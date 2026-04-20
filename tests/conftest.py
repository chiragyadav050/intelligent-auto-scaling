"""Shared fixtures for autoscaler test suite."""

from datetime import datetime, timezone, timedelta

import pytest

from autoscaler.collector.base import MetricSnapshot


@pytest.fixture
def now():
    return datetime.now(timezone.utc)


@pytest.fixture
def normal_snapshot(now):
    """A healthy, normal-state metric snapshot."""
    return MetricSnapshot(
        timestamp=now,
        cpu_utilization=45.0,
        memory_usage=50.0,
        request_rate=200.0,
        network_in=1000.0,
        network_out=2000.0,
        pod_count=5,
        response_latency=120.0,
    )


@pytest.fixture
def spike_snapshot(now):
    """A high-load metric snapshot."""
    return MetricSnapshot(
        timestamp=now,
        cpu_utilization=92.0,
        memory_usage=85.0,
        request_rate=2000.0,
        network_in=10000.0,
        network_out=20000.0,
        pod_count=5,
        response_latency=800.0,
    )


@pytest.fixture
def low_load_snapshot(now):
    """A very low load metric snapshot."""
    return MetricSnapshot(
        timestamp=now,
        cpu_utilization=8.0,
        memory_usage=15.0,
        request_rate=10.0,
        network_in=100.0,
        network_out=200.0,
        pod_count=5,
        response_latency=20.0,
    )


def make_snapshot(
    timestamp: datetime,
    cpu: float = 45.0,
    memory: float = 50.0,
    rps: float = 200.0,
    latency: float = 120.0,
    pods: int = 5,
) -> MetricSnapshot:
    """Helper to create snapshots with sensible defaults."""
    return MetricSnapshot(
        timestamp=timestamp,
        cpu_utilization=cpu,
        memory_usage=memory,
        request_rate=rps,
        network_in=1000.0,
        network_out=2000.0,
        pod_count=pods,
        response_latency=latency,
    )
