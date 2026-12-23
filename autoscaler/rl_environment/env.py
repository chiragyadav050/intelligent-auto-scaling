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
from autoscaler.rl_environment.cluster_model import (
    effective_load,
    latency_ms,
)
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
        random_start: bool = False,
    ):
        """
        Args:
            traffic: Sequence of MetricSnapshots to replay.
                     Can be set later via set_traffic().
            predictions: Corresponding LSTM predictions (optional).
            rl_config: RL hyperparameters and reward weights.
            scaling_config: Min/max pod bounds.
            random_start: Start episodes at a random pod count (training
                only) so the agent sees over- and under-provisioned states.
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
        self._random_start = random_start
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
        self._current_pods = (
            int(self.np_random.integers(self._min_pods, self._max_pods + 1))
            if self._random_start
            else self._min_pods
        )
        self._episode_rewards = []
        self._episode_actions = []
        self._state_builder.reset()
        self._reward_calc.reset()

        if not self._traffic:
            # Return zero state if no traffic loaded
            obs = np.zeros(STATE_DIM, dtype=np.float32)
            return obs, {}

        snapshot = self._simulate(self._traffic[0])
        prediction = (
            self._predictions[0] if self._predictions else None
        )

        obs = self._state_builder.build(snapshot, prediction)
        return obs, self._info(snapshot, 0)

    def step(
        self, action: int
    ) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        """Execute one scaling step.

        Args:
            action: Integer in [0, 4] mapping to pod delta.

        Returns:
            observation, reward, terminated, truncated, info
        """
        return self._advance(
            self._current_pods + ACTION_MAP[int(action)], int(action)
        )

    def step_to(
        self, target_pods: int
    ) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        """Jump straight to ``target_pods``.

        Lets rule-based baselines (e.g. HPA) run in this exact simulator
        without being restricted to the agent's +/-2 action space.
        """
        return self._advance(target_pods, action=None)

    def _advance(
        self, target_pods: int, action: Optional[int]
    ) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        prev_pods = self._current_pods
        self._current_pods = int(
            np.clip(target_pods, self._min_pods, self._max_pods)
        )
        actual_delta = self._current_pods - prev_pods

        # The decision was made on the previous observation; it is judged
        # on the traffic that arrives next.
        self._step_idx += 1
        if self._step_idx >= len(self._traffic):
            obs = np.zeros(STATE_DIM, dtype=np.float32)
            return obs, 0.0, True, False, self._episode_info()

        snapshot = self._simulate(self._traffic[self._step_idx])
        prediction = (
            self._predictions[self._step_idx]
            if self._step_idx < len(self._predictions)
            else None
        )
        obs = self._state_builder.build(snapshot, prediction)

        reward = self._reward_calc.calculate(
            cpu=snapshot.cpu_utilization,
            memory=snapshot.memory_usage,
            latency_ms=snapshot.response_latency,
            pod_count=self._current_pods,
            max_pods=self._max_pods,
            action_delta=actual_delta,
        )
        self._episode_rewards.append(reward)
        self._episode_actions.append(2 if action is None else action)
        return obs, reward, False, False, self._info(snapshot, actual_delta)

    def _simulate(self, raw: MetricSnapshot) -> MetricSnapshot:
        """Metrics the cluster would report with the current pod count."""
        scale = self._rl_config.load_scale
        cpu = effective_load(raw.cpu_utilization * scale, self._current_pods)
        return MetricSnapshot(
            timestamp=raw.timestamp,
            cpu_utilization=cpu,
            memory_usage=effective_load(
                raw.memory_usage * scale, self._current_pods
            ),
            request_rate=raw.request_rate,
            network_in=raw.network_in,
            network_out=raw.network_out,
            pod_count=self._current_pods,
            response_latency=latency_ms(cpu, raw.response_latency),
        )

    def _info(self, snapshot: MetricSnapshot, delta: int) -> Dict[str, Any]:
        return {
            "pod_count": self._current_pods,
            "effective_cpu": snapshot.cpu_utilization,
            "effective_memory": snapshot.memory_usage,
            "effective_latency": snapshot.response_latency,
            "action_delta": delta,
            "step": self._step_idx,
        }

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
