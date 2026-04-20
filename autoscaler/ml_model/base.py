"""Base interface for prediction models."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import numpy as np

from autoscaler.dataset_builder.sequences import TimeSeriesDataset


@dataclass(frozen=True)
class TrainingResult:
    """Results from model training."""
    train_loss: float
    val_loss: float
    epochs_trained: int
    best_epoch: int
    metrics: Dict[str, float]


@dataclass(frozen=True)
class EvaluationResult:
    """Results from model evaluation."""
    mse: float
    rmse: float
    mae: float
    mape: float
    r2: float
    per_target: Dict[str, Dict[str, float]]


class BasePredictor(ABC):
    """Abstract base for all prediction models.

    Any model (LSTM, XGBoost, Transformer) must implement this interface
    to be used in the prediction pipeline.
    """

    @abstractmethod
    def train(self, dataset: TimeSeriesDataset) -> TrainingResult:
        """Train the model on a dataset."""
        ...

    @abstractmethod
    def predict(self, X: np.ndarray) -> np.ndarray:
        """Predict future values.

        Args:
            X: Input sequence (batch_size, seq_len, n_features)

        Returns:
            Predictions (batch_size, n_targets)
        """
        ...

    @abstractmethod
    def save(self, path: str) -> None:
        """Save model to disk."""
        ...

    @abstractmethod
    def load(self, path: str) -> None:
        """Load model from disk."""
        ...

    def evaluate(self, dataset: TimeSeriesDataset) -> EvaluationResult:
        """Evaluate model on the test split."""
        predictions = self.predict(dataset.X_test)
        actuals = dataset.y_test

        mse = float(np.mean((predictions - actuals) ** 2))
        rmse = float(np.sqrt(mse))
        mae = float(np.mean(np.abs(predictions - actuals)))

        # MAPE with epsilon to avoid division by zero
        eps = 1e-8
        mape = float(np.mean(np.abs((actuals - predictions) / (actuals + eps)))) * 100

        # R-squared
        ss_res = np.sum((actuals - predictions) ** 2)
        ss_tot = np.sum((actuals - np.mean(actuals, axis=0)) ** 2)
        r2 = float(1 - ss_res / (ss_tot + eps))

        # Per-target metrics
        per_target = {}
        for i, name in enumerate(dataset.target_names):
            pred_col = predictions[:, i]
            actual_col = actuals[:, i]
            col_mse = float(np.mean((pred_col - actual_col) ** 2))
            per_target[name] = {
                "mse": col_mse,
                "rmse": float(np.sqrt(col_mse)),
                "mae": float(np.mean(np.abs(pred_col - actual_col))),
            }

        return EvaluationResult(
            mse=mse,
            rmse=rmse,
            mae=mae,
            mape=mape,
            r2=r2,
            per_target=per_target,
        )
