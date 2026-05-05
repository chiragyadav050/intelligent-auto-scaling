"""SQLite-backed repository for dashboard run history.

Single writer (the dashboard's run worker) plus many readers. WAL mode is
enabled in the schema; per-connection PRAGMAs are reapplied on open so an
in-memory test DB also gets sensible defaults.
"""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Iterable, Iterator, Optional

from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)

logger = logging.getLogger(__name__)

_SCHEMA_RESOURCE = "schema.sql"


def _load_schema() -> str:
    return (
        resources.files("dashboard.storage")
        .joinpath(_SCHEMA_RESOURCE)
        .read_text(encoding="utf-8")
    )


def _isoformat(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


class RunRepository:
    """Thin repository over SQLite. All public methods are transactional."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    # ----- lifecycle ---------------------------------------------------- #

    @classmethod
    def from_path(cls, db_path: Path | str) -> "RunRepository":
        path = Path(db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), isolation_level=None, timeout=30.0)
        repo = cls(conn)
        repo.init_schema()
        return repo

    def init_schema(self) -> None:
        self._conn.executescript(_load_schema())

    def close(self) -> None:
        with contextlib.suppress(sqlite3.Error):
            self._conn.close()

    # ----- writes ------------------------------------------------------- #

    def insert_run(self, payload: IngestPayload) -> int:
        """Atomically insert a run, its test results, coverage, and refresh
        the flaky index. Returns the new run id."""
        summary = payload.summary
        cur = self._conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute(
                """
                INSERT INTO runs (
                    started_at, finished_at, trigger, git_sha, status,
                    duration_ms, total, passed, failed, skipped, errors,
                    coverage_pct, pytest_exit_code, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _isoformat(summary.started_at),
                    _isoformat(summary.finished_at),
                    summary.trigger,
                    summary.git_sha,
                    summary.status,
                    summary.duration_ms,
                    summary.total,
                    summary.passed,
                    summary.failed,
                    summary.skipped,
                    summary.errors,
                    summary.coverage_pct,
                    summary.pytest_exit_code,
                    summary.notes,
                ),
            )
            run_id = int(cur.lastrowid or 0)

            self._insert_test_results(cur, run_id, payload.test_results)
            self._insert_coverage(cur, run_id, payload.coverage)
            self._refresh_flaky_index(cur, run_id, payload.test_results)

            cur.execute("COMMIT")
            return run_id
        except Exception:
            with contextlib.suppress(sqlite3.Error):
                cur.execute("ROLLBACK")
            raise

    @staticmethod
    def _insert_test_results(
        cur: sqlite3.Cursor, run_id: int, results: Iterable[TestResult]
    ) -> None:
        cur.executemany(
            """
            INSERT INTO test_results (
                run_id, nodeid, module, file, classname, name,
                outcome, duration_ms, error_message, error_trace
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    r.nodeid,
                    r.module,
                    r.file,
                    r.classname,
                    r.name,
                    r.outcome,
                    r.duration_ms,
                    r.error_message,
                    r.error_trace,
                )
                for r in results
            ],
        )

    @staticmethod
    def _insert_coverage(
        cur: sqlite3.Cursor, run_id: int, coverage: Iterable[CoverageModule]
    ) -> None:
        cur.executemany(
            """
            INSERT INTO coverage_modules (
                run_id, module_path, statements, missed, branches,
                partial, percent
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    c.module_path,
                    c.statements,
                    c.missed,
                    c.branches,
                    c.partial,
                    c.percent,
                )
                for c in coverage
            ],
        )

    def _refresh_flaky_index(
        self,
        cur: sqlite3.Cursor,
        run_id: int,
        results: Iterable[TestResult],
    ) -> None:
        """Update flaky_index for every nodeid touched by this run.

        Score is `transitions / max(run_count - 1, 1)`. A test that always
        passes or always fails scores 0; one that flips on every run scores 1.
        """
        now = _isoformat(datetime.now(timezone.utc))
        for r in results:
            prior = cur.execute(
                """
                SELECT outcome FROM test_results
                WHERE nodeid = ? AND run_id < ?
                ORDER BY run_id DESC
                LIMIT 1
                """,
                (r.nodeid, run_id),
            ).fetchone()

            existing = cur.execute(
                "SELECT fail_count, run_count, transitions FROM flaky_index WHERE nodeid = ?",
                (r.nodeid,),
            ).fetchone()

            fail_count = (existing["fail_count"] if existing else 0) + (
                1 if r.outcome in ("failed", "error") else 0
            )
            run_count = (existing["run_count"] if existing else 0) + 1
            transitions = (existing["transitions"] if existing else 0) + (
                1 if prior is not None and prior["outcome"] != r.outcome else 0
            )
            denom = max(run_count - 1, 1)
            flake_score = transitions / denom

            cur.execute(
                """
                INSERT INTO flaky_index (
                    nodeid, last_seen_run_id, fail_count, run_count,
                    transitions, flake_score, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(nodeid) DO UPDATE SET
                    last_seen_run_id = excluded.last_seen_run_id,
                    fail_count       = excluded.fail_count,
                    run_count        = excluded.run_count,
                    transitions      = excluded.transitions,
                    flake_score      = excluded.flake_score,
                    updated_at       = excluded.updated_at
                """,
                (
                    r.nodeid,
                    run_id,
                    fail_count,
                    run_count,
                    transitions,
                    flake_score,
                    now,
                ),
            )

    # ----- reads -------------------------------------------------------- #

    def latest_runs(self, limit: int = 25) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)
            )
        )

    def get_run(self, run_id: int) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM runs WHERE id = ?", (run_id,)
        ).fetchone()

    def latest_run(self) -> Optional[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()

    def test_results_for_run(self, run_id: int) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM test_results WHERE run_id = ? ORDER BY duration_ms DESC",
                (run_id,),
            )
        )

    def coverage_for_run(self, run_id: int) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                "SELECT * FROM coverage_modules WHERE run_id = ? ORDER BY module_path",
                (run_id,),
            )
        )

    def flaky_top(self, limit: int = 25, min_runs: int = 5) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                """
                SELECT * FROM flaky_index
                WHERE run_count >= ?
                ORDER BY flake_score DESC, fail_count DESC
                LIMIT ?
                """,
                (min_runs, limit),
            )
        )

    def slowest_tests(self, run_id: int, limit: int = 10) -> list[sqlite3.Row]:
        return list(
            self._conn.execute(
                """
                SELECT nodeid, duration_ms, outcome
                FROM test_results
                WHERE run_id = ?
                ORDER BY duration_ms DESC
                LIMIT ?
                """,
                (run_id, limit),
            )
        )


@contextlib.contextmanager
def open_repository(db_path: Path | str) -> Iterator[RunRepository]:
    """Context manager that ensures the connection is closed."""
    repo = RunRepository.from_path(db_path)
    try:
        yield repo
    finally:
        repo.close()
