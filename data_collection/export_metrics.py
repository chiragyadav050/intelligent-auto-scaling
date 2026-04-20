#!/usr/bin/env python3
"""
Export CloudWatch Metrics to S3

This script fetches metrics from CloudWatch and exports them to S3
for later analysis and ML model training.
"""

import boto3
import json
import os
from datetime import datetime, timedelta
from typing import Dict, List, Any


class CloudWatchMetricsExporter:
    def __init__(self, region: str = "us-east-1"):
        """Initialize CloudWatch and S3 clients."""
        self.cloudwatch = boto3.client("cloudwatch", region_name=region)
        self.s3 = boto3.client("s3", region_name=region)
        self.region = region

    def get_metric_data(
        self,
        namespace: str,
        metric_name: str,
        dimensions: Dict[str, str],
        start_time: datetime,
        end_time: datetime,
        period: int = 300,  # 5 minutes
    ) -> List[Dict[str, Any]]:
        """
        Fetch metric data from CloudWatch.

        Args:
            namespace: CloudWatch namespace (e.g., 'AWS/EC2')
            metric_name: Name of the metric
            dimensions: Metric dimensions (e.g., {'AutoScalingGroupName': 'asg-name'})
            start_time: Start time for data collection
            end_time: End time for data collection
            period: Period in seconds (default: 300 = 5 minutes)

        Returns:
            List of metric data points
        """
        metric_id = f"m_{metric_name.lower().replace('/', '_')}"

        response = self.cloudwatch.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric_name,
            Dimensions=[{"Name": k, "Value": v} for k, v in dimensions.items()],
            StartTime=start_time,
            EndTime=end_time,
            Period=period,
            Statistics=["Average", "Maximum", "Minimum", "Sum", "SampleCount"],
        )

        return response.get("Datapoints", [])

    def export_asg_metrics(
        self,
        asg_name: str,
        bucket_name: str,
        days_back: int = 7,
    ) -> Dict[str, Any]:
        """
        Export Auto Scaling Group metrics to S3.

        Args:
            asg_name: Auto Scaling Group name
            bucket_name: S3 bucket name
            days_back: Number of days to look back

        Returns:
            Dictionary with export summary
        """
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=days_back)

        dimensions = {"AutoScalingGroupName": asg_name}

        # Metrics to collect
        metrics_config = [
            {
                "namespace": "AWS/EC2",
                "metric_name": "CPUUtilization",
                "dimensions": dimensions,
            },
            {
                "namespace": "AWS/EC2",
                "metric_name": "NetworkIn",
                "dimensions": dimensions,
            },
            {
                "namespace": "AWS/EC2",
                "metric_name": "NetworkOut",
                "dimensions": dimensions,
            },
            {
                "namespace": "AWS/ApplicationELB",
                "metric_name": "RequestCount",
                "dimensions": dimensions,
            },
            {
                "namespace": "IntelligentAutoScaling",
                "metric_name": "mem_used_percent",
                "dimensions": dimensions,
            },
        ]

        all_metrics = {}

        print(f"Exporting metrics for ASG: {asg_name}")
        print(f"Time range: {start_time} to {end_time}")

        for config in metrics_config:
            metric_name = config["metric_name"]
            print(f"  Fetching {metric_name}...")

            try:
                datapoints = self.get_metric_data(
                    namespace=config["namespace"],
                    metric_name=metric_name,
                    dimensions=config["dimensions"],
                    start_time=start_time,
                    end_time=end_time,
                )

                if datapoints:
                    all_metrics[metric_name] = datapoints
                    print(f"    Found {len(datapoints)} data points")
                else:
                    print(f"    No data points found")
            except Exception as e:
                print(f"    Error fetching {metric_name}: {e}")

        # Prepare data for export
        export_data = {
            "asg_name": asg_name,
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "export_timestamp": datetime.utcnow().isoformat(),
            "metrics": all_metrics,
        }

        # Generate S3 key
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        s3_key = f"metrics/{asg_name}/{timestamp}_metrics.json"

        # Upload to S3
        print(f"\nUploading to S3: s3://{bucket_name}/{s3_key}")
        self.s3.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=json.dumps(export_data, indent=2, default=str),
            ContentType="application/json",
        )

        print(f"✅ Successfully exported metrics to S3")

        return {
            "bucket": bucket_name,
            "key": s3_key,
            "metrics_count": len(all_metrics),
            "total_datapoints": sum(len(v) for v in all_metrics.values()),
        }


def main():
    """Main function to run the export."""
    import argparse

    parser = argparse.ArgumentParser(description="Export CloudWatch metrics to S3")
    parser.add_argument(
        "--asg-name",
        required=True,
        help="Auto Scaling Group name",
    )
    parser.add_argument(
        "--bucket",
        required=True,
        help="S3 bucket name",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days to look back (default: 7)",
    )
    parser.add_argument(
        "--region",
        default="us-east-1",
        help="AWS region (default: us-east-1)",
    )

    args = parser.parse_args()

    exporter = CloudWatchMetricsExporter(region=args.region)
    result = exporter.export_asg_metrics(
        asg_name=args.asg_name,
        bucket_name=args.bucket,
        days_back=args.days,
    )

    print("\n" + "=" * 60)
    print("Export Summary:")
    print(f"  Bucket: {result['bucket']}")
    print(f"  Key: {result['key']}")
    print(f"  Metrics: {result['metrics_count']}")
    print(f"  Total Data Points: {result['total_datapoints']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
