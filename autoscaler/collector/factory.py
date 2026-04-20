"""Factory for creating metrics collectors."""

from autoscaler.collector.base import MetricsCollector
from autoscaler.config.settings import CollectorConfig


def create_collector(config: CollectorConfig) -> MetricsCollector:
    """Create a metrics collector based on configuration."""
    if config.source == "prometheus":
        from autoscaler.collector.prometheus import PrometheusCollector
        return PrometheusCollector(config=config.prometheus)
    elif config.source == "cloudwatch":
        from autoscaler.collector.cloudwatch import CloudWatchCollector
        return CloudWatchCollector(config=config.cloudwatch)
    else:
        raise ValueError(f"Unknown metrics source: {config.source}")
