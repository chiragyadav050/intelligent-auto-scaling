"""Scaling agent wrapping Stable-Baselines3 algorithms.

Provides a unified interface over PPO and DQN for:
  - Training on a KubeScalingEnv
  - Saving / loading trained policies
  - Predicting actions from observations
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np

from autoscaler.config.settings import RLConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

try:
    from stable_baselines3 import PPO, DQN
    from stable_baselines3.common.callbacks import (
        EvalCallback,
        StopTrainingOnNoModelImprovement,
    )

    SB3_AVAILABLE = True
except ImportError:
    SB3_AVAILABLE = False


class ScalingAgent:
    """Unified RL agent for autoscaling decisions.

    Wraps Stable-Baselines3 PPO or DQN behind a consistent interface.
    """

    def __init__(
        self,
        env: Any,
        config: Optional[RLConfig] = None,
        algorithm: Optional[str] = None,
        seed: Optional[int] = None,
    ):
        """
        Args:
            env: A Gymnasium environment (KubeScalingEnv or compatible).
            config: RL configuration.
            algorithm: Override for config.algorithm ("ppo" or "dqn").
        """
        if not SB3_AVAILABLE:
            raise ImportError(
                "stable-baselines3 required. "
                "Install: pip install 'stable-baselines3[extra]'"
            )

        self._config = config or RLConfig()
        self._algo_name = (algorithm or self._config.algorithm).lower()
        self._env = env
        self._seed = seed
        self._model = self._build_model()

        logger.info(
            "ScalingAgent initialized: algorithm=%s, lr=%s",
            self._algo_name,
            self._config.learning_rate,
        )

    def _build_model(self) -> Any:
        """Construct the SB3 model."""
        common_kwargs = {
            "policy": "MlpPolicy",
            "env": self._env,
            "learning_rate": self._config.learning_rate,
            "gamma": self._config.gamma,
            "verbose": 0,
            "seed": self._seed,
            "device": "cpu",
        }

        if self._algo_name == "ppo":
            return PPO(
                **common_kwargs,
                n_steps=self._config.n_steps,
                batch_size=self._config.batch_size,
                n_epochs=self._config.n_epochs,
                ent_coef=self._config.ent_coef,
                clip_range=self._config.clip_range,
            )
        elif self._algo_name == "dqn":
            return DQN(
                **common_kwargs,
                batch_size=self._config.batch_size,
                buffer_size=self._config.buffer_capacity,
                exploration_fraction=0.2,
                exploration_final_eps=0.05,
            )
        else:
            raise ValueError(
                f"Unknown algorithm: {self._algo_name}. Use 'ppo' or 'dqn'."
            )

    def train(
        self,
        total_timesteps: Optional[int] = None,
        eval_env: Optional[Any] = None,
        eval_freq: int = 5000,
        log_interval: int = 10,
    ) -> Dict[str, Any]:
        """Train the agent.

        Args:
            total_timesteps: Total environment steps (default from config).
            eval_env: Optional evaluation environment for early stopping.
            eval_freq: Steps between evaluations.
            log_interval: Episodes between log outputs.

        Returns:
            Training summary dict.
        """
        timesteps = total_timesteps or self._config.total_timesteps

        callbacks = []
        if eval_env is not None:
            stop_callback = StopTrainingOnNoModelImprovement(
                max_no_improvement_evals=8, min_evals=10, verbose=0
            )
            eval_callback = EvalCallback(
                eval_env,
                eval_freq=eval_freq,
                n_eval_episodes=5,
                callback_after_eval=stop_callback,
                verbose=0,
            )
            callbacks.append(eval_callback)

        logger.info(
            "Training %s for %d timesteps...", self._algo_name, timesteps
        )
        self._model.learn(
            total_timesteps=timesteps,
            callback=callbacks or None,
            log_interval=log_interval,
        )
        logger.info("Training complete.")

        return {
            "algorithm": self._algo_name,
            "total_timesteps": timesteps,
        }

    def predict(
        self,
        observation: np.ndarray,
        deterministic: bool = True,
    ) -> Tuple[int, Optional[np.ndarray]]:
        """Predict the best action for a given observation.

        Args:
            observation: State vector of shape (STATE_DIM,).
            deterministic: If True, use greedy policy.

        Returns:
            (action_index, None)
        """
        action, _states = self._model.predict(
            observation, deterministic=deterministic
        )
        return int(action), None

    def save(self, path: str) -> None:
        """Save trained policy to disk."""
        save_dir = Path(path)
        save_dir.mkdir(parents=True, exist_ok=True)

        model_path = save_dir / "policy"
        self._model.save(str(model_path))

        meta = {
            "algorithm": self._algo_name,
            "learning_rate": self._config.learning_rate,
            "gamma": self._config.gamma,
        }
        with open(save_dir / "agent_meta.json", "w") as f:
            json.dump(meta, f, indent=2)

        logger.info("Policy saved to %s", path)

    def load(self, path: str) -> None:
        """Load a trained policy from disk."""
        load_dir = Path(path)
        model_path = load_dir / "policy.zip"

        if self._algo_name == "ppo":
            self._model = PPO.load(str(model_path), env=self._env)
        elif self._algo_name == "dqn":
            self._model = DQN.load(str(model_path), env=self._env)

        logger.info("Policy loaded from %s", path)

    @classmethod
    def from_pretrained(
        cls,
        path: str,
        env: Any,
        config: Optional[RLConfig] = None,
    ) -> "ScalingAgent":
        """Load a pre-trained agent.

        Args:
            path: Directory containing policy.zip and agent_meta.json.
            env: Environment for inference (can be dummy).
            config: RL config override.
        """
        load_dir = Path(path)

        with open(load_dir / "agent_meta.json") as f:
            meta = json.load(f)

        agent = cls(
            env=env,
            config=config,
            algorithm=meta["algorithm"],
        )
        agent.load(path)
        return agent

    @property
    def algorithm(self) -> str:
        return self._algo_name
