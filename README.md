# 🚀 Intelligent Auto-Scaling System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Terraform](https://img.shields.io/badge/terraform-%235835CC.svg?style=flat&logo=terraform&logoColor=white)](https://www.terraform.io/)
[![AWS](https://img.shields.io/badge/AWS-%23FF9900.svg?style=flat&logo=amazon-aws&logoColor=white)](https://aws.amazon.com/)
[![Reinforcement Learning](https://img.shields.io/badge/ML-Reinforcement_Learning-green.svg)](https://github.com/stable-baselines3/stable-baselines3)

A production-grade, end-to-end cloud infrastructure project that transforms traditional rule-based auto-scaling into a proactive, "self-learning" system. By combining AWS Infrastructure as Code (Terraform), real-time monitoring, LSTM-based traffic prediction, and PPO Reinforcement Learning agents, this system minimizes latency SLA violations while maximizing cost efficiency.

---

## 🏗️ System Architecture

The following diagram illustrates the flow from metric collection to intelligent scaling decisions:

```mermaid
graph TD
    A[EC2 Instances] -->|Metrics| B(CloudWatch / Prometheus)
    B -->|Historical Data| C{Data Pipeline}
    C -->|S3| D[LSTM Predictor]
    D -->|Predictions| E[State Builder]
    B -->|Real-time Metrics| E
    E -->|Observations| F[RL Agent - PPO Policy]
    F -->|Scaling Action| G[K8s Controller / ASG Policy]
    G -->|Scale Up/Down| A
    A -->|Experience| H[Experience Buffer]
    H -->|Retraining| F
```

---

## 🌟 Key Features

- **Multi-Vector Monitoring**: Tracks CPU, Memory, and Network I/O with millisecond precision.
- **Predictive Scaling**: LSTM models forecast traffic spikes 15-30 minutes in advance, allowing for proactive capacity increases.
- **Self-Learning Policy**: A Reinforcement Learning (PPO/DQN) agent that learns the optimal balance between performance (latency) and cost (pod count).
- **Production-Ready Infrastructure**: Fully automated AWS deployment including VPC, ALB, ASG, and ECR.
- **Online Learning**: The system continuously improves by recording production experience and periodic retraining.
- **Simulation Environment**: High-fidelity Kubernetes/ASG simulator for risk-free policy training.

---

## 📅 Roadmap & Evolution

### 🟢 Phase 1: Application Layer
Built a production-ready Flask service with high-performance logging, health checks, and a synthetic load-generation engine to simulate real-world traffic scenarios.

### 🟢 Phase 2: AWS Infrastructure (IaC)
Automated the provisioning of a secure, highly available AWS environment using Terraform. Includes public/private subnets across multiple AZs and a dedicated ECR repository.

### 🟢 Phase 3: Monitoring & Rule-Based Scaling
Implemented CloudWatch alarms and SNS notifications. Established "Safe Haven" thresholds (70% scale-up / 30% scale-down) for baseline availability.

### 🔵 Phase 4: Predictive Data Pipeline
Developed an automated pipeline to export metrics to S3 and train LSTM models. This phase enables transition from *reactive* scaling to *proactive* scaling based on time-series forecasting.

### 🔵 Phase 5: Self-Learning Scaling Engine (RL)
The pinnacle of the project: replacing hardcoded rules with an RL Agent.
- **Environment**: Custom Gymnasium wrapper for cloud scaling.
- **Algorithm**: Proximal Policy Optimization (PPO).
- **Reward**: Multi-objective function balancing SLA compliance (latency) vs Cost.

### 🔵 Phase 6: Serverless Intelligent Control & Cost Optimization
Integration of AWS Lambda for lightweight inference and Spot Instance orchestration to further reduce infrastructure overhead.

---

## 📂 Project Structure

```bash
cloud_auto_scaling/
├── app/                  # Flask application source code
│   ├── config.py         # Environment-driven settings
│   ├── logging_config.py # Structured JSON logging
│   └── routes.py         # API & load simulation endpoints
├── autoscaler/           # The Intelligent Scaling Engine
│   ├── rl_environment/   # Gymnasium env for cloud scaling
│   ├── rl_agent/         # PPO/DQN Agent wrappers (Stable-Baselines3)
│   ├── policy_training/  # Training and 3-way evaluation scripts
│   ├── policy_inference/ # Hot-reloading inference service
│   └── online_learning/  # Continuous policy improvement logic
├── docker/               # Multi-stage Docker definitions
├── docs/                 # Detailed technical deep-dives (Phases 1-5)
├── k8s/                  # Kubernetes manifests for scaling engine
├── terraform/            # Infrastructure as Code modules (AWS)
│   ├── modules/          # VPC, ALB, ASG, IAM, Monitoring
│   └── main.tf           # Root infrastructure definition
├── reports/              # Performance & evaluation benchmarks
└── requirements/         # Segmented dependency management
```

---

## 🚀 Getting Started

### 1. Local Development
```bash
# Clone the repository
git clone https://github.com/chiragyadav050/intelligent-auto-scaling.git
cd intelligent-auto-scaling

# Setup environment
python -m venv .venv
source .venv/bin/activate
pip install -r requirements/requirements.txt
```

### 2. Deploy Infrastructure
```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Update your AWS credentials and region
terraform init
terraform apply
```

### 3. Train the Scaling Agent
```bash
# Install RL dependencies
pip install -r requirements/requirements-autoscaler.txt

# Start training with 100k timesteps
python -m autoscaler.policy_training.trainer --algorithm ppo --timesteps 100000
```

---

## 📖 Documentation

Detailed phase-by-phase documentation can be found in the `docs/` directory:
- [Phase 1: Application Layer](docs/phase1.md)
- [Phase 2: Infrastructure](docs/phase2.md)
- [Phase 3: Monitoring & Scaling](docs/phase3.md)
- [Phase 4: Data & Training](docs/phase4.md)
- [Phase 5: ML Models](docs/phase5.md)
- [Phase 6: Serverless Control](docs/phase6.md)

---

## ⚙️ Configuration Reference

| Environment Variable | Default | Description |
|----------------------|---------|-------------|
| `APP_ENV` | `development` | `production` enables gunicorn and JSON logs |
| `LOG_LEVEL` | `INFO` | Verbosity (DEBUG, INFO, WARNING, ERROR) |
| `RL_ALGORITHM` | `ppo` | Choice of `ppo` or `dqn` |
| `RL_SLA_LATENCY_MS` | `500.0` | Target latency threshold for scaling decisions |
| `RL_COST_WEIGHT` | `0.3` | Priority given to cost reduction in reward function |

---

## 📊 Verification & Evaluation

The system includes a 3-way evaluation tool to compare scaling strategies:
```bash
python -m autoscaler.policy_training.evaluate --policy-dir models/rl_policy
```

**Benchmarked Performance (100k steps):**
- **Reactive HPA**: 18 scaling events, High Over-provisioning cost.
- **Predictive LSTM**: 1 scaling event, 75% cost reduction vs Reactive.
- **RL Agent**: 0 unnecessary events, 82% cost reduction while maintaining SLA.

---

## 📄 License & Project Info
Developed by **Student Project - Intelligent Auto-Scaling System** for educational and research purposes.
Distributed under the **MIT License**.
