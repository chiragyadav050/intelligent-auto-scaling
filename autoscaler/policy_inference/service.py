"""Real-time RL inference service.

Reads cluster metrics, constructs the RL state vector, queries the
trained policy, and returns a scaling action.  Supports hot-reloading
the policy when online learning produces a new version.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult
from autoscaler.rl_environment.env import ACTION_MAP
from autoscaler.rl_environment.state import StateBuilder
from autoscaler.config.settings import RLConfig, ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class RLScalingDecision:
    """Scaling decision produced by the RL policy."""

    __slots__ = (
        "timestamp",
        "action_index",
        "action_delta",
        "current_pods",
        "desired_pods",
        "state_vector",
    )

    def __init__(
        self,
        action_index: int,
        current_pods: int,
        min_pods: int,
        max_pods: int,
    ):
        self.timestamp = datetime.now(timezone.utc)
        self.action_index = action_index
        self.action_delta = ACTION_MAP[action_index]
        self.current_pods = current_pods
        self.desired_pods = int(
            np.clip(current_pods + self.action_delta, min_pods, max_pods)
        )
        self.state_vector: Optional[np.ndarray] = None

    @property
    def should_scale(self) -> bool:
        return self.desired_pods != self.current_pods

    @property
    def action_name(self) -> str:
        names = {0: "scale_down_2", 1: "scale_down_1", 2: "maintain",
                 3: "scale_up_1", 4: "scale_up_2"}
        return names.get(self.action_index, "unknown")

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "action": self.action_name,
            "action_delta": self.action_delta,
            "current_pods": self.current_pods,
            "desired_pods": self.desired_pods,
        }


class RLInferenceService:
    """Service that queries the trained RL policy for scaling decisions.

    Usage:
        service = RLInferenceService("models/rl_policy")
        decision = service.get_action(snapshot, prediction, current_pods=4)
    """

    def __init__(
        self,
        policy_dir: str,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
    ):
        self._rl_config = rl_config or RLConfig()
        self._scaling_config = scaling_config or ScalingConfig()
        self._policy_dir = Path(policy_dir)
        self._state_builder = StateBuilder(
            max_pods=self._scaling_config.max_replicas
        )

        self._agent: Optional[Any] = None
        self._policy_mtime: float = 0.0

        self._load_policy()

    def _load_policy(self) -> None:
        """Load or reload the policy from disk."""
        policy_path = self._policy_dir / "policy.zip"
        if not policy_path.exists():
            logger.warning("No policy found at %s", policy_path)
            return

        # Lazy import
        from autoscaler.rl_agent.agent import ScalingAgent
        from autoscaler.rl_environment.env import KubeScalingEnv

        # Create a dummy env for loading (SB3 requires an env reference)
        dummy_env = KubeScalingEnv(
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
        )

        try:
            self._agent = ScalingAgent.from_pretrained(
                str(self._policy_dir),
                env=dummy_env,
                config=self._rl_config,
            )
            self._policy_mtime = policy_path.stat().st_mtime
            logger.info("RL policy loaded from %s", self._policy_dir)
        except Exception as e:
            logger.error("Failed to load policy: %s", e)
            self._agent = None

    def reload_if_changed(self) -> bool:
        """Check if the policy file has been updated and reload."""
        policy_path = self._policy_dir / "policy.zip"
        if not policy_path.exists():
            return False

        current_mtime = policy_path.stat().st_mtime
        if current_mtime > self._policy_mtime:
            logger.info("Policy file changed, reloading...")
            self._load_policy()
            return True
        return False

    def get_action(
        self,
        snapshot: MetricSnapshot,
        prediction: Optional[PredictionResult] = None,
        current_pods: int = 2,
    ) -> RLScalingDecision:
        """Get a scaling action from the RL policy.

        Args:
            snapshot: Current cluster metrics.
            prediction: LSTM prediction from Phase 4 (if available).
            current_pods: Current number of running pods.

        Returns:
            RLScalingDecision with the recommended action.
        """
        state = self._state_builder.build(snapshot, prediction)

        if self._agent is None:
            # Fallback: maintain if no policy loaded
            logger.warning("No policy loaded, defaulting to maintain")
            decision = RLScalingDecision(
                action_index=2,  # maintain
                current_pods=current_pods,
                min_pods=self._scaling_config.min_replicas,
                max_pods=self._scaling_config.max_replicas,
            )
            decision.state_vector = state
            return decision

        action, _ = self._agent.predict(state, deterministic=True)

        decision = RLScalingDecision(
            action_index=action,
            current_pods=current_pods,
            min_pods=self._scaling_config.min_replicas,
            max_pods=self._scaling_config.max_replicas,
        )
        decision.state_vector = state

        logger.info(
            "RL decision: %s (pods %d -> %d)",
            decision.action_name,
            decision.current_pods,
            decision.desired_pods,
        )

        return decision

    @property
    def is_ready(self) -> bool:
        return self._agent is not None
