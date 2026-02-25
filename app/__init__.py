from flask import Flask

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

    # Generic error handlers
    register_error_handlers(app)

    return app


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found_error(error):  # type: ignore[override]
        app.logger.warning("404 Not Found", extra={"error": str(error)})
        return {"message": "Resource not found"}, 404

    @app.errorhandler(500)
    def internal_error(error):  # type: ignore[override]
        app.logger.error("500 Internal Server Error", extra={"error": str(error)})
        return {"message": "Internal server error"}, 500

