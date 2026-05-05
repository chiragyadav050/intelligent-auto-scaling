"""Prometheus metrics endpoint for the testing dashboard.

Exposes ops-friendly counters and gauges so the existing Grafana stack can
alert on dashboard staleness, queue saturation, and pass-rate drops.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from flask import Response

from dashboard.runner.queue import get_queue
from dashboard.web.blueprint import bp, get_repo


def _metric(name: str, kind: str, help_text: str, value: float | int, labels: dict | None = None) -> Iterable[str]:
    yield f"# HELP {name} {help_text}"
    yield f"# TYPE {name} {kind}"
    if labels:
        rendered = ",".join(f'{k}="{_escape(str(v))}"' for k, v in labels.items())
        yield f"{name}{{{rendered}}} {value}"
    else:
        yield f"{name} {value}"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


@bp.route("/metrics", methods=["GET"])
def prometheus_metrics() -> Response:
    repo = get_repo()
    latest = repo.latest_run()
    queue_state = get_queue().state()

    lines: list[str] = []

    if latest is not None:
        finished_iso = latest["finished_at"] or latest["started_at"]
        try:
            finished_dt = datetime.fromisoformat(finished_iso)
        except ValueError:
            finished_dt = None
        age_seconds = (
            (datetime.now(timezone.utc) - finished_dt).total_seconds()
            if finished_dt is not None
            else 0.0
        )
        total = int(latest["total"] or 0)
        passed = int(latest["passed"] or 0)
        pass_rate = (passed / total * 100.0) if total else 0.0
        lines.extend(
            _metric(
                "dashboard_last_run_age_seconds",
                "gauge",
                "Seconds since the most recent run finished.",
                round(age_seconds, 1),
            )
        )
        lines.extend(
            _metric(
                "dashboard_last_run_pass_rate",
                "gauge",
                "Pass rate (0-100) of the most recent run.",
                round(pass_rate, 2),
            )
        )
        lines.extend(
            _metric(
                "dashboard_last_run_coverage_pct",
                "gauge",
                "Overall code coverage of the most recent run.",
                round(float(latest["coverage_pct"] or 0.0), 2),
            )
        )
        lines.extend(
            _metric(
                "dashboard_last_run_status",
                "gauge",
                "1 if the most recent run passed, 0 otherwise.",
                1 if latest["status"] == "passed" else 0,
                labels={"status": latest["status"]},
            )
        )
        lines.extend(
            _metric(
                "dashboard_last_run_duration_seconds",
                "gauge",
                "Wall-clock duration of the most recent run, in seconds.",
                round(int(latest["duration_ms"] or 0) / 1000.0, 2),
            )
        )

    total_runs = repo._conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    lines.extend(
        _metric(
            "dashboard_runs_total",
            "counter",
            "Total number of runs recorded.",
            int(total_runs),
        )
    )
    lines.extend(
        _metric(
            "dashboard_queue_in_flight",
            "gauge",
            "1 if the run worker is currently executing, 0 otherwise.",
            1 if queue_state.in_flight else 0,
        )
    )
    lines.extend(
        _metric(
            "dashboard_queue_backlog",
            "gauge",
            "Number of pending runs waiting in the worker queue.",
            int(queue_state.backlog),
        )
    )

    body = "\n".join(lines) + "\n"
    return Response(body, mimetype="text/plain; version=0.0.4; charset=utf-8")
