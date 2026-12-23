"""End-to-end policy training pipeline.

Pipeline:  traffic patterns -> KubeScalingEnv -> SB3 agent -> trained policy

Handles:
  - Environment creation with diverse traffic
  - Agent training with evaluation callbacks
  - Model saving with metadata
  - Training report generation
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from autoscaler.config.settings import RLConfig, ScalingConfig, load_config
from autoscaler.rl_environment.simulator import TrainingSimulator
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class PolicyTrainer:
    """Orchestrates the full RL training pipeline."""

    def __init__(
        self,
        rl_config: Optional[RLConfig] = None,
        scaling_config: Optional[ScalingConfig] = None,
        output_dir: str = "models/rl_policy",
    ):
        self._rl_config = rl_config or RLConfig()
        self._scaling_config = scaling_config or ScalingConfig()
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def train(
        self,
        total_timesteps: Optional[int] = None,
        algorithm: Optional[str] = None,
        seed: int = 42,
    ) -> Dict[str, Any]:
        """Run the complete training pipeline.

        Args:
            total_timesteps: Override for RL_TOTAL_TIMESTEPS.
            algorithm: Override for RL_ALGORITHM ("ppo" or "dqn").
            seed: Random seed for reproducibility.

        Returns:
            Training report dict.
        """
        # Lazy import to avoid requiring SB3 at module level
        from autoscaler.rl_agent.agent import ScalingAgent

        timesteps = total_timesteps or self._rl_config.total_timesteps
        algo = algorithm or self._rl_config.algorithm

        logger.info("=" * 60)
        logger.info("Starting RL Policy Training")
        logger.info("  Algorithm:       %s", algo)
        logger.info("  Total timesteps: %d", timesteps)
        logger.info("  Output:          %s", self._output_dir)
        logger.info("=" * 60)

        # 1. Create training and evaluation environments
        sim = TrainingSimulator(
            rl_config=self._rl_config,
            scaling_config=self._scaling_config,
            seed=seed,
        )

        train_env = sim.make_env()
        eval_env = sim.make_eval_env()

        logger.info(
            "Created environments: %d traffic patterns", sim.num_patterns
        )

        # 2. Create agent
        agent = ScalingAgent(
            env=train_env,
            config=self._rl_config,
            algorithm=algo,
            seed=seed,
        )

        # 3. Train
        start_time = time.monotonic()
        train_result = agent.train(
            total_timesteps=timesteps,
            eval_env=eval_env,
            eval_freq=max(timesteps // 20, 1000),
        )
        train_duration = time.monotonic() - start_time

        # 4. Save policy
        agent.save(str(self._output_dir))

        # 5. Evaluate on held-out scenarios
        eval_metrics = self._evaluate_policy(agent, eval_env)

        # 6. Generate report
        report = {
            "training": {
                "algorithm": algo,
                "total_timesteps": timesteps,
                "duration_seconds": round(train_duration, 1),
                "num_traffic_patterns": sim.num_patterns,
            },
            "evaluation": eval_metrics,
            "config": {
                "learning_rate": self._rl_config.learning_rate,
                "gamma": self._rl_config.gamma,
                "latency_weight": self._rl_config.latency_weight,
                "efficiency_weight": self._rl_config.efficiency_weight,
                "cost_weight": self._rl_config.cost_weight,
                "oscillation_penalty": self._rl_config.oscillation_penalty,
            },
            "output_dir": str(self._output_dir),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        report_path = self._output_dir / "training_report.json"
        with open(report_path, "w") as f:
            json.dump(report, f, indent=2)

        logger.info("Training report saved to %s", report_path)
        return report

    def _evaluate_policy(
        self, agent: Any, env: Any, n_episodes: int = 10
    ) -> Dict[str, Any]:
        """Evaluate trained policy over multiple episodes."""
        episode_rewards = []
        episode_lengths = []
        total_scaling_events = []

        for ep in range(n_episodes):
            obs, info = env.reset()
            ep_reward = 0.0
            ep_len = 0
            scaling_events = 0
            done = False

            while not done:
                action, _ = agent.predict(obs, deterministic=True)
                obs, reward, terminated, truncated, info = env.step(action)
                ep_reward += reward
                ep_len += 1
                if action != 2:  # not maintain
                    scaling_events += 1
                done = terminated or truncated

            episode_rewards.append(ep_reward)
            episode_lengths.append(ep_len)
            total_scaling_events.append(scaling_events)

        import numpy as np

        return {
            "mean_reward": round(float(np.mean(episode_rewards)), 3),
            "std_reward": round(float(np.std(episode_rewards)), 3),
            "mean_episode_length": round(float(np.mean(episode_lengths)), 1),
            "mean_scaling_events": round(
                float(np.mean(total_scaling_events)), 1
            ),
            "n_episodes": n_episodes,
        }


def main():
    """CLI entry point for policy training."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Train RL scaling policy"
    )
    parser.add_argument(
        "--algorithm",
        choices=["ppo", "dqn"],
        default=None,
        help="RL algorithm (default: from env RL_ALGORITHM or ppo)",
    )
    parser.add_argument(
        "--timesteps",
        type=int,
        default=None,
        help="Total training timesteps (default: from env or 100000)",
    )
    parser.add_argument(
        "--output",
        default="models/rl_policy",
        help="Output directory for trained policy",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed",
    )

    args = parser.parse_args()
    config = load_config()

    trainer = PolicyTrainer(
        rl_config=config.rl,
        scaling_config=config.scaling,
        output_dir=args.output,
    )

    report = trainer.train(
        total_timesteps=args.timesteps,
        algorithm=args.algorithm,
        seed=args.seed,
    )

    print("\n" + "=" * 60)
    print("RL Training Report")
    print("=" * 60)
    t = report["training"]
    e = report["evaluation"]
    print(f"  Algorithm:         {t['algorithm']}")
    print(f"  Timesteps:         {t['total_timesteps']}")
    print(f"  Duration:          {t['duration_seconds']}s")
    print(f"  Traffic patterns:  {t['num_traffic_patterns']}")
    print(f"  Mean reward:       {e['mean_reward']} +/- {e['std_reward']}")
    print(f"  Mean scaling evt:  {e['mean_scaling_events']}")
    print(f"  Policy saved to:   {report['output_dir']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
