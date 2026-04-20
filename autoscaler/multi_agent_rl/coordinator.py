"""Multi-agent RL coordinator.

Manages per-service RL agents, coordinates training across the shared
environment, and produces coordinated scaling decisions.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import AutoscalerConfig, MultiAgentConfig, load_config
from autoscaler.multi_agent_rl.environment import MultiServiceEnv, ACTION_MAP
from autoscaler.utils.logging import get_logger

logger = get_logger("multi_agent_coordinator")


class MultiAgentCoordinator:
    """Trains and coordinates multiple RL agents, one per service.

    Each agent is a Stable-Baselines3 PPO/DQN model trained on its
    local observation slice of the shared MultiServiceEnv.
    """

    def __init__(
        self,
        service_names: List[str],
        config: Optional[AutoscalerConfig] = None,
    ) -> None:
        cfg = config or load_config()
        self._services = service_names
        self._ma_config = cfg.multi_agent
        self._rl_config = cfg.rl
        self._scaling_config = cfg.scaling
        self._policy_dir = cfg.multi_agent.agent_policy_dir

        self._agents: Dict[str, Any] = {}
        self._env: Optional[MultiServiceEnv] = None

    @property
    def service_names(self) -> List[str]:
        return list(self._services)

    def build_environment(
        self,
        traffic_data: Optional[Dict[str, List[MetricSnapshot]]] = None,
    ) -> MultiServiceEnv:
        """Create the shared multi-agent environment."""
        self._env = MultiServiceEnv(
            service_names=self._services,
            traffic_data=traffic_data,
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
            ma_config=self._ma_config,
        )
        return self._env

    def train(
        self,
        traffic_data: Dict[str, List[MetricSnapshot]],
        total_timesteps: int = 10000,
    ) -> Dict[str, Any]:
        """Train all agents in the shared environment.

        Uses a simple loop: at each step, every agent selects an action
        based on its observation, all actions are applied, and each agent
        learns from its individual reward.
        """
        try:
            from stable_baselines3 import PPO
            from gymnasium import spaces
        except ImportError:
            logger.warning("stable-baselines3/gymnasium not installed — skipping training")
            return {"status": "skipped", "reason": "missing dependencies"}

        env = self.build_environment(traffic_data)
        obs_dim = env.observation_dim

        for svc in self._services:
            obs_space = spaces.Box(low=-1.0, high=1.0, shape=(obs_dim,), dtype=np.float32)
            act_space = spaces.Discrete(5)

            class _SingleAgentEnvWrapper:
                """Minimal gym-like wrapper for a single agent's view."""
                observation_space = obs_space
                action_space = act_space

                def __init__(self, svc_name, shared_env):
                    self._svc = svc_name
                    self._env = shared_env
                    self._all_obs = None
                    self._other_actions = {}

                def reset(self, **kwargs):
                    self._all_obs = self._env.reset()
                    return self._all_obs[self._svc], {}

                def step(self, action):
                    actions = {s: 2 for s in self._env.service_names}
                    actions[self._svc] = int(action)
                    obs, rewards, done, info = self._env.step(actions)
                    self._all_obs = obs
                    return obs[self._svc], rewards[self._svc], done, False, info

            wrapper = _SingleAgentEnvWrapper(svc, env)
            agent = PPO(
                "MlpPolicy",
                wrapper,
                learning_rate=self._rl_config.learning_rate,
                n_steps=min(self._rl_config.n_steps, 256),
                batch_size=min(self._rl_config.batch_size, 32),
                verbose=0,
            )
            self._agents[svc] = agent

        reports = {}
        for svc, agent in self._agents.items():
            logger.info("Training agent for %s (%d timesteps)...", svc, total_timesteps)
            agent.learn(total_timesteps=total_timesteps)
            reports[svc] = {"timesteps": total_timesteps, "status": "trained"}

        return reports

    def predict(
        self,
        observations: Dict[str, np.ndarray],
        deterministic: bool = True,
    ) -> Dict[str, int]:
        """Get scaling actions from all agents."""
        actions: Dict[str, int] = {}
        for svc, obs in observations.items():
            agent = self._agents.get(svc)
            if agent is None:
                actions[svc] = 2  # maintain
                continue
            action, _ = agent.predict(obs, deterministic=deterministic)
            actions[svc] = int(action)
        return actions

    def get_pod_deltas(
        self, observations: Dict[str, np.ndarray],
    ) -> Dict[str, int]:
        """Get pod delta recommendations from all agents."""
        actions = self.predict(observations)
        return {svc: ACTION_MAP.get(a, 0) for svc, a in actions.items()}

    def save(self, directory: Optional[str] = None) -> None:
        """Save all agent policies to disk."""
        base = Path(directory or self._policy_dir)
        base.mkdir(parents=True, exist_ok=True)

        for svc, agent in self._agents.items():
            agent_dir = base / svc
            agent_dir.mkdir(exist_ok=True)
            agent.save(str(agent_dir / "policy"))

        meta = {
            "services": self._services,
            "n_agents": len(self._agents),
            "obs_dim": self._env.observation_dim if self._env else 0,
        }
        (base / "coordinator_meta.json").write_text(json.dumps(meta, indent=2))
        logger.info("Saved %d agent policies to %s", len(self._agents), base)

    def load(self, directory: Optional[str] = None) -> None:
        """Load agent policies from disk."""
        try:
            from stable_baselines3 import PPO
        except ImportError:
            logger.warning("stable-baselines3 not installed — cannot load policies")
            return

        base = Path(directory or self._policy_dir)
        meta_path = base / "coordinator_meta.json"
        if not meta_path.exists():
            logger.warning("No coordinator metadata at %s", meta_path)
            return

        meta = json.loads(meta_path.read_text())

        for svc in self._services:
            policy_path = base / svc / "policy.zip"
            if policy_path.exists():
                self._agents[svc] = PPO.load(str(base / svc / "policy"))
                logger.info("Loaded policy for %s", svc)
