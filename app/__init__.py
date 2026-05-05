from pathlib import Path

from flask import Flask, render_template

from app.config import get_config
from app.logging_config import configure_logging
from app.routes import register_routes


def create_app(config_name: str | None = None) -> Flask:
    """
    Application factory for creating Flask app instances.

    :param config_name: Optional configuration name (e.g. 'development', 'production').
                        If not provided, reads from APP_ENV environment variable.
    """
    app = Flask(__name__)

    # Load configuration
    app.config.from_object(get_config(config_name))

    # Configure logging
    configure_logging(app)

    # Register routes / blueprints
    register_routes(app)

    if app.config.get("DASHBOARD_ENABLED", True):
        _setup_dashboard(app)

    # Generic error handlers
    register_error_handlers(app)

    return app


def _setup_dashboard(app: Flask) -> None:
    """Register the dashboard blueprint and (optionally) start its workers."""
    from dashboard.runner.queue import get_queue
    from dashboard.web import create_blueprint as create_dashboard_blueprint

    app.register_blueprint(create_dashboard_blueprint())

    if app.config.get("DASHBOARD_QUEUE_AUTOSTART", True) and not app.config.get(
        "TESTING", False
    ):
        get_queue().start()

    if app.config.get("DASHBOARD_SCHEDULER_ENABLED", False) and not app.config.get(
        "TESTING", False
    ):
        from dashboard.scheduler import start_if_leader

        db_path = _resolve_dashboard_db_path(app)
        start_if_leader(
            queue=get_queue(),
            repo_root=Path(app.root_path).parent,
            db_path=db_path,
            cron_expression=str(app.config.get("DASHBOARD_SCHEDULE_CRON", "0 */6 * * *")),
            timeout_seconds=int(app.config.get("DASHBOARD_RUN_TIMEOUT_SECONDS", 1800)),
        )


def _resolve_dashboard_db_path(app: Flask) -> Path:
    raw = app.config.get("DASHBOARD_DB_PATH", "instance/dashboard.db")
    path = Path(raw)
    if not path.is_absolute():
        path = Path(app.root_path).parent / path
    return path


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found_error(error):  # type: ignore[override]
        app.logger.warning("404 Not Found", extra={"error": str(error)})
        # Render the dashboard 404 if the request was inside the dashboard surface,
        # otherwise fall back to the JSON 404 the API consumers expect.
        from flask import request

        if request.path.startswith("/dashboard") and app.config.get(
            "DASHBOARD_ENABLED", True
        ):
            try:
                return render_template("dashboard/404.html"), 404
            except Exception:  # pragma: no cover - defensive
                pass
        return {"message": "Resource not found"}, 404

    @app.errorhandler(500)
    def internal_error(error):  # type: ignore[override]
        app.logger.error("500 Internal Server Error", extra={"error": str(error)})
        return {"message": "Internal server error"}, 500
