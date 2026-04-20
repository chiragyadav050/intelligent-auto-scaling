terraform {
  required_version = ">= 1.5.0"
  
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Optional: Uncomment to use remote state (S3 backend)
  # backend "s3" {
  #   bucket = "your-terraform-state-bucket"
  #   key    = "intelligent-auto-scaling/terraform.tfstate"
  #   region = "us-east-1"
  # }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "Intelligent-Auto-Scaling"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

# Data sources
data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_caller_identity" "current" {}

# VPC Module
module "vpc" {
  source = "./modules/vpc"

  project_name     = var.project_name
  environment      = var.environment
  vpc_cidr         = var.vpc_cidr
  availability_zones = data.aws_availability_zones.available.names
  public_subnet_cidrs  = var.public_subnet_cidrs
  private_subnet_cidrs = var.private_subnet_cidrs
}

# Security Groups Module
module "security_groups" {
  source = "./modules/security-groups"

  project_name = var.project_name
  environment  = var.environment
  vpc_id       = module.vpc.vpc_id
  vpc_cidr     = var.vpc_cidr
}

# IAM Module
module "iam" {
  source = "./modules/iam"

  project_name = var.project_name
  environment  = var.environment
}

# Application Load Balancer Module
module "alb" {
  source = "./modules/alb"

  project_name      = var.project_name
  environment       = var.environment
  vpc_id            = module.vpc.vpc_id
  public_subnet_ids = module.vpc.public_subnet_ids
  security_group_id = module.security_groups.alb_security_group_id
  health_check_path = "/health"
}

# Auto Scaling Group Module
module "asg" {
  source = "./modules/asg"

  project_name           = var.project_name
  environment            = var.environment
  vpc_id                 = module.vpc.vpc_id
  private_subnet_ids     = module.vpc.private_subnet_ids
  security_group_id      = module.security_groups.ec2_security_group_id
  iam_instance_profile   = module.iam.ec2_instance_profile_name
  target_group_arn       = module.alb.target_group_arn
  instance_type          = var.instance_type
  min_size               = var.asg_min_size
  max_size               = var.asg_max_size
  desired_capacity       = var.asg_desired_capacity
  docker_image_tag       = var.docker_image_tag
  aws_region             = var.aws_region
  aws_account_id         = data.aws_caller_identity.current.account_id
}

# Monitoring Module (Phase 3)
module "monitoring" {
  source = "./modules/monitoring"

  project_name              = var.project_name
  environment               = var.environment
  asg_name                  = module.asg.asg_name
  cpu_scale_up_threshold    = var.cpu_scale_up_threshold
  cpu_scale_down_threshold  = var.cpu_scale_down_threshold
  memory_scale_up_threshold = var.memory_scale_up_threshold
  network_scale_up_threshold = var.network_scale_up_threshold
}

# S3 Module (Phase 4)
module "s3" {
  source = "./modules/s3"

  project_name = var.project_name
  environment  = var.environment
}
