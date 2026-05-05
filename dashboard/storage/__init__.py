"""Persistence layer for the testing dashboard."""

from dashboard.storage.repository import RunRepository, open_repository

__all__ = ["RunRepository", "open_repository"]
