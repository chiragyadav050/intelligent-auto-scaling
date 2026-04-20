"""ML models for workload prediction."""

from autoscaler.ml_model.base import BasePredictor
from autoscaler.ml_model.factory import create_model

__all__ = ["BasePredictor", "create_model"]
