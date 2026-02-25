# SNS Topic for Alarm Notifications (Optional but recommended)
resource "aws_sns_topic" "alarms" {
  name = "${var.project_name}-${var.environment}-alarms"

  tags = {
    Name = "${var.project_name}-${var.environment}-alarms"
  }
}

# CloudWatch Alarm: High CPU Utilization (Scale Up)
resource "aws_cloudwatch_metric_alarm" "cpu_high" {
  alarm_name          = "${var.project_name}-${var.environment}-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/EC2"
  period              = 300  # 5 minutes
  statistic           = "Average"
  threshold           = var.cpu_scale_up_threshold
  alarm_description   = "This metric monitors EC2 CPU utilization for scale up"
  alarm_actions       = [aws_autoscaling_policy.scale_up.arn, aws_sns_topic.alarms.arn]

  dimensions = {
    AutoScalingGroupName = var.asg_name
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-cpu-high"
  }
}

# CloudWatch Alarm: Low CPU Utilization (Scale Down)
resource "aws_cloudwatch_metric_alarm" "cpu_low" {
  alarm_name          = "${var.project_name}-${var.environment}-cpu-low"
  comparison_operator = "LessThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/EC2"
  period              = 300  # 5 minutes
  statistic           = "Average"
  threshold           = var.cpu_scale_down_threshold
  alarm_description   = "This metric monitors EC2 CPU utilization for scale down"
  alarm_actions       = [aws_autoscaling_policy.scale_down.arn, aws_sns_topic.alarms.arn]

  dimensions = {
    AutoScalingGroupName = var.asg_name
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-cpu-low"
  }
}

# CloudWatch Alarm: High Memory Utilization (Scale Up)
# Note: Memory metrics from CloudWatch Agent use instance-level dimensions
# We'll use a composite approach or aggregate at ASG level
resource "aws_cloudwatch_metric_alarm" "memory_high" {
  alarm_name          = "${var.project_name}-${var.environment}-memory-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "mem_used_percent"
  namespace           = "IntelligentAutoScaling"  # From CloudWatch Agent
  period              = 300  # 5 minutes
  statistic           = "Average"
  threshold           = var.memory_scale_up_threshold
  alarm_description   = "This metric monitors EC2 memory utilization for scale up"
  alarm_actions       = [aws_autoscaling_policy.scale_up.arn, aws_sns_topic.alarms.arn]

  # For CloudWatch Agent metrics, we use AutoScalingGroupName dimension
  # The agent automatically tags metrics with this dimension
  dimensions = {
    AutoScalingGroupName = var.asg_name
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-memory-high"
  }
}

# CloudWatch Alarm: Network In High (Scale Up)
resource "aws_cloudwatch_metric_alarm" "network_in_high" {
  alarm_name          = "${var.project_name}-${var.environment}-network-in-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "NetworkIn"
  namespace           = "AWS/EC2"
  period              = 300  # 5 minutes
  statistic           = "Average"
  threshold           = var.network_scale_up_threshold
  alarm_description   = "This metric monitors EC2 network in for scale up"
  alarm_actions       = [aws_autoscaling_policy.scale_up.arn, aws_sns_topic.alarms.arn]

  dimensions = {
    AutoScalingGroupName = var.asg_name
  }

  tags = {
    Name = "${var.project_name}-${var.environment}-network-in-high"
  }
}

# Auto Scaling Policy: Scale Up
resource "aws_autoscaling_policy" "scale_up" {
  name                   = "${var.project_name}-${var.environment}-scale-up"
  autoscaling_group_name = var.asg_name
  adjustment_type       = "ChangeInCapacity"
  scaling_adjustment    = 1  # Add 1 instance
  cooldown              = 300  # 5 minutes cooldown
  policy_type           = "SimpleScaling"
}

# Auto Scaling Policy: Scale Down
resource "aws_autoscaling_policy" "scale_down" {
  name                   = "${var.project_name}-${var.environment}-scale-down"
  autoscaling_group_name = var.asg_name
  adjustment_type       = "ChangeInCapacity"
  scaling_adjustment    = -1  # Remove 1 instance
  cooldown              = 300  # 5 minutes cooldown
  policy_type           = "SimpleScaling"
}
