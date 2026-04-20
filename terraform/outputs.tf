output "vpc_id" {
  description = "VPC ID"
  value       = module.vpc.vpc_id
}

output "public_subnet_ids" {
  description = "Public subnet IDs"
  value       = module.vpc.public_subnet_ids
}

output "private_subnet_ids" {
  description = "Private subnet IDs"
  value       = module.vpc.private_subnet_ids
}

output "alb_dns_name" {
  description = "DNS name of the Application Load Balancer"
  value       = module.alb.alb_dns_name
}

output "alb_arn" {
  description = "ARN of the Application Load Balancer"
  value       = module.alb.alb_arn
}

output "target_group_arn" {
  description = "ARN of the target group"
  value       = module.alb.target_group_arn
}

output "asg_id" {
  description = "Auto Scaling Group ID"
  value       = module.asg.asg_id
}

output "asg_arn" {
  description = "Auto Scaling Group ARN"
  value       = module.asg.asg_arn
}

output "ec2_instance_profile_name" {
  description = "IAM instance profile name for EC2 instances"
  value       = module.iam.ec2_instance_profile_name
}

output "alb_security_group_id" {
  description = "Security group ID for ALB"
  value       = module.security_groups.alb_security_group_id
}

output "ec2_security_group_id" {
  description = "Security group ID for EC2 instances"
  value       = module.security_groups.ec2_security_group_id
}

output "ecr_repository_url" {
  description = "ECR repository URL for Docker images"
  value       = module.asg.ecr_repository_url
}

# Monitoring Outputs (Phase 3)
output "sns_topic_arn" {
  description = "SNS topic ARN for alarm notifications"
  value       = module.monitoring.sns_topic_arn
}

output "cpu_high_alarm_arn" {
  description = "CloudWatch alarm ARN for high CPU"
  value       = module.monitoring.cpu_high_alarm_arn
}

output "cpu_low_alarm_arn" {
  description = "CloudWatch alarm ARN for low CPU"
  value       = module.monitoring.cpu_low_alarm_arn
}

output "scale_up_policy_arn" {
  description = "Auto Scaling policy ARN for scale up"
  value       = module.monitoring.scale_up_policy_arn
}

output "scale_down_policy_arn" {
  description = "Auto Scaling policy ARN for scale down"
  value       = module.monitoring.scale_down_policy_arn
}

# S3 Outputs (Phase 4)
output "s3_bucket_name" {
  description = "S3 bucket name for metrics storage"
  value       = module.s3.bucket_name
}

output "s3_bucket_arn" {
  description = "S3 bucket ARN for metrics storage"
  value       = module.s3.bucket_arn
}
