import math
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict

from flask import Blueprint, current_app, jsonify, request

bp = Blueprint("main", __name__)


def _cpu_intensive_task(duration_seconds: int) -> None:
    """
    Simulate CPU load by performing math operations in a tight loop.
    """
    end_time = time.time() + duration_seconds
    x = 0.0001
    while time.time() < end_time:
        x = math.sqrt(x**2 + 1.2345)  # noqa: F841


def register_routes(app) -> None:
    app.register_blueprint(bp)


@bp.route("/", methods=["GET"])
def index() -> Any:
    """
    Basic index page to confirm the service is running.
    """
    current_app.logger.info("Index endpoint called")
    return jsonify(
        {
            "app": current_app.config.get("APP_NAME"),
            "status": "running",
            "environment": current_app.config.get("ENV"),
        }
    )


@bp.route("/health", methods=["GET"])
def health() -> Any:
    """
    Health check endpoint used by load balancers and monitoring systems.
    """
    current_app.logger.debug("Health check requested")
    payload = {"status": "healthy"}
    if current_app.config.get("DASHBOARD_ENABLED", True):
        try:
            from dashboard.web.blueprint import repo_db_path
            from dashboard.runner.queue import get_queue
            import sqlite3
            from datetime import datetime, timezone

            db = repo_db_path()
            dash = {
                "scheduler_enabled": bool(
                    current_app.config.get("DASHBOARD_SCHEDULER_ENABLED", False)
                ),
                "queue_in_flight": get_queue().state().in_flight,
            }
            if db.exists():
                conn = sqlite3.connect(str(db), isolation_level=None, timeout=2.0)
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    "SELECT id, finished_at, started_at FROM runs ORDER BY started_at DESC LIMIT 1"
                ).fetchone()
                conn.close()
                if row is not None:
                    when = row["finished_at"] or row["started_at"]
                    try:
                        finished_dt = datetime.fromisoformat(when)
                        age = (datetime.now(timezone.utc) - finished_dt).total_seconds()
                        dash["last_run_id"] = row["id"]
                        dash["last_run_age_seconds"] = round(age, 1)
                    except ValueError:
                        pass
            payload["dashboard"] = dash
        except Exception:  # pragma: no cover - never fail the health check
            current_app.logger.exception("dashboard health probe failed")
    return jsonify(payload), 200


@bp.route("/load", methods=["POST"])
def load() -> Any:
    """
    Simulate CPU load.

    Request JSON body (all optional):
    {
      "duration_seconds": 10,
      "workers": 4
    }
    """
    body: Dict[str, Any] = request.get_json(silent=True) or {}
    duration_seconds = int(
        body.get("duration_seconds", current_app.config["LOAD_DURATION_SECONDS"])
    )
    workers = int(body.get("workers", current_app.config["LOAD_WORKERS"]))

    current_app.logger.info(
        "Load simulation requested",
        extra={"duration_seconds": duration_seconds, "workers": workers},
    )

    if duration_seconds <= 0 or workers <= 0:
        current_app.logger.warning(
            "Invalid load parameters",
            extra={"duration_seconds": duration_seconds, "workers": workers},
        )
        return (
            jsonify(
                {
                    "message": "duration_seconds and workers must be positive integers",
                    "duration_seconds": duration_seconds,
                    "workers": workers,
                }
            ),
            400,
        )

    start_time = time.time()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(_cpu_intensive_task, duration_seconds)
            for _ in range(workers)
        ]
        for future in futures:
            future.result()

    elapsed = time.time() - start_time
    current_app.logger.info(
        "Load simulation completed",
        extra={
            "duration_seconds": duration_seconds,
            "workers": workers,
            "elapsed_seconds": elapsed,
        },
    )

    return (
        jsonify(
            {
                "message": "load simulation completed",
                "configured_duration_seconds": duration_seconds,
                "workers": workers,
                "actual_elapsed_seconds": round(elapsed, 3),
            }
        ),
        200,
    )

