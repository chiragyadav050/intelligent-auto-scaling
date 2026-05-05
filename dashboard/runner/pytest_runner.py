"""Run pytest in a subprocess and collect structured artifacts.

Why subprocess: pytest mutates `sys.modules`, registers signal handlers, and
imports the project under test. Running in-process would corrupt the
dashboard's Flask app. The subprocess also lets us enforce a wall-clock
timeout cleanly via SIGTERM.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Sequence

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunOptions:
    repo_root: Path
    timeout_seconds: int = 1800
    pytest_args: tuple[str, ...] = field(default_factory=tuple)
    enable_coverage: bool = True
    keep_artifacts: bool = False
    extra_env: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RunArtifacts:
    started_at: datetime
    finished_at: datetime
    exit_code: Optional[int]
    timed_out: bool
    pytest_report: Mapping[str, object]
    coverage_report: Optional[Mapping[str, object]]
    stdout: str
    stderr: str
    git_sha: Optional[str]


class PytestRunner:
    """Drives pytest via subprocess and collects JSON artifacts."""

    def __init__(self, options: RunOptions) -> None:
        if not options.repo_root.is_dir():
            raise FileNotFoundError(
                f"repo_root does not exist: {options.repo_root}"
            )
        self._opts = options

    def run(self) -> RunArtifacts:
        workdir = Path(tempfile.mkdtemp(prefix="dashboard-run-"))
        json_report = workdir / "json-report.json"
        coverage_json = workdir / "coverage.json"
        stdout = ""
        stderr = ""
        exit_code: Optional[int] = None
        timed_out = False
        started_at = datetime.now(timezone.utc)

        try:
            cmd = self._build_command(json_report, coverage_json)
            env = self._build_env()
            logger.info(
                "Launching pytest subprocess",
                extra={"cmd": cmd, "cwd": str(self._opts.repo_root)},
            )
            try:
                completed = subprocess.run(
                    cmd,
                    cwd=str(self._opts.repo_root),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=self._opts.timeout_seconds,
                    check=False,
                )
                stdout = completed.stdout
                stderr = completed.stderr
                exit_code = completed.returncode
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                stdout = (exc.stdout or b"").decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = (exc.stderr or b"").decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                logger.error(
                    "pytest subprocess timed out",
                    extra={"timeout_seconds": self._opts.timeout_seconds},
                )
            finished_at = datetime.now(timezone.utc)

            pytest_report = self._safe_load_json(json_report) or {}
            coverage_report = (
                self._safe_load_json(coverage_json)
                if self._opts.enable_coverage
                else None
            )
            git_sha = self._capture_git_sha()

            return RunArtifacts(
                started_at=started_at,
                finished_at=finished_at,
                exit_code=exit_code,
                timed_out=timed_out,
                pytest_report=pytest_report,
                coverage_report=coverage_report,
                stdout=stdout,
                stderr=stderr,
                git_sha=git_sha,
            )
        finally:
            if not self._opts.keep_artifacts:
                shutil.rmtree(workdir, ignore_errors=True)

    # ----- helpers ------------------------------------------------------ #

    def _build_command(
        self, json_report: Path, coverage_json: Path
    ) -> list[str]:
        cmd: list[str] = [
            sys.executable,
            "-m",
            "pytest",
            "--json-report",
            f"--json-report-file={json_report}",
            "--json-report-omit=keywords,collectors,warnings",
        ]
        if self._opts.enable_coverage:
            cmd.extend(
                [
                    "--cov",
                    "--cov-report=",  # suppress terminal coverage
                    f"--cov-report=json:{coverage_json}",
                ]
            )
        cmd.extend(self._opts.pytest_args)
        return cmd

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        # Force unbuffered output so timeouts capture the latest line.
        env["PYTHONUNBUFFERED"] = "1"
        # Ensure repo root is on sys.path for `tests/conftest.py`'s
        # `from autoscaler.collector.base import MetricSnapshot` import.
        existing = env.get("PYTHONPATH", "")
        repo = str(self._opts.repo_root)
        env["PYTHONPATH"] = f"{repo}:{existing}" if existing else repo
        env.update(self._opts.extra_env)
        return env

    @staticmethod
    def _safe_load_json(path: Path) -> Optional[Mapping[str, object]]:
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning(
                "Failed to parse JSON artifact", extra={"path": str(path), "error": str(exc)}
            )
            return None

    def _capture_git_sha(self) -> Optional[str]:
        git = shutil.which("git")
        if not git:
            return None
        try:
            result = subprocess.run(
                [git, "rev-parse", "HEAD"],
                cwd=str(self._opts.repo_root),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        sha = result.stdout.strip()
        return sha or None


def default_pytest_args(
    *,
    include_slow: bool = False,
    include_aws: bool = False,
    extra: Sequence[str] = (),
) -> tuple[str, ...]:
    """Build pytest -m expression honouring the project's marker convention."""
    excluded: list[str] = []
    if not include_slow:
        excluded.append("slow")
    if not include_aws:
        excluded.append("requires_aws")
    args: list[str] = []
    if excluded:
        expr = " and ".join(f"not {m}" for m in excluded)
        args.extend(["-m", expr])
    args.extend(extra)
    return tuple(args)
