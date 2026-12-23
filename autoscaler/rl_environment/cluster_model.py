"""Shared cluster physics used by BOTH training and evaluation.

Keeping these in one place guarantees that every strategy (RL, HPA,
threshold, static) is trained and judged against the same cluster.
"""

import numpy as np

BASE_PODS = 2  # traces express load as "CPU % if served by 2 pods"


def effective_load(demand_pct: float, pods: int) -> float:
    """Per-pod utilisation (0-100) when ``demand_pct`` is spread over ``pods``."""
    return float(np.clip(demand_pct * BASE_PODS / max(1, pods), 0.0, 100.0))


def latency_ms(cpu_pct: float, base_latency: float) -> float:
    """Latency degrades non-linearly as pods approach saturation."""
    if cpu_pct >= 95:
        return base_latency * 5.0
    if cpu_pct >= 80:
        return base_latency * (1.5 + (cpu_pct - 80) / 10.0)
    if cpu_pct >= 60:
        return base_latency * (1.0 + (cpu_pct - 60) / 40.0)
    return base_latency
