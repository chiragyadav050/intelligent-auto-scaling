Phase 3 – Monitoring and Auto-Scaling Summary
==============================================

High-level goal
---------------
Phase 3 implements comprehensive monitoring and automatic scaling capabilities for the Intelligent Auto-Scaling System. We configure CloudWatch alarms to monitor CPU, memory, and network metrics, and create Auto Scaling policies that automatically adjust the number of EC2 instances based on these metrics. The system scales up when CPU exceeds 70% and scales down when CPU drops below 30%, ensuring optimal performance while controlling costs.

Architecture overview
---------------------
Phase 3 adds monitoring and scaling intelligence to the infrastructure:

1. **CloudWatch Alarms**
   - CPU High Alarm: Triggers when average CPU > 70% for 2 consecutive periods
   - CPU Low Alarm: Triggers when average CPU < 30% for 2 consecutive periods
   - Memory High Alarm: Triggers when memory > 80% for 2 consecutive periods
   - Network High Alarm: Triggers when network in > 100 MB for 2 consecutive periods

2. **Auto Scaling Policies**
   - Scale Up Policy: Adds 1 instance when triggered
   - Scale Down Policy: Removes 1 instance when triggered
   - Cooldown Period: 5 minutes between scaling actions

3. **SNS Topic**
   - Notification topic for alarm events
   - Can be subscribed to for email/SMS alerts

4. **Metric Sources**
   - AWS/EC2 namespace: CPU and Network metrics (automatic)
   - IntelligentAutoScaling namespace: Memory metrics (from CloudWatch Agent)

Terraform module structure
--------------------------
Phase 3 adds a new monitoring module:

```
terraform/
├── main.tf                    # Updated to include monitoring module
├── variables.tf                # Added monitoring configuration variables
├── outputs.tf                 # Added monitoring outputs
└── modules/
    └── monitoring/            # NEW: Monitoring and scaling module
        ├── main.tf            # CloudWatch alarms and ASG policies
        ├── variables.tf       # Monitoring thresholds
        └── outputs.tf         # Alarm and policy ARNs
```

Detailed component breakdown
-----------------------------

1. CloudWatch Alarms (modules/monitoring/main.tf)
   -------------------------------------------------
   **Purpose**: Monitor key metrics and trigger scaling actions

   **CPU High Alarm**:
   - Metric: CPUUtilization (AWS/EC2 namespace)
   - Threshold: 70% (configurable)
   - Evaluation Periods: 2 (alarm triggers after 2 consecutive periods)
   - Period: 300 seconds (5 minutes)
   - Statistic: Average
   - Action: Triggers scale-up policy and SNS notification

   **CPU Low Alarm**:
   - Metric: CPUUtilization (AWS/EC2 namespace)
   - Threshold: 30% (configurable)
   - Evaluation Periods: 2
   - Period: 300 seconds (5 minutes)
   - Statistic: Average
   - Action: Triggers scale-down policy and SNS notification

   **Memory High Alarm**:
   - Metric: mem_used_percent (IntelligentAutoScaling namespace)
   - Threshold: 80% (configurable)
   - Evaluation Periods: 2
   - Period: 300 seconds (5 minutes)
   - Statistic: Average
   - Action: Triggers scale-up policy and SNS notification
   - Note: Requires CloudWatch Agent (already installed in Phase 2)

   **Network In High Alarm**:
   - Metric: NetworkIn (AWS/EC2 namespace)
   - Threshold: 100 MB (100,000,000 bytes, configurable)
   - Evaluation Periods: 2
   - Period: 300 seconds (5 minutes)
   - Statistic: Average
   - Action: Triggers scale-up policy and SNS notification

   **Why These Metrics**:
   - CPU: Primary indicator of compute load
   - Memory: Prevents out-of-memory situations
   - Network: Indicates traffic volume and potential bottlenecks

2. Auto Scaling Policies (modules/monitoring/main.tf)
   ---------------------------------------------------
   **Purpose**: Define how the ASG responds to alarm triggers

   **Scale Up Policy**:
   - Type: SimpleScaling
   - Adjustment Type: ChangeInCapacity
   - Scaling Adjustment: +1 (adds 1 instance)
   - Cooldown: 300 seconds (5 minutes)
   - Triggered by: CPU High, Memory High, Network High alarms

   **Scale Down Policy**:
   - Type: SimpleScaling
   - Adjustment Type: ChangeInCapacity
   - Scaling Adjustment: -1 (removes 1 instance)
   - Cooldown: 300 seconds (5 minutes)
   - Triggered by: CPU Low alarm

   **Cooldown Period**:
   - Prevents rapid scaling oscillations
   - 5 minutes between scaling actions
   - Allows metrics to stabilize after scaling

3. SNS Topic (modules/monitoring/main.tf)
   ---------------------------------------
   **Purpose**: Centralized notification system for alarms

   **SNS Topic**:
   - Name: {project}-{environment}-alarms
   - Subscribers: Can be added for email/SMS notifications
   - Actions: All alarms send notifications to this topic

   **Why SNS**:
   - Single point for alarm notifications
   - Can subscribe multiple endpoints (email, SMS, Lambda, etc.)
   - Decouples alarms from notification delivery

Configuration variables
------------------------
All monitoring thresholds are configurable via `terraform.tfvars`:

- **cpu_scale_up_threshold**: CPU % to trigger scale up (default: 70)
- **cpu_scale_down_threshold**: CPU % to trigger scale down (default: 30)
- **memory_scale_up_threshold**: Memory % to trigger scale up (default: 80)
- **network_scale_up_threshold**: Network In bytes to trigger scale up (default: 100000000)

Deployment workflow
-------------------
1. **Update Terraform Configuration**:
   ```bash
   cd terraform
   
   # Update terraform.tfvars with monitoring thresholds (optional)
   # Defaults are already set: CPU 70%/30%, Memory 80%, Network 100MB
   
   # Initialize (if not already done)
   terraform init
   
   # Review changes
   terraform plan
   
   # Apply monitoring module
   terraform apply
   ```

2. **Verify Deployment**:
   ```bash
   # Check CloudWatch alarms
   aws cloudwatch describe-alarms \
     --alarm-name-prefix "intelligent-auto-scaling-dev"
   
   # Check Auto Scaling policies
   aws autoscaling describe-policies \
     --auto-scaling-group-name $(terraform output -raw asg_name)
   ```

3. **Test Scaling**:
   ```bash
   # Use the test script
   chmod +x ../scripts/test_scaling.sh
   ../scripts/test_scaling.sh
   ```

How auto-scaling works
----------------------
1. **Metric Collection**:
   - CloudWatch automatically collects CPU and Network metrics from EC2
   - CloudWatch Agent (installed in Phase 2) collects Memory metrics
   - Metrics are aggregated every 5 minutes

2. **Alarm Evaluation**:
   - CloudWatch evaluates alarms every 5 minutes
   - If threshold is exceeded for 2 consecutive periods (10 minutes), alarm triggers
   - Alarm state changes to "ALARM"

3. **Scaling Action**:
   - Alarm triggers the associated Auto Scaling policy
   - ASG adds or removes instances based on policy
   - New instances go through launch process (Docker pull, container start)
   - Instances register with ALB target group

4. **Cooldown Period**:
   - After scaling action, 5-minute cooldown prevents rapid oscillations
   - During cooldown, alarms still evaluate but don't trigger new actions

5. **Health Checks**:
   - ALB health checks verify new instances are healthy
   - Unhealthy instances are replaced automatically
   - Only healthy instances receive traffic

Testing auto-scaling
--------------------
1. **Generate Load**:
   ```bash
   # Get ALB DNS
   ALB_DNS=$(cd terraform && terraform output -raw alb_dns_name)
   
   # Generate CPU load
   curl -X POST "http://$ALB_DNS/load" \
     -H "Content-Type: application/json" \
     -d '{"duration_seconds": 300, "workers": 8}'
   ```

2. **Monitor Scaling**:
   ```bash
   # Watch ASG instance count
   watch -n 30 'aws autoscaling describe-auto-scaling-groups \
     --auto-scaling-group-names $(cd terraform && terraform output -raw asg_name) \
     --query "AutoScalingGroups[0].[DesiredCapacity,Instances[*].InstanceId]" \
     --output table'
   ```

3. **Check CloudWatch**:
   - Navigate to CloudWatch Console
   - View alarms: Should see CPU High alarm in ALARM state
   - View metrics: CPUUtilization should show spike
   - View ASG activity: Should see scaling activity

4. **Verify Scale Down**:
   - Stop generating load
   - Wait 10-15 minutes
   - CPU should drop below 30%
   - CPU Low alarm should trigger
   - ASG should scale down

Monitoring best practices
-------------------------
1. **Threshold Tuning**:
   - Start with defaults (70%/30%)
   - Monitor for false positives/negatives
   - Adjust based on application behavior
   - Consider different thresholds for different times of day

2. **Cooldown Periods**:
   - 5 minutes is a good starting point
   - Too short: Risk of oscillations
   - Too long: Slow response to traffic spikes

3. **Multiple Metrics**:
   - Don't rely solely on CPU
   - Monitor memory, network, and application metrics
   - Use composite alarms for complex conditions

4. **Alerting**:
   - Subscribe to SNS topic for email/SMS
   - Set up CloudWatch dashboards
   - Monitor scaling activities

5. **Cost Optimization**:
   - Set appropriate min/max limits
   - Use scheduled scaling for predictable patterns
   - Monitor costs in Cost Explorer

Integration with Phase 2
-------------------------
Phase 3 builds on Phase 2 infrastructure:

1. **CloudWatch Agent**: Already installed and configured in Phase 2
2. **ASG**: Uses the ASG created in Phase 2
3. **IAM Permissions**: EC2 instances already have CloudWatch permissions
4. **Metrics**: Leverages existing metric collection

The monitoring module seamlessly integrates with existing infrastructure.

Troubleshooting
---------------
1. **Alarms not triggering**:
   - Verify metrics are being collected: Check CloudWatch Metrics
   - Check alarm configuration: Thresholds, evaluation periods
   - Verify ASG policies are attached to alarms
   - Check IAM permissions for CloudWatch

2. **Scaling not happening**:
   - Verify alarm is in ALARM state
   - Check ASG min/max limits (might be at limit)
   - Verify scaling policies are attached to ASG
   - Check ASG activity history for errors

3. **Rapid oscillations**:
   - Increase cooldown period
   - Adjust thresholds (wider gap between scale up/down)
   - Use step scaling instead of simple scaling

4. **Memory alarm not working**:
   - Verify CloudWatch Agent is running: `sudo systemctl status amazon-cloudwatch-agent`
   - Check agent configuration: `/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json`
   - Verify metrics in IntelligentAutoScaling namespace

5. **Metrics not appearing**:
   - Wait 5-10 minutes for metrics to appear (CloudWatch aggregation delay)
   - Verify instance is running and healthy
   - Check CloudWatch Agent logs

CLI commands reference
---------------------
```bash
# View all alarms
aws cloudwatch describe-alarms --alarm-name-prefix "intelligent-auto-scaling-dev"

# Get alarm state
aws cloudwatch describe-alarms \
  --alarm-names "intelligent-auto-scaling-dev-cpu-high" \
  --query 'MetricAlarms[0].[AlarmName,StateValue,StateReason]'

# View ASG policies
aws autoscaling describe-policies \
  --auto-scaling-group-name "intelligent-auto-scaling-dev-asg"

# View scaling activities
aws autoscaling describe-scaling-activities \
  --auto-scaling-group-name "intelligent-auto-scaling-dev-asg" \
  --max-records 10

# Get CPU metrics
aws cloudwatch get-metric-statistics \
  --namespace AWS/EC2 \
  --metric-name CPUUtilization \
  --dimensions Name=AutoScalingGroupName,Value=intelligent-auto-scaling-dev-asg \
  --start-time $(date -u -d '1 hour ago' +"%Y-%m-%dT%H:%M:%S") \
  --end-time $(date -u +"%Y-%m-%dT%H:%M:%S") \
  --period 300 \
  --statistics Average

# Subscribe to SNS topic (email)
aws sns subscribe \
  --topic-arn $(cd terraform && terraform output -raw sns_topic_arn) \
  --protocol email \
  --notification-endpoint your-email@example.com
```

Preparation for Phase 4
------------------------
Phase 3 sets the foundation for Phase 4 (Data Collection):

1. **Metrics Collection**: CloudWatch is collecting all necessary metrics
2. **Metric Export**: Can export metrics to S3 for ML training
3. **Scaling Patterns**: Historical scaling data available for analysis
4. **Baseline Established**: Current thresholds provide baseline for ML predictions

Next steps (Phase 4)
--------------------
After Phase 3 is deployed and tested:
1. Export CloudWatch metrics to S3
2. Build Python scripts to fetch and preprocess metrics
3. Create training dataset for ML model
4. Train prediction model (regression, then LSTM)
5. Implement intelligent scaling engine (Phase 6)

Best practices implemented
--------------------------
1. **Multiple Metrics**: CPU, Memory, and Network monitoring
2. **Appropriate Thresholds**: 70% scale up, 30% scale down (industry standard)
3. **Cooldown Periods**: Prevents scaling oscillations
4. **SNS Integration**: Centralized notification system
5. **Configurable**: All thresholds can be adjusted via variables
6. **Modular Design**: Monitoring is separate module, easy to maintain
7. **Documentation**: Comprehensive scripts and documentation

Deployment checklist
--------------------
Before deploying Phase 3:
- [ ] Phase 2 infrastructure is deployed and working
- [ ] ASG has at least 1 healthy instance
- [ ] CloudWatch Agent is running on instances
- [ ] Terraform variables configured (or using defaults)

After deploying Phase 3:
- [ ] CloudWatch alarms created successfully
- [ ] Auto Scaling policies attached to ASG
- [ ] SNS topic created
- [ ] Test scaling by generating load
- [ ] Verify scale up and scale down work correctly
- [ ] Subscribe to SNS topic for notifications (optional)
