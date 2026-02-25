import os
from dataclasses import dataclass


@dataclass
class BaseConfig:
    APP_NAME: str = "intelligent-auto-scaling-app"
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    ENV: str = os.getenv("APP_ENV", "production")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-me-in-production")

    # Load simulation defaults
    LOAD_WORKERS: int = int(os.getenv("LOAD_WORKERS", "4"))
    LOAD_DURATION_SECONDS: int = int(os.getenv("LOAD_DURATION_SECONDS", "10"))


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

