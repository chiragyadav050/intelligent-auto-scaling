"""Prometheus metrics collector."""

import requests
from datetime import datetime, timezone
from typing import Dict, List, Optional

from autoscaler.collector.base import MetricsCollector, MetricSnapshot
from autoscaler.config.settings import PrometheusConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

# Default PromQL queries - configurable per deployment
DEFAULT_QUERIES: Dict[str, str] = {
    "cpu_utilization": (
        '100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])))'
    ),
    "memory_usage": (
        "100 * (1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes))"
    ),
    "request_rate": (
        'sum(rate(http_requests_total[5m]))'
    ),
    "network_in": (
        'sum(rate(node_network_receive_bytes_total{device!="lo"}[5m]))'
    ),
    "network_out": (
        'sum(rate(node_network_transmit_bytes_total{device!="lo"}[5m]))'
    ),
    "pod_count": (
        'count(kube_pod_status_ready{condition="true"})'
    ),
    "response_latency": (
        'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le)) * 1000'
    ),
}


class PrometheusCollector(MetricsCollector):
    """Collect metrics from a Prometheus server."""

    def __init__(
        self,
        config: Optional[PrometheusConfig] = None,
        queries: Optional[Dict[str, str]] = None,
    ):
        self._config = config or PrometheusConfig()
        self._queries = queries or DEFAULT_QUERIES
        self._base_url = self._config.url.rstrip("/")

    def _query_instant(self, promql: str) -> float:
        """Execute an instant query against Prometheus."""
        resp = requests.get(
            f"{self._base_url}/api/v1/query",
            params={"query": promql},
            timeout=self._config.query_timeout,
        )
        resp.raise_for_status()
        data = resp.json()

        if data["status"] != "success" or not data["data"]["result"]:
            return 0.0

        return float(data["data"]["result"][0]["value"][1])

    def _query_range(
        self,
        promql: str,
        start: datetime,
        end: datetime,
        step: int,
    ) -> List[tuple]:
        """Execute a range query against Prometheus."""
        resp = requests.get(
            f"{self._base_url}/api/v1/query_range",
            params={
                "query": promql,
                "start": start.timestamp(),
                "end": end.timestamp(),
                "step": f"{step}s",
            },
            timeout=self._config.query_timeout,
        )
        resp.raise_for_status()
        data = resp.json()

        if data["status"] != "success" or not data["data"]["result"]:
            return []

        return [
            (float(ts), float(val))
            for ts, val in data["data"]["result"][0]["values"]
        ]

    def collect_current(self) -> MetricSnapshot:
        """Collect current metrics from Prometheus."""
        logger.info("Collecting current metrics from Prometheus")

        values = {}
        for metric_name, query in self._queries.items():
            try:
                values[metric_name] = self._query_instant(query)
            except Exception as e:
                logger.warning("Failed to query %s: %s", metric_name, e)
                values[metric_name] = 0.0

        return MetricSnapshot(
            timestamp=datetime.now(timezone.utc),
            cpu_utilization=values.get("cpu_utilization", 0.0),
            memory_usage=values.get("memory_usage", 0.0),
            request_rate=values.get("request_rate", 0.0),
            network_in=values.get("network_in", 0.0),
            network_out=values.get("network_out", 0.0),
            pod_count=int(values.get("pod_count", 0)),
            response_latency=values.get("response_latency", 0.0),
        )

    def collect_range(
        self,
        start: datetime,
        end: datetime,
        step_seconds: int = 300,
    ) -> List[MetricSnapshot]:
        """Collect metrics over a time range from Prometheus."""
        logger.info(
            "Collecting range metrics: %s to %s (step=%ds)",
            start.isoformat(),
            end.isoformat(),
            step_seconds,
        )

        # Fetch all metrics as range queries
        range_data: Dict[str, List[tuple]] = {}
        for metric_name, query in self._queries.items():
            try:
                range_data[metric_name] = self._query_range(
                    query, start, end, step_seconds
                )
            except Exception as e:
                logger.warning("Failed range query for %s: %s", metric_name, e)
                range_data[metric_name] = []

        # Build timestamps from the longest series
        all_timestamps = set()
        for series in range_data.values():
            for ts, _ in series:
                all_timestamps.add(ts)

        if not all_timestamps:
            return []

        # Build lookup tables per metric
        metric_lookups: Dict[str, Dict[float, float]] = {}
        for metric_name, series in range_data.items():
            metric_lookups[metric_name] = {ts: val for ts, val in series}

        # Assemble snapshots
        snapshots = []
        for ts in sorted(all_timestamps):
            def _get(name: str) -> float:
                return metric_lookups.get(name, {}).get(ts, 0.0)

            snapshots.append(MetricSnapshot(
                timestamp=datetime.fromtimestamp(ts, tz=timezone.utc),
                cpu_utilization=_get("cpu_utilization"),
                memory_usage=_get("memory_usage"),
                request_rate=_get("request_rate"),
                network_in=_get("network_in"),
                network_out=_get("network_out"),
                pod_count=int(_get("pod_count")),
                response_latency=_get("response_latency"),
            ))

        return snapshots

    def health_check(self) -> bool:
        """Check if Prometheus is reachable."""
        try:
            resp = requests.get(
                f"{self._base_url}/-/healthy",
                timeout=5,
            )
            return resp.status_code == 200
        except Exception:
            return False
