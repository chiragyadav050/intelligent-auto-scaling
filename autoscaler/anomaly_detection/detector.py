"""Anomaly detection for infrastructure metrics.

Detects traffic spikes, latency anomalies, memory leaks, and abnormal
resource consumption using statistical methods and Isolation Forest.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Deque, Dict, List, Optional, Sequence

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import AnomalyConfig
from autoscaler.utils.logging import get_logger

logger = get_logger("anomaly_detection")


class AnomalyType(Enum):
    TRAFFIC_SPIKE = "traffic_spike"
    LATENCY_ANOMALY = "latency_anomaly"
    MEMORY_LEAK = "memory_leak"
    CPU_ANOMALY = "cpu_anomaly"
    ERROR_RATE_SPIKE = "error_rate_spike"


class Severity(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MitigationAction(Enum):
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    RESTART_PODS = "restart_pods"
    ALERT_ONLY = "alert_only"
    DRAIN_NODE = "drain_node"
    RATE_LIMIT = "rate_limit"


@dataclass(frozen=True)
class Anomaly:
    """A detected anomaly with context and recommended action."""
    timestamp: datetime
    anomaly_type: AnomalyType
    severity: Severity
    metric_name: str
    current_value: float
    expected_range_low: float
    expected_range_high: float
    z_score: float
    mitigation: MitigationAction
    description: str

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "type": self.anomaly_type.value,
            "severity": self.severity.value,
            "metric": self.metric_name,
            "current": round(self.current_value, 2),
            "expected_low": round(self.expected_range_low, 2),
            "expected_high": round(self.expected_range_high, 2),
            "z_score": round(self.z_score, 2),
            "mitigation": self.mitigation.value,
            "description": self.description,
        }


class _RollingStats:
    """Efficient online mean/std with a fixed-size window."""

    def __init__(self, window: int) -> None:
        self._window = window
        self._values: Deque[float] = deque(maxlen=window)

    @property
    def count(self) -> int:
        return len(self._values)

    def push(self, value: float) -> None:
        self._values.append(value)

    def mean(self) -> float:
        if not self._values:
            return 0.0
        return sum(self._values) / len(self._values)

    def std(self) -> float:
        if len(self._values) < 2:
            return 0.0
        mu = self.mean()
        variance = sum((v - mu) ** 2 for v in self._values) / (len(self._values) - 1)
        return math.sqrt(variance)

    def z_score(self, value: float) -> float:
        s = self.std()
        if s < 1e-9:
            return 0.0
        return (value - self.mean()) / s

    def values_list(self) -> List[float]:
        return list(self._values)


class AnomalyDetector:
    """Statistical anomaly detector for infrastructure metrics.

    Uses z-score analysis and trend detection to identify anomalies
    in real-time. Optionally delegates to Isolation Forest for
    multivariate anomaly detection when sklearn is available.
    """

    def __init__(self, config: Optional[AnomalyConfig] = None) -> None:
        cfg = config or AnomalyConfig()
        self._window = cfg.window_size
        self._z_threshold = cfg.z_score_threshold
        self._latency_spike_factor = cfg.latency_spike_factor
        self._mem_leak_slope = cfg.memory_leak_slope
        self._contamination = cfg.contamination
        self._cooldown = cfg.cooldown_seconds

        self._cpu_stats = _RollingStats(self._window)
        self._mem_stats = _RollingStats(self._window)
        self._rps_stats = _RollingStats(self._window)
        self._lat_stats = _RollingStats(self._window)

        self._mem_history: Deque[float] = deque(maxlen=self._window)
        self._last_alert_time: Dict[AnomalyType, datetime] = {}

        self._isolation_forest = None

    def ingest(self, snapshot: MetricSnapshot) -> List[Anomaly]:
        """Ingest a metric snapshot and return any detected anomalies."""
        self._cpu_stats.push(snapshot.cpu_utilization)
        self._mem_stats.push(snapshot.memory_usage)
        self._rps_stats.push(snapshot.request_rate)
        self._lat_stats.push(snapshot.response_latency)
        self._mem_history.append(snapshot.memory_usage)

        if self._cpu_stats.count < 10:
            return []

        anomalies: List[Anomaly] = []
        now = snapshot.timestamp

        spike = self._check_traffic_spike(snapshot, now)
        if spike:
            anomalies.append(spike)

        lat = self._check_latency_anomaly(snapshot, now)
        if lat:
            anomalies.append(lat)

        leak = self._check_memory_leak(snapshot, now)
        if leak:
            anomalies.append(leak)

        cpu = self._check_cpu_anomaly(snapshot, now)
        if cpu:
            anomalies.append(cpu)

        if anomalies:
            for a in anomalies:
                logger.warning(
                    "Anomaly detected: %s (%s) — %s",
                    a.anomaly_type.value, a.severity.value, a.description,
                )

        return anomalies

    def fit_isolation_forest(self, history: Sequence[MetricSnapshot]) -> None:
        """Train an Isolation Forest on historical data for multivariate detection."""
        try:
            from sklearn.ensemble import IsolationForest
        except ImportError:
            logger.warning("scikit-learn not available, skipping Isolation Forest")
            return

        if len(history) < 50:
            return

        X = np.array([
            [s.cpu_utilization, s.memory_usage, s.request_rate, s.response_latency]
            for s in history
        ])
        self._isolation_forest = IsolationForest(
            contamination=self._contamination,
            random_state=42,
            n_estimators=100,
        )
        self._isolation_forest.fit(X)
        logger.info("Isolation Forest fitted on %d samples", len(history))

    def predict_isolation_forest(self, snapshot: MetricSnapshot) -> bool:
        """Returns True if the snapshot is anomalous per Isolation Forest."""
        if self._isolation_forest is None:
            return False
        X = np.array([[
            snapshot.cpu_utilization,
            snapshot.memory_usage,
            snapshot.request_rate,
            snapshot.response_latency,
        ]])
        return bool(self._isolation_forest.predict(X)[0] == -1)

    def _in_cooldown(self, atype: AnomalyType, now: datetime) -> bool:
        last = self._last_alert_time.get(atype)
        if last is None:
            return False
        return (now - last).total_seconds() < self._cooldown

    def _record_alert(self, atype: AnomalyType, now: datetime) -> None:
        self._last_alert_time[atype] = now

    def _check_traffic_spike(
        self, snap: MetricSnapshot, now: datetime,
    ) -> Optional[Anomaly]:
        z = self._rps_stats.z_score(snap.request_rate)
        if z <= self._z_threshold or self._in_cooldown(AnomalyType.TRAFFIC_SPIKE, now):
            return None
        self._record_alert(AnomalyType.TRAFFIC_SPIKE, now)
        mu, sigma = self._rps_stats.mean(), self._rps_stats.std()
        return Anomaly(
            timestamp=now,
            anomaly_type=AnomalyType.TRAFFIC_SPIKE,
            severity=Severity.HIGH if z > 4.0 else Severity.MEDIUM,
            metric_name="request_rate",
            current_value=snap.request_rate,
            expected_range_low=mu - 2 * sigma,
            expected_range_high=mu + 2 * sigma,
            z_score=z,
            mitigation=MitigationAction.SCALE_UP,
            description=f"Request rate {snap.request_rate:.0f} rps is {z:.1f}σ above normal",
        )

    def _check_latency_anomaly(
        self, snap: MetricSnapshot, now: datetime,
    ) -> Optional[Anomaly]:
        z = self._lat_stats.z_score(snap.response_latency)
        if z <= self._z_threshold or self._in_cooldown(AnomalyType.LATENCY_ANOMALY, now):
            return None
        self._record_alert(AnomalyType.LATENCY_ANOMALY, now)
        mu, sigma = self._lat_stats.mean(), self._lat_stats.std()
        severity = Severity.CRITICAL if z > 5.0 else (Severity.HIGH if z > 4.0 else Severity.MEDIUM)
        return Anomaly(
            timestamp=now,
            anomaly_type=AnomalyType.LATENCY_ANOMALY,
            severity=severity,
            metric_name="response_latency",
            current_value=snap.response_latency,
            expected_range_low=mu - 2 * sigma,
            expected_range_high=mu + 2 * sigma,
            z_score=z,
            mitigation=MitigationAction.SCALE_UP,
            description=f"Latency {snap.response_latency:.0f}ms is {z:.1f}σ above normal",
        )

    def _check_memory_leak(
        self, snap: MetricSnapshot, now: datetime,
    ) -> Optional[Anomaly]:
        if len(self._mem_history) < 20:
            return None
        values = list(self._mem_history)
        n = len(values)
        x = np.arange(n, dtype=np.float64)
        y = np.array(values, dtype=np.float64)
        slope = (n * np.sum(x * y) - np.sum(x) * np.sum(y)) / max(
            n * np.sum(x ** 2) - np.sum(x) ** 2, 1e-9
        )

        if slope < self._mem_leak_slope or self._in_cooldown(AnomalyType.MEMORY_LEAK, now):
            return None

        self._record_alert(AnomalyType.MEMORY_LEAK, now)
        mu = self._mem_stats.mean()
        return Anomaly(
            timestamp=now,
            anomaly_type=AnomalyType.MEMORY_LEAK,
            severity=Severity.HIGH if snap.memory_usage > 85 else Severity.MEDIUM,
            metric_name="memory_usage",
            current_value=snap.memory_usage,
            expected_range_low=mu - 10,
            expected_range_high=mu + 10,
            z_score=slope / max(self._mem_leak_slope, 1e-9),
            mitigation=MitigationAction.RESTART_PODS,
            description=f"Memory trending up at {slope:.2f}%/sample (current {snap.memory_usage:.1f}%)",
        )

    def _check_cpu_anomaly(
        self, snap: MetricSnapshot, now: datetime,
    ) -> Optional[Anomaly]:
        z = self._cpu_stats.z_score(snap.cpu_utilization)
        if abs(z) <= self._z_threshold or self._in_cooldown(AnomalyType.CPU_ANOMALY, now):
            return None
        self._record_alert(AnomalyType.CPU_ANOMALY, now)
        mu, sigma = self._cpu_stats.mean(), self._cpu_stats.std()
        if z > 0:
            mitigation = MitigationAction.SCALE_UP
            desc = f"CPU {snap.cpu_utilization:.1f}% is {z:.1f}σ above normal"
        else:
            mitigation = MitigationAction.SCALE_DOWN
            desc = f"CPU {snap.cpu_utilization:.1f}% is {abs(z):.1f}σ below normal"
        return Anomaly(
            timestamp=now,
            anomaly_type=AnomalyType.CPU_ANOMALY,
            severity=Severity.HIGH if abs(z) > 4.0 else Severity.MEDIUM,
            metric_name="cpu_utilization",
            current_value=snap.cpu_utilization,
            expected_range_low=mu - 2 * sigma,
            expected_range_high=mu + 2 * sigma,
            z_score=z,
            mitigation=mitigation,
            description=desc,
        )

    def reset(self) -> None:
        self._cpu_stats = _RollingStats(self._window)
        self._mem_stats = _RollingStats(self._window)
        self._rps_stats = _RollingStats(self._window)
        self._lat_stats = _RollingStats(self._window)
        self._mem_history.clear()
        self._last_alert_time.clear()
        self._isolation_forest = None
