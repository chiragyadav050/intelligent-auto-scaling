output "ec2_role_arn" {
  description = "IAM role ARN for EC2 instances"
  value       = aws_iam_role.ec2.arn
}

output "ec2_role_name" {
  description = "IAM role name for EC2 instances"
  value       = aws_iam_role.ec2.name
}

output "ec2_instance_profile_name" {
  description = "IAM instance profile name for EC2 instances"
  value       = aws_iam_instance_profile.ec2.name
}

output "ec2_instance_profile_arn" {
  description = "IAM instance profile ARN for EC2 instances"
  value       = aws_iam_instance_profile.ec2.arn
}
