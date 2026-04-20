"""Sequence generation for time-series model training."""

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler

from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TimeSeriesDataset:
    """Container for train/val/test splits of sequence data."""
    X_train: np.ndarray
    y_train: np.ndarray
    X_val: np.ndarray
    y_val: np.ndarray
    X_test: np.ndarray
    y_test: np.ndarray
    feature_names: List[str]
    target_names: List[str]
    scaler: MinMaxScaler


class SequenceGenerator:
    """Generate input/output sequences for time-series models."""

    def __init__(
        self,
        sequence_length: int = 12,
        prediction_horizon: int = 3,
        train_split: float = 0.8,
        val_split: float = 0.1,
    ):
        self._seq_len = sequence_length
        self._horizon = prediction_horizon
        self._train_split = train_split
        self._val_split = val_split

    def create_sequences(
        self,
        data: np.ndarray,
        target_indices: List[int],
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Create sliding window sequences.

        Args:
            data: Scaled feature matrix (n_samples, n_features)
            target_indices: Column indices for prediction targets

        Returns:
            X: (n_sequences, seq_len, n_features)
            y: (n_sequences, n_targets)
        """
        n_samples = len(data)
        total_len = self._seq_len + self._horizon

        if n_samples < total_len:
            raise ValueError(
                f"Need at least {total_len} samples, got {n_samples}"
            )

        X, y = [], []
        for i in range(n_samples - total_len + 1):
            X.append(data[i : i + self._seq_len])
            # Target: values at prediction_horizon steps ahead
            y.append(data[i + self._seq_len + self._horizon - 1, target_indices])

        return np.array(X), np.array(y)

    def build_dataset(
        self,
        df: pd.DataFrame,
        feature_columns: List[str],
        target_columns: List[str],
    ) -> TimeSeriesDataset:
        """Build a complete train/val/test dataset from a DataFrame.

        Args:
            df: Feature-engineered DataFrame
            feature_columns: Columns to use as input features
            target_columns: Columns to predict

        Returns:
            TimeSeriesDataset with scaled, sequenced data
        """
        # Validate columns exist
        missing = [c for c in feature_columns + target_columns if c not in df.columns]
        if missing:
            raise ValueError(f"Missing columns: {missing}")

        # Select and scale features
        all_columns = list(dict.fromkeys(feature_columns + target_columns))
        data = df[all_columns].values.astype(np.float32)

        scaler = MinMaxScaler(feature_range=(0, 1))
        scaled_data = scaler.fit_transform(data)

        # Get target column indices in the combined array
        target_indices = [all_columns.index(c) for c in target_columns]

        # Create sequences
        X, y = self.create_sequences(scaled_data, target_indices)
        logger.info("Created %d sequences (seq_len=%d, horizon=%d)", len(X), self._seq_len, self._horizon)

        # Split into train/val/test
        n = len(X)
        train_end = int(n * self._train_split)
        val_end = int(n * (self._train_split + self._val_split))

        return TimeSeriesDataset(
            X_train=X[:train_end],
            y_train=y[:train_end],
            X_val=X[train_end:val_end],
            y_val=y[train_end:val_end],
            X_test=X[val_end:],
            y_test=y[val_end:],
            feature_names=all_columns,
            target_names=target_columns,
            scaler=scaler,
        )
