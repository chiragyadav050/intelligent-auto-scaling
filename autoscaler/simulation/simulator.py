"""Scaling simulation engine."""

import math
from typing import List, Optional

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult
from autoscaler.scaling_engine.engine import ScalingEngine
from autoscaler.scaling_engine.decision import ScalingAction
from autoscaler.simulation.report import SimulationReport, StrategyMetrics
from autoscaler.config.settings import ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

# SLA threshold: latency above this = violation
SLA_LATENCY_MS = 500.0


class ReactiveScaler:
    """Simple threshold-based reactive scaler for comparison."""

    def __init__(
        self,
        scale_up_threshold: float = 70.0,
        scale_down_threshold: float = 30.0,
        min_replicas: int = 2,
        max_replicas: int = 20,
        cooldown_steps: int = 3,
    ):
        self._up_threshold = scale_up_threshold
        self._down_threshold = scale_down_threshold
        self._min = min_replicas
        self._max = max_replicas
        self._cooldown_steps = cooldown_steps
        self._steps_since_scale = cooldown_steps  # Start ready to scale

    def decide(self, snapshot: MetricSnapshot, current_replicas: int) -> int:
        """Reactive scaling: scale based on current CPU only."""
        self._steps_since_scale += 1

        if self._steps_since_scale < self._cooldown_steps:
            return current_replicas

        if snapshot.cpu_utilization > self._up_threshold:
            new = min(self._max, current_replicas + 1)
            if new != current_replicas:
                self._steps_since_scale = 0
            return new

        if snapshot.cpu_utilization < self._down_threshold:
            new = max(self._min, current_replicas - 1)
            if new != current_replicas:
                self._steps_since_scale = 0
            return new

        return current_replicas


class ScalingSimulator:
    """Simulate and compare reactive vs predictive scaling strategies."""

    def __init__(self, scaling_config: Optional[ScalingConfig] = None):
        self._config = scaling_config or ScalingConfig()

    def run(
        self,
        traffic: List[MetricSnapshot],
        predictions: Optional[List[PredictionResult]] = None,
        pattern_name: str = "custom",
    ) -> SimulationReport:
        """Run simulation comparing reactive and predictive scaling.

        Args:
            traffic: Historical or generated traffic snapshots
            predictions: Pre-computed predictions (if None, uses a simple
                        lookahead as a stand-in for the ML model)
            pattern_name: Name for the traffic pattern in the report
        """
        if len(traffic) < 10:
            raise ValueError("Need at least 10 traffic snapshots")

        interval_minutes = 5  # Default interval

        # Generate simple predictions if not provided
        if predictions is None:
            predictions = self._generate_lookahead_predictions(traffic)

        reactive_metrics = self._simulate_reactive(traffic, interval_minutes)
        predictive_metrics = self._simulate_predictive(
            traffic, predictions, interval_minutes
        )

        report = SimulationReport(
            reactive=reactive_metrics,
            predictive=predictive_metrics,
            duration_minutes=len(traffic) * interval_minutes,
            traffic_pattern=pattern_name,
        )

        return report

    def _simulate_reactive(
        self,
        traffic: List[MetricSnapshot],
        interval: int,
    ) -> StrategyMetrics:
        """Simulate reactive threshold-based scaling."""
        scaler = ReactiveScaler(
            scale_up_threshold=self._config.target_cpu,
            scale_down_threshold=self._config.scale_down_threshold * 100,
            min_replicas=self._config.min_replicas,
            max_replicas=self._config.max_replicas,
        )

        metrics = StrategyMetrics(name="reactive")
        replicas = self._config.min_replicas
        replica_history = []
        cpu_history = []
        latency_history = []

        for snapshot in traffic:
            prev_replicas = replicas
            replicas = scaler.decide(snapshot, replicas)

            if replicas > prev_replicas:
                metrics.scale_up_events += 1
                metrics.total_scaling_events += 1
            elif replicas < prev_replicas:
                metrics.scale_down_events += 1
                metrics.total_scaling_events += 1

            # Simulate effective CPU based on replica count
            effective_cpu = self._effective_cpu(snapshot.cpu_utilization, replicas)
            latency = self._simulate_latency(effective_cpu, snapshot.response_latency)

            replica_history.append(replicas)
            cpu_history.append(effective_cpu)
            latency_history.append(latency)

            if latency > SLA_LATENCY_MS:
                metrics.sla_violations += 1
            if effective_cpu < 20:
                metrics.over_provisioned_minutes += interval
            if effective_cpu > 90:
                metrics.under_provisioned_minutes += interval

            metrics.total_cost_units += replicas * interval

        metrics.avg_replicas = float(np.mean(replica_history))
        metrics.max_replicas = max(replica_history)
        metrics.avg_cpu_utilization = float(np.mean(cpu_history))
        metrics.avg_response_latency = float(np.mean(latency_history))
        metrics.max_response_latency = float(np.max(latency_history))

        return metrics

    def _simulate_predictive(
        self,
        traffic: List[MetricSnapshot],
        predictions: List[PredictionResult],
        interval: int,
    ) -> StrategyMetrics:
        """Simulate predictive ML-based scaling."""
        engine = ScalingEngine(config=self._config)

        metrics = StrategyMetrics(name="predictive")
        replicas = self._config.min_replicas
        replica_history = []
        cpu_history = []
        latency_history = []

        for i, snapshot in enumerate(traffic):
            if i < len(predictions):
                prediction = predictions[i]
                decision = engine.decide(prediction, replicas)

                prev_replicas = replicas
                if not decision.suppressed:
                    replicas = decision.desired_replicas

                if replicas > prev_replicas:
                    metrics.scale_up_events += 1
                    metrics.total_scaling_events += 1
                elif replicas < prev_replicas:
                    metrics.scale_down_events += 1
                    metrics.total_scaling_events += 1

            effective_cpu = self._effective_cpu(snapshot.cpu_utilization, replicas)
            latency = self._simulate_latency(effective_cpu, snapshot.response_latency)

            replica_history.append(replicas)
            cpu_history.append(effective_cpu)
            latency_history.append(latency)

            if latency > SLA_LATENCY_MS:
                metrics.sla_violations += 1
            if effective_cpu < 20:
                metrics.over_provisioned_minutes += interval
            if effective_cpu > 90:
                metrics.under_provisioned_minutes += interval

            metrics.total_cost_units += replicas * interval

        metrics.avg_replicas = float(np.mean(replica_history))
        metrics.max_replicas = max(replica_history)
        metrics.avg_cpu_utilization = float(np.mean(cpu_history))
        metrics.avg_response_latency = float(np.mean(latency_history))
        metrics.max_response_latency = float(np.max(latency_history))

        return metrics

    def _effective_cpu(self, raw_cpu: float, replicas: int) -> float:
        """Simulate how CPU distributes across replicas."""
        # More replicas = lower per-instance CPU
        base_replicas = 2
        if replicas >= base_replicas:
            return raw_cpu * (base_replicas / replicas)
        return raw_cpu

    def _simulate_latency(self, cpu_pct: float, base_latency: float) -> float:
        """Simulate response latency based on CPU load."""
        # Latency increases exponentially as CPU approaches 100%
        if cpu_pct >= 95:
            return base_latency * 5.0
        elif cpu_pct >= 80:
            return base_latency * (1.0 + (cpu_pct - 80) / 10)
        return base_latency

    def _generate_lookahead_predictions(
        self, traffic: List[MetricSnapshot]
    ) -> List[PredictionResult]:
        """Generate 'perfect' predictions using lookahead (for simulation)."""
        predictions = []
        horizon = 3  # Look 3 steps ahead

        for i in range(len(traffic)):
            future_idx = min(i + horizon, len(traffic) - 1)
            future = traffic[future_idx]

            predictions.append(PredictionResult(
                timestamp=traffic[i].timestamp,
                prediction_horizon_minutes=horizon * 5,
                predicted_cpu=future.cpu_utilization,
                predicted_memory=future.memory_usage,
                predicted_request_rate=future.request_rate,
                confidence=0.85,
            ))

        return predictions
