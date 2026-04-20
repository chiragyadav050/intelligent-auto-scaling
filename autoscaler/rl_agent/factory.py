"""Factory for creating RL agents."""

from typing import Any, Optional

from autoscaler.config.settings import RLConfig


def create_agent(
    env: Any,
    config: Optional[RLConfig] = None,
    algorithm: Optional[str] = None,
) -> "ScalingAgent":
    """Create an RL agent.

    Lazy import to avoid requiring stable-baselines3 at module load time.
    """
    from autoscaler.rl_agent.agent import ScalingAgent
    return ScalingAgent(env=env, config=config, algorithm=algorithm)
