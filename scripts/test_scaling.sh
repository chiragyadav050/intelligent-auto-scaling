#!/bin/bash
# Script to test auto-scaling by generating load

set -e

echo "=== Auto-Scaling Test Script ==="
echo ""

# Get ALB DNS name from Terraform
cd terraform
ALB_DNS=$(terraform output -raw alb_dns_name)
cd ..

echo "ALB DNS: $ALB_DNS"
echo ""

# Function to check current instance count
check_instances() {
    echo "Current ASG instance count:"
    cd terraform
    ASG_NAME=$(terraform output -raw asg_name)
    aws autoscaling describe-auto-scaling-groups \
        --auto-scaling-group-names $ASG_NAME \
        --query 'AutoScalingGroups[0].[DesiredCapacity,MinSize,MaxSize,Instances[*].InstanceId]' \
        --output table
    cd ..
    echo ""
}

# Function to generate load
generate_load() {
    echo "Generating CPU load for $1 seconds with $2 workers..."
    curl -X POST "http://$ALB_DNS/load" \
        -H "Content-Type: application/json" \
        -d "{\"duration_seconds\": $1, \"workers\": $2}" \
        -w "\nHTTP Status: %{http_code}\n" \
        -s
    echo ""
}

echo "=== Initial State ==="
check_instances

echo "=== Generating Load to Trigger Scale Up ==="
echo "This will generate CPU load to push CPU above 70% threshold"
echo ""

# Generate sustained load
for i in {1..5}; do
    echo "Load cycle $i/5..."
    generate_load 60 8  # 60 seconds, 8 workers
    sleep 10
done

echo ""
echo "=== Waiting for Scaling Activity (30 seconds) ==="
sleep 30

echo ""
echo "=== Final State ==="
check_instances

echo ""
echo "=== Checking CloudWatch Alarms ==="
cd terraform
PROJECT_NAME=$(terraform output -raw project_name 2>/dev/null || echo "intelligent-auto-scaling")
ENV=$(terraform output -raw environment 2>/dev/null || echo "dev")
cd ..

echo "CPU High Alarm:"
aws cloudwatch describe-alarms \
    --alarm-names "${PROJECT_NAME}-${ENV}-cpu-high" \
    --query 'MetricAlarms[0].[AlarmName,StateValue,StateReason]' \
    --output table

echo ""
echo "CPU Low Alarm:"
aws cloudwatch describe-alarms \
    --alarm-names "${PROJECT_NAME}-${ENV}-cpu-low" \
    --query 'MetricAlarms[0].[AlarmName,StateValue,StateReason]' \
    --output table

echo ""
echo "=== Test Complete ==="
echo "Monitor CloudWatch Console for scaling activities:"
echo "https://console.aws.amazon.com/cloudwatch/home?region=us-east-1#alarmsV2:"
