#!/usr/bin/env python3
"""
Fetch Metrics from S3 and Preprocess for ML Training

This script downloads metrics from S3, converts to CSV format,
and preprocesses the data for machine learning model training.
"""

import boto3
import json
import pandas as pd
import numpy as np
from datetime import datetime
from typing import List, Dict, Any
import os


class MetricsPreprocessor:
    def __init__(self, region: str = "us-east-1"):
        """Initialize S3 client."""
        self.s3 = boto3.client("s3", region_name=region)
        self.region = region

    def fetch_from_s3(
        self,
        bucket_name: str,
        prefix: str = "metrics/",
        latest_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Fetch metric files from S3.

        Args:
            bucket_name: S3 bucket name
            prefix: S3 key prefix (default: 'metrics/')
            latest_only: If True, fetch only the latest file

        Returns:
            List of metric data dictionaries
        """
        print(f"Fetching metrics from s3://{bucket_name}/{prefix}")

        # List objects in S3
        response = self.s3.list_objects_v2(Bucket=bucket_name, Prefix=prefix)

        if "Contents" not in response:
            print("No files found in S3")
            return []

        files = sorted(
            response["Contents"], key=lambda x: x["LastModified"], reverse=True
        )

        if latest_only:
            files = files[:1]

        metrics_data = []

        for file_obj in files:
            key = file_obj["Key"]
            print(f"  Downloading {key}...")

            try:
                response = self.s3.get_object(Bucket=bucket_name, Key=key)
                content = response["Body"].read().decode("utf-8")
                data = json.loads(content)
                metrics_data.append(data)
                print(f"    ✅ Loaded {len(data.get('metrics', {}))} metrics")
            except Exception as e:
                print(f"    ❌ Error loading {key}: {e}")

        return metrics_data

    def convert_to_dataframe(self, metrics_data: List[Dict[str, Any]]) -> pd.DataFrame:
        """
        Convert metrics data to pandas DataFrame.

        Args:
            metrics_data: List of metric data dictionaries

        Returns:
            Pandas DataFrame with time series data
        """
        all_rows = []

        for data in metrics_data:
            asg_name = data.get("asg_name", "unknown")
            export_time = data.get("export_timestamp", "")

            # Process each metric
            for metric_name, datapoints in data.get("metrics", {}).items():
                for point in datapoints:
                    row = {
                        "timestamp": point.get("Timestamp"),
                        "metric_name": metric_name,
                        "average": point.get("Average"),
                        "maximum": point.get("Maximum"),
                        "minimum": point.get("Minimum"),
                        "sum": point.get("Sum"),
                        "sample_count": point.get("SampleCount"),
                        "asg_name": asg_name,
                        "export_time": export_time,
                    }
                    all_rows.append(row)

        if not all_rows:
            print("No data to convert")
            return pd.DataFrame()

        df = pd.DataFrame(all_rows)

        # Convert timestamp to datetime
        df["timestamp"] = pd.to_datetime(df["timestamp"])

        # Sort by timestamp
        df = df.sort_values("timestamp").reset_index(drop=True)

        return df

    def pivot_metrics(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Pivot metrics DataFrame to have one column per metric.

        Args:
            df: DataFrame with metric data

        Returns:
            Pivoted DataFrame with metrics as columns
        """
        if df.empty:
            return df

        # Pivot to have metrics as columns
        pivoted = df.pivot_table(
            index="timestamp",
            columns="metric_name",
            values="average",
            aggfunc="mean",
        ).reset_index()

        return pivoted

    def clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Clean and preprocess the data.

        Args:
            df: DataFrame to clean

        Returns:
            Cleaned DataFrame
        """
        if df.empty:
            return df

        print("Cleaning data...")

        # Remove duplicates
        initial_count = len(df)
        df = df.drop_duplicates(subset=["timestamp"], keep="first")
        print(f"  Removed {initial_count - len(df)} duplicate timestamps")

        # Fill missing values with forward fill, then backward fill
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        df[numeric_cols] = df[numeric_cols].fillna(method="ffill").fillna(
            method="bfill"
        )

        # Remove any remaining NaN rows
        df = df.dropna()

        print(f"  Final data points: {len(df)}")

        return df

    def add_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add time-based features for ML.

        Args:
            df: DataFrame to enhance

        Returns:
            DataFrame with additional features
        """
        if df.empty or "timestamp" not in df.columns:
            return df

        print("Adding time-based features...")

        df["hour"] = df["timestamp"].dt.hour
        df["day_of_week"] = df["timestamp"].dt.dayofweek
        df["day_of_month"] = df["timestamp"].dt.day
        df["month"] = df["timestamp"].dt.month

        # Add rolling averages (if we have enough data)
        numeric_cols = df.select_dtypes(include=[np.number]).columns
        for col in numeric_cols:
            if col not in ["hour", "day_of_week", "day_of_month", "month"]:
                df[f"{col}_rolling_3h"] = (
                    df[col].rolling(window=36, min_periods=1).mean()
                )  # 36 * 5min = 3 hours

        print("  Added time features and rolling averages")

        return df

    def save_to_csv(self, df: pd.DataFrame, output_path: str):
        """
        Save DataFrame to CSV file.

        Args:
            df: DataFrame to save
            output_path: Output file path
        """
        if df.empty:
            print("No data to save")
            return

        df.to_csv(output_path, index=False)
        print(f"✅ Saved {len(df)} rows to {output_path}")


def main():
    """Main function to run fetch and preprocessing."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Fetch metrics from S3 and preprocess for ML"
    )
    parser.add_argument(
        "--bucket",
        required=True,
        help="S3 bucket name",
    )
    parser.add_argument(
        "--output",
        default="data/metrics_processed.csv",
        help="Output CSV file path (default: data/metrics_processed.csv)",
    )
    parser.add_argument(
        "--latest-only",
        action="store_true",
        help="Fetch only the latest metrics file",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (default: us-east-1)",
    )

    args = parser.parse_args()

    # Create output directory if needed
    os.makedirs(os.path.dirname(args.output) if os.path.dirname(args.output) else ".", exist_ok=True)

    preprocessor = MetricsPreprocessor(region=args.region)

    # Fetch from S3
    metrics_data = preprocessor.fetch_from_s3(
        bucket_name=args.bucket, latest_only=args.latest_only
    )

    if not metrics_data:
        print("No metrics data found. Exiting.")
        return

    # Convert to DataFrame
    print("\nConverting to DataFrame...")
    df = preprocessor.convert_to_dataframe(metrics_data)
    print(f"  Total rows: {len(df)}")

    # Pivot metrics
    print("\nPivoting metrics...")
    df_pivoted = preprocessor.pivot_metrics(df)
    print(f"  Pivoted rows: {len(df_pivoted)}")

    # Clean data
    print("\nCleaning data...")
    df_clean = preprocessor.clean_data(df_pivoted)

    # Add features
    print("\nAdding features...")
    df_final = preprocessor.add_features(df_clean)

    # Save to CSV
    print(f"\nSaving to {args.output}...")
    preprocessor.save_to_csv(df_final, args.output)

    print("\n" + "=" * 60)
    print("Preprocessing Summary:")
    print(f"  Final rows: {len(df_final)}")
    print(f"  Columns: {len(df_final.columns)}")
    print(f"  Time range: {df_final['timestamp'].min()} to {df_final['timestamp'].max()}")
    print("=" * 60)


if __name__ == "__main__":
    main()
