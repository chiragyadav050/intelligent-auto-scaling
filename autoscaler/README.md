# Intelligent Auto-Scaling System

Phases 4 & 5: From **reactive** to **predictive** to **self-learning** autoscaling.

## Phase 4: Predictive Intelligence Layer

Transforms the system from reactive autoscaling to predictive autoscaling using LSTM-based workload forecasting.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    Predictive Autoscaler                        │
│                                                                 │
│  ┌──────────┐    ┌───────────┐    ┌──────────┐    ┌──────────┐ │
│  │ Collector │───>│  Dataset   │───>│ ML Model │───>│Predictor │ │
│  │          │    │  Builder   │    │  (LSTM)  │    │ Service  │ │
│  └────┬─────┘    └───────────┘    └──────────┘    └────┬─────┘ │
│       │                                                │       │
│       │  ┌──────────────────────────────────────────┐  │       │
│       │  │         Metrics Store (Parquet)           │  │       │
│       │  └──────────────────────────────────────────┘  │       │
│       │                                                │       │
│       │                                          ┌─────▼─────┐ │
│       │                                          │  Scaling   │ │
│       │                                          │  Engine    │ │
│       │                                          └─────┬─────┘ │
│       │                                                │       │
│  ┌────▼─────┐                                    ┌─────▼─────┐ │
│  │Prometheus │                                   │    K8s     │ │
│  │    or     │                                   │ Controller │ │
│  │CloudWatch │                                   └─────┬─────┘ │
│  └──────────┘                                          │       │
└────────────────────────────────────────────────────────┼───────┘
                                                         │
                                                    ┌────▼────┐
                                                    │Kubernetes│
                                                    │ Cluster  │
                                                    └─────────┘
```

## Module Overview

| Module | Purpose |
|--------|---------|
| `collector/` | Pulls metrics from Prometheus or CloudWatch |
| `dataset_builder/` | Converts time-series metrics into ML training data |
| `ml_model/` | LSTM model for workload prediction (pluggable) |
| `predictor/` | Real-time prediction service with rolling window |
| `scaling_engine/` | Converts predictions into scaling decisions |
| `k8s_controller/` | Applies decisions to Kubernetes deployments |
| `simulation/` | Benchmarks predictive vs reactive scaling |
| `config/` | Centralized configuration via environment variables |
| `utils/` | Structured logging |

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements-autoscaler.txt
```

### 2. Run Simulation (No Infrastructure Needed)

Test the system immediately with synthetic traffic:

```bash
# Daily traffic pattern
python -m autoscaler.simulation.run_simulation --pattern daily

# Traffic spike
python -m autoscaler.simulation.run_simulation --pattern spike

# Gradual ramp
python -m autoscaler.simulation.run_simulation --pattern ramp

# From historical CSV (Phase 4 output)
python -m autoscaler.simulation.run_simulation --pattern csv --csv data/metrics_processed.csv
```

### 3. Train a Model

From stored metrics:
```bash
python -m autoscaler.ml_model.train --storage-dir data/metrics --model-dir models/latest --days 7
```

From a CSV file:
```bash
python -m autoscaler.ml_model.train --csv data/metrics_processed.csv --model-dir models/latest
```

### 4. Run the Autoscaler

```bash
# With Kubernetes (production)
export K8S_IN_CLUSTER=true
export K8S_DEPLOYMENT=web-app
python -m autoscaler.k8s_controller.loop --model-path models/latest --interval 60

# Dry run (no actual scaling)
export K8S_DRY_RUN=true
python -m autoscaler.k8s_controller.loop --model-path models/latest
```

### 5. Deploy to Kubernetes

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/rbac.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/training-job.yaml
```

## Training Workflow

```
1. Collect Metrics (continuous)
   └─> collector pulls from Prometheus/CloudWatch every 60s
   └─> MetricsStore saves to Parquet files partitioned by date

2. Build Dataset (on-demand or scheduled)
   └─> DatasetBuilder loads from MetricsStore
   └─> FeatureEngineer adds time features, rolling stats, lags
   └─> SequenceGenerator creates sliding window sequences
   └─> Splits into train/val/test with MinMaxScaler

3. Train Model (daily via CronJob)
   └─> LSTMPredictor trains on sequences
   └─> Early stopping on validation loss
   └─> Saves model weights + metadata + training report

4. Predict (real-time)
   └─> PredictionService maintains rolling buffer
   └─> Generates predictions for next 15 minutes
   └─> Tracks accuracy for confidence scoring

5. Scale (real-time)
   └─> ScalingEngine converts prediction to replica count
   └─> Applies cooldown, oscillation detection, safety margins
   └─> K8sScalingController patches deployment replicas
```

## Configuration

All settings via environment variables (see `autoscaler/config/settings.py`):

| Variable | Default | Description |
|----------|---------|-------------|
| `METRICS_SOURCE` | `prometheus` | `prometheus` or `cloudwatch` |
| `PROMETHEUS_URL` | `http://localhost:9090` | Prometheus server URL |
| `MODEL_TYPE` | `lstm` | Model architecture |
| `SEQUENCE_LENGTH` | `12` | Input sequence length (x5min = 60min) |
| `PREDICTION_HORIZON` | `15` | Minutes ahead to predict |
| `TARGET_CPU` | `70.0` | Target CPU utilization % |
| `MIN_REPLICAS` | `2` | Minimum replica count |
| `MAX_REPLICAS` | `20` | Maximum replica count |
| `COOLDOWN_SECONDS` | `300` | Cooldown between scaling events |
| `SAFETY_MARGIN` | `0.2` | Extra capacity headroom (20%) |
| `K8S_DRY_RUN` | `true` | Disable actual scaling |

## Adding New Models

Implement `BasePredictor` interface:

```python
from autoscaler.ml_model.base import BasePredictor, TrainingResult
from autoscaler.dataset_builder.sequences import TimeSeriesDataset

class XGBoostPredictor(BasePredictor):
    def train(self, dataset: TimeSeriesDataset) -> TrainingResult:
        ...
    def predict(self, X: np.ndarray) -> np.ndarray:
        ...
    def save(self, path: str) -> None:
        ...
    def load(self, path: str) -> None:
        ...
```

Then register in `autoscaler/ml_model/factory.py`.

---

## Phase 5: Self-Learning Auto Scaling (Reinforcement Learning)

Adds an RL agent that **learns optimal scaling policies** from experience, surpassing both reactive HPA and predictive LSTM approaches.

### Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                   Self-Learning Autoscaler                           │
│                                                                      │
│  ┌──────────┐   ┌───────────┐   ┌──────────────┐   ┌────────────┐  │
│  │ Collector │──>│ LSTM      │──>│ State Builder │──>│ RL Agent   │  │
│  │ (metrics) │   │ Predictor │   │ (10-dim vec)  │   │ (PPO/DQN)  │  │
│  └──────────┘   └───────────┘   └──────────────┘   └─────┬──────┘  │
│                                                           │         │
│         ┌─────────────────────────────────────────────────┘         │
│         │   Action: pod_delta ∈ {-2, -1, 0, +1, +2}                │
│         ▼                                                           │
│  ┌────────────┐   ┌──────────────┐   ┌───────────────────────────┐ │
│  │ K8s        │──>│ Reward       │──>│ Experience Buffer         │ │
│  │ Controller │   │ Calculator   │   │ (ring buffer + .npz disk) │ │
│  └────────────┘   └──────────────┘   └───────────┬───────────────┘ │
│                                                   │                 │
│                                          ┌────────▼────────┐       │
│                                          │ Online Learner   │       │
│                                          │ (periodic retrain│       │
│                                          │  + policy swap)  │       │
│                                          └─────────────────┘       │
└──────────────────────────────────────────────────────────────────────┘
```

### Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Algorithm | PPO (default) / DQN | PPO is stable for continuous control; DQN as lightweight alternative |
| State space | 10-dim normalized vector | CPU, memory, RPS, latency, pods, 3 LSTM predictions, CPU trend, latency trend |
| Action space | Discrete(5) → {-2,-1,0,+1,+2} | Bounded pod deltas prevent dangerous scaling jumps |
| Reward | Multi-objective weighted sum | Balances latency SLA, CPU efficiency (60-75%), cost, oscillation penalty |
| Training | Rotating traffic playlist (21 patterns) | Daily, spike, ramp variations prevent overfitting to one pattern |
| Online learning | Experience buffer → periodic fine-tune | Adapts to production drift without catastrophic forgetting |

### Phase 5 Modules

| Module | Purpose |
|--------|---------|
| `rl_environment/` | Gymnasium environment, state builder, reward calculator, traffic simulator |
| `rl_agent/` | Stable-Baselines3 PPO/DQN wrapper with save/load |
| `policy_training/` | End-to-end training pipeline + 3-way evaluation |
| `policy_inference/` | Real-time inference service with hot-reload |
| `experience_buffer/` | Ring buffer with numpy arrays and .npz persistence |
| `online_learning/` | Continuous learning: buffer → retrain → evaluate → promote |
| `k8s_controller/rl_loop.py` | Production RL control loop with optional online learning |

### Quick Start: RL Training

```bash
# Install RL dependencies
pip install -r requirements-autoscaler.txt

# Train a PPO policy (default: 100k timesteps)
python -m autoscaler.policy_training.trainer --algorithm ppo --timesteps 100000

# Train a DQN policy
python -m autoscaler.policy_training.trainer --algorithm dqn --timesteps 50000

# Custom output directory
python -m autoscaler.policy_training.trainer --output models/rl_policy_v2
```

### Quick Start: 3-Way Evaluation

```bash
# Compare reactive vs predictive vs RL on daily traffic
python -m autoscaler.policy_training.evaluate --policy-dir models/rl_policy --pattern daily

# Spike traffic comparison
python -m autoscaler.policy_training.evaluate --pattern spike
```

### Quick Start: RL Control Loop (Production)

```bash
# Dry run (no actual scaling)
export K8S_DRY_RUN=true
python -m autoscaler.k8s_controller.rl_loop --policy-dir models/rl_policy

# Production with online learning
export K8S_IN_CLUSTER=true
python -m autoscaler.k8s_controller.rl_loop \
    --policy-dir models/rl_policy \
    --enable-online-learning \
    --interval 30
```

### RL Configuration

All settings via environment variables (see `autoscaler/config/settings.py`):

| Variable | Default | Description |
|----------|---------|-------------|
| `RL_ALGORITHM` | `ppo` | `ppo` or `dqn` |
| `RL_LEARNING_RATE` | `0.0003` | Optimizer learning rate |
| `RL_GAMMA` | `0.99` | Discount factor |
| `RL_TOTAL_TIMESTEPS` | `100000` | Training budget |
| `RL_LATENCY_WEIGHT` | `1.0` | Reward: latency SLA weight |
| `RL_EFFICIENCY_WEIGHT` | `0.5` | Reward: CPU efficiency weight |
| `RL_COST_WEIGHT` | `0.3` | Reward: cost minimization weight |
| `RL_OSCILLATION_PENALTY` | `0.5` | Reward: direction-flip penalty |
| `RL_SLA_LATENCY_MS` | `500.0` | Latency SLA threshold (ms) |
| `RL_OPTIMAL_CPU_LOW` | `60.0` | CPU sweet spot lower bound % |
| `RL_OPTIMAL_CPU_HIGH` | `75.0` | CPU sweet spot upper bound % |
| `RL_BUFFER_CAPACITY` | `50000` | Experience buffer max size |
| `RL_RETRAIN_INTERVAL` | `10000` | Steps between online retrains |
| `RL_MIN_RETRAIN_SAMPLES` | `5000` | Min samples before retraining |
| `RL_POLICY_DIR` | `models/rl_policy` | Policy save/load directory |

### Reward Function

```
reward = w_lat × R_latency + w_eff × R_efficiency + w_cost × R_cost - w_osc × P_oscillation
```

- **R_latency**: +1.0 when latency < 50% SLA, 0 at SLA, -2.0 at 2× SLA
- **R_efficiency**: +1.0 when CPU in [60%, 75%], degrades outside
- **R_cost**: +0.5 at min pods, -1.0 at max pods (linear interpolation)
- **P_oscillation**: 1.0 penalty when scaling direction flips vs previous action

## Project Structure

```
autoscaler/
├── __init__.py
├── config/
│   └── settings.py               # All configuration (Phase 4 + 5)
├── utils/
│   └── logging.py                # Structured JSON logging
│
│  ── Phase 4: Predictive Intelligence ──
├── collector/
│   ├── base.py                   # MetricsCollector interface
│   ├── prometheus.py             # Prometheus backend
│   ├── cloudwatch.py             # CloudWatch backend
│   ├── factory.py                # Collector factory
│   └── storage.py                # Parquet-based metrics store
├── dataset_builder/
│   ├── builder.py                # End-to-end pipeline
│   ├── features.py               # Feature engineering
│   └── sequences.py              # Sequence generation + splitting
├── ml_model/
│   ├── base.py                   # BasePredictor interface
│   ├── lstm.py                   # LSTM implementation
│   ├── factory.py                # Model factory
│   └── train.py                  # CLI training script
├── predictor/
│   ├── result.py                 # PredictionResult dataclass
│   └── service.py                # Real-time prediction service
├── scaling_engine/
│   ├── decision.py               # ScalingDecision + ScalingAction
│   └── engine.py                 # Decision engine with cooldown
├── k8s_controller/
│   ├── controller.py             # Kubernetes API integration
│   ├── loop.py                   # Predictive control loop
│   └── rl_loop.py                # RL-powered control loop
├── simulation/
│   ├── traffic.py                # Traffic pattern generators
│   ├── simulator.py              # Reactive vs predictive comparison
│   ├── report.py                 # Simulation reporting
│   └── run_simulation.py         # CLI simulation runner
│
│  ── Phase 5: Self-Learning RL ──
├── rl_environment/
│   ├── env.py                    # KubeScalingEnv (Gymnasium)
│   ├── state.py                  # 10-dim normalized state builder
│   ├── reward.py                 # Multi-objective reward calculator
│   └── simulator.py              # Traffic playlist + training envs
├── rl_agent/
│   ├── agent.py                  # ScalingAgent (PPO/DQN wrapper)
│   └── factory.py                # Lazy agent factory
├── policy_training/
│   ├── trainer.py                # End-to-end training pipeline
│   └── evaluate.py               # 3-way strategy comparison
├── policy_inference/
│   └── service.py                # Real-time RL inference + hot-reload
├── experience_buffer/
│   └── buffer.py                 # Ring buffer with .npz persistence
└── online_learning/
    └── learner.py                # Continuous retrain + policy swap
```

```
autoscaler/
├── __init__.py
├── config/
│   └── settings.py           # All configuration
├── utils/
│   └── logging.py            # Structured JSON logging
├── collector/
│   ├── base.py               # MetricsCollector interface
│   ├── prometheus.py          # Prometheus backend
│   ├── cloudwatch.py          # CloudWatch backend
│   ├── factory.py             # Collector factory
│   └── storage.py             # Parquet-based metrics store
├── dataset_builder/
│   ├── builder.py             # End-to-end pipeline
│   ├── features.py            # Feature engineering
│   └── sequences.py           # Sequence generation + splitting
├── ml_model/
│   ├── base.py                # BasePredictor interface
│   ├── lstm.py                # LSTM implementation
│   ├── factory.py             # Model factory
│   └── train.py               # CLI training script
├── predictor/
│   ├── result.py              # PredictionResult dataclass
│   └── service.py             # Real-time prediction service
├── scaling_engine/
│   ├── decision.py            # ScalingDecision + ScalingAction
│   └── engine.py              # Decision engine with cooldown
├── k8s_controller/
│   ├── controller.py          # Kubernetes API integration
│   └── loop.py                # Main control loop
└── simulation/
    ├── traffic.py             # Traffic pattern generators
    ├── simulator.py           # Reactive vs predictive comparison
    ├── report.py              # Simulation reporting
    └── run_simulation.py      # CLI simulation runner
```
