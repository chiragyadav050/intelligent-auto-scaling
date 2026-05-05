"""Tests for dashboard.ingest.parser."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from dashboard.ingest.parser import (
    build_payload,
    parse_coverage_json,
    parse_pytest_json_report,
    summarise,
)


@pytest.mark.unit
class TestParsePytestJsonReport:
    def test_extracts_test_results(self, sample_pytest_report):
        results, summary = parse_pytest_json_report(sample_pytest_report)
        assert summary["total"] == 4
        assert len(results) == 4

        by_node = {r.nodeid: r for r in results}
        passed = by_node["tests/test_a.py::test_pass"]
        assert passed.outcome == "passed"
        assert passed.module == "tests.test_a"
        assert passed.file == "tests/test_a.py"
        assert passed.classname is None
        assert passed.duration_ms == 11

    def test_classname_extracted_for_methods(self, sample_pytest_report):
        results, _ = parse_pytest_json_report(sample_pytest_report)
        failed = next(r for r in results if r.outcome == "failed")
        assert failed.classname == "TestThing"
        assert failed.name == "test_fail"
        assert failed.error_message == "AssertionError: nope"
        assert failed.error_trace is not None and "line 42" in failed.error_trace

    def test_handles_missing_optional_fields(self):
        results, summary = parse_pytest_json_report({})
        assert results == ()
        assert summary == {}

    def test_unknown_outcome_falls_back_to_error(self):
        report = {
            "tests": [
                {
                    "nodeid": "tests/test_x.py::test_weird",
                    "outcome": "unexpected-outcome",
                }
            ]
        }
        results, _ = parse_pytest_json_report(report)
        assert results[0].outcome == "error"


@pytest.mark.unit
class TestParseCoverageJson:
    def test_extracts_modules_and_overall(self, sample_coverage_report):
        modules, overall = parse_coverage_json(sample_coverage_report)
        assert overall == pytest.approx(73.5)
        by_path = {m.module_path: m for m in modules}
        assert by_path["app/routes.py"].percent == pytest.approx(87.5)
        assert by_path["app/routes.py"].statements == 80
        assert by_path["app/routes.py"].missed == 10

    def test_empty_report(self):
        modules, overall = parse_coverage_json({})
        assert modules == ()
        assert overall is None


@pytest.mark.unit
class TestSummarise:
    def test_uses_pytest_duration_when_available(self, sample_pytest_report):
        started = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
        finished = started + timedelta(seconds=999)
        summary = summarise(
            started_at=started,
            finished_at=finished,
            trigger="cli",
            pytest_report=sample_pytest_report,
            coverage_pct=73.5,
            pytest_exit_code=1,
        )
        # Pytest reported 1.234s, so wall-clock is ignored.
        assert summary.duration_ms == 1234
        assert summary.status == "failed"
        assert summary.coverage_pct == pytest.approx(73.5)

    def test_falls_back_to_wallclock_when_pytest_duration_missing(self):
        started = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
        finished = started + timedelta(seconds=2)
        summary = summarise(
            started_at=started,
            finished_at=finished,
            trigger="cli",
            pytest_report={"summary": {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "error": 0}},
            coverage_pct=None,
            pytest_exit_code=5,
        )
        assert summary.duration_ms == 2000
        assert summary.status == "errored"

    def test_passed_status_for_zero_exit(self, sample_pytest_report):
        started = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
        summary = summarise(
            started_at=started,
            finished_at=started,
            trigger="manual",
            pytest_report=sample_pytest_report,
            coverage_pct=None,
            pytest_exit_code=0,
        )
        assert summary.status == "passed"


@pytest.mark.unit
def test_build_payload_combines_everything(sample_pytest_report, sample_coverage_report):
    started = datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)
    finished = started + timedelta(seconds=2)
    payload = build_payload(
        started_at=started,
        finished_at=finished,
        trigger="ci",
        pytest_report=sample_pytest_report,
        coverage_report=sample_coverage_report,
        pytest_exit_code=1,
        git_sha="deadbeef",
        notes=None,
    )
    assert payload.summary.coverage_pct == pytest.approx(73.5)
    assert payload.summary.git_sha == "deadbeef"
    assert len(payload.test_results) == 4
    assert len(payload.coverage) == 2
