"""Tests for Phase 3 — auth gates, queue behaviour, POST endpoints, scheduler."""

from __future__ import annotations

import os
import threading
import time
from base64 import b64encode
from datetime import datetime, timezone
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from dashboard.runner.queue import RunQueue, TriggerRequest, reset_queue_for_tests
from dashboard.scheduler.scheduler import SchedulerLeader
from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)
from dashboard.storage.repository import RunRepository


def _seed(db_path: Path) -> None:
    repo = RunRepository.from_path(db_path)
    repo.insert_run(
        IngestPayload(
            summary=RunSummary(
                started_at=datetime(2026, 5, 5, 10, tzinfo=timezone.utc),
                finished_at=datetime(2026, 5, 5, 10, tzinfo=timezone.utc),
                trigger="cli",
                status="passed",
                duration_ms=1000,
                total=1,
                passed=1,
                failed=0,
                skipped=0,
                errors=0,
                coverage_pct=80.0,
                pytest_exit_code=0,
            ),
            test_results=(
                TestResult(
                    nodeid="tests/test_a.py::t",
                    module="tests.test_a",
                    file="tests/test_a.py",
                    name="t",
                    outcome="passed",
                    duration_ms=10,
                ),
            ),
            coverage=(
                CoverageModule(module_path="app/x.py", statements=10, missed=2, percent=80.0),
            ),
        )
    )
    repo.close()


def _basic_header(user: str, password: str) -> str:
    raw = f"{user}:{password}".encode("utf-8")
    return "Basic " + b64encode(raw).decode("ascii")


@pytest.fixture(autouse=True)
def _reset_queue_singleton():
    reset_queue_for_tests()
    yield
    reset_queue_for_tests()


@pytest.fixture
def base_env(tmp_path, monkeypatch):
    db_path = tmp_path / "dashboard.db"
    _seed(db_path)
    monkeypatch.setenv("DASHBOARD_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("DASHBOARD_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("DASHBOARD_QUEUE_AUTOSTART", "false")
    # Each test owns its own auth state — reject inheritance from the
    # parent process so a Flask host with auth on doesn't poison its own
    # auth-off test cases.
    monkeypatch.delenv("DASHBOARD_AUTH_USER", raising=False)
    monkeypatch.delenv("DASHBOARD_AUTH_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("DASHBOARD_INGEST_TOKEN", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    return db_path


def _make_app(env: str = "development", **config_overrides):
    from app import create_app

    app = create_app(env)
    app.config["TESTING"] = True
    app.config.update(config_overrides)
    return app


@pytest.mark.integration
class TestAuthGates:
    def test_trigger_open_in_dev_without_creds(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.post("/dashboard/api/runs/trigger", json={"trigger": "manual"})
        # No auth configured + dev env → request goes through, queue rejects because
        # no worker is running, but the auth gate itself didn't block it.
        # The endpoint should not return 401 / 503.
        assert resp.status_code in (202, 409)

    def test_trigger_blocked_in_production_without_creds(self, base_env, monkeypatch):
        monkeypatch.setenv("APP_ENV", "production")
        app = _make_app("production")
        client = app.test_client()
        resp = client.post("/dashboard/api/runs/trigger", json={})
        assert resp.status_code == 503

    def test_trigger_requires_correct_password(self, base_env):
        password_hash = generate_password_hash("hunter2")
        app = _make_app(
            "development",
            DASHBOARD_AUTH_USER="ops",
            DASHBOARD_AUTH_PASSWORD_HASH=password_hash,
        )
        client = app.test_client()

        # No header → 401
        resp = client.post("/dashboard/api/runs/trigger", json={})
        assert resp.status_code == 401
        assert resp.headers.get("WWW-Authenticate", "").startswith("Basic")

        # Wrong password → 401
        resp = client.post(
            "/dashboard/api/runs/trigger",
            headers={"Authorization": _basic_header("ops", "nope")},
            json={},
        )
        assert resp.status_code == 401

        # Correct creds → accepted
        resp = client.post(
            "/dashboard/api/runs/trigger",
            headers={"Authorization": _basic_header("ops", "hunter2")},
            json={},
        )
        assert resp.status_code in (202, 409)

    def test_ingest_token_gate(self, base_env):
        app = _make_app(
            "development",
            DASHBOARD_INGEST_TOKEN="secret-token",
        )
        client = app.test_client()

        body = {
            "trigger": "ci",
            "git_sha": "deadbeef",
            "started_at": "2026-05-05T12:00:00Z",
            "finished_at": "2026-05-05T12:00:30Z",
            "pytest_exit_code": 0,
            "pytest_report": {
                "duration": 0.1,
                "summary": {"total": 1, "passed": 1, "failed": 0, "skipped": 0, "error": 0},
                "tests": [
                    {
                        "nodeid": "tests/x.py::ok",
                        "outcome": "passed",
                        "call": {"duration": 0.05},
                    }
                ],
            },
        }

        # No header → 401
        resp = client.post("/dashboard/api/runs", json=body)
        assert resp.status_code == 401

        # Wrong token → 403
        resp = client.post(
            "/dashboard/api/runs",
            headers={"Authorization": "Bearer wrong"},
            json=body,
        )
        assert resp.status_code == 403

        # Correct token → 201
        resp = client.post(
            "/dashboard/api/runs",
            headers={"Authorization": "Bearer secret-token"},
            json=body,
        )
        assert resp.status_code == 201
        payload = resp.get_json()
        assert payload["status"] == "passed"
        assert payload["run_id"] >= 1

    def test_ingest_validates_payload_shape(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.post("/dashboard/api/runs", json={"foo": "bar"})
        assert resp.status_code == 400


@pytest.mark.integration
class TestRunQueueRejection:
    def test_busy_worker_returns_409(self, base_env):
        """Hold the slot manually so the next trigger gets a 409."""
        from dashboard.runner.queue import get_queue

        q = get_queue()
        # Don't start the worker — keep one item parked in the queue so the
        # next enqueue trips Queue.Full (depth=1).
        q._q.put_nowait(
            TriggerRequest(
                trigger="manual",
                repo_root=Path("/tmp"),
                db_path=base_env,
                timeout_seconds=10,
            )
        )

        app = _make_app("development")
        client = app.test_client()
        resp = client.post("/dashboard/api/runs/trigger", json={})
        assert resp.status_code == 409


@pytest.mark.unit
class TestRunQueueWorker:
    def test_worker_executes_callable(self, tmp_path):
        """Smoke-test: worker drains a request without crashing.

        We don't actually run pytest here (too slow); this test just verifies
        the lifecycle methods don't deadlock.
        """
        q = RunQueue()
        q.start()
        try:
            assert q.state().backlog == 0
        finally:
            q.stop(timeout=2.0)


@pytest.mark.unit
class TestSchedulerLeader:
    def test_only_one_acquires(self, tmp_path):
        lock_path = tmp_path / "leader.lock"
        a = SchedulerLeader(lock_path)
        b = SchedulerLeader(lock_path)
        try:
            assert a.acquire() is True
            assert b.acquire() is False
        finally:
            a.release()
            b.release()

    def test_release_lets_next_acquire(self, tmp_path):
        lock_path = tmp_path / "leader.lock"
        a = SchedulerLeader(lock_path)
        assert a.acquire() is True
        a.release()
        b = SchedulerLeader(lock_path)
        try:
            assert b.acquire() is True
        finally:
            b.release()


@pytest.mark.integration
class TestHealthShowsQueue:
    def test_health_includes_queue_state(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.get("/dashboard/api/health")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert "queue" in payload
        assert payload["queue"]["in_flight"] is False
        assert payload["queue"]["backlog"] == 0
