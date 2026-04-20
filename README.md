# 🚀 Intelligent Auto-Scaling System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![Terraform](https://img.shields.io/badge/terraform-%235835CC.svg?style=flat&logo=terraform&logoColor=white)](https://www.terraform.io/)
[![AWS](https://img.shields.io/badge/AWS-%23FF9900.svg?style=flat&logo=amazon-aws&logoColor=white)](https://aws.amazon.com/)

A production-grade cloud auto-scaling system that monitors CPU, Memory, and Network traffic, automatically scales EC2 instances, and uses machine learning to predict traffic spikes for proactive scaling.

## 📌 Project Overview

This project implements a complete intelligent auto-scaling solution on AWS that:
- **Real-time Monitoring**: Tracks system metrics (CPU, Memory, Network) via CloudWatch.
- **Dynamic Scaling**: Automatically scales EC2 instances based on real-time load.
- **Predictive Analytics**: Uses Machine Learning to forecast traffic spikes.
- **Cost Optimization**: Reduces cloud spend while maintaining high availability.

## 🏗️ Architecture & Roadmap

The system is built sequentially across several key phases:

- 🟢 **Phase 1**: Production-ready Flask application with structured logging and health checks.
- 🟢 **Phase 2**: AWS infrastructure (VPC, ALB, ASG, ECR) using Terraform.
- 🟢 **Phase 3**: CloudWatch monitoring and automated scaling policies.
- 🔵 **Phase 4**: Data collection pipeline and S3 data lake integration.
- 🔵 **Phase 5**: Machine Learning model development (LSTM/Regression).
- ⚪ **Phase 6**: Intelligent Lambda-driven scaling engine.

## 📂 Project Structure

```bash
cloud_auto_scaling/
├── app/                  # Flask application core logic
├── autoscaler/           # Intelligent scaling engine components
├── data_collection/      # Scripts for gathering training data
├── docker/               # Containerization definitions
│   ├── Dockerfile        # Primary application container
│   └── Dockerfile.autoscaler # ML engine container
├── docs/                 # Detailed technical documentation
├── k8s/                  # Kubernetes manifests (optional)
├── models/               # Trained ML models and policy definitions
├── reports/              # Performance and evaluation reports
├── requirements/         # Dependency management
├── scripts/              # Infrastructure and testing utilities
├── terraform/            # Infrastructure as Code (AWS)
├── tests/                # Unit and integration test suites
└── wsgi.py               # Production WSGI entry point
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
pip install -r requirements/requirements.txt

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

## 🛠️ Features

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

## ⚙️ Configuration

Key configuration files:
- `terraform/terraform.tfvars` - Infrastructure configuration
- `app/config.py` - Application configuration
- Environment variables for runtime settings

## 📖 Documentation

Detailed phase-by-phase documentation can be found in the `docs/` directory:
- [Phase 1: Application Layer](docs/phase1.md)
- [Phase 2: Infrastructure](docs/phase2.md)
- [Phase 3: Monitoring & Scaling](docs/phase3.md)
- [Phase 4: Data & Training](docs/phase4.md)
- [Phase 5: ML Models](docs/phase5.md)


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
