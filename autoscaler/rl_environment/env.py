"""Gymnasium environment for Kubernetes autoscaling.

This environment simulates a Kubernetes cluster and allows an RL agent
to learn scaling policies by interacting with historical or synthetic
workload data.

Action Space (Discrete, 5):
    0: decrease pods by 2
    1: decrease pods by 1
    2: maintain current pods
    3: increase pods by 1
    4: increase pods by 2

Observation Space (Box, 10 dims):
    See state.py for full description.

Episode:
    One episode = one replay of a traffic trace.
    Terminates when all traffic snapshots are consumed.
"""

from typing import Any, Dict, List, Optional, Tuple

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult
from autoscaler.rl_environment.reward import RewardCalculator
from autoscaler.rl_environment.state import StateBuilder, STATE_DIM
from autoscaler.config.settings import RLConfig, ScalingConfig


# Maps discrete action index -> pod delta
ACTION_MAP = {
    0: -2,
    1: -1,
    2: 0,
    3: +1,
    4: +2,
}
NUM_ACTIONS = len(ACTION_MAP)


class KubeScalingEnv(gym.Env):
    """Gymnasium environment that simulates K8s autoscaling.

    The environment replays a sequence of MetricSnapshots. At each step,
    the agent observes the current state and chooses a scaling action.
    The environment simulates the effect of that action on the cluster
    and returns a reward based on latency, efficiency, and cost.
    """

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        traffic: Optional[List[MetricSnapshot]] = None,
        predictions: Optional[List[PredictionResult]] = None,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
    ):
        """
        Args:
            traffic: Sequence of MetricSnapshots to replay.
                     Can be set later via set_traffic().
            predictions: Corresponding LSTM predictions (optional).
            rl_config: RL hyperparameters and reward weights.
            scaling_config: Min/max pod bounds.
        """
        super().__init__()

        self._rl_config = rl_config or RLConfig()
        self._scaling_config = scaling_config or ScalingConfig()

        self._min_pods = self._scaling_config.min_replicas
        self._max_pods = self._scaling_config.max_replicas

        # Action: 5 discrete choices
        self.action_space = spaces.Discrete(NUM_ACTIONS)

        # Observation: 10-dim continuous vector, all ~[0, 1]
        self.observation_space = spaces.Box(
            low=-1.0, high=1.0, shape=(STATE_DIM,), dtype=np.float32
        )

        self._state_builder = StateBuilder(max_pods=self._max_pods)
        self._reward_calc = RewardCalculator(config=self._rl_config)

        # Traffic data (set via constructor or set_traffic)
        self._traffic: List[MetricSnapshot] = traffic or []
        self._predictions: List[Optional[PredictionResult]] = list(
            predictions or []
        )

        # Episode state
        self._step_idx = 0
        self._current_pods = self._min_pods
        self._episode_rewards: List[float] = []
        self._episode_actions: List[int] = []

    def set_traffic(
        self,
        traffic: List[MetricSnapshot],
        predictions: Optional[List[PredictionResult]] = None,
    ) -> None:
        """Set or replace the traffic trace for future episodes."""
        self._traffic = traffic
        self._predictions = list(predictions or [])

    def reset(
        self,
        *,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Reset the environment to the start of the traffic trace."""
        super().reset(seed=seed)

        self._step_idx = 0
        self._current_pods = self._min_pods
        self._episode_rewards = []
        self._episode_actions = []
        self._state_builder.reset()
        self._reward_calc.reset()

        if not self._traffic:
            # Return zero state if no traffic loaded
            obs = np.zeros(STATE_DIM, dtype=np.float32)
            return obs, {}

        snapshot = self._traffic[0]
        prediction = (
            self._predictions[0] if self._predictions else None
        )

        obs = self._state_builder.build(snapshot, prediction)
        return obs, {"pod_count": self._current_pods}

    def step(
        self, action: int
    ) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        """Execute one scaling step.

        Args:
            action: Integer in [0, 4] mapping to pod delta.

        Returns:
            observation, reward, terminated, truncated, info
        """
        delta = ACTION_MAP[int(action)]

        # Apply action: adjust pod count within bounds
        prev_pods = self._current_pods
        self._current_pods = int(
            np.clip(
                self._current_pods + delta,
                self._min_pods,
                self._max_pods,
            )
        )
        actual_delta = self._current_pods - prev_pods

        # Advance to next timestep
        self._step_idx += 1
        terminated = self._step_idx >= len(self._traffic)

        if terminated:
            obs = np.zeros(STATE_DIM, dtype=np.float32)
            reward = 0.0
            info = self._episode_info()
            return obs, reward, True, False, info

        # Get current traffic snapshot
        snapshot = self._traffic[self._step_idx]
        prediction = (
            self._predictions[self._step_idx]
            if self._step_idx < len(self._predictions)
            else None
        )

        # Simulate the effect of the current pod count on metrics
        effective_cpu = self._simulate_effective_cpu(
            snapshot.cpu_utilization, self._current_pods
        )
        effective_latency = self._simulate_latency(
            effective_cpu, snapshot.response_latency
        )

        # Build state from the *simulated* metrics
        simulated_snapshot = MetricSnapshot(
            timestamp=snapshot.timestamp,
            cpu_utilization=effective_cpu,
            memory_usage=snapshot.memory_usage
            * (2 / max(1, self._current_pods)),
            request_rate=snapshot.request_rate,
            network_in=snapshot.network_in,
            network_out=snapshot.network_out,
            pod_count=self._current_pods,
            response_latency=effective_latency,
        )

        obs = self._state_builder.build(simulated_snapshot, prediction)

        # Calculate reward
        reward = self._reward_calc.calculate(
            cpu=effective_cpu,
            memory=simulated_snapshot.memory_usage,
            latency_ms=effective_latency,
            pod_count=self._current_pods,
            max_pods=self._max_pods,
            action_delta=actual_delta,
        )

        self._episode_rewards.append(reward)
        self._episode_actions.append(int(action))

        info = {
            "pod_count": self._current_pods,
            "effective_cpu": round(effective_cpu, 2),
            "effective_latency": round(effective_latency, 2),
            "action_delta": actual_delta,
            "step": self._step_idx,
        }

        return obs, reward, False, False, info

    def _simulate_effective_cpu(
        self, raw_cpu: float, pods: int
    ) -> float:
        """Simulate how CPU distributes across pods.

        More pods means each pod handles less load.
        Baseline assumes the raw_cpu was measured at 2 pods.
        """
        base_pods = 2
        effective = raw_cpu * (base_pods / max(1, pods))
        return float(np.clip(effective, 0.0, 100.0))

    def _simulate_latency(
        self, cpu_pct: float, base_latency: float
    ) -> float:
        """Simulate latency as a function of CPU load.

        Latency degrades non-linearly as CPU approaches 100%.
        """
        if cpu_pct >= 95:
            return base_latency * 5.0
        elif cpu_pct >= 80:
            return base_latency * (1.0 + (cpu_pct - 80) / 10.0)
        elif cpu_pct >= 60:
            return base_latency * (1.0 + (cpu_pct - 60) / 40.0)
        return base_latency

    def _episode_info(self) -> Dict[str, Any]:
        """Compile episode-level statistics."""
        if not self._episode_rewards:
            return {}

        actions = self._episode_actions
        return {
            "episode_reward": sum(self._episode_rewards),
            "episode_length": len(self._episode_rewards),
            "avg_reward": float(np.mean(self._episode_rewards)),
            "final_pods": self._current_pods,
            "total_scaling_events": sum(
                1 for a in actions if a != 2  # action 2 = maintain
            ),
            "scale_up_events": sum(1 for a in actions if a in (3, 4)),
            "scale_down_events": sum(1 for a in actions if a in (0, 1)),
        }

    def render(self) -> None:
        """Print current step info."""
        if self._step_idx < len(self._traffic):
            s = self._traffic[self._step_idx]
            print(
                f"Step {self._step_idx}: pods={self._current_pods}, "
                f"cpu={s.cpu_utilization:.1f}%, "
                f"latency={s.response_latency:.0f}ms"
            )
