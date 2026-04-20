"""RL-powered autoscaler control loop (Phase 5).

Main loop:
  1. Collect current metrics from Prometheus/CloudWatch
  2. (Optional) Get LSTM prediction from Phase 4
  3. Query the RL policy for a scaling action
  4. Apply the scaling decision to Kubernetes
  5. Record the experience for online learning
  6. Periodically retrain the policy

This replaces the Phase 4 rule-based loop with a learned policy.
"""

import signal
import time
from datetime import datetime, timezone
from typing import Optional

from autoscaler.collector.base import MetricSnapshot
from autoscaler.collector.factory import create_collector
from autoscaler.collector.storage import MetricsStore
from autoscaler.predictor.result import PredictionResult
from autoscaler.policy_inference.service import RLInferenceService
from autoscaler.k8s_controller.controller import K8sScalingController
from autoscaler.scaling_engine.decision import ScalingDecision, ScalingAction
from autoscaler.online_learning.learner import OnlineLearner
from autoscaler.config.settings import AutoscalerConfig, load_config
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class RLAutoscalerLoop:
    """Main production loop: collect -> predict -> RL decide -> scale -> learn.

    This is the Phase 5 equivalent of k8s_controller.loop.AutoscalerLoop,
    replacing the rule-based ScalingEngine with a trained RL policy.
    """

    def __init__(
        self,
        policy_dir: str = "models/rl_policy",
        config: Optional[AutoscalerConfig] = None,
        enable_online_learning: bool = True,
    ):
        self._config = config or load_config()
        self._running = False

        # Metrics collection (reuses Phase 4 collector)
        self._collector = create_collector(self._config.collector)
        self._store = MetricsStore()

        # Optional LSTM predictor (Phase 4 integration)
        self._predictor = None
        self._init_predictor()

        # RL policy inference
        self._inference = RLInferenceService(
            policy_dir=policy_dir,
            rl_config=self._config.rl,
            scaling_config=self._config.scaling,
        )

        # K8s controller (same as Phase 4)
        self._controller = K8sScalingController(config=self._config.kubernetes)

        # Online learning
        self._online_learner: Optional[OnlineLearner] = None
        if enable_online_learning:
            self._online_learner = OnlineLearner(
                policy_dir=policy_dir,
                rl_config=self._config.rl,
                scaling_config=self._config.scaling,
            )

        logger.info(
            "RLAutoscalerLoop initialized (online_learning=%s)",
            enable_online_learning,
        )

    def _init_predictor(self) -> None:
        """Try to initialize the Phase 4 LSTM predictor."""
        model_path = self._config.model.model_dir
        try:
            from autoscaler.predictor.service import PredictionService
            self._predictor = PredictionService(
                model_path=model_path, config=self._config
            )
            logger.info("LSTM predictor loaded from %s", model_path)
        except Exception as e:
            logger.info(
                "LSTM predictor not available (running RL-only): %s", e
            )
            self._predictor = None

    def run(self, interval_seconds: int = 60) -> None:
        """Run the RL autoscaler loop."""
        self._running = True

        def _stop(signum, frame):
            logger.info("Received signal %d, stopping", signum)
            self._running = False

        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)

        logger.info("Starting RL autoscaler loop (interval=%ds)", interval_seconds)

        while self._running:
            try:
                self._iterate()
            except Exception as e:
                logger.error("Loop iteration failed: %s", e, exc_info=True)

            if self._running:
                time.sleep(interval_seconds)

        # Flush experience buffer on shutdown
        if self._online_learner is not None:
            self._online_learner._buffer.flush()

        logger.info("RL autoscaler loop stopped")

    def _iterate(self) -> None:
        """Single iteration of the RL control loop."""
        # 1. Collect current metrics
        snapshot = self._collector.collect_current()
        self._store.append(snapshot)

        logger.info(
            "Metrics: cpu=%.1f%%, mem=%.1f%%, rps=%.1f, lat=%.0fms, pods=%d",
            snapshot.cpu_utilization,
            snapshot.memory_usage,
            snapshot.request_rate,
            snapshot.response_latency,
            snapshot.pod_count,
        )

        # 2. Get LSTM prediction (optional, enriches RL state)
        prediction = self._get_prediction(snapshot)

        # 3. Get current pod count
        current_pods = self._controller.get_current_replicas()
        if current_pods == 0:
            current_pods = snapshot.pod_count

        # 4. Check for policy updates (hot reload)
        self._inference.reload_if_changed()

        # 5. RL policy decision
        decision = self._inference.get_action(
            snapshot=snapshot,
            prediction=prediction,
            current_pods=current_pods,
        )

        logger.info(
            "RL action: %s (pods %d -> %d)",
            decision.action_name,
            decision.current_pods,
            decision.desired_pods,
        )

        # 6. Apply to Kubernetes
        if decision.should_scale:
            scaling_decision = ScalingDecision(
                timestamp=decision.timestamp,
                action=(
                    ScalingAction.SCALE_UP
                    if decision.action_delta > 0
                    else ScalingAction.SCALE_DOWN
                ),
                current_replicas=decision.current_pods,
                desired_replicas=decision.desired_pods,
                predicted_cpu=prediction.predicted_cpu if prediction else 0.0,
                predicted_memory=prediction.predicted_memory if prediction else 0.0,
                predicted_request_rate=prediction.predicted_request_rate if prediction else 0.0,
                confidence=0.9,
                reason=f"RL policy: {decision.action_name}",
                cooldown_remaining=0,
                suppressed=False,
            )
            self._controller.apply_decision(scaling_decision)

        # 7. Record experience for online learning
        if self._online_learner is not None:
            self._online_learner.record_step(
                snapshot=snapshot,
                prediction=prediction,
                action=decision.action_index,
                pod_count=decision.desired_pods,
                action_delta=decision.action_delta,
            )

            # 8. Check if we should retrain
            if self._online_learner.should_retrain():
                logger.info("Triggering online retraining...")
                report = self._online_learner.retrain()
                if report:
                    logger.info(
                        "Retrain complete: promoted=%s, reward=%.3f",
                        report["promoted"],
                        report["new_reward"],
                    )

    def _get_prediction(
        self, snapshot: MetricSnapshot
    ) -> Optional[PredictionResult]:
        """Get LSTM prediction, if predictor is available."""
        if self._predictor is None:
            return None

        try:
            self._predictor.ingest(snapshot)
            return self._predictor.predict()
        except Exception as e:
            logger.warning("Prediction failed: %s", e)
            return None


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Run the RL-powered autoscaler"
    )
    parser.add_argument(
        "--policy-dir",
        default="models/rl_policy",
        help="Trained RL policy directory",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Loop interval in seconds (default: 60)",
    )
    parser.add_argument(
        "--no-online-learning",
        action="store_true",
        help="Disable online learning (inference only)",
    )

    args = parser.parse_args()

    loop = RLAutoscalerLoop(
        policy_dir=args.policy_dir,
        enable_online_learning=not args.no_online_learning,
    )
    loop.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
