"""Training simulator that wraps traffic generators for RL episodes.

This module bridges the Phase 4 traffic generators with the RL environment
so the agent can train on diverse, realistic workload patterns without
touching a real cluster.

Each call to reset() picks a new traffic pattern (or cycles through
a playlist) so the agent generalizes across scenarios.
"""

from typing import List, Optional, Tuple

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.simulation.traffic import TrafficGenerator
from autoscaler.rl_environment.env import KubeScalingEnv
from autoscaler.config.settings import RLConfig, ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class TrafficPlaylist:
    """Manages a rotating set of traffic patterns for training diversity."""

    def __init__(self, seed: int = 42):
        self._generator = TrafficGenerator()
        self._rng = np.random.default_rng(seed)
        self._patterns = self._build_patterns()
        self._index = 0

    def _build_patterns(self) -> List[Tuple[str, List[MetricSnapshot]]]:
        """Pre-generate diverse traffic patterns."""
        patterns = []

        def noise_seed() -> int:
            # Below 10_000: reserved ranges above are for validation/test.
            return int(self._rng.integers(0, 10_000))

        # Standard daily patterns with varying peaks
        for peak_hour in [10, 14, 18]:
            for base, peak in [(20, 70), (30, 85), (15, 95)]:
                patterns.append((
                    f"daily_peak{peak_hour}_base{base}",
                    self._generator.generate_daily_pattern(
                        duration_hours=24,
                        base_cpu=float(base),
                        peak_cpu=float(peak),
                        peak_hour=peak_hour,
                        noise_level=5.0,
                        seed=noise_seed(),
                    ),
                ))

        # Spike patterns
        for spike_hour in [1.0, 3.0, 5.0]:
            for spike_dur in [15, 30, 60]:
                patterns.append((
                    f"spike_at{spike_hour}h_dur{spike_dur}m",
                    self._generator.generate_spike_pattern(
                        duration_hours=8,
                        spike_start_hour=spike_hour,
                        spike_duration_minutes=spike_dur,
                        seed=noise_seed(),
                    ),
                ))

        # Gradual ramps
        for end_cpu in [70, 85, 95]:
            patterns.append((
                f"ramp_to{end_cpu}",
                self._generator.generate_gradual_ramp(
                    duration_hours=6,
                    end_cpu=float(end_cpu),
                    seed=noise_seed(),
                ),
            ))

        logger.info("Built %d training traffic patterns", len(patterns))
        return patterns

    def next(self) -> Tuple[str, List[MetricSnapshot]]:
        """Get the next traffic pattern (round-robin)."""
        name, traffic = self._patterns[self._index]
        self._index = (self._index + 1) % len(self._patterns)
        return name, traffic

    def random(self) -> Tuple[str, List[MetricSnapshot]]:
        """Get a random traffic pattern."""
        idx = self._rng.integers(0, len(self._patterns))
        return self._patterns[idx]

    def __len__(self) -> int:
        return len(self._patterns)


class TrainingSimulator:
    """Creates RL training environments with rotating traffic.

    Usage:
        sim = TrainingSimulator()
        env = sim.make_env()
        # env is a KubeScalingEnv that auto-rotates traffic on reset()
    """

    def __init__(
        self,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
        seed: int = 42,
    ):
        self._rl_config = rl_config or RLConfig()
        self._scaling_config = scaling_config or ScalingConfig()
        self._playlist = TrafficPlaylist(seed=seed)

    def make_env(self) -> KubeScalingEnv:
        """Create a KubeScalingEnv that rotates traffic on reset."""
        name, traffic = self._playlist.next()
        env = _RotatingTrafficEnv(
            playlist=self._playlist,
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
        )
        return env

    def make_eval_env(self) -> KubeScalingEnv:
        """Fixed validation trace (noise never seen in training or test)."""
        gen = TrafficGenerator()
        traffic = gen.generate_daily_pattern(
            duration_hours=24, peak_hour=12, seed=15_000
        )
        return KubeScalingEnv(
            traffic=traffic,
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
        )

    @property
    def num_patterns(self) -> int:
        return len(self._playlist)


class _RotatingTrafficEnv(KubeScalingEnv):
    """KubeScalingEnv that loads new traffic from a playlist on each reset."""

    def __init__(
        self,
        playlist: TrafficPlaylist,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
    ):
        super().__init__(
            traffic=[],
            rl_config=rl_config,
            scaling_config=scaling_config,
            random_start=True,
        )
        self._playlist = playlist
        # Load first pattern
        name, traffic = self._playlist.random()
        self.set_traffic(traffic)

    def reset(self, **kwargs):
        """Reset with a new random traffic pattern."""
        name, traffic = self._playlist.random()
        self.set_traffic(traffic)
        return super().reset(**kwargs)
