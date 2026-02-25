import logging
import os
import sys
from logging.config import dictConfig


def configure_logging(app) -> None:
    """
    Configure structured logging for the Flask application.
    Uses JSON-like format that is friendly for log aggregation systems.
    """
    log_level = app.config.get("LOG_LEVEL", "INFO")

    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "format": (
                        '{"level": "%(levelname)s", '
                        '"time": "%(asctime)s", '
                        '"logger": "%(name)s", '
                        '"message": "%(message)s", '
                        '"module": "%(module)s", '
                        '"funcName": "%(funcName)s", '
                        '"lineno": %(lineno)d}'
                    ),
                    "datefmt": "%Y-%m-%dT%H:%M:%S%z",
                }
            },
            "handlers": {
                "stdout": {
                    "class": "logging.StreamHandler",
                    "level": log_level,
                    "formatter": "default",
                    "stream": sys.stdout,
                }
            },
            "root": {
                "level": log_level,
                "handlers": ["stdout"],
            },
        }
    )

    # Ensure Flask's logger uses the configured handlers
    app.logger.handlers = logging.getLogger().handlers
    app.logger.setLevel(log_level)

    # Reduce noise from werkzeug in production
    if os.getenv("APP_ENV", "production") == "production":
        logging.getLogger("werkzeug").setLevel(logging.WARNING)

