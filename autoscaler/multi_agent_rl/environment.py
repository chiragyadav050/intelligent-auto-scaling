"""Multi-agent RL environment for coordinated scaling.

Each microservice has its own agent that observes local + shared state
and takes scaling actions. Agents are coordinated through a shared
reward component that penalises conflicting decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import MultiAgentConfig, RLConfig, ScalingConfig
from autoscaler.rl_environment.reward import RewardCalculator
from autoscaler.utils.logging import get_logger

logger = get_logger("multi_agent_env")

# Per-agent observation: 10 local dims + communication_dim shared dims
LOCAL_STATE_DIM = 10
ACTION_MAP = {0: -2, 1: -1, 2: 0, 3: +1, 4: +2}


@dataclass(frozen=True)
class ServiceMetrics:
    """Metrics for a single service in the multi-agent setup."""
    name: str
    cpu_utilization: float
    memory_usage: float
    request_rate: float
    response_latency: float
    pod_count: int
    predicted_cpu: float = 50.0
    predicted_memory: float = 50.0
    predicted_rps: float = 100.0


class MultiServiceEnv:
    """Multi-agent environment where each service has its own RL agent.

    Agents observe their own service metrics plus a shared communication
    vector. The reward combines per-agent performance with a coordination
    bonus/penalty based on aggregate cluster health.
    """

    def __init__(
        self,
        service_names: List[str],
        traffic_data: Optional[Dict[str, List[MetricSnapshot]]] = None,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
        ma_config: Optional[MultiAgentConfig] = None,
    ) -> None:
        self._services = service_names
        self._n_agents = len(service_names)
        ma_cfg = ma_config or MultiAgentConfig()
        sc_cfg = scaling_config or ScalingConfig()
        rl_cfg = rl_config or RLConfig()

        self._comm_dim = ma_cfg.communication_dim
        self._shared_reward_weight = ma_cfg.shared_reward_weight
        self._coord_penalty = ma_cfg.coordination_penalty
        self._min_pods = sc_cfg.min_replicas
        self._max_pods = sc_cfg.max_replicas

        self._obs_dim = LOCAL_STATE_DIM + self._comm_dim
        self._reward_calc = RewardCalculator(rl_cfg)

        self._traffic = traffic_data or {}
        self._step_idx = 0
        self._pods: Dict[str, int] = {s: self._min_pods for s in service_names}
        self._prev_actions: Dict[str, int] = {s: 2 for s in service_names}
        self._comm_buffer = np.zeros((self._n_agents, self._comm_dim), dtype=np.float32)

    @property
    def observation_dim(self) -> int:
        return self._obs_dim

    @property
    def n_agents(self) -> int:
        return self._n_agents

    @property
    def service_names(self) -> List[str]:
        return list(self._services)

    def reset(self) -> Dict[str, np.ndarray]:
        """Reset all agents and return initial observations."""
        self._step_idx = 0
        self._pods = {s: self._min_pods for s in self._services}
        self._prev_actions = {s: 2 for s in self._services}
        self._comm_buffer = np.zeros((self._n_agents, self._comm_dim), dtype=np.float32)
        return self._get_observations()

    def step(
        self, actions: Dict[str, int],
    ) -> Tuple[Dict[str, np.ndarray], Dict[str, float], bool, Dict[str, Any]]:
        """Execute one step for all agents simultaneously.

        Args:
            actions: {service_name: action_index (0-4)}

        Returns:
            observations, rewards, done, info
        """
        for svc, action_idx in actions.items():
            delta = ACTION_MAP.get(action_idx, 0)
            new_pods = max(self._min_pods, min(self._max_pods, self._pods[svc] + delta))
            self._pods[svc] = new_pods

        metrics = self._get_current_metrics()
        rewards = self._compute_rewards(metrics, actions)

        self._update_communication(metrics, actions)
        self._prev_actions = dict(actions)
        self._step_idx += 1

        max_steps = min(
            (len(t) for t in self._traffic.values()),
            default=288,
        )
        done = self._step_idx >= max_steps

        obs = self._get_observations()
        info = {
            "step": self._step_idx,
            "pods": dict(self._pods),
            "metrics": {s: m.cpu_utilization for s, m in metrics.items()},
        }

        return obs, rewards, done, info

    def _get_current_metrics(self) -> Dict[str, ServiceMetrics]:
        """Get metrics for current step (from traffic data or synthetic)."""
        result: Dict[str, ServiceMetrics] = {}
        for i, svc in enumerate(self._services):
            traffic = self._traffic.get(svc, [])
            if self._step_idx < len(traffic):
                snap = traffic[self._step_idx]
                pods = self._pods[svc]
                eff_cpu = snap.cpu_utilization * (2.0 / max(1, pods))
                result[svc] = ServiceMetrics(
                    name=svc,
                    cpu_utilization=min(100.0, eff_cpu),
                    memory_usage=snap.memory_usage,
                    request_rate=snap.request_rate,
                    response_latency=snap.response_latency * (1 + max(0, eff_cpu - 70) / 30),
                    pod_count=pods,
                )
            else:
                result[svc] = ServiceMetrics(
                    name=svc,
                    cpu_utilization=50.0,
                    memory_usage=40.0,
                    request_rate=100.0,
                    response_latency=100.0,
                    pod_count=self._pods[svc],
                )
        return result

    def _compute_rewards(
        self,
        metrics: Dict[str, ServiceMetrics],
        actions: Dict[str, int],
    ) -> Dict[str, float]:
        """Compute per-agent rewards with shared coordination component."""
        rewards: Dict[str, float] = {}

        local_rewards: Dict[str, float] = {}
        for svc in self._services:
            m = metrics[svc]
            action_delta = ACTION_MAP.get(actions.get(svc, 2), 0)
            local_r = self._reward_calc.calculate(
                cpu=m.cpu_utilization,
                memory=m.memory_usage,
                latency_ms=m.response_latency,
                pod_count=m.pod_count,
                max_pods=self._max_pods,
                action_delta=action_delta,
            )
            local_rewards[svc] = local_r

        shared_reward = sum(local_rewards.values()) / max(len(local_rewards), 1)

        total_pods = sum(self._pods.values())
        total_max = self._max_pods * self._n_agents
        cluster_cost_penalty = (total_pods / max(total_max, 1)) * self._coord_penalty

        for svc in self._services:
            rewards[svc] = (
                (1.0 - self._shared_reward_weight) * local_rewards[svc]
                + self._shared_reward_weight * shared_reward
                - cluster_cost_penalty
            )

        return rewards

    def _update_communication(
        self,
        metrics: Dict[str, ServiceMetrics],
        actions: Dict[str, int],
    ) -> None:
        """Update the shared communication buffer between agents."""
        for i, svc in enumerate(self._services):
            m = metrics[svc]
            comm = np.zeros(self._comm_dim, dtype=np.float32)
            comm[0] = m.cpu_utilization / 100.0
            comm[1] = m.response_latency / 1000.0
            if self._comm_dim > 2:
                comm[2] = float(self._pods[svc]) / self._max_pods
            if self._comm_dim > 3:
                comm[3] = float(ACTION_MAP.get(actions.get(svc, 2), 0)) / 2.0
            self._comm_buffer[i] = comm

    def _get_observations(self) -> Dict[str, np.ndarray]:
        """Build per-agent observations: local state + aggregated comm."""
        metrics = self._get_current_metrics()
        obs: Dict[str, np.ndarray] = {}

        agg_comm = np.mean(self._comm_buffer, axis=0)

        for i, svc in enumerate(self._services):
            m = metrics[svc]
            local = np.array([
                m.cpu_utilization / 100.0,
                m.memory_usage / 100.0,
                min(m.request_rate / 1000.0, 1.0),
                min(m.response_latency / 2000.0, 1.0),
                float(m.pod_count) / self._max_pods,
                m.predicted_cpu / 100.0,
                m.predicted_memory / 100.0,
                min(m.predicted_rps / 1000.0, 1.0),
                0.0,  # cpu trend placeholder
                0.0,  # latency trend placeholder
            ], dtype=np.float32)

            obs[svc] = np.concatenate([local, agg_comm])

        return obs
