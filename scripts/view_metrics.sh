#!/bin/bash
# Script to view CloudWatch metrics and alarms

set -e

echo "=== CloudWatch Metrics Viewer ==="
echo ""

cd terraform
ASG_NAME=$(terraform output -raw asg_name)
PROJECT_NAME=$(terraform output -raw project_name 2>/dev/null || echo "intelligent-auto-scaling")
ENV=$(terraform output -raw environment 2>/dev/null || echo "dev")
cd ..

echo "=== Auto Scaling Group: $ASG_NAME ==="
echo ""

# Get current instance count
echo "Current Instances:"
aws autoscaling describe-auto-scaling-groups \
    --auto-scaling-group-names $ASG_NAME \
    --query 'AutoScalingGroups[0].[DesiredCapacity,MinSize,MaxSize]' \
    --output table \
    --output text | awk '{print "Desired: " $1 ", Min: " $2 ", Max: " $3}'

echo ""
echo "Instance Details:"
aws autoscaling describe-auto-scaling-groups \
    --auto-scaling-group-names $ASG_NAME \
    --query 'AutoScalingGroups[0].Instances[*].[InstanceId,HealthStatus,LifecycleState]' \
    --output table

echo ""
echo "=== CloudWatch Alarms ==="
echo ""

# List all alarms for this project
aws cloudwatch describe-alarms \
    --alarm-name-prefix "${PROJECT_NAME}-${ENV}" \
    --query 'MetricAlarms[*].[AlarmName,StateValue,MetricName,Threshold]' \
    --output table

echo ""
echo "=== Recent CPU Metrics (Last 1 Hour) ==="
echo ""

END_TIME=$(date -u +"%Y-%m-%dT%H:%M:%S")
START_TIME=$(date -u -d '1 hour ago' +"%Y-%m-%dT%H:%M:%S")

aws cloudwatch get-metric-statistics \
    --namespace AWS/EC2 \
    --metric-name CPUUtilization \
    --dimensions Name=AutoScalingGroupName,Value=$ASG_NAME \
    --start-time $START_TIME \
    --end-time $END_TIME \
    --period 300 \
    --statistics Average \
    --query 'Datapoints[*].[Timestamp,Average]' \
    --output table \
    --output text | sort -k1

echo ""
echo "=== View in Console ==="
echo "CloudWatch Alarms: https://console.aws.amazon.com/cloudwatch/home?region=us-east-1#alarmsV2:"
echo "CloudWatch Metrics: https://console.aws.amazon.com/cloudwatch/home?region=us-east-1#metricsV2:"
