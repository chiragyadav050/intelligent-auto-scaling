"""Tests for dashboard.storage.repository."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from dashboard.ingest.parser import build_payload
from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)


def _make_payload(
    *,
    started_at: datetime,
    status: str = "passed",
    failed: int = 0,
    test_results: tuple[TestResult, ...] | None = None,
    coverage: tuple[CoverageModule, ...] | None = None,
    coverage_pct: float | None = 80.0,
) -> IngestPayload:
    summary = RunSummary(
        started_at=started_at,
        finished_at=started_at,
        trigger="cli",
        status=status,
        duration_ms=1500,
        total=2,
        passed=2 - failed,
        failed=failed,
        skipped=0,
        errors=0,
        coverage_pct=coverage_pct,
        pytest_exit_code=0 if failed == 0 else 1,
    )
    return IngestPayload(
        summary=summary,
        test_results=test_results
        or (
            TestResult(
                nodeid="tests/test_a.py::test_one",
                module="tests.test_a",
                file="tests/test_a.py",
                classname=None,
                name="test_one",
                outcome="passed",
                duration_ms=10,
            ),
            TestResult(
                nodeid="tests/test_a.py::test_two",
                module="tests.test_a",
                file="tests/test_a.py",
                classname=None,
                name="test_two",
                outcome="failed" if failed else "passed",
                duration_ms=20,
                error_message="boom" if failed else None,
            ),
        ),
        coverage=coverage
        or (
            CoverageModule(
                module_path="app/routes.py",
                statements=80,
                missed=10,
                percent=87.5,
            ),
        ),
    )


@pytest.mark.unit
class TestRunRepository:
    def test_insert_run_round_trip(self, repo, now):
        payload = _make_payload(started_at=now)
        run_id = repo.insert_run(payload)
        assert run_id == 1

        row = repo.get_run(run_id)
        assert row is not None
        assert row["status"] == "passed"
        assert row["coverage_pct"] == pytest.approx(80.0)

        results = repo.test_results_for_run(run_id)
        assert len(results) == 2
        coverage = repo.coverage_for_run(run_id)
        assert coverage[0]["module_path"] == "app/routes.py"

    def test_latest_runs_orders_by_started_at_desc(self, repo, now):
        for i in range(3):
            started = now.replace(minute=i)
            repo.insert_run(_make_payload(started_at=started))
        latest = repo.latest_runs(limit=10)
        assert [r["started_at"] for r in latest] == sorted(
            (r["started_at"] for r in latest), reverse=True
        )

    def test_flaky_index_records_transitions(self, repo, now):
        # Run 1: test_two passes
        repo.insert_run(_make_payload(started_at=now))
        # Run 2: test_two fails -> 1 transition
        repo.insert_run(_make_payload(started_at=now.replace(minute=1), failed=1))
        # Run 3: test_two passes -> 2 transitions
        repo.insert_run(_make_payload(started_at=now.replace(minute=2)))

        flaky = repo.flaky_top(limit=10, min_runs=1)
        by_node = {row["nodeid"]: row for row in flaky}
        flapping = by_node["tests/test_a.py::test_two"]
        assert flapping["run_count"] == 3
        assert flapping["transitions"] == 2
        assert flapping["fail_count"] == 1
        assert flapping["flake_score"] == pytest.approx(2 / 2)  # 2 transitions / (3-1)

        stable = by_node["tests/test_a.py::test_one"]
        assert stable["transitions"] == 0
        assert stable["flake_score"] == 0.0

    def test_slowest_tests_orders_by_duration(self, repo, now):
        results = (
            TestResult(
                nodeid="tests/test_a.py::fast",
                module="tests.test_a",
                file="tests/test_a.py",
                name="fast",
                outcome="passed",
                duration_ms=5,
            ),
            TestResult(
                nodeid="tests/test_a.py::slow",
                module="tests.test_a",
                file="tests/test_a.py",
                name="slow",
                outcome="passed",
                duration_ms=500,
            ),
        )
        run_id = repo.insert_run(_make_payload(started_at=now, test_results=results))
        slowest = repo.slowest_tests(run_id, limit=2)
        assert slowest[0]["nodeid"].endswith("slow")
        assert slowest[1]["nodeid"].endswith("fast")

    def test_rollback_on_bad_outcome(self, repo, now):
        bad = TestResult(
            nodeid="tests/x.py::bad",
            module="tests.x",
            file="tests/x.py",
            name="bad",
            outcome="not-a-real-outcome",  # violates CHECK constraint
            duration_ms=1,
        )
        payload = _make_payload(started_at=now, test_results=(bad,))
        with pytest.raises(Exception):
            repo.insert_run(payload)
        # The run row should have been rolled back too.
        assert repo.latest_run() is None
