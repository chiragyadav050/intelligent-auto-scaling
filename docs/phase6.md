# Phase 6 – Serverless Intelligent Control & Cost Optimization

## High-level goal
Phase 6 evolves the Intelligent Auto-Scaling System into a fully serverless, event-driven architecture that incorporates advanced cost-optimization techniques like AWS Spot Instance integration. By moving the scaling engine to AWS Lambda, we eliminate the cost of a dedicated controller instance and create a highly resilient management plane.

## Architecture overview
Phase 6 introduces three major architectural shifts:

1. **Serverless Scaling Engine (AWS Lambda)**
   - Port the RL inference and online learning logic to AWS Lambda.
   - Trigger scaling decisions via EventBridge (scheduled) or CloudWatch Alarms (reactive).
   - Use EFS (Elastic File System) to share the ML model and experience buffer across Lambda invocations.

2. **Step Functions Orchestration**
   - Use AWS Step Functions to manage complex scaling workflows.
   - Example: If a "Scale Up" action is chosen, Step Functions handles the ASG update, waits for the health check, and verifies SLA recovery before completing.

3. **Spot Instance Awareness**
   - Integrate Spot Instance pricing and interruption notices into the observation space.
   - Teach the RL agent to prefer Spot instances when reliability is high but pivot to On-Demand during high-risk / high-volatility periods.

## New components and modules

### 1. Lambda Inference Function (`autoscaler/lambda_engine/`)
- A containerized Lambda function (using the existing `Dockerfile.autoscaler` base).
- Handles lightweight state building and RL policy inference.
- Interfaces with Kubernetes API (EKS) or AWS ASG API to apply changes.

### 2. Spot Price Collector (`data_collection/spot_prices.py`)
- Continuously polls AWS EC2 Spot Price history for the target instance types (t3.micro, etc.).
- Feeds pricing data into the S3 data lake for RL state enrichment.

### 3. Advanced Reward Function (v2)
- Adds `w_spot` and `w_reliability` weights.
- Penalizes actions that choose Spot during periods of high interruption likelihood (predicted via historical volatility).

## Phase 6 Implementation Roadmap

| Milestone | Description |
|-----------|-------------|
| **6.1: Containerized Lambda** | Package RL model and inference code into an AWS Lambda-compatible container. |
| **6.2: Event-Driven Triggering** | Configure EventBridge to trigger the Lambda engine every 60 seconds. |
| **6.3: Spot Data Integration** | Enrich the RL state vector with real-time Spot/On-Demand price ratios. |
| **6.4: Cost-Aware Training** | Retrain Phase 5 agents in an environment that simulates Spot interruptions. |
| **6.5: CloudWatch Dashboard** | Deploy a central dashboard for "Scaling Intelligence" metrics. |

## Future Expansion
- **Phase 7: Multi-Region Global Scaling** (Route 53 latency-based routing).
- **Phase 8: Fine-grained Pod Autoscaling (VPA Integration)**.
