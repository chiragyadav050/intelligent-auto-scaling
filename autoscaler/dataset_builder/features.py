"""Feature engineering for metrics data."""

import numpy as np
import pandas as pd

from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class FeatureEngineer:
    """Transform raw metrics into ML-ready features."""

    def add_time_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add cyclical time-based features."""
        if df.empty or "timestamp" not in df.columns:
            return df

        ts = pd.to_datetime(df["timestamp"])

        result = df.copy()
        result["hour"] = ts.dt.hour
        result["day_of_week"] = ts.dt.dayofweek
        result["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int)

        # Cyclical encoding for hour (captures 23:00 close to 00:00)
        result["hour_sin"] = np.sin(2 * np.pi * ts.dt.hour / 24)
        result["hour_cos"] = np.cos(2 * np.pi * ts.dt.hour / 24)

        # Cyclical encoding for day of week
        result["dow_sin"] = np.sin(2 * np.pi * ts.dt.dayofweek / 7)
        result["dow_cos"] = np.cos(2 * np.pi * ts.dt.dayofweek / 7)

        logger.info("Added time features: hour, day_of_week, is_weekend, cyclical encodings")
        return result

    def add_rolling_features(
        self,
        df: pd.DataFrame,
        columns: list,
        windows: list = None,
    ) -> pd.DataFrame:
        """Add rolling statistics as features."""
        if df.empty:
            return df

        if windows is None:
            windows = [6, 12, 36]  # 30min, 1hr, 3hr at 5min intervals

        result = df.copy()
        for col in columns:
            if col not in result.columns:
                continue
            for window in windows:
                result[f"{col}_rolling_mean_{window}"] = (
                    result[col].rolling(window=window, min_periods=1).mean()
                )
                result[f"{col}_rolling_std_{window}"] = (
                    result[col].rolling(window=window, min_periods=1).std().fillna(0)
                )

        logger.info("Added rolling features for %d columns, %d windows", len(columns), len(windows))
        return result

    def add_lag_features(
        self,
        df: pd.DataFrame,
        columns: list,
        lags: list = None,
    ) -> pd.DataFrame:
        """Add lagged values as features."""
        if df.empty:
            return df

        if lags is None:
            lags = [1, 3, 6, 12]  # 5min, 15min, 30min, 1hr

        result = df.copy()
        for col in columns:
            if col not in result.columns:
                continue
            for lag in lags:
                result[f"{col}_lag_{lag}"] = result[col].shift(lag)

        # Fill NaN from lag operations
        result = result.bfill()
        logger.info("Added lag features for %d columns, %d lags", len(columns), len(lags))
        return result

    def add_rate_of_change(
        self,
        df: pd.DataFrame,
        columns: list,
    ) -> pd.DataFrame:
        """Add rate of change (derivative) features."""
        if df.empty:
            return df

        result = df.copy()
        for col in columns:
            if col not in result.columns:
                continue
            result[f"{col}_roc"] = result[col].diff().fillna(0)
            result[f"{col}_roc_pct"] = result[col].pct_change().fillna(0)

        return result

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply full feature engineering pipeline."""
        metric_cols = [
            "cpu_utilization",
            "memory_usage",
            "request_rate",
            "network_in",
            "network_out",
            "pod_count",
            "response_latency",
        ]
        existing_cols = [c for c in metric_cols if c in df.columns]

        result = self.add_time_features(df)
        result = self.add_rolling_features(result, existing_cols, windows=[6, 12])
        result = self.add_lag_features(result, existing_cols, lags=[1, 3, 6])
        result = self.add_rate_of_change(result, existing_cols)

        logger.info("Feature engineering complete: %d columns total", len(result.columns))
        return result
