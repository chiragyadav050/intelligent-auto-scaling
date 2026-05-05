"""Phase 4 tests — model evaluation adapter, Models page, Prometheus metrics."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from dashboard.models_eval import (
    fingerprint_policy,
    ingest_evaluation_file,
    list_evaluations,
    parse_evaluation_report,
)
from dashboard.runner.queue import reset_queue_for_tests
from dashboard.storage.models import (
    CoverageModule,
    IngestPayload,
    RunSummary,
    TestResult,
)
from dashboard.storage.repository import RunRepository

# Mirrors the live evaluation_report.json shape exactly.
SAMPLE_REPORT = {
    "pattern": "daily",
    "duration_steps": 288,
    "strategies": {
        "reactive": {
            "name": "reactive",
            "total_scaling_events": 18,
            "avg_replicas": 11.22,
            "avg_cpu": 22.12,
            "avg_latency": 124.93,
            "max_latency": 223.34,
            "sla_violations": 0,
            "total_cost": 16160.0,
        },
        "predictive": {
            "name": "predictive",
            "total_scaling_events": 1,
            "avg_replicas": 2.71,
            "avg_cpu": 41.64,
            "avg_latency": 124.93,
            "max_latency": 223.34,
            "sla_violations": 0,
            "total_cost": 3905.0,
        },
        "rl_agent": {
            "name": "rl_agent",
            "total_scaling_events": 0,
            "avg_replicas": 2.0,
            "avg_cpu": 57.45,
            "avg_latency": 155.91,
            "max_latency": 991.56,
            "sla_violations": 1,
            "total_cost": 2870.0,
        },
    },
    "rl_vs_reactive": {
        "cost_savings_pct": 82.2,
        "latency_improvement_pct": -24.8,
        "fewer_sla_violations": -1,
    },
    "rl_vs_predictive": {
        "cost_savings_pct": 26.5,
    },
}


def _seed_run(repo: RunRepository) -> None:
    """Phase 1 prerequisite — at least one pytest run row exists."""
    base = datetime(2026, 5, 5, 10, tzinfo=timezone.utc)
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


@pytest.fixture(autouse=True)
def _reset_queue_singleton():
    reset_queue_for_tests()
    yield
    reset_queue_for_tests()


@pytest.fixture
def base_env(tmp_path, monkeypatch):
    db_path = tmp_path / "dashboard.db"
    repo = RunRepository.from_path(db_path)
    _seed_run(repo)
    repo.close()
    monkeypatch.setenv("DASHBOARD_ENABLED", "true")
    monkeypatch.setenv("DASHBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("DASHBOARD_QUEUE_AUTOSTART", "false")
    monkeypatch.delenv("DASHBOARD_AUTH_USER", raising=False)
    monkeypatch.delenv("DASHBOARD_AUTH_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("DASHBOARD_INGEST_TOKEN", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    return db_path


def _make_app(env: str = "development", **overrides):
    from app import create_app

    app = create_app(env)
    app.config["TESTING"] = True
    app.config.update(overrides)
    return app


# ----- Adapter ----------------------------------------------------------- #


@pytest.mark.unit
class TestParser:
    def test_parses_three_strategies(self):
        snap = parse_evaluation_report(SAMPLE_REPORT)
        assert snap.pattern == "daily"
        assert snap.duration_steps == 288
        assert {s.name for s in snap.strategies} == {"reactive", "predictive", "rl_agent"}
        assert snap.cost_savings_pct == pytest.approx(82.2)
        assert snap.total_sla_violations == 1

    def test_handles_missing_sections(self):
        snap = parse_evaluation_report({})
        assert snap.pattern == "unknown"
        assert snap.strategies == ()
        assert snap.cost_savings_pct is None

    def test_rl_property_returns_rl_agent(self):
        snap = parse_evaluation_report(SAMPLE_REPORT)
        assert snap.rl is not None
        assert snap.rl.name == "rl_agent"
        assert snap.rl.total_cost == pytest.approx(2870.0)


@pytest.mark.unit
class TestFingerprint:
    def test_fingerprint_is_stable(self, tmp_path):
        d = tmp_path / "policy"
        d.mkdir()
        (d / "policy.zip").write_bytes(b"abc")
        (d / "agent_meta.json").write_text("{}")
        a = fingerprint_policy(d)
        b = fingerprint_policy(d)
        assert a == b
        assert isinstance(a, str) and len(a) == 64

    def test_returns_none_when_dir_missing(self, tmp_path):
        assert fingerprint_policy(tmp_path / "nope") is None

    def test_returns_none_when_no_artifacts(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        assert fingerprint_policy(empty) is None

    def test_changes_when_policy_changes(self, tmp_path):
        d = tmp_path / "policy"
        d.mkdir()
        (d / "policy.zip").write_bytes(b"v1")
        a = fingerprint_policy(d)
        (d / "policy.zip").write_bytes(b"v2")
        b = fingerprint_policy(d)
        assert a != b


@pytest.mark.integration
class TestIngest:
    def test_inserts_evaluation(self, tmp_path):
        db = tmp_path / "dashboard.db"
        repo = RunRepository.from_path(db)
        repo.close()

        report_path = tmp_path / "evaluation_report.json"
        report_path.write_text(json.dumps(SAMPLE_REPORT))
        policy_dir = tmp_path / "policy"
        policy_dir.mkdir()
        (policy_dir / "policy.zip").write_bytes(b"binary")
        (policy_dir / "agent_meta.json").write_text("{}")

        eval_id = ingest_evaluation_file(
            db_path=db, report_path=report_path, policy_dir=policy_dir
        )
        assert eval_id == 1

        rows = list(list_evaluations(db, limit=10))
        assert len(rows) == 1
        row = rows[0]
        assert row["pattern"] == "daily"
        assert row["cost_savings_pct"] == pytest.approx(82.2)
        assert row["sla_violations"] == 1
        assert row["model_sha"] is not None
        assert json.loads(row["payload_json"])["strategies"]["rl_agent"]["total_cost"] == 2870.0

    def test_missing_report_raises(self, tmp_path):
        db = tmp_path / "dashboard.db"
        with pytest.raises(FileNotFoundError):
            ingest_evaluation_file(db_path=db, report_path=tmp_path / "missing.json")


# ----- Web surface ------------------------------------------------------- #


@pytest.mark.integration
class TestModelsView:
    def _seed_eval(self, db_path: Path) -> None:
        report = db_path.parent / "evaluation_report.json"
        report.write_text(json.dumps(SAMPLE_REPORT))
        ingest_evaluation_file(db_path=db_path, report_path=report)

    def test_models_page_renders(self, base_env):
        app = _make_app("development")
        client = app.test_client()

        # Empty state first
        resp = client.get("/dashboard/models")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "No evaluations recorded yet" in body

        # After ingest, the page surfaces the comparison
        self._seed_eval(base_env)
        resp = client.get("/dashboard/models")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Reactive" in body or "reactive" in body
        assert "rl_agent" in body
        assert "+82.2" in body or "82.2" in body
        assert "16,160" in body  # reactive cost

    def test_evaluations_api(self, base_env):
        self._seed_eval(base_env)
        app = _make_app("development")
        client = app.test_client()
        resp = client.get("/dashboard/api/models/evaluations")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["count"] == 1
        assert data["evaluations"][0]["pattern"] == "daily"

    def test_evaluation_detail_404(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.get("/dashboard/api/models/evaluations/9999")
        assert resp.status_code == 404


# ----- Prometheus metrics ----------------------------------------------- #


@pytest.mark.integration
class TestPrometheusMetrics:
    def test_emits_expected_series(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.get("/dashboard/metrics")
        assert resp.status_code == 200
        assert resp.content_type.startswith("text/plain")
        body = resp.get_data(as_text=True)
        assert "dashboard_runs_total " in body
        assert "dashboard_last_run_pass_rate" in body
        assert "dashboard_last_run_status{status=\"passed\"} 1" in body
        assert "dashboard_queue_in_flight 0" in body
        assert "dashboard_queue_backlog 0" in body
        assert "# HELP dashboard_runs_total" in body
        assert "# TYPE dashboard_runs_total counter" in body


@pytest.mark.integration
class TestExtendedHealth:
    def test_health_includes_dashboard_section(self, base_env):
        app = _make_app("development")
        client = app.test_client()
        resp = client.get("/health")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["status"] == "healthy"
        assert "dashboard" in payload
        assert payload["dashboard"]["last_run_id"] == 1
        assert payload["dashboard"]["queue_in_flight"] is False
        assert payload["dashboard"]["scheduler_enabled"] is False
