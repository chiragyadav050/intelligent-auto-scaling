"""JSON API for the testing dashboard.

Read endpoints are unauthenticated. Write endpoints sit behind two
independent gates (see ``dashboard.web.auth``):

* ``POST /api/runs/trigger`` — HTTP Basic, queues a pytest run.
* ``POST /api/runs``         — bearer token, accepts a pre-collected
  pytest+coverage JSON payload from CI.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import current_app, jsonify, request

from dashboard.ingest.parser import build_payload
from dashboard.models_eval import (
    get_evaluation,
    ingest_evaluation_file,
    list_evaluations,
)
from dashboard.runner.queue import TriggerRequest, get_queue
from dashboard.web.auth import require_dashboard_user, require_ingest_token
from dashboard.web.blueprint import bp, get_repo, row_to_dict, repo_db_path


def _serialise_run(row) -> dict:
    d = row_to_dict(row)
    if d.get("coverage_pct") is not None:
        d["coverage_pct"] = round(float(d["coverage_pct"]), 2)
    return d


@bp.route("/api/runs", methods=["GET"])
def api_runs():
    repo = get_repo()
    runs = [_serialise_run(r) for r in repo.latest_runs(limit=50)]
    return jsonify({"runs": runs, "count": len(runs)})


@bp.route("/api/runs/<int:run_id>", methods=["GET"])
def api_run_detail(run_id: int):
    repo = get_repo()
    run = repo.get_run(run_id)
    if run is None:
        return jsonify({"message": "run not found"}), 404
    results = [row_to_dict(r) for r in repo.test_results_for_run(run_id)]
    coverage = [row_to_dict(c) for c in repo.coverage_for_run(run_id)]
    slowest = [row_to_dict(r) for r in repo.slowest_tests(run_id, limit=10)]
    return jsonify(
        {
            "run": _serialise_run(run),
            "results": results,
            "coverage": coverage,
            "slowest": slowest,
        }
    )


@bp.route("/api/coverage", methods=["GET"])
def api_coverage():
    repo = get_repo()
    latest = repo.latest_run()
    if latest is None:
        return jsonify({"run": None, "modules": []})
    coverage = [row_to_dict(c) for c in repo.coverage_for_run(latest["id"])]
    return jsonify(
        {
            "run": _serialise_run(latest),
            "modules": coverage,
        }
    )


@bp.route("/api/flaky", methods=["GET"])
def api_flaky():
    repo = get_repo()
    rows = [row_to_dict(r) for r in repo.flaky_top(limit=50, min_runs=1)]
    return jsonify({"flaky": rows, "count": len(rows)})


@bp.route("/api/health", methods=["GET"])
def api_health():
    repo = get_repo()
    latest = repo.latest_run()
    state = get_queue().state()
    return jsonify(
        {
            "status": "ok",
            "has_runs": latest is not None,
            "latest_run_id": latest["id"] if latest else None,
            "queue": {
                "in_flight": state.in_flight,
                "in_flight_trigger": state.in_flight_trigger,
                "started_at": state.started_at.isoformat() if state.started_at else None,
                "last_run_id": state.last_run_id,
                "last_status": state.last_status,
                "backlog": state.backlog,
            },
        }
    )


def _repo_root() -> Path:
    return Path(current_app.root_path).parent


@bp.route("/api/runs/trigger", methods=["POST"])
@require_dashboard_user
def api_trigger_run():
    body: dict[str, Any] = request.get_json(silent=True) or {}
    timeout = int(
        body.get("timeout_seconds")
        or current_app.config.get("DASHBOARD_RUN_TIMEOUT_SECONDS", 1800)
    )
    queued = get_queue().enqueue(
        TriggerRequest(
            trigger=str(body.get("trigger", "manual")),
            repo_root=_repo_root(),
            db_path=repo_db_path(),
            timeout_seconds=timeout,
            include_slow=bool(body.get("include_slow", False)),
            include_aws=bool(body.get("include_aws", False)),
        )
    )
    if not queued:
        return jsonify({"message": "a run is already in progress"}), 409
    return jsonify({"message": "queued", "queue": get_queue().state().__dict__ | {
        "started_at": (
            get_queue().state().started_at.isoformat()
            if get_queue().state().started_at
            else None
        ),
        "last_finished_at": (
            get_queue().state().last_finished_at.isoformat()
            if get_queue().state().last_finished_at
            else None
        ),
    }}), 202


@bp.route("/api/runs", methods=["POST"])
@require_ingest_token
def api_ingest_run():
    """Accept a pre-collected pytest + coverage JSON payload from CI.

    Expected body shape:
        {
          "trigger": "ci",
          "git_sha": "<sha>",
          "started_at": "<iso8601>",
          "finished_at": "<iso8601>",
          "pytest_exit_code": 0,
          "pytest_report": { ... pytest-json-report ... },
          "coverage_report": { ... coverage.py json ... }   // optional
        }
    """
    body = request.get_json(silent=True) or {}
    pytest_report = body.get("pytest_report")
    if not isinstance(pytest_report, dict):
        return jsonify({"message": "pytest_report (object) is required"}), 400
    coverage_report = body.get("coverage_report")
    if coverage_report is not None and not isinstance(coverage_report, dict):
        return jsonify({"message": "coverage_report must be an object"}), 400

    started_at = _parse_iso(body.get("started_at")) or datetime.now(timezone.utc)
    finished_at = _parse_iso(body.get("finished_at")) or datetime.now(timezone.utc)

    payload = build_payload(
        started_at=started_at,
        finished_at=finished_at,
        trigger=str(body.get("trigger", "ci")),
        pytest_report=pytest_report,
        coverage_report=coverage_report,
        pytest_exit_code=body.get("pytest_exit_code"),
        git_sha=body.get("git_sha"),
        notes=body.get("notes"),
    )
    repo = get_repo()
    run_id = repo.insert_run(payload)
    return jsonify({"run_id": run_id, "status": payload.summary.status}), 201


@bp.route("/api/models/evaluations", methods=["GET"])
def api_model_evaluations():
    db = repo_db_path()
    rows = list(list_evaluations(db, limit=50)) if db.exists() else []
    return jsonify({"evaluations": rows, "count": len(rows)})


@bp.route("/api/models/evaluations/<int:eval_id>", methods=["GET"])
def api_model_evaluation_detail(eval_id: int):
    db = repo_db_path()
    if not db.exists():
        return jsonify({"message": "evaluation not found"}), 404
    row = get_evaluation(db, eval_id)
    if row is None:
        return jsonify({"message": "evaluation not found"}), 404
    return jsonify({"evaluation": row})


@bp.route("/api/models/ingest", methods=["POST"])
@require_dashboard_user
def api_model_ingest_latest():
    """Pull the on-disk evaluation report into the dashboard's history.

    Reads ``reports/evaluation_report.json`` and ``models/rl_policy/`` from
    the project root by default; both can be overridden via JSON body.
    """
    body = request.get_json(silent=True) or {}
    repo_root = Path(current_app.root_path).parent
    report_path = Path(body.get("report_path") or repo_root / "reports" / "evaluation_report.json")
    policy_dir = Path(body.get("policy_dir") or repo_root / "models" / "rl_policy")

    if not report_path.is_file():
        return jsonify({"message": f"evaluation report not found: {report_path}"}), 404

    try:
        eval_id = ingest_evaluation_file(
            db_path=repo_db_path(),
            report_path=report_path,
            policy_dir=policy_dir if policy_dir.exists() else None,
        )
    except Exception as exc:
        current_app.logger.exception("model evaluation ingest failed")
        return jsonify({"message": f"ingest failed: {exc}"}), 500
    return jsonify({"evaluation_id": eval_id}), 201


def _parse_iso(raw) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    try:
        # Accept trailing 'Z'.
        cleaned = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt
