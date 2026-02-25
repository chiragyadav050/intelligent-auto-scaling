variable "project_name" {
  description = "Project name for resource naming"
  type        = string
}

variable "environment" {
  description = "Environment name"
  type        = string
}

variable "asg_name" {
  description = "Auto Scaling Group name"
  type        = string
}

variable "cpu_scale_up_threshold" {
  description = "CPU threshold percentage to trigger scale up"
  type        = number
  default     = 70
}

variable "cpu_scale_down_threshold" {
  description = "CPU threshold percentage to trigger scale down"
  type        = number
  default     = 30
}

variable "memory_scale_up_threshold" {
  description = "Memory threshold percentage to trigger scale up"
  type        = number
  default     = 80
}

variable "network_scale_up_threshold" {
  description = "Network In threshold (bytes) to trigger scale up"
  type        = number
  default     = 100000000  # 100 MB
}
