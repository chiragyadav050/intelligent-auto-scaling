"""Unified Phase 6 orchestrator — the production control loop.

Integrates all Phase 6 components into a single autonomous loop:
  metrics → anomaly detection → LSTM prediction → RL decision
  → safety check → coordinated scaling → cost analysis → bus publish.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

from autoscaler.anomaly_detection.detector import AnomalyDetector, MitigationAction
from autoscaler.collector.base import MetricSnapshot
from autoscaler.collector.factory import create_collector
from autoscaler.config.settings import AutoscalerConfig, ServiceConfig, load_config
from autoscaler.control_plane.bus import (
    CHANNEL_ANOMALIES,
    CHANNEL_COST,
    CHANNEL_DECISIONS,
    CHANNEL_METRICS,
    CHANNEL_PREDICTIONS,
    InMemoryBus,
    MessageBus,
    create_bus,
)
from autoscaler.cost_optimizer.engine import CostOptimizer
from autoscaler.k8s_controller.controller import K8sScalingController
from autoscaler.multi_metric.scorer import MetricScorer
from autoscaler.safety.circuit_breaker import (
    SafetyGuard,
    ScalingSnapshot,
)
from autoscaler.scaling_engine.decision import ScalingAction, ScalingDecision
from autoscaler.service_registry.registry import ServiceRegistry, ServiceState
from autoscaler.utils.logging import get_logger

logger = get_logger("orchestrator")


class Orchestrator:
    """Production-grade autonomous scaling orchestrator.

    Runs a control loop that:
    1. Collects metrics from all managed services
    2. Scores metrics through the multi-metric optimiser
    3. Runs anomaly detection
    4. Gets LSTM predictions (optional)
    5. Gets RL policy decisions (optional)
    6. Validates through safety guard
    7. Applies coordinated scaling via K8s controller
    8. Analyses cost and publishes to control plane bus

    Each iteration is self-contained and failure-tolerant.
    """

    def __init__(
        self,
        config: Optional[AutoscalerConfig] = None,
        bus: Optional[MessageBus] = None,
    ) -> None:
        self._config = config or load_config()
        self._bus = bus or create_bus(self._config.control_plane)

        # Core components
        self._registry = ServiceRegistry()
        self._scorer = MetricScorer(config=self._config.scaling)
        self._anomaly = AnomalyDetector(config=self._config.anomaly)
        self._cost = CostOptimizer(config=self._config.cost)
        self._safety = SafetyGuard(config=self._config.safety)

        # K8s controller (optional — only if not dry-run testing)
        self._k8s: Optional[K8sScalingController] = None

        # Optional Phase 4/5 components (lazy loaded)
        self._predictor = None
        self._rl_service = None

        self._iteration = 0

    @property
    def registry(self) -> ServiceRegistry:
        return self._registry

    @property
    def bus(self) -> MessageBus:
        return self._bus

    def register_service(
        self,
        config: ServiceConfig,
        tier: int = 0,
        dependencies: frozenset = frozenset(),
    ) -> None:
        """Register a service for management."""
        self._registry.register(config, tier=tier, dependencies=dependencies)

    def init_k8s(self) -> None:
        """Initialise the Kubernetes controller."""
        self._k8s = K8sScalingController(self._config.kubernetes)

    def init_predictor(self, model_path: str) -> None:
        """Initialise the LSTM prediction service (Phase 4)."""
        try:
            from autoscaler.predictor.service import PredictionService
            self._predictor = PredictionService(model_path, self._config)
            logger.info("LSTM predictor initialised from %s", model_path)
        except Exception as exc:
            logger.warning("LSTM predictor unavailable: %s", exc)

    def init_rl_service(self, policy_dir: str) -> None:
        """Initialise the RL inference service (Phase 5)."""
        try:
            from autoscaler.policy_inference.service import RLInferenceService
            self._rl_service = RLInferenceService(
                policy_dir,
                rl_config=self._config.rl,
                scaling_config=self._config.scaling,
            )
            logger.info("RL inference service initialised from %s", policy_dir)
        except Exception as exc:
            logger.warning("RL service unavailable: %s", exc)

    def run(self, interval_seconds: int = 60) -> None:
        """Main control loop — runs until interrupted."""
        logger.info(
            "Orchestrator starting: %d services, interval=%ds",
            len(self._registry.service_names), interval_seconds,
        )
        try:
            while True:
                self._iterate()
                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            logger.info("Orchestrator stopped")

    def iterate_once(self) -> Dict:
        """Execute a single iteration and return the result (for testing)."""
        return self._iterate()

    def _iterate(self) -> Dict:
        """Single orchestrator iteration."""
        self._iteration += 1
        now = datetime.now(timezone.utc)
        result: Dict = {"iteration": self._iteration, "timestamp": now.isoformat()}

        # --- 1. Collect metrics ---
        try:
            collector = create_collector(self._config.collector)
            snapshot = collector.collect_current()
        except Exception:
            logger.exception("Metrics collection failed")
            snapshot = None

        if snapshot is None:
            result["status"] = "no_metrics"
            return result

        self._bus.publish(CHANNEL_METRICS, snapshot.to_dict(), "orchestrator")

        # --- 2. Update service states ---
        for svc_name in self._registry.service_names:
            state = ServiceState(
                name=svc_name,
                current_replicas=snapshot.pod_count,
                cpu_utilization=snapshot.cpu_utilization,
                memory_usage=snapshot.memory_usage,
                request_rate=snapshot.request_rate,
                response_latency=snapshot.response_latency,
            )
            self._registry.update_state(state)

        # --- 3. Multi-metric scoring ---
        composite = self._scorer.score(snapshot)
        result["composite_score"] = composite.overall
        result["recommendation"] = composite.recommendation
        result["dominant_metric"] = composite.dominant_metric

        # --- 4. Anomaly detection ---
        anomalies = self._anomaly.ingest(snapshot)
        if anomalies:
            result["anomalies"] = [a.to_dict() for a in anomalies]
            for a in anomalies:
                self._bus.publish(CHANNEL_ANOMALIES, a.to_dict(), "anomaly_detector")

            for a in anomalies:
                if a.mitigation == MitigationAction.SCALE_UP:
                    logger.info(
                        "Anomaly mitigation: scale up triggered by %s",
                        a.anomaly_type.value,
                    )

        # --- 5. LSTM prediction (optional) ---
        prediction = None
        if self._predictor is not None:
            try:
                self._predictor.ingest(snapshot)
                prediction = self._predictor.predict()
                if prediction:
                    self._bus.publish(
                        CHANNEL_PREDICTIONS,
                        {
                            "predicted_cpu": prediction.predicted_cpu,
                            "predicted_memory": prediction.predicted_memory,
                            "confidence": prediction.confidence,
                        },
                        "predictor",
                    )
                    result["prediction"] = {
                        "cpu": prediction.predicted_cpu,
                        "confidence": prediction.confidence,
                    }
            except Exception:
                logger.exception("Prediction failed")

        # --- 6. RL policy decision (optional) ---
        rl_decision = None
        if self._rl_service is not None and self._rl_service.is_ready:
            try:
                rl_decision = self._rl_service.get_action(
                    snapshot, prediction, snapshot.pod_count,
                )
                result["rl_action"] = rl_decision.action_name
                result["rl_delta"] = rl_decision.action_delta
            except Exception:
                logger.exception("RL inference failed")

        # --- 7. Compute scaling decision ---
        if rl_decision is not None and rl_decision.should_scale:
            desired = rl_decision.desired_pods
            action = ScalingAction.SCALE_UP if rl_decision.action_delta > 0 else ScalingAction.SCALE_DOWN
            reason = f"RL agent: {rl_decision.action_name}"
        elif composite.recommendation == "scale_up":
            desired = min(
                self._config.scaling.max_replicas,
                snapshot.pod_count + 2,
            )
            action = ScalingAction.SCALE_UP
            reason = f"Composite score {composite.overall:.2f} ({composite.dominant_metric})"
        elif composite.recommendation == "scale_down":
            desired = max(
                self._config.scaling.min_replicas,
                snapshot.pod_count - 1,
            )
            action = ScalingAction.SCALE_DOWN
            reason = f"Composite score {composite.overall:.2f} (low utilisation)"
        else:
            desired = snapshot.pod_count
            action = ScalingAction.MAINTAIN
            reason = "Composite score within bounds"

        decision = ScalingDecision(
            timestamp=now,
            action=action,
            current_replicas=snapshot.pod_count,
            desired_replicas=desired,
            predicted_cpu=prediction.predicted_cpu if prediction else snapshot.cpu_utilization,
            predicted_memory=prediction.predicted_memory if prediction else snapshot.memory_usage,
            predicted_request_rate=prediction.predicted_request_rate if prediction else snapshot.request_rate,
            confidence=prediction.confidence if prediction else 0.5,
            reason=reason,
            cooldown_remaining=0,
            suppressed=False,
        )

        # --- 8. Safety check ---
        self._safety.record_snapshot(ScalingSnapshot(
            timestamp=now,
            service=self._config.kubernetes.deployment_name,
            replicas=snapshot.pod_count,
            cpu_utilization=snapshot.cpu_utilization,
            response_latency=snapshot.response_latency,
            error_rate=0.0,
        ))

        verdict = self._safety.check(decision)
        result["safety"] = verdict.to_dict()

        if not verdict.allowed:
            logger.warning("Safety blocked: %s", verdict.reason)
            if self._safety.should_fallback_to_hpa():
                result["fallback"] = "hpa"
                logger.warning("Falling back to standard HPA")
            result["status"] = "blocked"
            return result

        # --- 9. Apply scaling (if K8s available and not maintain) ---
        if action != ScalingAction.MAINTAIN and self._k8s is not None:
            try:
                clamped_desired = snapshot.pod_count + verdict.clamped_delta
                clamped_decision = ScalingDecision(
                    timestamp=now,
                    action=action,
                    current_replicas=snapshot.pod_count,
                    desired_replicas=clamped_desired,
                    predicted_cpu=decision.predicted_cpu,
                    predicted_memory=decision.predicted_memory,
                    predicted_request_rate=decision.predicted_request_rate,
                    confidence=decision.confidence,
                    reason=decision.reason,
                    cooldown_remaining=0,
                    suppressed=False,
                )
                success = self._k8s.apply_decision(clamped_decision)
                if success:
                    self._safety.record_scaling_success()
                    result["scaled"] = True
                else:
                    self._safety.record_scaling_failure()
            except Exception:
                logger.exception("K8s scaling failed")
                self._safety.record_scaling_failure()

        self._bus.publish(CHANNEL_DECISIONS, decision.to_dict(), "orchestrator")

        # --- 10. Cost analysis ---
        states = self._registry.get_all_states()
        if states:
            min_reps = {
                name: (self._registry.get_policy(name).min_replicas
                       if self._registry.get_policy(name) else 2)
                for name in states
            }
            cost_report = self._cost.analyse(states, min_reps)
            result["cost"] = {
                "hourly": cost_report.total_hourly_cost,
                "efficiency": cost_report.efficiency_score,
                "recommendations": len(cost_report.recommendations),
            }
            self._bus.publish(CHANNEL_COST, cost_report.to_dict(), "cost_optimizer")

        result["status"] = "ok"
        logger.info(
            "Iteration %d: score=%.2f, action=%s, pods=%d→%d",
            self._iteration, composite.overall, action.value,
            snapshot.pod_count, desired,
        )
        return result
