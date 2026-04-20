"""Reward function for the RL scaling agent.

Reward Design Philosophy:
─────────────────────────
The reward balances three competing objectives:
  1. PERFORMANCE: Keep latency under the SLA threshold
  2. EFFICIENCY:  Keep CPU in the optimal 60-75% sweet spot
  3. COST:        Minimize the number of running pods

An additional penalty discourages oscillation (frequent scaling events).

Reward = w_latency * R_latency + w_efficiency * R_efficiency
       + w_cost * R_cost - w_oscillation * P_oscillation

Component Ranges:
  R_latency:     [-2.0, +1.0]  (large penalty for SLA violation)
  R_efficiency:  [-1.0, +1.0]  (peak at 60-75% CPU)
  R_cost:        [-1.0, +0.5]  (lower pods = higher reward)
  P_oscillation: [0.0,  +1.0]  (penalty when direction flips)
"""

from collections import deque
from typing import Optional

import numpy as np

from autoscaler.config.settings import RLConfig


class RewardCalculator:
    """Calculate multi-objective rewards for scaling decisions."""

    def __init__(self, config: Optional[RLConfig] = None):
        self._config = config or RLConfig()
        self._recent_deltas: deque = deque(maxlen=5)

    def calculate(
        self,
        cpu: float,
        memory: float,
        latency_ms: float,
        pod_count: int,
        max_pods: int,
        action_delta: int,
    ) -> float:
        """Calculate the composite reward.

        Args:
            cpu: Current CPU utilization (0-100)
            memory: Current memory utilization (0-100)
            latency_ms: Current p95 response latency in ms
            pod_count: Current number of pods
            max_pods: Maximum allowed pods
            action_delta: Change in pods from this action (-2, -1, 0, +1, +2)

        Returns:
            Scalar reward value
        """
        r_lat = self._latency_reward(latency_ms)
        r_eff = self._efficiency_reward(cpu, memory)
        r_cost = self._cost_reward(pod_count, max_pods)
        p_osc = self._oscillation_penalty(action_delta)

        reward = (
            self._config.latency_weight * r_lat
            + self._config.efficiency_weight * r_eff
            + self._config.cost_weight * r_cost
            - self._config.oscillation_penalty * p_osc
        )

        return float(reward)

    def _latency_reward(self, latency_ms: float) -> float:
        """Reward for keeping latency under SLA.

        Returns:
            +1.0 if latency < 50% of SLA (excellent)
            0.0  at SLA threshold
            -2.0 if latency >= 2x SLA (critical)
        """
        sla = self._config.sla_latency_ms
        ratio = latency_ms / sla

        if ratio <= 0.5:
            return 1.0
        elif ratio <= 1.0:
            # Linear decay from +1.0 at 50% to 0.0 at 100%
            return 1.0 - 2.0 * (ratio - 0.5)
        else:
            # Increasing penalty beyond SLA, capped at -2.0
            return max(-2.0, -(ratio - 1.0) * 2.0)

    def _efficiency_reward(self, cpu: float, memory: float) -> float:
        """Reward for keeping CPU in the optimal zone (60-75%).

        Returns:
            +1.0  if CPU in [60, 75]% (sweet spot)
            ~0.0  at boundaries (30%, 90%)
            -1.0  at extremes (<10% over-provisioned, >95% under-provisioned)
        """
        lo = self._config.optimal_cpu_low
        hi = self._config.optimal_cpu_high

        # Use the higher of CPU/memory for composite load
        load = max(cpu, memory)

        if lo <= load <= hi:
            return 1.0
        elif load < lo:
            # Under-utilized: penalty increases as load drops
            return max(-1.0, (load - lo) / lo)
        else:
            # Over-utilized: penalty increases as load rises
            return max(-1.0, (hi - load) / (100.0 - hi))

    def _cost_reward(self, pod_count: int, max_pods: int) -> float:
        """Reward for minimizing infrastructure cost.

        Returns:
            +0.5 at min pods, -1.0 at max pods
        """
        utilization = pod_count / max(1, max_pods)
        return 0.5 - 1.5 * utilization

    def _oscillation_penalty(self, action_delta: int) -> float:
        """Penalty for frequent direction changes.

        Detects patterns like +1, -1, +1 (thrashing).

        Returns:
            1.0 if direction just flipped, 0.0 otherwise
        """
        self._recent_deltas.append(action_delta)

        if len(self._recent_deltas) < 2:
            return 0.0

        deltas = list(self._recent_deltas)
        prev = deltas[-2]
        curr = deltas[-1]

        # Direction flip: one positive, one negative
        if prev != 0 and curr != 0 and (prev > 0) != (curr > 0):
            return 1.0

        return 0.0

    def reset(self) -> None:
        """Clear history between episodes."""
        self._recent_deltas.clear()
