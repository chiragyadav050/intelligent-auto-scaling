"""Main autoscaler control loop."""

import signal
import time
from datetime import datetime, timezone
from typing import Optional

from autoscaler.collector.base import MetricsCollector
from autoscaler.collector.factory import create_collector
from autoscaler.collector.storage import MetricsStore
from autoscaler.predictor.service import PredictionService
from autoscaler.scaling_engine.engine import ScalingEngine
from autoscaler.k8s_controller.controller import K8sScalingController
from autoscaler.config.settings import AutoscalerConfig, load_config
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class AutoscalerLoop:
    """Main control loop: collect -> predict -> decide -> scale."""

    def __init__(
        self,
        model_path: str,
        config: Optional[AutoscalerConfig] = None,
    ):
        self._config = config or load_config()
        self._running = False

        # Initialize components
        self._collector = create_collector(self._config.collector)
        self._store = MetricsStore()
        self._predictor = PredictionService(
            model_path=model_path, config=self._config
        )
        self._engine = ScalingEngine(config=self._config.scaling)
        self._controller = K8sScalingController(config=self._config.kubernetes)

        logger.info("AutoscalerLoop initialized")

    def run(self, interval_seconds: int = 60) -> None:
        """Run the autoscaler loop.

        Args:
            interval_seconds: Seconds between each iteration
        """
        self._running = True

        # Handle graceful shutdown
        def _handle_signal(signum, frame):
            logger.info("Received signal %d, shutting down", signum)
            self._running = False

        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)

        logger.info("Starting autoscaler loop (interval=%ds)", interval_seconds)

        while self._running:
            try:
                self._iterate()
            except Exception as e:
                logger.error("Loop iteration failed: %s", e, exc_info=True)

            if self._running:
                time.sleep(interval_seconds)

        logger.info("Autoscaler loop stopped")

    def _iterate(self) -> None:
        """Single iteration of the control loop."""
        # 1. Collect current metrics
        snapshot = self._collector.collect_current()
        self._store.append(snapshot)
        self._predictor.ingest(snapshot)

        logger.info(
            "Collected: cpu=%.1f%%, mem=%.1f%%, rps=%.1f, pods=%d",
            snapshot.cpu_utilization,
            snapshot.memory_usage,
            snapshot.request_rate,
            snapshot.pod_count,
        )

        # 2. Generate prediction
        prediction = self._predictor.predict()
        if prediction is None:
            logger.info("Waiting for more data before predicting")
            return

        logger.info(
            "Prediction (next %dmin): cpu=%.1f%%, mem=%.1f%%, rps=%.1f (confidence=%.2f)",
            prediction.prediction_horizon_minutes,
            prediction.predicted_cpu,
            prediction.predicted_memory,
            prediction.predicted_request_rate,
            prediction.confidence,
        )

        # 3. Get current replicas
        current_replicas = self._controller.get_current_replicas()
        if current_replicas == 0:
            current_replicas = snapshot.pod_count

        # 4. Make scaling decision
        decision = self._engine.decide(prediction, current_replicas)

        # 5. Apply decision
        if not decision.suppressed:
            self._controller.apply_decision(decision)


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run the predictive autoscaler")
    parser.add_argument(
        "--model-path",
        default="models/latest",
        help="Path to trained model directory",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=60,
        help="Loop interval in seconds (default: 60)",
    )

    args = parser.parse_args()

    loop = AutoscalerLoop(model_path=args.model_path)
    loop.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
