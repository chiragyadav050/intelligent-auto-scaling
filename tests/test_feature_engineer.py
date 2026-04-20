"""Tests for feature engineering pipeline."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from autoscaler.dataset_builder.features import FeatureEngineer


@pytest.fixture
def sample_df():
    """Create a sample metrics dataframe."""
    n = 50
    base = datetime(2026, 1, 1, 8, 0)
    timestamps = [base + timedelta(minutes=5 * i) for i in range(n)]
    return pd.DataFrame({
        "timestamp": timestamps,
        "cpu_utilization": np.random.uniform(30, 70, n),
        "memory_usage": np.random.uniform(40, 60, n),
        "request_rate": np.random.uniform(100, 500, n),
        "network_in": np.random.uniform(500, 2000, n),
        "network_out": np.random.uniform(1000, 3000, n),
        "pod_count": np.random.randint(3, 10, n),
        "response_latency": np.random.uniform(50, 200, n),
    })


@pytest.fixture
def engineer():
    return FeatureEngineer()


class TestFeatureEngineer:
    def test_add_time_features(self, engineer, sample_df):
        result = engineer.add_time_features(sample_df)
        assert "hour" in result.columns
        assert "day_of_week" in result.columns
        assert "is_weekend" in result.columns
        assert "hour_sin" in result.columns
        assert "hour_cos" in result.columns
        assert len(result) == len(sample_df)

    def test_add_rolling_features(self, engineer, sample_df):
        result = engineer.add_rolling_features(sample_df, ["cpu_utilization"], windows=[3, 6])
        assert "cpu_utilization_rolling_mean_3" in result.columns
        assert "cpu_utilization_rolling_std_6" in result.columns

    def test_add_lag_features(self, engineer, sample_df):
        result = engineer.add_lag_features(sample_df, ["cpu_utilization"], lags=[1, 3])
        assert "cpu_utilization_lag_1" in result.columns
        assert "cpu_utilization_lag_3" in result.columns
        assert not result.isnull().any().any()

    def test_add_rate_of_change(self, engineer, sample_df):
        result = engineer.add_rate_of_change(sample_df, ["cpu_utilization"])
        assert "cpu_utilization_roc" in result.columns
        assert "cpu_utilization_roc_pct" in result.columns

    def test_transform_full_pipeline(self, engineer, sample_df):
        result = engineer.transform(sample_df)
        assert len(result.columns) > len(sample_df.columns)
        assert "hour_sin" in result.columns
        assert "cpu_utilization_rolling_mean_6" in result.columns
        assert "cpu_utilization_lag_1" in result.columns
        assert "cpu_utilization_roc" in result.columns

    def test_empty_dataframe(self, engineer):
        empty = pd.DataFrame()
        assert engineer.add_time_features(empty).empty
        assert engineer.add_rolling_features(empty, ["cpu"]).empty
        assert engineer.add_lag_features(empty, ["cpu"]).empty
        assert engineer.add_rate_of_change(empty, ["cpu"]).empty

    def test_missing_columns_handled(self, engineer, sample_df):
        result = engineer.add_rolling_features(sample_df, ["nonexistent_col"])
        assert len(result.columns) == len(sample_df.columns)

    def test_immutability(self, engineer, sample_df):
        original_cols = list(sample_df.columns)
        engineer.transform(sample_df)
        assert list(sample_df.columns) == original_cols
