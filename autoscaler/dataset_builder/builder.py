"""High-level dataset building pipeline."""

from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List, Optional

import pandas as pd

from autoscaler.collector.storage import MetricsStore
from autoscaler.dataset_builder.features import FeatureEngineer
from autoscaler.dataset_builder.sequences import SequenceGenerator, TimeSeriesDataset
from autoscaler.config.settings import DatasetConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

DEFAULT_FEATURES = [
    "cpu_utilization",
    "memory_usage",
    "request_rate",
    "network_in",
    "network_out",
    "pod_count",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_weekend",
    "cpu_utilization_rolling_mean_12",
    "memory_usage_rolling_mean_12",
    "request_rate_rolling_mean_12",
    "cpu_utilization_roc",
    "request_rate_roc",
]

DEFAULT_TARGETS = ["cpu_utilization", "memory_usage", "request_rate"]


class DatasetBuilder:
    """End-to-end pipeline: raw metrics -> ML-ready sequences."""

    def __init__(
        self,
        config: Optional[DatasetConfig] = None,
        storage_dir: str = "data/metrics",
    ):
        self._config = config or DatasetConfig()
        self._store = MetricsStore(storage_dir=storage_dir)
        self._feature_eng = FeatureEngineer()
        self._seq_gen = SequenceGenerator(
            sequence_length=self._config.sequence_length,
            prediction_horizon=self._config.prediction_horizon_minutes // 5,
            train_split=self._config.train_split,
            val_split=self._config.val_split,
        )

    def build_from_store(
        self,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        feature_columns: Optional[List[str]] = None,
        target_columns: Optional[List[str]] = None,
    ) -> TimeSeriesDataset:
        """Build dataset from stored metrics.

        Args:
            start: Start time (default: 7 days ago)
            end: End time (default: now)
            feature_columns: Input features (default: DEFAULT_FEATURES)
            target_columns: Prediction targets (default: DEFAULT_TARGETS)
        """
        if end is None:
            end = datetime.now(timezone.utc)
        if start is None:
            start = end - timedelta(days=7)

        features = feature_columns or DEFAULT_FEATURES
        targets = target_columns or DEFAULT_TARGETS

        logger.info("Building dataset: %s to %s", start.isoformat(), end.isoformat())

        # Load raw metrics
        raw_df = self._store.query_range(start, end)
        if raw_df.empty:
            raise ValueError("No metrics data found for the specified range")

        logger.info("Loaded %d raw records", len(raw_df))

        return self._build_from_dataframe(raw_df, features, targets)

    def build_from_csv(
        self,
        csv_path: str,
        feature_columns: Optional[List[str]] = None,
        target_columns: Optional[List[str]] = None,
    ) -> TimeSeriesDataset:
        """Build dataset from a CSV file (e.g., Phase 4 preprocessed output).

        Args:
            csv_path: Path to CSV file
            feature_columns: Input features
            target_columns: Prediction targets
        """
        features = feature_columns or DEFAULT_FEATURES
        targets = target_columns or DEFAULT_TARGETS

        logger.info("Building dataset from CSV: %s", csv_path)
        raw_df = pd.read_csv(csv_path)

        if "timestamp" in raw_df.columns:
            raw_df["timestamp"] = pd.to_datetime(raw_df["timestamp"])

        return self._build_from_dataframe(raw_df, features, targets)

    def _build_from_dataframe(
        self,
        df: pd.DataFrame,
        feature_columns: List[str],
        target_columns: List[str],
    ) -> TimeSeriesDataset:
        """Internal: engineer features and build sequences."""
        # Clean
        df = df.sort_values("timestamp").reset_index(drop=True)
        df = df.drop_duplicates(subset=["timestamp"], keep="last")

        # Fill gaps
        numeric_cols = df.select_dtypes(include=["number"]).columns
        df[numeric_cols] = df[numeric_cols].ffill().bfill()

        # Feature engineering
        df = self._feature_eng.transform(df)

        # Filter to columns that actually exist after feature engineering
        available_features = [c for c in feature_columns if c in df.columns]
        available_targets = [c for c in target_columns if c in df.columns]

        if not available_features:
            raise ValueError(
                f"No feature columns found. Available: {list(df.columns)}"
            )
        if not available_targets:
            raise ValueError(
                f"No target columns found. Available: {list(df.columns)}"
            )

        logger.info(
            "Using %d features, %d targets, %d samples",
            len(available_features),
            len(available_targets),
            len(df),
        )

        dataset = self._seq_gen.build_dataset(
            df, available_features, available_targets
        )

        logger.info(
            "Dataset built: train=%d, val=%d, test=%d sequences",
            len(dataset.X_train),
            len(dataset.X_val),
            len(dataset.X_test),
        )

        return dataset
