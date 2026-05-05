"""Fixtures for dashboard tests.

Kept separate from the autoscaler conftest so the dashboard tests do not
need the heavy `autoscaler.collector` import path.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from dashboard.storage.repository import RunRepository


@pytest.fixture
def repo(tmp_path: Path) -> RunRepository:
    db_path = tmp_path / "dashboard.db"
    repo = RunRepository.from_path(db_path)
    yield repo
    repo.close()


@pytest.fixture
def now() -> datetime:
    return datetime(2026, 5, 5, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def sample_pytest_report() -> dict:
    """Mirror of pytest-json-report's emitted shape."""
    return {
        "duration": 1.234,
        "summary": {
            "total": 4,
            "passed": 2,
            "failed": 1,
            "skipped": 1,
            "error": 0,
        },
        "tests": [
            {
                "nodeid": "tests/test_a.py::test_pass",
                "outcome": "passed",
                "setup": {"duration": 0.001},
                "call": {"duration": 0.010},
                "teardown": {"duration": 0.000},
            },
            {
                "nodeid": "tests/test_a.py::TestThing::test_fail",
                "outcome": "failed",
                "setup": {"duration": 0.001},
                "call": {
                    "duration": 0.020,
                    "crash": {"message": "AssertionError: nope"},
                    "longrepr": "AssertionError: nope\n  at line 42",
                },
                "teardown": {"duration": 0.000},
            },
            {
                "nodeid": "tests/test_b.py::test_skip",
                "outcome": "skipped",
                "setup": {"duration": 0.000},
                "call": {"duration": 0.000},
                "teardown": {"duration": 0.000},
            },
            {
                "nodeid": "tests/test_b.py::test_other",
                "outcome": "passed",
                "setup": {"duration": 0.000},
                "call": {"duration": 0.005},
                "teardown": {"duration": 0.000},
            },
        ],
    }


@pytest.fixture
def sample_coverage_report() -> dict:
    """Mirror of `coverage json`'s emitted shape."""
    return {
        "totals": {"percent_covered": 73.5},
        "files": {
            "app/routes.py": {
                "summary": {
                    "num_statements": 80,
                    "missing_lines": 10,
                    "num_branches": 12,
                    "num_partial_branches": 2,
                    "percent_covered": 87.5,
                }
            },
            "autoscaler/safety/guard.py": {
                "summary": {
                    "num_statements": 200,
                    "missing_lines": 60,
                    "num_branches": 30,
                    "num_partial_branches": 4,
                    "percent_covered": 70.0,
                }
            },
        },
    }
