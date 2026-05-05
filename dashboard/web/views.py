"""HTML views for the testing dashboard."""

from __future__ import annotations

import json
from pathlib import Path

from flask import abort, current_app, flash, redirect, render_template, request, url_for

from dashboard.models_eval import list_evaluations, parse_evaluation_report
from dashboard.runner.queue import TriggerRequest, get_queue
from dashboard.web.auth import require_dashboard_user
from dashboard.web.blueprint import bp, get_repo, repo_db_path, row_to_dict


def _percent(value):
    if value is None:
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _format_runs(rows) -> list[dict]:
    return [
        {**row_to_dict(r), "coverage_pct": _percent(r["coverage_pct"])}
        for r in rows
    ]


@bp.route("/", methods=["GET"])
def index():
    repo = get_repo()
    runs = _format_runs(repo.latest_runs(limit=15))
    latest = runs[0] if runs else None
    return render_template(
        "dashboard/index.html",
        latest=latest,
        runs=runs,
    )


@bp.route("/runs", methods=["GET"])
def runs_list():
    repo = get_repo()
    runs = _format_runs(repo.latest_runs(limit=100))
    return render_template("dashboard/runs.html", runs=runs)


@bp.route("/runs/<int:run_id>", methods=["GET"])
def run_detail(run_id: int):
    repo = get_repo()
    run = repo.get_run(run_id)
    if run is None:
        abort(404)
    results = [row_to_dict(r) for r in repo.test_results_for_run(run_id)]
    coverage = [
        {**row_to_dict(c), "percent": _percent(c["percent"])}
        for c in repo.coverage_for_run(run_id)
    ]
    slowest = [row_to_dict(r) for r in repo.slowest_tests(run_id, limit=10)]
    failures = [r for r in results if r["outcome"] in ("failed", "error")]
    return render_template(
        "dashboard/run_detail.html",
        run={**row_to_dict(run), "coverage_pct": _percent(run["coverage_pct"])},
        results=results,
        failures=failures,
        coverage=coverage,
        slowest=slowest,
    )


@bp.route("/coverage", methods=["GET"])
def coverage():
    repo = get_repo()
    latest = repo.latest_run()
    if latest is None:
        return render_template("dashboard/coverage.html", run=None, coverage=[])
    rows = [
        {**row_to_dict(c), "percent": _percent(c["percent"])}
        for c in repo.coverage_for_run(latest["id"])
    ]
    rows.sort(key=lambda r: r["percent"] or 0)
    return render_template(
        "dashboard/coverage.html",
        run={**row_to_dict(latest), "coverage_pct": _percent(latest["coverage_pct"])},
        coverage=rows,
    )


@bp.route("/flaky", methods=["GET"])
def flaky():
    repo = get_repo()
    flaky_rows = [row_to_dict(r) for r in repo.flaky_top(limit=50, min_runs=1)]
    return render_template("dashboard/flaky.html", flaky=flaky_rows)


@bp.route("/models", methods=["GET"])
def models():
    db = repo_db_path()
    rows = list(list_evaluations(db, limit=50)) if db.exists() else []
    parsed = []
    for row in rows:
        try:
            payload = json.loads(row.get("payload_json") or "{}")
        except (TypeError, ValueError):
            payload = {}
        snapshot = parse_evaluation_report(payload) if payload else None
        parsed.append({"row": row, "snapshot": snapshot})
    latest = parsed[0] if parsed else None
    return render_template(
        "dashboard/models.html",
        latest=latest,
        history=parsed,
    )


@bp.route("/runs/trigger", methods=["POST"])
@require_dashboard_user
def trigger_run_form():
    """HTML form-POST entrypoint used by the Overview "Run now" button."""
    queued = get_queue().enqueue(
        TriggerRequest(
            trigger="manual",
            repo_root=Path(current_app.root_path).parent,
            db_path=repo_db_path(),
            timeout_seconds=int(
                current_app.config.get("DASHBOARD_RUN_TIMEOUT_SECONDS", 1800)
            ),
        )
    )
    if queued:
        flash("Run queued.", "success")
    else:
        flash("A run is already in progress — try again when it finishes.", "warning")
    return redirect(url_for("dashboard.index"))
