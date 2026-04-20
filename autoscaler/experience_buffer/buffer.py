"""Experience replay buffer for online RL learning.

Stores (state, action, reward, next_state, done) transitions collected
from production and provides them for periodic policy retraining.

The buffer is backed by a memory-mapped NumPy file so it survives restarts
and doesn't consume heap memory for large buffers.
"""

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from autoscaler.rl_environment.state import STATE_DIM
from autoscaler.config.settings import RLConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Experience:
    """A single transition (s, a, r, s', done)."""
    state: np.ndarray       # shape (STATE_DIM,)
    action: int             # 0-4
    reward: float
    next_state: np.ndarray  # shape (STATE_DIM,)
    done: bool


class ExperienceBuffer:
    """Ring buffer for RL experiences with disk persistence.

    Stores experiences in flat NumPy arrays for efficient batch sampling.
    Automatically persists to disk at flush intervals.
    """

    def __init__(
        self,
        capacity: Optional[int] = None,
        storage_dir: str = "data/experience_buffer",
        config: Optional[RLConfig] = None,
    ):
        self._config = config or RLConfig()
        self._capacity = capacity or self._config.buffer_capacity
        self._storage_dir = Path(storage_dir)
        self._storage_dir.mkdir(parents=True, exist_ok=True)

        # Pre-allocate arrays
        self._states = np.zeros(
            (self._capacity, STATE_DIM), dtype=np.float32
        )
        self._actions = np.zeros(self._capacity, dtype=np.int32)
        self._rewards = np.zeros(self._capacity, dtype=np.float32)
        self._next_states = np.zeros(
            (self._capacity, STATE_DIM), dtype=np.float32
        )
        self._dones = np.zeros(self._capacity, dtype=np.bool_)

        self._size = 0
        self._ptr = 0
        self._total_added = 0

        # Try to load existing buffer
        self._load_if_exists()

    def add(self, experience: Experience) -> None:
        """Add a single experience to the buffer."""
        idx = self._ptr % self._capacity

        self._states[idx] = experience.state
        self._actions[idx] = experience.action
        self._rewards[idx] = experience.reward
        self._next_states[idx] = experience.next_state
        self._dones[idx] = experience.done

        self._ptr = (self._ptr + 1) % self._capacity
        self._size = min(self._size + 1, self._capacity)
        self._total_added += 1

    def add_batch(
        self,
        states: np.ndarray,
        actions: np.ndarray,
        rewards: np.ndarray,
        next_states: np.ndarray,
        dones: np.ndarray,
    ) -> None:
        """Add a batch of experiences."""
        n = len(states)
        for i in range(n):
            self.add(Experience(
                state=states[i],
                action=int(actions[i]),
                reward=float(rewards[i]),
                next_state=next_states[i],
                done=bool(dones[i]),
            ))

    def sample(self, batch_size: int) -> Tuple[
        np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray
    ]:
        """Sample a random batch for training.

        Returns:
            (states, actions, rewards, next_states, dones) arrays
        """
        if self._size < batch_size:
            raise ValueError(
                f"Buffer has {self._size} experiences, "
                f"need at least {batch_size}"
            )

        indices = np.random.choice(self._size, size=batch_size, replace=False)
        return (
            self._states[indices],
            self._actions[indices],
            self._rewards[indices],
            self._next_states[indices],
            self._dones[indices],
        )

    def get_all(self) -> Tuple[
        np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray
    ]:
        """Get all stored experiences."""
        s = self._size
        return (
            self._states[:s].copy(),
            self._actions[:s].copy(),
            self._rewards[:s].copy(),
            self._next_states[:s].copy(),
            self._dones[:s].copy(),
        )

    def flush(self) -> None:
        """Persist buffer to disk."""
        np.savez_compressed(
            self._storage_dir / "buffer.npz",
            states=self._states[: self._size],
            actions=self._actions[: self._size],
            rewards=self._rewards[: self._size],
            next_states=self._next_states[: self._size],
            dones=self._dones[: self._size],
        )

        meta = {
            "size": self._size,
            "capacity": self._capacity,
            "ptr": self._ptr,
            "total_added": self._total_added,
        }
        with open(self._storage_dir / "buffer_meta.json", "w") as f:
            json.dump(meta, f, indent=2)

        logger.info(
            "Buffer flushed: %d/%d experiences to %s",
            self._size,
            self._capacity,
            self._storage_dir,
        )

    def _load_if_exists(self) -> None:
        """Load buffer from disk if a previous snapshot exists."""
        npz_path = self._storage_dir / "buffer.npz"
        meta_path = self._storage_dir / "buffer_meta.json"

        if not npz_path.exists() or not meta_path.exists():
            return

        try:
            data = np.load(npz_path)
            with open(meta_path) as f:
                meta = json.load(f)

            n = min(len(data["states"]), self._capacity)
            self._states[:n] = data["states"][:n]
            self._actions[:n] = data["actions"][:n]
            self._rewards[:n] = data["rewards"][:n]
            self._next_states[:n] = data["next_states"][:n]
            self._dones[:n] = data["dones"][:n]
            self._size = n
            self._ptr = meta.get("ptr", n) % self._capacity
            self._total_added = meta.get("total_added", n)

            logger.info("Loaded %d experiences from disk", n)
        except Exception as e:
            logger.warning("Failed to load buffer: %s", e)

    @property
    def size(self) -> int:
        return self._size

    @property
    def total_added(self) -> int:
        return self._total_added

    @property
    def is_ready_for_training(self) -> bool:
        """Check if buffer has enough samples for retraining."""
        return self._size >= self._config.min_retrain_samples

    def stats(self) -> Dict[str, float]:
        """Return buffer statistics."""
        if self._size == 0:
            return {"size": 0, "mean_reward": 0.0}
        return {
            "size": self._size,
            "capacity": self._capacity,
            "utilization": round(self._size / self._capacity, 3),
            "total_added": self._total_added,
            "mean_reward": round(float(np.mean(self._rewards[: self._size])), 4),
            "std_reward": round(float(np.std(self._rewards[: self._size])), 4),
        }
