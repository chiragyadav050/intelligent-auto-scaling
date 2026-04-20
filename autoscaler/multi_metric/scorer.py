"""Multi-metric composite optimization scorer.

Combines CPU, memory, request rate, latency, error rate, and pod startup time
into a single optimisation score that drives scaling decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import ScalingConfig


@dataclass(frozen=True)
class MetricWeights:
    """Relative importance of each metric in the composite score."""
    cpu: float = 0.25
    memory: float = 0.15
    request_rate: float = 0.15
    latency: float = 0.25
    error_rate: float = 0.15
    pod_startup_time: float = 0.05


@dataclass(frozen=True)
class CompositeScore:
    """Result of multi-metric optimisation scoring."""
    overall: float  # 0 = perfectly healthy, 1 = critical
    cpu_score: float
    memory_score: float
    request_rate_score: float
    latency_score: float
    error_rate_score: float
    startup_score: float
    dominant_metric: str  # the metric contributing most to the score
    recommendation: str  # "scale_up", "scale_down", "maintain"

    def to_dict(self) -> Dict[str, float]:
        return {
            "overall": round(self.overall, 4),
            "cpu": round(self.cpu_score, 4),
            "memory": round(self.memory_score, 4),
            "request_rate": round(self.request_rate_score, 4),
            "latency": round(self.latency_score, 4),
            "error_rate": round(self.error_rate_score, 4),
            "startup": round(self.startup_score, 4),
            "dominant_metric": self.dominant_metric,
            "recommendation": self.recommendation,
        }


class MetricScorer:
    """Scores cluster health across multiple metrics.

    Each metric is normalised to [0, 1] where 0 = optimal and 1 = critical.
    The composite score is a weighted sum used to drive scaling.
    """

    def __init__(
        self,
        weights: Optional[MetricWeights] = None,
        config: Optional[ScalingConfig] = None,
    ) -> None:
        self._weights = weights or MetricWeights()
        cfg = config or ScalingConfig()
        self._target_cpu = cfg.target_cpu
        self._target_memory = cfg.target_memory
        self._scale_up_threshold = cfg.scale_up_threshold
        self._scale_down_threshold = cfg.scale_down_threshold

    def score(
        self,
        snapshot: MetricSnapshot,
        error_rate: float = 0.0,
        pod_startup_time_seconds: float = 0.0,
        sla_latency_ms: float = 500.0,
        max_rps: float = 1000.0,
    ) -> CompositeScore:
        """Compute composite optimisation score from current metrics."""
        cpu_s = self._score_cpu(snapshot.cpu_utilization)
        mem_s = self._score_memory(snapshot.memory_usage)
        rps_s = self._score_request_rate(snapshot.request_rate, max_rps)
        lat_s = self._score_latency(snapshot.response_latency, sla_latency_ms)
        err_s = self._score_error_rate(error_rate)
        start_s = self._score_startup_time(pod_startup_time_seconds)

        w = self._weights
        components = {
            "cpu": (cpu_s, w.cpu),
            "memory": (mem_s, w.memory),
            "request_rate": (rps_s, w.request_rate),
            "latency": (lat_s, w.latency),
            "error_rate": (err_s, w.error_rate),
            "pod_startup_time": (start_s, w.pod_startup_time),
        }

        total_weight = sum(wt for _, wt in components.values())
        overall = sum(sc * wt for sc, wt in components.values()) / max(total_weight, 1e-9)

        dominant = max(components, key=lambda k: components[k][0] * components[k][1])

        if overall >= self._scale_up_threshold:
            recommendation = "scale_up"
        elif overall <= self._scale_down_threshold:
            recommendation = "scale_down"
        else:
            recommendation = "maintain"

        return CompositeScore(
            overall=overall,
            cpu_score=cpu_s,
            memory_score=mem_s,
            request_rate_score=rps_s,
            latency_score=lat_s,
            error_rate_score=err_s,
            startup_score=start_s,
            dominant_metric=dominant,
            recommendation=recommendation,
        )

    def _score_cpu(self, cpu_pct: float) -> float:
        """0 at target, 1 at 100%."""
        if cpu_pct <= self._target_cpu:
            return cpu_pct / max(self._target_cpu, 1.0)
        excess = (cpu_pct - self._target_cpu) / max(100.0 - self._target_cpu, 1.0)
        return min(1.0, 0.7 + 0.3 * excess)

    def _score_memory(self, mem_pct: float) -> float:
        if mem_pct <= self._target_memory:
            return mem_pct / max(self._target_memory, 1.0)
        excess = (mem_pct - self._target_memory) / max(100.0 - self._target_memory, 1.0)
        return min(1.0, 0.7 + 0.3 * excess)

    def _score_request_rate(self, rps: float, max_rps: float) -> float:
        return min(1.0, rps / max(max_rps, 1.0))

    def _score_latency(self, latency_ms: float, sla_ms: float) -> float:
        if latency_ms <= sla_ms * 0.5:
            return latency_ms / max(sla_ms, 1.0)
        if latency_ms <= sla_ms:
            return 0.5 + 0.3 * (latency_ms - sla_ms * 0.5) / max(sla_ms * 0.5, 1.0)
        return min(1.0, 0.8 + 0.2 * (latency_ms - sla_ms) / max(sla_ms, 1.0))

    def _score_error_rate(self, error_rate_pct: float) -> float:
        if error_rate_pct <= 0.1:
            return 0.0
        if error_rate_pct <= 1.0:
            return error_rate_pct / 1.0 * 0.5
        return min(1.0, 0.5 + 0.5 * (error_rate_pct - 1.0) / 4.0)

    def _score_startup_time(self, startup_seconds: float) -> float:
        if startup_seconds <= 10.0:
            return 0.0
        if startup_seconds <= 60.0:
            return (startup_seconds - 10.0) / 50.0 * 0.5
        return min(1.0, 0.5 + 0.5 * (startup_seconds - 60.0) / 120.0)
