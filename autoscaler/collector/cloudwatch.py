"""AWS CloudWatch metrics collector."""

from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional

from autoscaler.collector.base import MetricsCollector, MetricSnapshot
from autoscaler.config.settings import CloudWatchConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

# Metric definitions: (namespace, metric_name, stat)
CLOUDWATCH_METRICS = {
    "cpu_utilization": ("AWS/EC2", "CPUUtilization", "Average"),
    "memory_usage": ("IntelligentAutoScaling", "mem_used_percent", "Average"),
    "request_rate": ("AWS/ApplicationELB", "RequestCount", "Sum"),
    "network_in": ("AWS/EC2", "NetworkIn", "Average"),
    "network_out": ("AWS/EC2", "NetworkOut", "Average"),
    "response_latency": ("AWS/ApplicationELB", "TargetResponseTime", "p95"),
}


class CloudWatchCollector(MetricsCollector):
    """Collect metrics from AWS CloudWatch."""

    def __init__(
        self,
        config: Optional[CloudWatchConfig] = None,
        asg_name: str = "",
        alb_arn: str = "",
    ):
        import boto3  # lazy import — only needed when actually using CloudWatch

        self._config = config or CloudWatchConfig()
        self._client = boto3.client(
            "cloudwatch", region_name=self._config.region
        )
        self._asg_name = asg_name
        self._alb_arn = alb_arn
        self._autoscaling = boto3.client(
            "autoscaling", region_name=self._config.region
        )

    def _get_dimensions(self, namespace: str) -> List[Dict[str, str]]:
        """Build CloudWatch dimensions based on metric namespace."""
        if namespace == "AWS/ApplicationELB" and self._alb_arn:
            return [{"Name": "LoadBalancer", "Value": self._alb_arn}]
        if self._asg_name:
            return [{"Name": "AutoScalingGroupName", "Value": self._asg_name}]
        return []

    def _query_metric(
        self,
        namespace: str,
        metric_name: str,
        stat: str,
        start: datetime,
        end: datetime,
        period: int = 300,
    ) -> List[Dict]:
        """Fetch a single metric from CloudWatch."""
        # p95 requires extended statistics
        if stat.startswith("p"):
            response = self._client.get_metric_statistics(
                Namespace=namespace,
                MetricName=metric_name,
                Dimensions=self._get_dimensions(namespace),
                StartTime=start,
                EndTime=end,
                Period=period,
                ExtendedStatistics=[stat],
            )
            datapoints = response.get("Datapoints", [])
            for dp in datapoints:
                dp["Value"] = dp.get("ExtendedStatistics", {}).get(stat, 0.0)
            return datapoints

        response = self._client.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric_name,
            Dimensions=self._get_dimensions(namespace),
            StartTime=start,
            EndTime=end,
            Period=period,
            Statistics=[stat],
        )
        datapoints = response.get("Datapoints", [])
        for dp in datapoints:
            dp["Value"] = dp.get(stat, 0.0)
        return datapoints

    def _get_instance_count(self) -> int:
        """Get current number of running instances in ASG."""
        if not self._asg_name:
            return 0
        try:
            resp = self._autoscaling.describe_auto_scaling_groups(
                AutoScalingGroupNames=[self._asg_name]
            )
            groups = resp.get("AutoScalingGroups", [])
            if groups:
                return len([
                    i for i in groups[0].get("Instances", [])
                    if i["LifecycleState"] == "InService"
                ])
        except Exception as e:
            logger.warning("Failed to get instance count: %s", e)
        return 0

    def collect_current(self) -> MetricSnapshot:
        """Collect current metrics from CloudWatch."""
        logger.info("Collecting current metrics from CloudWatch")

        now = datetime.now(timezone.utc)
        start = now - timedelta(minutes=10)

        values: Dict[str, float] = {}
        for key, (namespace, metric_name, stat) in CLOUDWATCH_METRICS.items():
            try:
                datapoints = self._query_metric(
                    namespace, metric_name, stat, start, now
                )
                if datapoints:
                    latest = max(datapoints, key=lambda d: d["Timestamp"])
                    values[key] = latest["Value"]
                else:
                    values[key] = 0.0
            except Exception as e:
                logger.warning("Failed to collect %s: %s", key, e)
                values[key] = 0.0

        return MetricSnapshot(
            timestamp=now,
            cpu_utilization=values.get("cpu_utilization", 0.0),
            memory_usage=values.get("memory_usage", 0.0),
            request_rate=values.get("request_rate", 0.0),
            network_in=values.get("network_in", 0.0),
            network_out=values.get("network_out", 0.0),
            pod_count=self._get_instance_count(),
            response_latency=values.get("response_latency", 0.0) * 1000,
        )

    def collect_range(
        self,
        start: datetime,
        end: datetime,
        step_seconds: int = 300,
    ) -> List[MetricSnapshot]:
        """Collect metrics over a time range from CloudWatch."""
        logger.info(
            "Collecting range metrics from CloudWatch: %s to %s",
            start.isoformat(),
            end.isoformat(),
        )

        # Fetch all metric series
        all_series: Dict[str, Dict[float, float]] = {}
        timestamps = set()

        for key, (namespace, metric_name, stat) in CLOUDWATCH_METRICS.items():
            try:
                datapoints = self._query_metric(
                    namespace, metric_name, stat, start, end, step_seconds
                )
                series = {}
                for dp in datapoints:
                    ts = dp["Timestamp"].timestamp()
                    series[ts] = dp["Value"]
                    timestamps.add(ts)
                all_series[key] = series
            except Exception as e:
                logger.warning("Failed range query for %s: %s", key, e)
                all_series[key] = {}

        if not timestamps:
            return []

        instance_count = self._get_instance_count()
        snapshots = []
        for ts in sorted(timestamps):
            def _get(name: str) -> float:
                return all_series.get(name, {}).get(ts, 0.0)

            snapshots.append(MetricSnapshot(
                timestamp=datetime.fromtimestamp(ts, tz=timezone.utc),
                cpu_utilization=_get("cpu_utilization"),
                memory_usage=_get("memory_usage"),
                request_rate=_get("request_rate"),
                network_in=_get("network_in"),
                network_out=_get("network_out"),
                pod_count=instance_count,
                response_latency=_get("response_latency") * 1000,
            ))

        return snapshots

    def health_check(self) -> bool:
        """Check if CloudWatch is reachable."""
        try:
            self._client.list_metrics(Limit=1)
            return True
        except Exception:
            return False
