"""Base interface for metrics collectors."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


@dataclass(frozen=True)
class MetricSnapshot:
    """A single point-in-time metrics snapshot."""
    timestamp: datetime
    cpu_utilization: float  # percentage (0-100)
    memory_usage: float  # percentage (0-100)
    request_rate: float  # requests per second
    network_in: float  # bytes per second
    network_out: float  # bytes per second
    pod_count: int  # current replica count
    response_latency: float  # milliseconds (p95)

    def to_dict(self) -> Dict[str, float]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "cpu_utilization": self.cpu_utilization,
            "memory_usage": self.memory_usage,
            "request_rate": self.request_rate,
            "network_in": self.network_in,
            "network_out": self.network_out,
            "pod_count": float(self.pod_count),
            "response_latency": self.response_latency,
        }

    @staticmethod
    def from_dict(data: Dict) -> "MetricSnapshot":
        return MetricSnapshot(
            timestamp=datetime.fromisoformat(data["timestamp"]),
            cpu_utilization=float(data["cpu_utilization"]),
            memory_usage=float(data["memory_usage"]),
            request_rate=float(data["request_rate"]),
            network_in=float(data["network_in"]),
            network_out=float(data["network_out"]),
            pod_count=int(data["pod_count"]),
            response_latency=float(data["response_latency"]),
        )


class MetricsCollector(ABC):
    """Abstract base for metrics collection backends."""

    @abstractmethod
    def collect_current(self) -> MetricSnapshot:
        """Collect current metrics snapshot."""
        ...

    @abstractmethod
    def collect_range(
        self,
        start: datetime,
        end: datetime,
        step_seconds: int = 300,
    ) -> List[MetricSnapshot]:
        """Collect metrics over a time range."""
        ...

    @abstractmethod
    def health_check(self) -> bool:
        """Check if the metrics source is reachable."""
        ...
