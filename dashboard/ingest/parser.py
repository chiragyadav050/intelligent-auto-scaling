"""Translate pytest-json-report and coverage.py JSON into IngestPayload.

Kept free of I/O concerns and Flask imports so it can be unit-tested with
fixture dicts only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)

# pytest-json-report uses these outcome strings; map to our schema's CHECK list.
_OUTCOME_MAP = {
    "passed": "passed",
    "failed": "failed",
    "skipped": "skipped",
    "error": "error",
    "xfailed": "xfailed",
    "xpassed": "xpassed",
}


def _to_ms(seconds: Any) -> int:
    try:
        return int(round(float(seconds) * 1000))
    except (TypeError, ValueError):
        return 0


def _split_nodeid(nodeid: str) -> tuple[str, Optional[str], str, str]:
    """Returns (file, classname, name, module).

    pytest nodeids look like:
        tests/test_foo.py::TestClass::test_method
        tests/test_foo.py::test_func
    """
    parts = nodeid.split("::")
    file_part = parts[0]
    classname: Optional[str] = None
    name: str
    if len(parts) == 1:
        name = file_part.rsplit("/", 1)[-1]
    elif len(parts) == 2:
        name = parts[1]
    else:
        classname = parts[1]
        name = "::".join(parts[2:])

    module = (
        file_part.replace("\\", "/")
        .removesuffix(".py")
        .replace("/", ".")
        .lstrip(".")
    )
    return file_part, classname, name, module


def _extract_error(test_obj: Mapping[str, Any]) -> tuple[Optional[str], Optional[str]]:
    """pytest-json-report stores failure details under call.crash and call.longrepr."""
    for phase in ("call", "setup", "teardown"):
        node = test_obj.get(phase) or {}
        crash = node.get("crash") or {}
        message = crash.get("message")
        longrepr = node.get("longrepr")
        if message or longrepr:
            return (
                str(message) if message else None,
                str(longrepr) if longrepr else None,
            )
    return None, None


def parse_pytest_json_report(
    report: Mapping[str, Any],
) -> tuple[tuple[TestResult, ...], Mapping[str, Any]]:
    """Returns (test_results, summary_meta).

    summary_meta is the raw `summary` dict from pytest-json-report so the
    caller can build a RunSummary that knows about coverage / timing.
    """
    tests = report.get("tests") or []
    results: list[TestResult] = []
    for t in tests:
        nodeid = str(t.get("nodeid", "")).strip()
        if not nodeid:
            continue
        file_part, classname, name, module = _split_nodeid(nodeid)
        outcome = _OUTCOME_MAP.get(str(t.get("outcome")), "error")
        # Total duration = setup + call + teardown.
        duration = sum(
            float((t.get(p) or {}).get("duration", 0.0) or 0.0)
            for p in ("setup", "call", "teardown")
        )
        message, trace = _extract_error(t)
        results.append(
            TestResult(
                nodeid=nodeid,
                module=module,
                file=file_part,
                classname=classname,
                name=name,
                outcome=outcome,
                duration_ms=_to_ms(duration),
                error_message=message,
                error_trace=trace,
            )
        )
    summary = report.get("summary") or {}
    return tuple(results), summary


def parse_coverage_json(
    report: Mapping[str, Any],
) -> tuple[tuple[CoverageModule, ...], Optional[float]]:
    """Coverage.py JSON (`coverage json -o coverage.json`).

    Returns (per-module rows, overall percent).
    """
    files = report.get("files") or {}
    modules: list[CoverageModule] = []
    for path, data in files.items():
        summary = data.get("summary") or {}
        statements = int(summary.get("num_statements", 0) or 0)
        missed = int(summary.get("missing_lines", 0) or 0)
        branches = int(summary.get("num_branches", 0) or 0)
        partial = int(summary.get("num_partial_branches", 0) or 0)
        percent = float(summary.get("percent_covered", 0.0) or 0.0)
        modules.append(
            CoverageModule(
                module_path=str(path),
                statements=statements,
                missed=missed,
                branches=branches,
                partial=partial,
                percent=percent,
            )
        )
    overall = report.get("totals", {}).get("percent_covered")
    overall_pct = float(overall) if overall is not None else None
    return tuple(modules), overall_pct


def _classify_status(
    summary_meta: Mapping[str, Any], pytest_exit_code: Optional[int]
) -> str:
    if pytest_exit_code in (None, 0):
        return "passed"
    if pytest_exit_code == 1:
        return "failed"
    if pytest_exit_code == 5:
        # No tests collected — treat as errored so it's visible in the UI.
        return "errored"
    if int(summary_meta.get("failed", 0) or 0) > 0:
        return "failed"
    if int(summary_meta.get("error", 0) or 0) > 0:
        return "errored"
    return "errored"


def summarise(
    *,
    started_at: datetime,
    finished_at: datetime,
    trigger: str,
    pytest_report: Mapping[str, Any],
    coverage_pct: Optional[float],
    pytest_exit_code: Optional[int],
    git_sha: Optional[str] = None,
    notes: Optional[str] = None,
) -> RunSummary:
    summary_meta = pytest_report.get("summary") or {}
    duration_ms = _to_ms(pytest_report.get("duration", 0.0))
    if duration_ms <= 0:
        duration_ms = int(
            round((finished_at - started_at).total_seconds() * 1000)
        )

    return RunSummary(
        started_at=started_at,
        finished_at=finished_at,
        trigger=trigger,
        status=_classify_status(summary_meta, pytest_exit_code),
        duration_ms=duration_ms,
        total=int(summary_meta.get("total", 0) or 0),
        passed=int(summary_meta.get("passed", 0) or 0),
        failed=int(summary_meta.get("failed", 0) or 0),
        skipped=int(summary_meta.get("skipped", 0) or 0),
        errors=int(summary_meta.get("error", 0) or 0),
        coverage_pct=coverage_pct,
        pytest_exit_code=pytest_exit_code,
        git_sha=git_sha,
        notes=notes,
    )


def build_payload(
    *,
    started_at: datetime,
    finished_at: datetime,
    trigger: str,
    pytest_report: Mapping[str, Any],
    coverage_report: Optional[Mapping[str, Any]],
    pytest_exit_code: Optional[int],
    git_sha: Optional[str] = None,
    notes: Optional[str] = None,
) -> IngestPayload:
    test_results, _ = parse_pytest_json_report(pytest_report)
    coverage_modules: tuple[CoverageModule, ...] = ()
    coverage_pct: Optional[float] = None
    if coverage_report:
        coverage_modules, coverage_pct = parse_coverage_json(coverage_report)
    summary = summarise(
        started_at=started_at,
        finished_at=finished_at,
        trigger=trigger,
        pytest_report=pytest_report,
        coverage_pct=coverage_pct,
        pytest_exit_code=pytest_exit_code,
        git_sha=git_sha,
        notes=notes,
    )
    return IngestPayload(
        summary=summary,
        test_results=test_results,
        coverage=coverage_modules,
    )


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
