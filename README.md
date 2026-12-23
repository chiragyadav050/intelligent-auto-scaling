# 🚀 Intelligent Auto-Scaling System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Terraform](https://img.shields.io/badge/terraform-%235835CC.svg?style=flat&logo=terraform&logoColor=white)](https://www.terraform.io/)
[![AWS](https://img.shields.io/badge/AWS-%23FF9900.svg?style=flat&logo=amazon-aws&logoColor=white)](https://aws.amazon.com/)
[![Reinforcement Learning](https://img.shields.io/badge/ML-Reinforcement_Learning-green.svg)](https://github.com/stable-baselines3/stable-baselines3)
[![Tests](https://img.shields.io/badge/tests-178_passing-success.svg)](#testing-dashboard)
[![Dashboard](https://img.shields.io/badge/dashboard-Flask_+_SQLite-orange.svg)](#testing-dashboard)

An end-to-end cloud infrastructure project that transforms traditional rule-based auto-scaling into a proactive, "self-learning" system. By combining AWS Infrastructure as Code (Terraform), real-time monitoring, LSTM-based traffic prediction, and PPO Reinforcement Learning agents, this system balances latency SLAs against cost — and ships with an integrated **automated testing dashboard** that monitors the test suite, code coverage, flaky tests, and ML model performance from a single web UI.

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
- **Predictive Scaling**: LSTM forecasting pipeline designed to predict load 15-30 minutes ahead for proactive scaling.
- **Self-Learning Policy**: A Reinforcement Learning (PPO/DQN) agent that learns the optimal balance between performance (latency) and cost (pod count).
- **Production-Ready Infrastructure**: Fully automated AWS deployment including VPC, ALB, ASG, and ECR.
- **Online Learning**: The system continuously improves by recording production experience and periodic retraining.
- **Simulation Environment**: High-fidelity Kubernetes/ASG simulator for risk-free policy training.
- **Automated Testing Dashboard**: Web UI tracking pytest history, per-module coverage, flaky tests, and RL model evaluations — with scheduled runs, on-demand triggers, CI ingest, and Prometheus metrics. See [Testing Dashboard](#testing-dashboard).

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

### 🟢 Phase 7: Automated Testing Dashboard
Web-based observability for the test suite itself: structured run history, per-module coverage attribution, flaky-test scoring, on-demand and scheduled execution, GitHub Actions ingest, RL model evaluation tracking, and Prometheus metrics — all behind a single Flask blueprint with SQLite persistence. **52 dashboard tests, 183 total passing**.

---

## 📂 Project Structure

```bash
cloud_auto_scaling/
├── app/                  # Flask application source code
│   ├── config.py         # Environment-driven settings (incl. dashboard flags)
│   ├── logging_config.py # Structured JSON logging
│   └── routes.py         # API & load simulation endpoints (extended /health)
├── autoscaler/           # The Intelligent Scaling Engine
│   ├── rl_environment/   # Gymnasium env for cloud scaling
│   ├── rl_agent/         # PPO/DQN Agent wrappers (Stable-Baselines3)
│   ├── policy_training/  # Training and 3-way evaluation scripts
│   ├── policy_inference/ # Hot-reloading inference service
│   └── online_learning/  # Continuous policy improvement logic
├── dashboard/            # Automated Testing Dashboard (Phase 7)
│   ├── runner/           # Subprocess pytest driver + single-flight queue
│   ├── ingest/           # JSON parsers for pytest-json-report + coverage.py
│   ├── storage/          # SQLite schema + RunRepository
│   ├── scheduler/        # APScheduler bootstrap with file-lock leader
│   ├── models_eval/      # RL evaluation report adapter + fingerprinting
│   ├── web/              # Flask blueprint, JSON API, auth, Prometheus metrics
│   ├── templates/        # Jinja templates (editorial dark UI)
│   ├── static/           # CSS design tokens + Chart.js wiring
│   └── cli.py            # `python -m dashboard ...` entrypoint
├── docker/               # Multi-stage Docker definitions
├── docs/                 # Detailed technical deep-dives (Phases 1-5)
├── k8s/                  # Kubernetes manifests for scaling engine
├── terraform/            # Infrastructure as Code modules (AWS)
│   ├── modules/          # VPC, ALB, ASG, IAM, Monitoring
│   └── main.tf           # Root infrastructure definition
├── tests/                # 183 tests (autoscaler + app + dashboard)
│   └── dashboard/        # 52 dashboard-specific tests
├── reports/              # Performance & evaluation benchmarks
├── requirements/         # Segmented dependency management
├── pyproject.toml        # pytest + coverage configuration
├── .github/workflows/    # CI: pytest + dashboard ingest
└── SETUP.md              # Full setup + presentation guide
```

---

## 🚀 Getting Started

For a fully copy-pasteable walkthrough on a fresh machine plus a stage-by-stage demo script, see **[SETUP.md](SETUP.md)**.

### 1. Local Development

```bash
# Clone the repository
git clone https://github.com/chiragyadav050/intelligent-auto-scaling.git cloud_auto_scaling
cd cloud_auto_scaling

# Setup environment (Python 3.12)
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip

# Install all three dependency layers
pip install -r requirements/requirements.txt
pip install -r requirements/requirements-autoscaler.txt
pip install -r requirements/requirements-dev.txt
```

### 2. Run the Tests

```bash
# Sanity check
python -m pytest -q
# Expected: 183 passed in ~5s

# Or run them through the dashboard CLI (records the result in SQLite)
python -m dashboard --db instance/dashboard.db init-db
python -m dashboard --db instance/dashboard.db run
```

### 3. Boot the Web App + Dashboard

```bash
DASHBOARD_DB_PATH=instance/dashboard.db DASHBOARD_QUEUE_AUTOSTART=true APP_ENV=development \
  python -m flask --app wsgi:app run --port 5000
```

Open <http://127.0.0.1:5000/dashboard/> for the testing dashboard.

### 4. Deploy Infrastructure

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Update your AWS credentials and region
terraform init
terraform apply
```

### 5. Train the Scaling Agent

```bash
# Start training with 100k timesteps
python -m autoscaler.policy_training.trainer --algorithm ppo --timesteps 100000

# Evaluate against reactive + predictive baselines
python -m autoscaler.policy_training.evaluate --policy-dir models/rl_policy

# Pull the evaluation into the dashboard's history
python -m dashboard --db instance/dashboard.db ingest-eval
```

---

## <a name="testing-dashboard"></a>📊 Testing Dashboard

A Flask blueprint mounted at `/dashboard/*` that turns pytest into a first-class observability target.

### What it does

- **Runs the test suite** in an isolated subprocess (`pytest --json-report --cov`).
- **Persists every run** to SQLite — pass/fail counts, durations, per-test results, per-module coverage.
- **Visualises history** with Chart.js trend lines and editorial-quality data tables.
- **Scores flaky tests** by tracking pass/fail transitions across runs.
- **Triggers runs** three ways: HTML "Run now" button (auth-gated), APScheduler cron, or POST from CI.
- **Tracks RL model performance** by ingesting `reports/evaluation_report.json` and fingerprinting policy artifacts.
- **Exposes Prometheus metrics** for Grafana alerting on coverage drops, stale runs, queue saturation.

### Page tour

| Page | Purpose |
|---|---|
| `/dashboard/` | Overview: KPIs + historical pass-rate & coverage chart + Run-now button |
| `/dashboard/runs` | Append-only run history |
| `/dashboard/runs/<id>` | One run in detail: failures, slowest tests, per-module coverage |
| `/dashboard/coverage` | Latest coverage sorted lowest first, with red/amber/green bands |
| `/dashboard/flaky` | Flaky-test leaderboard scored by transitions ÷ run count |
| `/dashboard/models` | Reactive vs predictive vs RL strategy comparison + evaluation history |
| `/dashboard/metrics` | Prometheus exposition (8 metrics) |

### CLI commands

```bash
python -m dashboard --db instance/dashboard.db init-db          # create SQLite db
python -m dashboard --db instance/dashboard.db run              # run pytest + ingest
python -m dashboard --db instance/dashboard.db show-latest      # latest summary
python -m dashboard --db instance/dashboard.db list-runs        # paginated history
python -m dashboard --db instance/dashboard.db show-run <id>    # full detail
python -m dashboard --db instance/dashboard.db ingest-eval      # import RL evaluation
python -m dashboard --db instance/dashboard.db list-evals       # evaluation history
```

### Architecture highlights

- **Subprocess isolation** — pytest runs in its own Python interpreter so the dashboard process can't be corrupted by the tests it executes.
- **Single-flight queue** — depth-1 worker, returns 409 when busy. SQLite stays consistent under concurrent triggers.
- **File-lock scheduler leader** — `fcntl.flock` ensures only one gunicorn worker schedules cron triggers in multi-worker deployments.
- **Two-tier auth** — HTTP Basic for human-driven endpoints, bearer token for CI ingest. Fail-closed in production.
- **Atomic ingest** — every run is a single SQLite transaction; no half-written history.

---

## 📖 Documentation

- **[SETUP.md](SETUP.md)** — fresh-machine setup + live demo script.
- Detailed phase-by-phase documentation in `docs/`:
  - [Phase 1: Application Layer](docs/phase1.md)
  - [Phase 2: Infrastructure](docs/phase2.md)
  - [Phase 3: Monitoring & Scaling](docs/phase3.md)
  - [Phase 4: Data & Training](docs/phase4.md)
  - [Phase 5: ML Models](docs/phase5.md)
  - [Phase 6: Serverless Control](docs/phase6.md)

---

## ⚙️ Configuration Reference

### Application

| Environment Variable | Default | Description |
|----------------------|---------|-------------|
| `APP_ENV` | `production` | `development` enables Flask debug mode |
| `LOG_LEVEL` | `INFO` | Verbosity (DEBUG, INFO, WARNING, ERROR) |
| `LOAD_WORKERS` | `4` | Default workers for the `/load` simulator |
| `LOAD_DURATION_SECONDS` | `10` | Default duration for the `/load` simulator |
| `RL_ALGORITHM` | `ppo` | Choice of `ppo` or `dqn` |
| `RL_SLA_LATENCY_MS` | `500.0` | Target latency threshold for scaling decisions |
| `RL_COST_WEIGHT` | `0.3` | Priority given to cost reduction in reward function |

### Testing Dashboard

| Environment Variable | Default | Description |
|----------------------|---------|-------------|
| `DASHBOARD_ENABLED` | `true` | Mount the `/dashboard/*` blueprint |
| `DASHBOARD_DB_PATH` | `instance/dashboard.db` | SQLite file location |
| `DASHBOARD_QUEUE_AUTOSTART` | `true` | Start the run worker on app boot |
| `DASHBOARD_RUN_TIMEOUT_SECONDS` | `1800` | Wall-clock cap per pytest invocation |
| `DASHBOARD_SCHEDULER_ENABLED` | `false` | Enable APScheduler cron triggers |
| `DASHBOARD_SCHEDULE_CRON` | `0 */6 * * *` | Cron expression (every 6h default) |
| `DASHBOARD_AUTH_USER` | `""` | HTTP Basic username for write endpoints |
| `DASHBOARD_AUTH_PASSWORD_HASH` | `""` | Werkzeug-style password hash |
| `DASHBOARD_INGEST_TOKEN` | `""` | Bearer token for `POST /api/runs` |

In **production** (`APP_ENV=production`), unset auth variables cause write endpoints to return `503` instead of falling open — fail-closed by design.

---

## 📊 Verification & Evaluation

### Test Suite

```bash
python -m pytest -q
# 183 passed in ~5s
```

### RL Strategy Comparison

Every strategy runs in the same simulator, on traffic the agent never trained on:

```bash
python -m autoscaler.policy_training.evaluate --policy-dir models/rl_policy
```

**Simulated results: 30 held-out traces (daily, spike, ramp), 4,530 steps**

| Strategy | Avg replicas | Pod-hours | SLA violations | p95 latency | Scaling events |
|---|---|---|---|---|---|
| Static, 2 replicas | 2.00 | 755 | 58.83% | 1002 ms | 0 |
| Static, sized for peak | 9.00 | 3,398 | 0.00% | 274 ms | 0 |
| Threshold (70% / 30%) | 6.96 | 2,626 | 1.66% | 221 ms | 308 |
| Kubernetes HPA formula | 5.80 | 2,189 | 0.62% | 257 ms | 707 |
| **RL agent (PPO)** | **5.84** | **2,205** | **0.73%** | **281 ms** | **240** |

The agent matches the Kubernetes HPA formula on resource use (within 1%) with 66% fewer scaling events, and uses 16% fewer pod-hours than threshold rules with fewer SLA violations. It does not beat HPA on cost or SLA.

**Limits**

- These are simulation results, not measurements from a live cluster. Cost is in pod-hours, not money.
- The policy is the best of four training seeds, chosen on separate validation traffic.
- On sudden spikes the agent uses more pods than HPA, because it can add at most 2 replicas per step.
- The LSTM forecaster is implemented, but no trained LSTM is included in this comparison.

**Correction (Dec 2026):** earlier versions of this README claimed 82.2% savings. That was wrong: the old
policy never scaled, the reactive baseline ignored its own replica count, and the traffic fitted on 2 replicas.
The simulator, baselines and policy were rebuilt, and `tests/test_rl_evaluation.py` guards against a repeat.

Pull the latest evaluation into the dashboard:

```bash
python -m dashboard --db instance/dashboard.db ingest-eval
# View at http://127.0.0.1:5000/dashboard/models
```

---

## 📄 License & Project Info

Developed by **Student Project - Intelligent Auto-Scaling System** for educational and research purposes.
Distributed under the **MIT License**.
