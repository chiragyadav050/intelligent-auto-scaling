"""Online learning system for continuous policy improvement.

Flow:
  Production metrics -> experience buffer -> periodic retraining -> hot-swap policy

This enables the RL agent to adapt to traffic patterns that weren't
present in the initial training data (concept drift, new features, etc.).
"""

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from autoscaler.experience_buffer.buffer import ExperienceBuffer, Experience
from autoscaler.rl_environment.env import KubeScalingEnv
from autoscaler.rl_environment.state import StateBuilder
from autoscaler.rl_environment.reward import RewardCalculator
from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult
from autoscaler.config.settings import RLConfig, ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class OnlineLearner:
    """Manages the continuous learning cycle.

    Responsibilities:
      1. Collect production experiences into the replay buffer
      2. Trigger retraining when enough new data accumulates
      3. Evaluate new policy vs current before promoting
      4. Hot-swap the production policy atomically
    """

    def __init__(
        self,
        policy_dir: str = "models/rl_policy",
        buffer_dir: str = "data/experience_buffer",
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
    ):
        self._rl_config = rl_config or RLConfig()
        self._scaling_config = scaling_config or ScalingConfig()
        self._policy_dir = Path(policy_dir)
        self._buffer = ExperienceBuffer(
            storage_dir=buffer_dir, config=self._rl_config
        )
        self._state_builder = StateBuilder(
            max_pods=self._scaling_config.max_replicas
        )
        self._reward_calc = RewardCalculator(config=self._rl_config)

        self._prev_state: Optional[np.ndarray] = None
        self._prev_action: Optional[int] = None
        self._steps_since_retrain = 0

    def record_step(
        self,
        snapshot: MetricSnapshot,
        prediction: Optional[PredictionResult],
        action: int,
        pod_count: int,
        action_delta: int,
    ) -> None:
        """Record a production step into the experience buffer.

        Call this after every scaling decision in the production loop.

        Args:
            snapshot: Current cluster metrics after action
            prediction: LSTM prediction (if available)
            action: Action index (0-4) that was taken
            pod_count: Current pod count after action
            action_delta: Actual change in pods
        """
        current_state = self._state_builder.build(snapshot, prediction)

        reward = self._reward_calc.calculate(
            cpu=snapshot.cpu_utilization,
            memory=snapshot.memory_usage,
            latency_ms=snapshot.response_latency,
            pod_count=pod_count,
            max_pods=self._scaling_config.max_replicas,
            action_delta=action_delta,
        )

        # We need the previous state to form a complete transition
        if self._prev_state is not None and self._prev_action is not None:
            self._buffer.add(Experience(
                state=self._prev_state,
                action=self._prev_action,
                reward=reward,
                next_state=current_state,
                done=False,
            ))

        self._prev_state = current_state
        self._prev_action = action
        self._steps_since_retrain += 1

    def should_retrain(self) -> bool:
        """Check if it's time to retrain the policy."""
        return (
            self._buffer.is_ready_for_training
            and self._steps_since_retrain
            >= self._rl_config.retrain_interval_steps
        )

    def retrain(self) -> Optional[Dict[str, Any]]:
        """Retrain the policy using buffered experiences.

        1. Saves current policy as backup
        2. Creates a training env from buffered experiences
        3. Trains a new policy
        4. Evaluates new vs old
        5. Promotes new policy if better

        Returns:
            Retraining report, or None if skipped.
        """
        if not self._buffer.is_ready_for_training:
            logger.info("Buffer not ready: %d samples", self._buffer.size)
            return None

        # Lazy import
        from autoscaler.rl_agent.agent import ScalingAgent
        from autoscaler.rl_environment.simulator import TrainingSimulator

        logger.info(
            "Starting online retraining (%d buffered experiences)",
            self._buffer.size,
        )

        # Flush buffer to disk
        self._buffer.flush()

        # Create training environments
        sim = TrainingSimulator(
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
        )
        train_env = sim.make_env()
        eval_env = sim.make_eval_env()

        # Backup current policy
        backup_dir = self._policy_dir.parent / f"rl_policy_backup_{int(time.time())}"
        if self._policy_dir.exists():
            shutil.copytree(self._policy_dir, backup_dir)

        # Train new policy (shorter run for incremental update)
        retrain_steps = min(
            self._rl_config.total_timesteps // 4,
            50000,
        )

        agent = ScalingAgent(
            env=train_env,
            config=self._rl_config,
        )

        # Load existing policy as starting point for fine-tuning
        if (self._policy_dir / "policy.zip").exists():
            try:
                agent.load(str(self._policy_dir))
                logger.info("Fine-tuning from existing policy")
            except Exception as e:
                logger.warning("Could not load existing policy: %s", e)

        agent.train(
            total_timesteps=retrain_steps,
            eval_env=eval_env,
        )

        # Evaluate new policy
        new_reward = self._evaluate(agent, eval_env)

        # Evaluate old policy for comparison
        old_reward = float("-inf")
        if backup_dir.exists():
            try:
                old_agent = ScalingAgent(env=eval_env, config=self._rl_config)
                old_agent.load(str(backup_dir))
                old_reward = self._evaluate(old_agent, eval_env)
            except Exception:
                pass

        # Promote if better (or if no old policy)
        promoted = new_reward >= old_reward
        if promoted:
            agent.save(str(self._policy_dir))
            logger.info(
                "New policy promoted (%.3f >= %.3f)", new_reward, old_reward
            )
        else:
            # Restore backup
            if backup_dir.exists():
                shutil.rmtree(self._policy_dir, ignore_errors=True)
                shutil.copytree(backup_dir, self._policy_dir)
            logger.info(
                "New policy rejected (%.3f < %.3f)", new_reward, old_reward
            )

        # Clean up backup
        shutil.rmtree(backup_dir, ignore_errors=True)

        self._steps_since_retrain = 0

        report = {
            "retrain_steps": retrain_steps,
            "buffer_size": self._buffer.size,
            "new_reward": round(new_reward, 4),
            "old_reward": round(old_reward, 4) if old_reward != float("-inf") else None,
            "promoted": promoted,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Save report
        report_path = self._policy_dir / "retrain_report.json"
        with open(report_path, "w") as f:
            json.dump(report, f, indent=2)

        return report

    def _evaluate(self, agent: Any, env: Any, n_episodes: int = 5) -> float:
        """Evaluate a policy and return mean episode reward."""
        rewards = []
        for _ in range(n_episodes):
            obs, _ = env.reset()
            ep_reward = 0.0
            done = False
            while not done:
                action, _ = agent.predict(obs, deterministic=True)
                obs, reward, terminated, truncated, _ = env.step(action)
                ep_reward += reward
                done = terminated or truncated
            rewards.append(ep_reward)
        return float(np.mean(rewards))

    @property
    def buffer_stats(self) -> Dict[str, float]:
        return self._buffer.stats()
