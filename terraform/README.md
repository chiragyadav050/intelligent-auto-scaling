# Terraform Infrastructure for Intelligent Auto-Scaling System

This directory contains Terraform configurations for provisioning AWS infrastructure for the Intelligent Auto-Scaling System.

## Structure

```
terraform/
├── main.tf                    # Main Terraform configuration
├── variables.tf                # Variable definitions
├── outputs.tf                 # Output values
├── terraform.tfvars.example   # Example variable values
├── README.md                  # This file
└── modules/
    ├── vpc/                   # VPC, subnets, NAT gateways
    ├── security-groups/       # Security groups for ALB and EC2
    ├── iam/                   # IAM roles and policies
    ├── alb/                   # Application Load Balancer
    └── asg/                   # Auto Scaling Group and Launch Template
```

## Prerequisites

1. **AWS CLI** installed and configured
2. **Terraform** >= 1.5.0 installed
3. **Docker** installed (for building and pushing images)
4. **AWS Account** with appropriate permissions
5. **ECR Repository** - The Terraform will create it, but you need to build and push your Docker image

## Quick Start

1. **Copy the example variables file:**
   ```bash
   cp terraform.tfvars.example terraform.tfvars
   ```

2. **Edit `terraform.tfvars` with your values:**
   - Set `aws_region`
   - Adjust instance types, ASG sizes, etc.

3. **Initialize Terraform:**
   ```bash
   terraform init
   ```

4. **Plan the deployment:**
   ```bash
   terraform plan
   ```

5. **Apply the configuration:**
   ```bash
   terraform apply
   ```

6. **Get the ALB DNS name:**
   ```bash
   terraform output alb_dns_name
   ```

## Building and Pushing Docker Image

Before deploying, you need to build and push your Docker image to ECR:

```bash
# Get ECR repository URL (after terraform apply)
ECR_REPO=$(terraform output -raw ecr_repository_url)

# Login to ECR
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $ECR_REPO

# Build image
cd ..
docker build -t intelligent-auto-scaling-app:latest .

# Tag for ECR
docker tag intelligent-auto-scaling-app:latest $ECR_REPO:latest

# Push to ECR
docker push $ECR_REPO:latest
```

## Destroying Infrastructure

```bash
terraform destroy
```

## Important Notes

- The infrastructure creates resources that incur AWS costs
- Security groups allow SSH from VPC CIDR - restrict in production
- ALB uses HTTP only - add HTTPS listener when you have SSL certificate
- ECR repository is created but you must push the Docker image manually
- CloudWatch Agent is installed and configured on EC2 instances
