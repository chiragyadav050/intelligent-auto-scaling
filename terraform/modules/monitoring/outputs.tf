output "sns_topic_arn" {
  description = "SNS topic ARN for alarm notifications"
  value       = aws_sns_topic.alarms.arn
}

output "cpu_high_alarm_arn" {
  description = "CloudWatch alarm ARN for high CPU"
  value       = aws_cloudwatch_metric_alarm.cpu_high.arn
}

output "cpu_low_alarm_arn" {
  description = "CloudWatch alarm ARN for low CPU"
  value       = aws_cloudwatch_metric_alarm.cpu_low.arn
}

output "scale_up_policy_arn" {
  description = "Auto Scaling policy ARN for scale up"
  value       = aws_autoscaling_policy.scale_up.arn
}

output "scale_down_policy_arn" {
  description = "Auto Scaling policy ARN for scale down"
  value       = aws_autoscaling_policy.scale_down.arn
}
