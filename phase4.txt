Phase 4 – Data Collection Summary
==================================

High-level goal
---------------
Phase 4 implements a complete data collection pipeline that exports CloudWatch metrics to S3, fetches them for analysis, and preprocesses the data for machine learning model training. This phase establishes the foundation for predictive scaling by creating a clean, structured dataset from historical metrics.

Architecture overview
--------------------
Phase 4 adds data collection capabilities:

1. **S3 Bucket Module**
   - Secure S3 bucket for storing metrics
   - Versioning enabled for data history
   - Encryption at rest (AES256)
   - Lifecycle policy (delete after 90 days)
   - Private access only

2. **Export Script (export_metrics.py)**
   - Fetches metrics from CloudWatch
   - Exports to S3 in JSON format
   - Supports multiple metrics (CPU, Memory, Network)
   - Configurable time range

3. **Preprocessing Script (fetch_and_preprocess.py)**
   - Downloads metrics from S3
   - Converts JSON to pandas DataFrame
   - Cleans and preprocesses data
   - Adds time-based features
   - Exports to CSV for ML training

Terraform module structure
--------------------------
Phase 4 adds an S3 module:

```
terraform/
└── modules/
    └── s3/                   # NEW: S3 bucket for metrics
        ├── main.tf           # S3 bucket configuration
        ├── variables.tf      # S3 variables
        └── outputs.tf        # S3 outputs
```

Data collection scripts
-----------------------
```
data_collection/
├── export_metrics.py         # Export CloudWatch metrics to S3
├── fetch_and_preprocess.py    # Fetch and preprocess for ML
└── README.md                  # Usage instructions
```

Detailed component breakdown
-----------------------------

1. S3 Bucket Module (modules/s3/)
   -------------------------------
   **Purpose**: Secure storage for metrics data

   **Resources Created**:
   - S3 bucket: `{project}-{environment}-metrics`
   - Versioning: Enabled (for data history)
   - Encryption: AES256 server-side encryption
   - Public access: Blocked (private bucket)
   - Lifecycle: Delete objects after 90 days

   **Why This Design**:
   - Versioning allows recovery of historical data
   - Encryption ensures data security
   - Lifecycle policy manages storage costs
   - Private access follows security best practices

2. Export Script (export_metrics.py)
   -----------------------------------
   **Purpose**: Export CloudWatch metrics to S3

   **Features**:
   - Fetches multiple metrics:
     * CPUUtilization (AWS/EC2)
     * NetworkIn/NetworkOut (AWS/EC2)
     * RequestCount (AWS/ApplicationELB)
     * mem_used_percent (IntelligentAutoScaling)
   - Configurable time range (default: 7 days)
   - Exports statistics: Average, Maximum, Minimum, Sum, SampleCount
   - Saves to S3 as JSON files
   - Organizes by ASG name and timestamp

   **Usage**:
   ```bash
   python data_collection/export_metrics.py \
     --asg-name intelligent-auto-scaling-dev-asg \
     --bucket intelligent-auto-scaling-dev-metrics \
     --days 7
   ```

   **Output Format**:
   - JSON files in S3: `s3://bucket/metrics/{asg_name}/{timestamp}_metrics.json`
   - Contains: metric name, datapoints, timestamps, statistics

3. Preprocessing Script (fetch_and_preprocess.py)
   ----------------------------------------------
   **Purpose**: Prepare data for ML training

   **Features**:
   - Downloads metrics from S3
   - Converts JSON to pandas DataFrame
   - Pivots metrics to columns (one per metric)
   - Cleans data:
     * Removes duplicate timestamps
     * Fills missing values (forward fill, backward fill)
     * Removes rows with NaN
   - Adds time-based features:
     * hour, day_of_week, day_of_month, month
     * Rolling averages (3-hour windows)
   - Exports to CSV for ML libraries

   **Usage**:
   ```bash
   python data_collection/fetch_and_preprocess.py \
     --bucket intelligent-auto-scaling-dev-metrics \
     --output data/metrics_processed.csv \
     --latest-only
   ```

   **Output Format**:
   - CSV file with columns:
     * timestamp
     * CPUUtilization, NetworkIn, NetworkOut, mem_used_percent
     * hour, day_of_week, day_of_month, month
     * *_rolling_3h (rolling averages)

Deployment workflow
-------------------
1. **Deploy S3 Bucket**:
   ```bash
   cd terraform
   terraform init  # If not already done
   terraform plan  # Review S3 bucket creation
   terraform apply # Create S3 bucket
   ```

2. **Export Metrics**:
   ```bash
   # Get ASG name and bucket name
   cd terraform
   ASG_NAME=$(terraform output -raw asg_name)
   BUCKET=$(terraform output -raw s3_bucket_name)
   cd ..
   
   # Install dependencies
   pip install -r requirements.txt
   
   # Export metrics
   python data_collection/export_metrics.py \
     --asg-name $ASG_NAME \
     --bucket $BUCKET \
     --days 7
   ```

3. **Fetch and Preprocess**:
   ```bash
   # Create data directory
   mkdir -p data
   
   # Fetch and preprocess
   python data_collection/fetch_and_preprocess.py \
     --bucket $BUCKET \
     --output data/metrics_processed.csv
   ```

4. **Verify Data**:
   ```bash
   # Check CSV file
   head -20 data/metrics_processed.csv
   
   # Or use pandas
   python -c "import pandas as pd; df = pd.read_csv('data/metrics_processed.csv'); print(df.head()); print(df.info())"
   ```

Data collection metrics
------------------------
The system collects the following metrics:

1. **CPUUtilization** (AWS/EC2)
   - Average CPU usage percentage
   - Used for scaling decisions
   - Collected every 5 minutes

2. **NetworkIn/NetworkOut** (AWS/EC2)
   - Network traffic in bytes
   - Indicates traffic volume
   - Collected every 5 minutes

3. **RequestCount** (AWS/ApplicationELB)
   - Number of requests to ALB
   - Indicates application load
   - Collected every 5 minutes

4. **mem_used_percent** (IntelligentAutoScaling)
   - Memory usage percentage
   - From CloudWatch Agent
   - Collected every 5 minutes

Data preprocessing steps
-------------------------
1. **Data Loading**:
   - Fetch JSON files from S3
   - Parse JSON to extract metrics
   - Convert to pandas DataFrame

2. **Data Transformation**:
   - Pivot metrics to columns
   - One row per timestamp
   - One column per metric

3. **Data Cleaning**:
   - Remove duplicate timestamps
   - Forward fill missing values
   - Backward fill remaining gaps
   - Remove rows with NaN

4. **Feature Engineering**:
   - Extract time features (hour, day, month)
   - Calculate rolling averages
   - Prepare for ML model training

5. **Data Export**:
   - Save to CSV format
   - Ready for pandas/scikit-learn
   - Compatible with ML libraries

Integration with previous phases
---------------------------------
Phase 4 builds on previous phases:

1. **Phase 1**: Application generates load for metrics
2. **Phase 2**: Infrastructure provides ASG and CloudWatch
3. **Phase 3**: Monitoring collects metrics continuously
4. **Phase 4**: Data collection exports and preprocesses metrics

The data pipeline:
- CloudWatch (Phase 3) → S3 (Phase 4) → CSV (Phase 4) → ML Model (Phase 5)

Configuration
-------------
Key configuration:

- **S3 Bucket**: Created via Terraform
- **Export Period**: Configurable (default: 7 days)
- **Metrics**: CPU, Memory, Network, Request Count
- **Preprocessing**: Automatic cleaning and feature engineering
- **Output Format**: CSV for ML training

CLI commands reference
---------------------
```bash
# Get infrastructure values
cd terraform
ASG_NAME=$(terraform output -raw asg_name)
BUCKET=$(terraform output -raw s3_bucket_name)
cd ..

# Export metrics
python data_collection/export_metrics.py \
  --asg-name $ASG_NAME \
  --bucket $BUCKET \
  --days 7 \
  --region us-east-1

# Fetch and preprocess
python data_collection/fetch_and_preprocess.py \
  --bucket $BUCKET \
  --output data/metrics_processed.csv \
  --latest-only

# View data
head data/metrics_processed.csv
python -c "import pandas as pd; print(pd.read_csv('data/metrics_processed.csv').describe())"
```

Troubleshooting
---------------
1. **No metrics in CloudWatch**:
   - Verify ASG has running instances
   - Check CloudWatch Agent is running
   - Wait 5-10 minutes for metrics to appear

2. **Export returns no data**:
   - Check time range (metrics may not exist for that period)
   - Verify ASG name is correct
   - Check IAM permissions for CloudWatch

3. **S3 upload fails**:
   - Verify bucket exists
   - Check IAM permissions for S3
   - Verify bucket name is correct

4. **Preprocessing errors**:
   - Ensure pandas and numpy are installed
   - Check CSV file exists
   - Verify data format is correct

5. **Missing metrics**:
   - Some metrics (like mem_used_percent) require CloudWatch Agent
   - Verify agent is installed and running
   - Check agent configuration

Preparation for Phase 5
------------------------
Phase 4 prepares data for Phase 5 (ML Model):

1. **Clean Dataset**: Preprocessed CSV ready for training
2. **Time Features**: Added for time-series prediction
3. **Multiple Metrics**: CPU, Memory, Network for comprehensive model
4. **Historical Data**: 7+ days of data for training

The processed CSV can be directly used with:
- scikit-learn (regression models)
- TensorFlow/Keras (LSTM models)
- XGBoost (gradient boosting)

Best practices implemented
--------------------------
1. **Secure Storage**: S3 with encryption and private access
2. **Data Versioning**: S3 versioning for data history
3. **Cost Management**: Lifecycle policy to delete old data
4. **Data Quality**: Cleaning and preprocessing pipeline
5. **Feature Engineering**: Time features for better predictions
6. **Modular Design**: Separate export and preprocessing scripts
7. **Documentation**: Comprehensive README and usage examples

Next steps (Phase 5)
--------------------
After Phase 4 is complete:
1. Review processed CSV data
2. Analyze data quality and distributions
3. Build regression model (simple baseline)
4. Evaluate model performance
5. Upgrade to LSTM for time-series prediction
6. Integrate with scaling engine (Phase 6)

Deployment checklist
--------------------
Before deploying Phase 4:
- [ ] Phase 3 monitoring is deployed and collecting metrics
- [ ] ASG has been running for at least a few hours (to collect data)
- [ ] CloudWatch metrics are visible in console

After deploying Phase 4:
- [ ] S3 bucket created successfully
- [ ] Export script runs without errors
- [ ] Metrics appear in S3
- [ ] Preprocessing script generates CSV
- [ ] CSV file contains expected columns and data
- [ ] Data quality is acceptable for ML training
