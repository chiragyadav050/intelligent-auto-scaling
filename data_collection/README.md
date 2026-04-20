# Data Collection Scripts (Phase 4)

This directory contains scripts for exporting CloudWatch metrics to S3 and preprocessing them for ML training.

## Scripts

### 1. `export_metrics.py`
Exports CloudWatch metrics to S3 in JSON format.

**Usage:**
```bash
python data_collection/export_metrics.py \
  --asg-name intelligent-auto-scaling-dev-asg \
  --bucket intelligent-auto-scaling-dev-metrics \
  --days 7 \
  --region us-east-1
```

**What it does:**
- Fetches metrics from CloudWatch (CPU, Memory, Network, etc.)
- Exports data for the last N days (default: 7)
- Saves to S3 as JSON files
- Organizes by ASG name and timestamp

### 2. `fetch_and_preprocess.py`
Fetches metrics from S3, converts to CSV, and preprocesses for ML.

**Usage:**
```bash
python data_collection/fetch_and_preprocess.py \
  --bucket intelligent-auto-scaling-dev-metrics \
  --output data/metrics_processed.csv \
  --latest-only \
  --region us-east-1
```

**What it does:**
- Downloads metrics from S3
- Converts JSON to pandas DataFrame
- Pivots metrics to columns
- Cleans data (removes duplicates, fills missing values)
- Adds time-based features (hour, day, rolling averages)
- Saves to CSV for ML training

## Quick Start

1. **Export metrics:**
   ```bash
   cd terraform
   ASG_NAME=$(terraform output -raw asg_name)
   BUCKET=$(terraform output -raw s3_bucket_name)
   cd ..
   
   python data_collection/export_metrics.py \
     --asg-name $ASG_NAME \
     --bucket $BUCKET \
     --days 7
   ```

2. **Fetch and preprocess:**
   ```bash
   python data_collection/fetch_and_preprocess.py \
     --bucket $BUCKET \
     --output data/metrics_processed.csv
   ```

## Output Format

The processed CSV contains:
- `timestamp`: Time of the metric
- `CPUUtilization`: CPU usage percentage
- `NetworkIn`: Network input (bytes)
- `NetworkOut`: Network output (bytes)
- `mem_used_percent`: Memory usage percentage
- `hour`, `day_of_week`, `day_of_month`, `month`: Time features
- `*_rolling_3h`: Rolling averages for metrics

## Requirements

Install dependencies:
```bash
pip install -r requirements.txt
```

## Notes

- Metrics are exported in JSON format for flexibility
- CSV format is optimized for pandas/ML libraries
- Data is cleaned and preprocessed automatically
- Time features are added for better ML predictions
