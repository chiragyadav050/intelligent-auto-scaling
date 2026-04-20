"""Time-series storage for collected metrics."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import pandas as pd

from autoscaler.collector.base import MetricSnapshot
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class MetricsStore:
    """File-backed time-series metrics storage.

    Stores metrics as Parquet files partitioned by date for efficient
    range queries and ML training data extraction.
    """

    def __init__(self, storage_dir: str = "data/metrics"):
        self._storage_dir = Path(storage_dir)
        self._storage_dir.mkdir(parents=True, exist_ok=True)

    def _partition_path(self, dt: datetime) -> Path:
        return self._storage_dir / f"{dt.strftime('%Y-%m-%d')}.parquet"

    def append(self, snapshot: MetricSnapshot) -> None:
        """Append a single snapshot to storage."""
        self.append_batch([snapshot])

    def append_batch(self, snapshots: List[MetricSnapshot]) -> None:
        """Append a batch of snapshots to storage."""
        if not snapshots:
            return

        new_df = pd.DataFrame([s.to_dict() for s in snapshots])
        new_df["timestamp"] = pd.to_datetime(new_df["timestamp"])

        # Group by date partition
        new_df["_date"] = new_df["timestamp"].dt.date
        for date_val, group in new_df.groupby("_date"):
            partition = group.drop(columns=["_date"])
            path = self._partition_path(
                datetime.combine(date_val, datetime.min.time())
            )

            if path.exists():
                existing = pd.read_parquet(path)
                merged = pd.concat([existing, partition], ignore_index=True)
                merged = merged.drop_duplicates(
                    subset=["timestamp"], keep="last"
                )
                merged = merged.sort_values("timestamp").reset_index(drop=True)
                merged.to_parquet(path, index=False)
            else:
                partition = partition.sort_values("timestamp").reset_index(
                    drop=True
                )
                partition.to_parquet(path, index=False)

        logger.info("Stored %d metrics snapshots", len(snapshots))

    def query_range(
        self,
        start: datetime,
        end: datetime,
    ) -> pd.DataFrame:
        """Query metrics within a time range."""
        frames = []
        current = start.date()
        end_date = end.date()

        while current <= end_date:
            path = self._partition_path(
                datetime.combine(current, datetime.min.time())
            )
            if path.exists():
                df = pd.read_parquet(path)
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                mask = (df["timestamp"] >= start) & (df["timestamp"] <= end)
                frames.append(df[mask])
            current += pd.Timedelta(days=1)

        if not frames:
            return pd.DataFrame()

        result = pd.concat(frames, ignore_index=True)
        return result.sort_values("timestamp").reset_index(drop=True)

    def get_latest(self, n: int = 1) -> List[MetricSnapshot]:
        """Get the N most recent snapshots."""
        # Find the most recent partition file
        parquet_files = sorted(self._storage_dir.glob("*.parquet"), reverse=True)
        if not parquet_files:
            return []

        for path in parquet_files:
            df = pd.read_parquet(path)
            if len(df) > 0:
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                df = df.sort_values("timestamp", ascending=False).head(n)
                return [MetricSnapshot.from_dict(row) for _, row in df.iterrows()]

        return []

    def total_records(self) -> int:
        """Count total stored records."""
        total = 0
        for path in self._storage_dir.glob("*.parquet"):
            df = pd.read_parquet(path)
            total += len(df)
        return total
