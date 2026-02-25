Phase 2 – Infrastructure Setup Summary
======================================

High-level goal
---------------
Phase 2 provisions the complete AWS infrastructure foundation for the Intelligent Auto-Scaling System. We use Infrastructure as Code (IaC) with Terraform to create a modular, production-ready architecture that includes: a VPC with public and private subnets, security groups, IAM roles, an Application Load Balancer (ALB), and an Auto Scaling Group (ASG) that automatically deploys our Flask application from Phase 1.

Architecture overview
---------------------
The infrastructure follows AWS best practices for high availability and security:

1. **Network Layer (VPC Module)**
   - VPC with public and private subnets across multiple availability zones
   - Internet Gateway for public internet access
   - NAT Gateways for private subnet outbound internet access
   - Route tables and associations for proper traffic routing

2. **Security Layer (Security Groups Module)**
   - ALB Security Group: Allows HTTP (80) and HTTPS (443) from internet
   - EC2 Security Group: Allows HTTP (8000) from ALB only, SSH (22) from VPC CIDR
   - Follows principle of least privilege

3. **Identity and Access Management (IAM Module)**
   - EC2 IAM Role with policies for:
     * CloudWatch Agent (metrics and logs)
     * S3 access (for metrics export in Phase 4)
     * Systems Manager (for secure access)
   - IAM Instance Profile attached to EC2 instances

4. **Load Balancing Layer (ALB Module)**
   - Application Load Balancer in public subnets
   - Target Group configured to health check on /health endpoint
   - HTTP listener (HTTPS can be added with SSL certificate)
   - Cross-zone load balancing enabled

5. **Compute Layer (ASG Module)**
   - Auto Scaling Group in private subnets
   - Launch Template with:
     * Amazon Linux 2023 AMI
     * User data script that installs Docker, CloudWatch Agent, and runs the app
     * Security groups and IAM instance profile
   - ECR repository for storing Docker images
   - Configurable min/max/desired capacity (configured for Free Tier)

Terraform module structure
--------------------------
The infrastructure is organized into reusable, modular Terraform modules:

```
terraform/
├── main.tf                    # Root module - orchestrates all sub-modules
├── variables.tf                # Root-level variable definitions
├── outputs.tf                 # Root-level outputs (ALB DNS, ASG ID, etc.)
├── terraform.tfvars           # Configuration values (customize for your environment)
├── terraform.tfvars.example   # Example configuration values
├── README.md                  # Deployment instructions
└── modules/
    ├── vpc/                   # Network infrastructure
    │   ├── main.tf
    │   ├── variables.tf
    │   └── outputs.tf
    ├── security-groups/       # Security group rules
    │   ├── main.tf
    │   ├── variables.tf
    │   └── outputs.tf
    ├── iam/                   # IAM roles and policies
    │   ├── main.tf
    │   ├── variables.tf
    │   └── outputs.tf
    ├── alb/                   # Load balancer and target group
    │   ├── main.tf
    │   ├── variables.tf
    │   └── outputs.tf
    └── asg/                   # Auto Scaling Group and launch configuration
        ├── main.tf
        ├── user_data.sh       # EC2 bootstrap script
        ├── variables.tf
        └── outputs.tf
```

This modular approach provides:
- **Reusability**: Modules can be reused across environments (dev, staging, prod)
- **Maintainability**: Changes to one component don't affect others
- **Testability**: Each module can be tested independently
- **Clarity**: Clear separation of concerns

Detailed component breakdown
-----------------------------

1. VPC Module (modules/vpc/)
   --------------------------
   **Purpose**: Creates isolated network environment

   **Resources Created**:
   - VPC with DNS support enabled
   - 2 Public subnets (one per availability zone)
   - 2 Private subnets (one per availability zone)
   - Internet Gateway for public subnet internet access
   - NAT Gateways (one per availability zone) for private subnet outbound access
   - Route tables and associations

   **Why This Design**:
   - Public subnets host the ALB (needs internet access)
   - Private subnets host EC2 instances (more secure, no direct internet exposure)
   - NAT Gateways allow EC2 instances to pull Docker images from ECR and send metrics to CloudWatch
   - Multi-AZ deployment ensures high availability

2. Security Groups Module (modules/security-groups/)
   -------------------------------------------------
   **Purpose**: Defines network-level firewall rules

   **ALB Security Group**:
   - Ingress: HTTP (80) and HTTPS (443) from 0.0.0.0/0 (internet)
   - Egress: All traffic (to reach EC2 instances)

   **EC2 Security Group**:
   - Ingress: HTTP (8000) only from ALB security group (not directly from internet)
   - Ingress: SSH (22) from VPC CIDR (for debugging - should be restricted in production)
   - Egress: All traffic (for CloudWatch, S3, ECR access)

   **Security Best Practices**:
   - EC2 instances are not directly accessible from internet
   - Only ALB can reach EC2 instances on port 8000
   - Principle of least privilege applied

3. IAM Module (modules/iam/)
   ---------------------------
   **Purpose**: Defines permissions for EC2 instances

   **Resources Created**:
   - IAM Role for EC2 instances
   - IAM Policies:
     * CloudWatch Agent Policy: Allows PutMetricData, PutLogEvents, etc.
     * S3 Access Policy: Allows PutObject, GetObject for metrics bucket (Phase 4)
   - IAM Instance Profile (attached to EC2 instances)

   **Why These Permissions**:
   - CloudWatch Agent needs to send metrics and logs
   - S3 access needed for exporting metrics in Phase 4
   - Systems Manager access enables secure remote access without SSH keys

4. ALB Module (modules/alb/)
   --------------------------
   **Purpose**: Distributes incoming traffic across healthy EC2 instances

   **Resources Created**:
   - Application Load Balancer (internet-facing, in public subnets)
   - Target Group (listens on port 8000, health checks /health endpoint)
   - HTTP Listener (port 80, forwards to target group)
   - Optional: HTTPS Listener (commented out, can be enabled with SSL certificate)

   **Health Check Configuration**:
   - Path: /health
   - Protocol: HTTP
   - Interval: 30 seconds
   - Healthy threshold: 2 consecutive successes
   - Unhealthy threshold: 3 consecutive failures
   - Timeout: 5 seconds

   **Benefits**:
   - Automatic traffic distribution
   - Health-based routing (only healthy instances receive traffic)
   - Single DNS endpoint for clients
   - SSL termination capability (when HTTPS is configured)

5. ASG Module (modules/asg/)
   --------------------------
   **Purpose**: Automatically manages EC2 instance capacity

   **Resources Created**:
   - ECR Repository (for storing Docker images)
   - Launch Template (defines EC2 instance configuration)
   - Auto Scaling Group (manages instance lifecycle)

   **Launch Template Configuration**:
   - AMI: Amazon Linux 2023 (latest)
   - Instance type: Configurable (default: t3.micro for Free Tier)
   - Security groups: EC2 security group
   - IAM instance profile: Attached for CloudWatch/S3 access
   - User data script: Installs Docker, CloudWatch Agent, pulls and runs container

   **User Data Script (user_data.sh) Details**:
   The script runs automatically when an EC2 instance launches:
   1. Updates system packages
   2. Installs Docker
   3. Installs AWS CLI v2
   4. Installs and configures CloudWatch Agent
   5. Logs into ECR
   6. Pulls Docker image
   7. Runs container on port 8000

   **Auto Scaling Group Configuration**:
   - Min size: 1 instance (Free Tier friendly)
   - Max size: 2 instances (configurable, Free Tier allows 750 hours/month)
   - Desired capacity: 1 instance (initial)
   - Health check type: ELB (uses ALB health checks)
   - Health check grace period: 300 seconds (time for app to start)
   - Instance refresh: Rolling update strategy

   **Why This Design**:
   - ECR stores Docker images securely
   - Launch Template ensures consistent instance configuration
   - ASG automatically replaces unhealthy instances
   - Multi-AZ deployment across private subnets
   - Configured for AWS Free Tier (t3.micro instances)

Deployment workflow
-------------------
1. **Prerequisites Setup**:
   - AWS CLI configured with credentials
   - Terraform installed (>= 1.5.0)
   - Docker installed locally
   - Required IAM permissions (EC2, IAM, ECR, ALB, ASG, CloudWatch, S3)

2. **Terraform Configuration**:
   ```bash
   cd terraform
   cp terraform.tfvars.example terraform.tfvars
   # Edit terraform.tfvars with your values
   terraform init
   terraform plan
   terraform apply
   ```

3. **Docker Image Build and Push**:
   After infrastructure is created:
   ```bash
   # Get ECR repository URL
   cd terraform
   ECR_REPO=$(terraform output -raw ecr_repository_url)
   
   # Login to ECR
   aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin $ECR_REPO
   
   # Build image (from project root)
   cd ..
   docker build -t intelligent-auto-scaling-app:latest .
   
   # Tag for ECR
   docker tag intelligent-auto-scaling-app:latest $ECR_REPO:latest
   
   # Push to ECR
   docker push $ECR_REPO:latest
   ```

4. **Instance Launch**:
   - ASG automatically launches instances
   - User data script installs Docker and runs container
   - Instances register with ALB target group
   - Health checks verify instances are healthy

5. **Access Application**:
   ```bash
   cd terraform
   ALB_DNS=$(terraform output -raw alb_dns_name)
   curl http://$ALB_DNS/health
   ```

Key configuration variables
----------------------------
All variables are defined in `terraform/variables.tf` and can be customized in `terraform.tfvars`:

- **aws_region**: AWS region (default: us-east-1)
- **environment**: Environment name (dev, staging, prod)
- **vpc_cidr**: VPC CIDR block (default: 10.0.0.0/16)
- **public_subnet_cidrs**: Public subnet CIDRs (default: 10.0.1.0/24, 10.0.2.0/24)
- **private_subnet_cidrs**: Private subnet CIDRs (default: 10.0.10.0/24, 10.0.20.0/24)
- **instance_type**: EC2 instance type (default: t3.micro for Free Tier)
- **asg_min_size**: Minimum instances (default: 1 for Free Tier)
- **asg_max_size**: Maximum instances (default: 2 for Free Tier)
- **asg_desired_capacity**: Initial desired instances (default: 1)
- **docker_image_tag**: Docker image tag (default: latest)

Free Tier considerations
-------------------------
The infrastructure is configured to work within AWS Free Tier limits:

- **EC2 Instances**: t3.micro (Free Tier eligible)
- **Free Tier Allowance**: 750 hours/month of t3.micro instances
- **Current Configuration**: 1 instance = ~750 hours/month (fits within Free Tier)
- **Note**: NAT Gateways and ALB are NOT Free Tier (costs apply)

Security considerations
-----------------------
1. **Network Isolation**:
   - EC2 instances in private subnets (no direct internet access)
   - Only ALB in public subnets

2. **Security Groups**:
   - EC2 instances only accept traffic from ALB
   - SSH access restricted to VPC CIDR (should be further restricted in production)

3. **IAM Least Privilege**:
   - EC2 instances only have permissions they need (CloudWatch, S3)
   - No overly permissive policies

4. **HTTPS Ready**:
   - ALB supports HTTPS listener (commented out, ready to enable with SSL certificate)

5. **ECR Image Security**:
   - ECR repository with image scanning enabled
   - Private repository (not publicly accessible)

Cost optimization features
--------------------------
1. **NAT Gateway Placement**:
   - One NAT Gateway per AZ (can be consolidated to single NAT in dev environments)
   - NAT Gateways cost ~$0.045/hour each (~$32/month per NAT)

2. **Instance Sizing**:
   - Configurable instance types (t3.micro for Free Tier)
   - ASG min/max limits prevent over-provisioning

3. **Auto Scaling**:
   - ASG automatically scales down during low traffic (will be enhanced in Phase 3)

4. **Resource Tagging**:
   - All resources tagged for cost tracking and management

5. **Cost Awareness**:
   - Destroy infrastructure when not testing: `terraform destroy`
   - Monitor costs in AWS Cost Explorer

Monitoring and observability (preparation for Phase 3)
-------------------------------------------------------
1. **CloudWatch Agent**:
   - Installed and configured on all EC2 instances
   - Collects CPU, memory, disk, network metrics
   - Sends logs to CloudWatch Logs

2. **ALB Metrics**:
   - Automatic CloudWatch metrics (request count, latency, error rates)
   - Target group health metrics

3. **ASG Metrics**:
   - Automatic CloudWatch metrics (desired, min, max capacity)
   - Instance lifecycle events

Testing and validation
----------------------
After deployment, validate the infrastructure:

1. **Check ALB Health**:
   ```bash
   cd terraform
   curl http://$(terraform output -raw alb_dns_name)/health
   # Should return: {"status": "healthy"}
   ```

2. **Check Application**:
   ```bash
   curl http://$(terraform output -raw alb_dns_name)/
   # Should return app status JSON
   ```

3. **Check ASG Instances**:
   ```bash
   aws autoscaling describe-auto-scaling-groups \
     --auto-scaling-group-names $(cd terraform && terraform output -raw asg_name) \
     --query 'AutoScalingGroups[0].Instances[*].[InstanceId,HealthStatus,LifecycleState]' \
     --output table
   ```

4. **Check Target Group Health**:
   ```bash
   aws elbv2 describe-target-health \
     --target-group-arn $(cd terraform && terraform output -raw target_group_arn)
   ```

5. **View CloudWatch Metrics**:
   - Navigate to CloudWatch Console
   - View metrics under "IntelligentAutoScaling" namespace
   - Check ALB and ASG metrics

Troubleshooting common issues
------------------------------
1. **Instances not registering with ALB**:
   - Check security group rules (EC2 must allow port 8000 from ALB)
   - Verify user data script completed successfully
   - Check CloudWatch Logs: /aws/ec2/intelligent-auto-scaling/user-data

2. **Health checks failing**:
   - Verify Docker container is running: `docker ps` (via SSM Session Manager)
   - Check application logs
   - Verify /health endpoint responds

3. **ECR authentication errors**:
   - Verify IAM role has ECR permissions (should be automatic via instance profile)
   - Check user data script ECR login step
   - Ensure Docker image was pushed to ECR

4. **CloudWatch Agent not sending metrics**:
   - Verify IAM permissions for CloudWatch
   - Check agent status: `sudo systemctl status amazon-cloudwatch-agent`
   - Review agent logs: `/opt/aws/amazon-cloudwatch-agent/logs/amazon-cloudwatch-agent.log`

5. **Free Tier instance type errors**:
   - Ensure instance_type is set to t3.micro or t2.micro
   - Check Free Tier eligibility: `aws ec2 describe-instance-types --filters "Name=free-tier-eligible,Values=true"`

Integration with Phase 1
-------------------------
Phase 2 infrastructure is designed to seamlessly run the Phase 1 Flask application:

1. **Docker Image**: Uses the Dockerfile from Phase 1
2. **Health Endpoint**: ALB health checks use /health endpoint from Phase 1
3. **Port Configuration**: Application runs on port 8000 as defined in Phase 1
4. **Environment Variables**: Can be passed via user data script or Systems Manager Parameter Store

Preparation for Phase 3
------------------------
Phase 2 sets the foundation for Phase 3 (Monitoring):

1. **CloudWatch Agent**: Already installed and configured
2. **IAM Permissions**: EC2 instances can send metrics to CloudWatch
3. **ALB Metrics**: Automatic metrics collection enabled
4. **ASG Metrics**: Ready for scaling policy attachment

The infrastructure is ready for:
- CloudWatch alarms (CPU, memory thresholds)
- Scaling policies (scale up at 70%, scale down at 30%)
- Metric collection and export to S3 (Phase 4)

Best practices implemented
--------------------------
1. **Infrastructure as Code**: All infrastructure defined in Terraform
2. **Modular Design**: Reusable, maintainable modules
3. **High Availability**: Multi-AZ deployment
4. **Security**: Private subnets, least privilege IAM, security groups
5. **Observability**: CloudWatch Agent pre-installed
6. **Scalability**: Auto Scaling Group ready for dynamic scaling
7. **Cost Awareness**: Configurable instance types and sizes, Free Tier compatible
8. **Documentation**: Comprehensive README and inline comments

Deployment checklist
--------------------
Before deploying, ensure:
- [ ] AWS CLI configured with credentials
- [ ] Terraform installed (>= 1.5.0)
- [ ] Docker installed locally
- [ ] Required IAM permissions attached to your user
- [ ] terraform.tfvars configured with your values
- [ ] Free Tier considerations understood (costs for NAT/ALB)

After deployment:
- [ ] Docker image built and pushed to ECR
- [ ] ASG instances launched successfully
- [ ] Instances registered with ALB target group
- [ ] Health checks passing
- [ ] Application accessible via ALB DNS

Next steps (Phase 3)
--------------------
After Phase 2 is deployed and validated:
1. Configure CloudWatch alarms for CPU and memory
2. Create scaling policies (scale up/down based on metrics)
3. Test auto-scaling behavior
4. Export metrics to S3 for ML model training (Phase 4)
