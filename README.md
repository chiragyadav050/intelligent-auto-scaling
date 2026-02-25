# Intelligent Auto-Scaling System

A production-grade cloud auto-scaling system that monitors CPU, Memory, and Network traffic, automatically scales EC2 instances, and uses machine learning to predict traffic spikes for proactive scaling.

## Project Overview

This project implements a complete intelligent auto-scaling solution on AWS that:
- Monitors system metrics (CPU, Memory, Network)
- Automatically scales EC2 instances based on load
- Predicts traffic spikes using ML (future phases)
- Reduces costs while maintaining availability

## Architecture

The system is built in phases:

- **Phase 1**: Production-ready Flask application with health checks and load simulation
- **Phase 2**: AWS infrastructure (VPC, ALB, ASG, ECR) using Terraform
- **Phase 3**: CloudWatch monitoring and auto-scaling policies
- **Phase 4**: Data collection and export to S3 (future)
- **Phase 5**: ML model for traffic prediction (future)
- **Phase 6**: Intelligent scaling engine with Lambda (future)

## Project Structure

```
cloud_auto_scaling/
├── app/                    # Flask application
│   ├── __init__.py        # Application factory
│   ├── config.py          # Configuration management
│   ├── logging_config.py  # Structured logging
│   └── routes.py          # API endpoints
├── terraform/             # Infrastructure as Code
│   ├── modules/           # Terraform modules
│   │   ├── vpc/           # VPC and networking
│   │   ├── security-groups/ # Security groups
│   │   ├── iam/           # IAM roles and policies
│   │   ├── alb/           # Application Load Balancer
│   │   ├── asg/           # Auto Scaling Group
│   │   └── monitoring/    # CloudWatch alarms and scaling
│   ├── main.tf            # Main Terraform configuration
│   ├── variables.tf       # Variable definitions
│   └── outputs.tf         # Output values
├── scripts/               # Utility scripts
│   ├── test_scaling.sh    # Test auto-scaling
│   └── view_metrics.sh    # View CloudWatch metrics
├── wsgi.py                # WSGI entry point
├── Dockerfile             # Container definition
├── requirements.txt       # Python dependencies
└── phase1.txt, phase2.txt, phase3.txt  # Documentation

```

## Prerequisites

- Python 3.8+
- Docker (for containerization)
- Terraform >= 1.5.0
- AWS CLI configured
- AWS Account with appropriate permissions

## Quick Start

### Phase 1: Run Flask Application Locally

```bash
# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export APP_ENV=development
export LOG_LEVEL=DEBUG

# Run application
python wsgi.py
```

Test endpoints:
- `GET /` - Index endpoint
- `GET /health` - Health check
- `POST /load` - Load simulation

### Phase 2: Deploy Infrastructure

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your values
terraform init
terraform plan
terraform apply
```

### Phase 3: Deploy Monitoring

```bash
cd terraform
terraform apply  # Monitoring module is included
```

## Features

### Phase 1 - Application Layer
- ✅ Production-ready Flask application
- ✅ Health check endpoint for load balancers
- ✅ Load simulation endpoint for testing
- ✅ Structured logging
- ✅ Environment-based configuration
- ✅ Docker containerization

### Phase 2 - Infrastructure
- ✅ VPC with public/private subnets
- ✅ Application Load Balancer
- ✅ Auto Scaling Group
- ✅ ECR repository for Docker images
- ✅ Security groups with least privilege
- ✅ IAM roles and policies

### Phase 3 - Monitoring & Scaling
- ✅ CloudWatch alarms (CPU, Memory, Network)
- ✅ Auto Scaling policies (scale up at 70%, down at 30%)
- ✅ SNS topic for notifications
- ✅ Configurable thresholds

## Configuration

Key configuration files:
- `terraform/terraform.tfvars` - Infrastructure configuration
- `app/config.py` - Application configuration
- Environment variables for runtime settings

## Documentation

- `phase1.txt` - Phase 1 detailed documentation
- `phase2.txt` - Phase 2 detailed documentation
- `phase3.txt` - Phase 3 detailed documentation

## Testing

### Test Application Locally
```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/load
```

### Test Auto-Scaling
```bash
chmod +x scripts/test_scaling.sh
./scripts/test_scaling.sh
```

## Cost Considerations

- **Free Tier**: Configured for t3.micro instances (750 hours/month)
- **NAT Gateways**: ~$32/month each (not Free Tier)
- **ALB**: ~$16/month + data transfer (not Free Tier)
- **Recommendation**: Destroy infrastructure when not testing

## Security

- EC2 instances in private subnets
- Security groups with least privilege
- IAM roles with minimal permissions
- ECR for secure image storage

## Future Phases

- Phase 4: Data collection and export to S3
- Phase 5: ML model training (regression, LSTM)
- Phase 6: Intelligent scaling engine with Lambda
- Phase 7: Cost optimization module

## License

This is a school project for educational purposes.

## Author

Student Project - Intelligent Auto-Scaling System
