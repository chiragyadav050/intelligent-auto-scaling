"""Pure functions translating pytest/coverage output into storage DTOs."""

from dashboard.ingest.parser import (
    parse_coverage_json,
    parse_pytest_json_report,
    summarise,
)

__all__ = ["parse_pytest_json_report", "parse_coverage_json", "summarise"]
