"""Intelligent scaling decision engine."""

import math
from collections import deque
from datetime import datetime, timezone, timedelta
from typing import Optional

from autoscaler.predictor.result import PredictionResult
from autoscaler.scaling_engine.decision import ScalingDecision, ScalingAction
from autoscaler.config.settings import ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class ScalingEngine:
    """Convert workload predictions into scaling decisions.

    Features:
    - Load-to-replica conversion with safety margins
    - Cooldown enforcement (prevents thrashing)
    - Oscillation detection (detects up/down/up patterns)
    - Confidence-weighted decisions
    - Min/max replica bounds
    """

    def __init__(self, config: Optional[ScalingConfig] = None):
        self._config = config or ScalingConfig()
        self._last_scale_time: Optional[datetime] = None
        self._recent_actions: deque = deque(maxlen=self._config.oscillation_window)
        self._decision_log: deque = deque(maxlen=100)

    def decide(
        self,
        prediction: PredictionResult,
        current_replicas: int,
    ) -> ScalingDecision:
        """Generate a scaling decision from a workload prediction.

        Args:
            prediction: Predicted workload metrics
            current_replicas: Current number of replicas/pods/instances

        Returns:
            ScalingDecision with action and reasoning
        """
        now = datetime.now(timezone.utc)

        # Calculate required replicas based on predicted load
        required = self._compute_required_replicas(prediction, current_replicas)

        # Determine action
        if required > current_replicas:
            action = ScalingAction.SCALE_UP
            reason = (
                f"Predicted CPU {prediction.predicted_cpu:.1f}% / "
                f"Memory {prediction.predicted_memory:.1f}% in {prediction.prediction_horizon_minutes}min "
                f"requires {required} replicas (currently {current_replicas})"
            )
        elif required < current_replicas:
            action = ScalingAction.SCALE_DOWN
            reason = (
                f"Predicted load dropping: CPU {prediction.predicted_cpu:.1f}% / "
                f"Memory {prediction.predicted_memory:.1f}%. "
                f"Can reduce from {current_replicas} to {required} replicas"
            )
        else:
            action = ScalingAction.MAINTAIN
            reason = (
                f"Predicted load stable: CPU {prediction.predicted_cpu:.1f}% / "
                f"Memory {prediction.predicted_memory:.1f}%. "
                f"Current {current_replicas} replicas sufficient"
            )

        # Check cooldown
        cooldown_remaining = self._cooldown_remaining(now)

        # Check oscillation
        is_oscillating = self._detect_oscillation(action)

        # Suppress if in cooldown, oscillating, or low confidence
        suppressed = False
        if action != ScalingAction.MAINTAIN:
            if cooldown_remaining > 0:
                suppressed = True
                reason = f"SUPPRESSED (cooldown {cooldown_remaining}s remaining): {reason}"
            elif is_oscillating:
                suppressed = True
                reason = f"SUPPRESSED (oscillation detected): {reason}"
            elif prediction.confidence < 0.3:
                suppressed = True
                reason = f"SUPPRESSED (low confidence {prediction.confidence:.2f}): {reason}"

        # Apply if not suppressed
        if not suppressed and action != ScalingAction.MAINTAIN:
            self._last_scale_time = now
            self._recent_actions.append(action)

        decision = ScalingDecision(
            timestamp=now,
            action=action if not suppressed else ScalingAction.MAINTAIN,
            current_replicas=current_replicas,
            desired_replicas=required if not suppressed else current_replicas,
            predicted_cpu=prediction.predicted_cpu,
            predicted_memory=prediction.predicted_memory,
            predicted_request_rate=prediction.predicted_request_rate,
            confidence=prediction.confidence,
            reason=reason,
            cooldown_remaining=cooldown_remaining,
            suppressed=suppressed,
        )

        self._decision_log.append(decision)
        logger.info(
            "Scaling decision: %s (current=%d, desired=%d, suppressed=%s)",
            action.value,
            current_replicas,
            decision.desired_replicas,
            suppressed,
        )

        return decision

    def _compute_required_replicas(
        self,
        prediction: PredictionResult,
        current_replicas: int,
    ) -> int:
        """Convert predicted load into required replica count."""
        target_cpu = self._config.target_cpu
        target_memory = self._config.target_memory
        safety = 1.0 + self._config.safety_margin

        # CPU-based calculation
        if target_cpu > 0:
            cpu_replicas = math.ceil(
                current_replicas * (prediction.predicted_cpu / target_cpu) * safety
            )
        else:
            cpu_replicas = current_replicas

        # Memory-based calculation
        if target_memory > 0:
            mem_replicas = math.ceil(
                current_replicas * (prediction.predicted_memory / target_memory) * safety
            )
        else:
            mem_replicas = current_replicas

        # Take the higher of CPU/memory requirements
        required = max(cpu_replicas, mem_replicas)

        # Apply confidence-weighted adjustment: low confidence = more conservative
        if prediction.confidence < 0.5:
            # Bias toward current state when confidence is low
            weight = prediction.confidence * 2  # 0-1 range
            required = round(
                current_replicas * (1 - weight) + required * weight
            )

        # Clamp to configured bounds
        required = max(self._config.min_replicas, min(self._config.max_replicas, required))

        return required

    def _cooldown_remaining(self, now: datetime) -> int:
        """Check if we're in a cooldown period."""
        if self._last_scale_time is None:
            return 0
        elapsed = (now - self._last_scale_time).total_seconds()
        remaining = self._config.cooldown_seconds - elapsed
        return max(0, int(remaining))

    def _detect_oscillation(self, proposed_action: ScalingAction) -> bool:
        """Detect rapid up/down oscillation pattern."""
        if len(self._recent_actions) < 3:
            return False

        actions = list(self._recent_actions) + [proposed_action]
        # Check for alternating pattern: UP, DOWN, UP or DOWN, UP, DOWN
        alternating = 0
        for i in range(1, len(actions)):
            if actions[i] != actions[i - 1] and actions[i] != ScalingAction.MAINTAIN:
                alternating += 1

        # If more than half the recent actions alternate direction, it's oscillating
        return alternating >= len(actions) // 2

    @property
    def recent_decisions(self) -> list:
        """Get recent scaling decisions."""
        return list(self._decision_log)
