"""Flask integration tests for the dashboard blueprint.

Boots create_app() with DASHBOARD_DB_PATH pointing at a tmp SQLite file that
we pre-populate with one passed run + one failed run.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)
from dashboard.storage.repository import RunRepository


def _seed(repo: RunRepository) -> None:
    base = datetime(2026, 5, 5, 10, 0, 0, tzinfo=timezone.utc)
    repo.insert_run(
        IngestPayload(
            summary=RunSummary(
                started_at=base,
                finished_at=base,
                trigger="cli",
                status="passed",
                duration_ms=1500,
                total=2,
                passed=2,
                failed=0,
                skipped=0,
                errors=0,
                coverage_pct=82.0,
                pytest_exit_code=0,
                git_sha="abcdef1234",
            ),
            test_results=(
                TestResult(
                    nodeid="tests/test_a.py::test_one",
                    module="tests.test_a",
                    file="tests/test_a.py",
                    name="test_one",
                    outcome="passed",
                    duration_ms=10,
                ),
                TestResult(
                    nodeid="tests/test_a.py::test_two",
                    module="tests.test_a",
                    file="tests/test_a.py",
                    name="test_two",
                    outcome="passed",
                    duration_ms=20,
                ),
            ),
            coverage=(
                CoverageModule(
                    module_path="app/routes.py",
                    statements=80,
                    missed=10,
                    percent=87.5,
                ),
            ),
        )
    )
    repo.insert_run(
        IngestPayload(
            summary=RunSummary(
                started_at=base.replace(hour=11),
                finished_at=base.replace(hour=11),
                trigger="ci",
                status="failed",
                duration_ms=2000,
                total=2,
                passed=1,
                failed=1,
                skipped=0,
                errors=0,
                coverage_pct=80.0,
                pytest_exit_code=1,
                git_sha="abcdef1234",
            ),
            test_results=(
                TestResult(
                    nodeid="tests/test_a.py::test_one",
                    module="tests.test_a",
                    file="tests/test_a.py",
                    name="test_one",
                    outcome="passed",
                    duration_ms=10,
                ),
                TestResult(
                    nodeid="tests/test_a.py::test_two",
                    module="tests.test_a",
                    file="tests/test_a.py",
                    name="test_two",
                    outcome="failed",
                    duration_ms=30,
                    error_message="AssertionError: nope",
                    error_trace="Traceback...\n  AssertionError",
                ),
            ),
            coverage=(
                CoverageModule(
                    module_path="app/routes.py",
                    statements=80,
                    missed=12,
                    percent=85.0,
                ),
            ),
        )
    )


@pytest.fixture
def app(tmp_path):
    db_path = tmp_path / "dashboard.db"
    repo = RunRepository.from_path(db_path)
    _seed(repo)
    repo.close()

    os.environ["DASHBOARD_DB_PATH"] = str(db_path)
    os.environ["DASHBOARD_ENABLED"] = "true"
    os.environ["APP_ENV"] = "development"

    from app import create_app

    app = create_app("development")
    app.config["TESTING"] = True
    app.config["DASHBOARD_DB_PATH"] = str(db_path)

    yield app

    os.environ.pop("DASHBOARD_DB_PATH", None)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.mark.integration
class TestDashboardHtml:
    def test_index_renders(self, client):
        resp = client.get("/dashboard/")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Testing Dashboard" in body
        assert "Run #2" in body  # latest

    def test_runs_list_renders(self, client):
        resp = client.get("/dashboard/runs")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Run #1" in body or "#1" in body
        assert "Run #2" in body or "#2" in body

    def test_run_detail_failure_shown(self, client):
        resp = client.get("/dashboard/runs/2")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "AssertionError" in body
        assert "test_two" in body

    def test_run_detail_404(self, client):
        resp = client.get("/dashboard/runs/99")
        assert resp.status_code == 404
        assert "doesn&#39;t exist" in resp.get_data(as_text=True) or "doesn't exist" in resp.get_data(as_text=True)

    def test_coverage_page(self, client):
        resp = client.get("/dashboard/coverage")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "app/routes.py" in body

    def test_flaky_page(self, client):
        resp = client.get("/dashboard/flaky")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "test_two" in body  # has 1 transition between runs


@pytest.mark.integration
class TestDashboardApi:
    def test_runs_json(self, client):
        resp = client.get("/dashboard/api/runs")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["count"] == 2
        ids = [r["id"] for r in payload["runs"]]
        assert ids == sorted(ids, reverse=True)

    def test_run_detail_json(self, client):
        resp = client.get("/dashboard/api/runs/2")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["run"]["id"] == 2
        assert payload["run"]["status"] == "failed"
        outcomes = {r["outcome"] for r in payload["results"]}
        assert "failed" in outcomes
        assert payload["coverage"][0]["module_path"] == "app/routes.py"

    def test_run_detail_json_404(self, client):
        resp = client.get("/dashboard/api/runs/9999")
        assert resp.status_code == 404

    def test_coverage_json(self, client):
        resp = client.get("/dashboard/api/coverage")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["run"]["id"] == 2
        assert len(payload["modules"]) == 1

    def test_flaky_json(self, client):
        resp = client.get("/dashboard/api/flaky")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["count"] >= 1

    def test_health_json(self, client):
        resp = client.get("/dashboard/api/health")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["status"] == "ok"
        assert payload["has_runs"] is True
        assert payload["latest_run_id"] == 2

    def test_disabled_dashboard_returns_404(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DASHBOARD_ENABLED", "false")
        from app import create_app

        app = create_app("development")
        client = app.test_client()
        resp = client.get("/dashboard/")
        assert resp.status_code == 404
