"""Data transfer objects for the dashboard persistence layer.

Frozen dataclasses keep ingest output immutable as it crosses module
boundaries (parser -> repository).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar, Optional


@dataclass(frozen=True)
class TestResult:
    # Prevent pytest from collecting this dataclass as a test class.
    __test__: ClassVar[bool] = False

    nodeid: str
    module: str
    file: str
    name: str
    outcome: str
    duration_ms: int
    classname: Optional[str] = None
    error_message: Optional[str] = None
    error_trace: Optional[str] = None


@dataclass(frozen=True)
class CoverageModule:
    module_path: str
    statements: int
    missed: int
    percent: float
    branches: int = 0
    partial: int = 0


@dataclass(frozen=True)
class RunSummary:
    started_at: datetime
    finished_at: datetime
    trigger: str
    status: str
    duration_ms: int
    total: int
    passed: int
    failed: int
    skipped: int
    errors: int
    coverage_pct: Optional[float] = None
    pytest_exit_code: Optional[int] = None
    git_sha: Optional[str] = None
    notes: Optional[str] = None


@dataclass(frozen=True)
class IngestPayload:
    """Everything one pytest run produces, bundled for atomic insert."""

    summary: RunSummary
    test_results: tuple[TestResult, ...] = field(default_factory=tuple)
    coverage: tuple[CoverageModule, ...] = field(default_factory=tuple)
