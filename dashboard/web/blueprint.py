"""Flask blueprint factory and shared helpers for the dashboard surface."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from flask import Blueprint, current_app, g

from dashboard.storage.repository import RunRepository

bp = Blueprint(
    "dashboard",
    __name__,
    url_prefix="/dashboard",
    template_folder="../templates",
    static_folder="../static",
    static_url_path="/static",
)


def repo_db_path() -> Path:
    raw = current_app.config.get("DASHBOARD_DB_PATH", "instance/dashboard.db")
    path = Path(raw)
    if not path.is_absolute():
        # Anchor relative paths to the project root (parent of app/).
        path = Path(current_app.root_path).parent / path
    return path


def get_repo() -> RunRepository:
    """Per-request repository handle; closed in teardown."""
    if "dashboard_repo" not in g:
        g.dashboard_repo = RunRepository.from_path(repo_db_path())
    return g.dashboard_repo


@bp.teardown_request
def _close_repo(exc: Optional[BaseException]) -> None:  # noqa: ARG001
    repo = g.pop("dashboard_repo", None)
    if repo is not None:
        repo.close()


def _to_iso(value: object) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def create_blueprint() -> Blueprint:
    """Import side-effects: ensures view modules are registered on `bp`."""
    # Imported here to avoid circular references at module import time.
    from dashboard.web import api, metrics, views  # noqa: F401

    return bp
