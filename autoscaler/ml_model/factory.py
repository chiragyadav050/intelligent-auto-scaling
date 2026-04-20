"""Factory for creating prediction models."""

from typing import Optional

from autoscaler.ml_model.base import BasePredictor
from autoscaler.ml_model.lstm import LSTMPredictor
from autoscaler.config.settings import ModelConfig


def create_model(config: Optional[ModelConfig] = None) -> BasePredictor:
    """Create a prediction model based on configuration.

    Supports: "lstm" (default). Add "xgboost", "transformer" by
    implementing BasePredictor and registering here.
    """
    config = config or ModelConfig()

    if config.model_type == "lstm":
        return LSTMPredictor(config)
    else:
        raise ValueError(
            f"Unknown model type: {config.model_type}. "
            f"Supported: lstm"
        )
