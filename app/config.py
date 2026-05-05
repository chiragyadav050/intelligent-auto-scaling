import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class BaseConfig:
    APP_NAME: str = "intelligent-auto-scaling-app"
    LOG_LEVEL: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    ENV: str = field(default_factory=lambda: os.getenv("APP_ENV", "production"))
    SECRET_KEY: str = field(
        default_factory=lambda: os.getenv("SECRET_KEY", "change-me-in-production")
    )

    # Load simulation defaults
    LOAD_WORKERS: int = field(default_factory=lambda: int(os.getenv("LOAD_WORKERS", "4")))
    LOAD_DURATION_SECONDS: int = field(
        default_factory=lambda: int(os.getenv("LOAD_DURATION_SECONDS", "10"))
    )

    # Testing dashboard
    DASHBOARD_ENABLED: bool = field(default_factory=lambda: _env_bool("DASHBOARD_ENABLED", True))
    DASHBOARD_DB_PATH: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_DB_PATH", "instance/dashboard.db")
    )
    DASHBOARD_AUTH_USER: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_AUTH_USER", "")
    )
    DASHBOARD_AUTH_PASSWORD_HASH: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_AUTH_PASSWORD_HASH", "")
    )
    DASHBOARD_INGEST_TOKEN: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_INGEST_TOKEN", "")
    )
    DASHBOARD_RUN_TIMEOUT_SECONDS: int = field(
        default_factory=lambda: int(os.getenv("DASHBOARD_RUN_TIMEOUT_SECONDS", "1800"))
    )
    DASHBOARD_SCHEDULER_ENABLED: bool = field(
        default_factory=lambda: _env_bool("DASHBOARD_SCHEDULER_ENABLED", False)
    )
    DASHBOARD_SCHEDULE_CRON: str = field(
        default_factory=lambda: os.getenv("DASHBOARD_SCHEDULE_CRON", "0 */6 * * *")
    )
    DASHBOARD_QUEUE_AUTOSTART: bool = field(
        default_factory=lambda: _env_bool("DASHBOARD_QUEUE_AUTOSTART", True)
    )


@dataclass
class DevelopmentConfig(BaseConfig):
    ENV: str = "development"
    DEBUG: bool = True


@dataclass
class ProductionConfig(BaseConfig):
    ENV: str = "production"
    DEBUG: bool = False


def get_config(config_name: str | None):
    config_name = config_name or os.getenv("APP_ENV", "production").lower()
    if config_name == "development":
        return DevelopmentConfig()
    return ProductionConfig()
