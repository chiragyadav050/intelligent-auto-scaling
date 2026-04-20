Phase 5 – Self-Learning Auto Scaling (Reinforcement Learning)
==============================================================

High-level goal
---------------
Phase 5 replaces rule-based and prediction-only scaling with a reinforcement learning agent that learns optimal scaling policies from experience. The RL agent observes cluster state (including LSTM predictions from Phase 4), takes discrete scaling actions, and maximises a multi-objective reward balancing latency SLA compliance, CPU efficiency, cost, and scaling stability.

Architecture overview
---------------------
Phase 5 adds six new modules and extends the K8s controller:

1. **RL Environment (rl_environment/)**
   - Custom Gymnasium environment simulating Kubernetes pod scaling
   - 10-dimensional normalised observation space
   - Discrete(5) action space mapping to pod deltas {-2, -1, 0, +1, +2}
   - Multi-objective reward function with configurable weights
   - Traffic playlist with 21 diverse patterns for training generalisation

2. **RL Agent (rl_agent/)**
   - Wraps Stable-Baselines3 PPO and DQN algorithms
   - Train, predict, save, load, and from_pretrained workflows
   - Lazy imports to avoid requiring SB3 when not using RL

3. **Policy Training (policy_training/)**
   - End-to-end training pipeline with rotating traffic environments
   - EvalCallback with early stopping on reward plateau
   - 3-way evaluation: Reactive HPA vs Predictive LSTM vs RL Agent

4. **Policy Inference (policy_inference/)**
   - Real-time inference service for production use
   - Hot-reload when online learning produces a new policy
   - Graceful fallback to "maintain" if no policy is loaded

5. **Experience Buffer (experience_buffer/)**
   - Ring buffer with pre-allocated numpy arrays
   - Stores (state, action, reward, next_state, done) tuples
   - Disk persistence via compressed .npz files
   - Configurable capacity (default 50,000 transitions)

6. **Online Learning (online_learning/)**
   - Records production experience into the buffer
   - Periodic retraining triggered by step count threshold
   - Evaluates new policy against current before promoting
   - Backs up old policy and cleans up on success

7. **RL Control Loop (k8s_controller/rl_loop.py)**
   - Production control loop using the RL agent
   - Integrates LSTM predictions as part of the state vector
   - Optional online learning for continuous adaptation
   - CLI entry point for deployment

Module structure
-----------------
```
autoscaler/
├── rl_environment/
│   ├── __init__.py
│   ├── env.py               # KubeScalingEnv (Gymnasium)
│   ├── state.py              # StateBuilder – 10-dim normalised vector
│   ├── reward.py             # RewardCalculator – multi-objective
│   └── simulator.py          # TrafficPlaylist + RotatingTrafficEnv
├── rl_agent/
│   ├── __init__.py           # Exports create_agent (lazy)
│   ├── agent.py              # ScalingAgent (PPO/DQN wrapper)
│   └── factory.py            # Lazy factory to avoid eager SB3 import
├── policy_training/
│   ├── __init__.py
│   ├── trainer.py            # PolicyTrainer – end-to-end pipeline
│   └── evaluate.py           # 3-way strategy comparison
├── policy_inference/
│   ├── __init__.py
│   └── service.py            # RLInferenceService + hot-reload
├── experience_buffer/
│   ├── __init__.py
│   └── buffer.py             # ExperienceBuffer (ring buffer + .npz)
├── online_learning/
│   ├── __init__.py
│   └── learner.py            # OnlineLearner – retrain + policy swap
└── k8s_controller/
    └── rl_loop.py            # RLAutoscalerLoop – production RL loop
```

Detailed component breakdown
------------------------------

1. RL Environment – KubeScalingEnv (rl_environment/env.py)
   --------------------------------------------------------
   **Purpose**: Simulate Kubernetes pod scaling for RL training

   **Observation Space**: Box(10,) – normalised float32 vector
   - cpu_utilization (0-100 → 0-1)
   - memory_usage (0-100 → 0-1)
   - request_rate (0-10000 → 0-1)
   - response_latency (0-5000ms → 0-1)
   - pod_count (min-max → 0-1)
   - predicted_cpu (from LSTM, 0-100 → 0-1)
   - predicted_memory (from LSTM, 0-100 → 0-1)
   - predicted_rps (from LSTM, 0-10000 → 0-1)
   - cpu_trend (slope of last 5 readings, clipped -1 to 1)
   - latency_trend (slope of last 5 readings, clipped -1 to 1)

   **Action Space**: Discrete(5)
   - 0 → scale down by 2 pods
   - 1 → scale down by 1 pod
   - 2 → maintain (no change)
   - 3 → scale up by 1 pod
   - 4 → scale up by 2 pods

   **Simulation Model**:
   - Effective CPU = raw_cpu × (2 / max(1, pods))
   - Latency = base + non-linear degradation (5× at 95%+ CPU)
   - Episode length = number of steps in traffic trace

2. State Builder (rl_environment/state.py)
   ----------------------------------------
   **Purpose**: Convert MetricSnapshot + PredictionResult into RL state

   **Features**:
   - 10-dimensional normalised vector (np.float32)
   - Tracks history for CPU and latency trend computation
   - Trend = linear regression slope over last 5 readings
   - All values clipped to [0, 1] after normalisation

3. Reward Calculator (rl_environment/reward.py)
   -----------------------------------------------
   **Purpose**: Multi-objective reward shaping

   **Formula**:
   ```
   reward = w_lat × R_latency + w_eff × R_efficiency + w_cost × R_cost - w_osc × P_oscillation
   ```

   **Components**:
   - R_latency: +1.0 at <50% SLA, linear to 0 at SLA, -2.0 at 2× SLA
   - R_efficiency: +1.0 when CPU in [60%, 75%] sweet spot, degrades outside
   - R_cost: +0.5 at min pods, -1.0 at max pods (linear interpolation)
   - P_oscillation: 1.0 penalty when scaling direction flips vs previous action

   **Default Weights**:
   - latency_weight = 1.0 (highest priority – SLA compliance)
   - efficiency_weight = 0.5
   - cost_weight = 0.3
   - oscillation_penalty = 0.5

4. Traffic Simulator (rl_environment/simulator.py)
   -------------------------------------------------
   **Purpose**: Diverse training scenarios for generalisation

   **Traffic Playlist** (21 patterns):
   - 9 daily patterns (varying amplitude, noise, peak hour)
   - 9 spike patterns (varying intensity, duration, timing)
   - 3 gradual ramp patterns (varying slope)

   **RotatingTrafficEnv**: On each episode reset(), loads a random
   pattern from the playlist so the agent never overfits to one scenario.

5. Scaling Agent (rl_agent/agent.py)
   -----------------------------------
   **Purpose**: Wrap Stable-Baselines3 for autoscaling

   **Supported Algorithms**:
   - PPO (Proximal Policy Optimisation) – default, stable for continuous control
   - DQN (Deep Q-Network) – lightweight alternative

   **Key Methods**:
   - train(total_timesteps, eval_env) – with EvalCallback + early stopping
   - predict(observation, deterministic) – returns (action_index, None)
   - save(path) / load(path) – policy persistence
   - from_pretrained(path, env) – load for fine-tuning or inference

6. Policy Trainer (policy_training/trainer.py)
   ---------------------------------------------
   **Purpose**: End-to-end training pipeline

   **Workflow**:
   1. Create training env (RotatingTrafficEnv with 21 patterns)
   2. Create evaluation env (single daily pattern)
   3. Build ScalingAgent with configured hyperparameters
   4. Train with EvalCallback (patience=5 evaluations)
   5. Save policy + training report JSON
   6. Print summary (duration, reward, scaling events)

   **CLI**:
   ```bash
   python -m autoscaler.policy_training.trainer \
       --algorithm ppo \
       --timesteps 100000 \
       --output models/rl_policy
   ```

7. Strategy Evaluator (policy_training/evaluate.py)
   --------------------------------------------------
   **Purpose**: Compare three scaling strategies on identical traffic

   **Strategies**:
   - Reactive: threshold-based HPA (scale up >70% CPU, down <40% CPU)
   - Predictive: Phase 4 ScalingEngine with LSTM predictions
   - RL Agent: trained PPO/DQN policy

   **Metrics Compared**:
   - Scaling events, avg/max replicas
   - Avg/max CPU%, avg/max latency
   - SLA violations, under/over-provisioned steps
   - Total cost (pod-steps)

   **CLI**:
   ```bash
   python -m autoscaler.policy_training.evaluate \
       --policy-dir models/rl_policy \
       --pattern daily
   ```

8. Inference Service (policy_inference/service.py)
   ------------------------------------------------
   **Purpose**: Real-time RL decisions in production

   **Features**:
   - Loads policy once at startup
   - reload_if_changed() checks file mtime for hot-reload
   - Returns RLScalingDecision (action, pod_delta, confidence, state_vector)
   - Falls back to action=2 (maintain) if no policy loaded

9. Experience Buffer (experience_buffer/buffer.py)
   ------------------------------------------------
   **Purpose**: Store production experience for online learning

   **Design**:
   - Pre-allocated numpy arrays (state, action, reward, next_state, done)
   - Ring buffer with configurable capacity (default 50,000)
   - Compressed .npz persistence (flush to disk periodically)
   - Random sampling for mini-batch training
   - is_ready_for_training checks min_retrain_samples threshold

10. Online Learner (online_learning/learner.py)
    ---------------------------------------------
    **Purpose**: Continuous policy improvement from production data

    **Workflow**:
    1. record_step() adds each production (s, a, r, s', done) to buffer
    2. should_retrain() checks buffer size + steps since last retrain
    3. retrain():
       a. Backup current policy
       b. Load policy into new agent
       c. Fine-tune on buffered experience
       d. Evaluate new vs old policy on eval environment
       e. Promote new policy if reward improves
       f. Clean up backup on success

11. RL Control Loop (k8s_controller/rl_loop.py)
    ---------------------------------------------
    **Purpose**: Production deployment of RL autoscaler

    **Iteration Cycle**:
    1. Collect current metrics from Prometheus/CloudWatch
    2. Run LSTM prediction (optional, Phase 4 integration)
    3. Build 10-dim state vector
    4. Query RL policy for action
    5. Apply scaling decision to Kubernetes
    6. Record experience (if online learning enabled)
    7. Trigger retrain if threshold reached

    **CLI**:
    ```bash
    python -m autoscaler.k8s_controller.rl_loop \
        --policy-dir models/rl_policy \
        --enable-online-learning \
        --interval 30
    ```

RL configuration reference
---------------------------
All settings via environment variables (autoscaler/config/settings.py):

| Variable                | Default          | Description                      |
|-------------------------|------------------|----------------------------------|
| RL_ALGORITHM            | ppo              | ppo or dqn                       |
| RL_LEARNING_RATE        | 0.0003           | Optimiser learning rate          |
| RL_GAMMA                | 0.99             | Discount factor                  |
| RL_N_STEPS              | 2048             | PPO rollout buffer size          |
| RL_BATCH_SIZE           | 64               | Mini-batch size                  |
| RL_N_EPOCHS             | 10               | PPO epochs per update            |
| RL_TOTAL_TIMESTEPS      | 100000           | Training budget                  |
| RL_ENT_COEF             | 0.01             | Entropy coefficient              |
| RL_CLIP_RANGE           | 0.2              | PPO clipping range               |
| RL_LATENCY_WEIGHT       | 1.0              | Reward: latency SLA weight       |
| RL_EFFICIENCY_WEIGHT    | 0.5              | Reward: CPU efficiency weight    |
| RL_COST_WEIGHT          | 0.3              | Reward: cost minimisation weight |
| RL_OSCILLATION_PENALTY  | 0.5              | Reward: direction-flip penalty   |
| RL_SLA_LATENCY_MS       | 500.0            | Latency SLA threshold (ms)      |
| RL_OPTIMAL_CPU_LOW      | 60.0             | CPU sweet spot lower bound %     |
| RL_OPTIMAL_CPU_HIGH     | 75.0             | CPU sweet spot upper bound %     |
| RL_BUFFER_CAPACITY      | 50000            | Experience buffer max size       |
| RL_RETRAIN_INTERVAL     | 10000            | Steps between online retrains    |
| RL_MIN_RETRAIN_SAMPLES  | 5000             | Min samples before retraining    |
| RL_POLICY_DIR           | models/rl_policy | Policy save/load directory       |

Training workflow
------------------
```
1. Generate Traffic Patterns (automatic)
   └─> TrafficPlaylist creates 21 patterns (daily, spike, ramp)
   └─> RotatingTrafficEnv loads random pattern each episode

2. Train RL Agent (on-demand or scheduled)
   └─> PolicyTrainer creates training + eval environments
   └─> ScalingAgent trains PPO/DQN with EvalCallback
   └─> Early stopping if no improvement for 5 evaluations
   └─> Saves policy weights + training report

3. Evaluate Policy (on-demand)
   └─> compare_strategies() runs 3-way comparison
   └─> Reactive HPA vs Predictive LSTM vs RL Agent
   └─> Reports cost savings, latency, SLA violations

4. Deploy to Production (manual)
   └─> RLAutoscalerLoop loads trained policy
   └─> Each iteration: collect → predict → decide → scale
   └─> Optional online learning for continuous adaptation

5. Online Learning (continuous, optional)
   └─> Production experience recorded to ring buffer
   └─> Periodic retraining when buffer threshold reached
   └─> New policy evaluated against current before promotion
   └─> Hot-reload via policy_inference service
```

Verified test results
---------------------
Training test (10,000 timesteps, PPO):
- Duration: 2.9 seconds
- Traffic patterns: 21 (9 daily + 9 spike + 3 ramp)
- Mean reward: 300.615
- Policy saved successfully

3-way comparison on daily traffic (288 steps):

| Metric              | Reactive | Predictive | RL Agent |
|---------------------|----------|------------|----------|
| Scaling Events      | 18       | 1          | 0        |
| Avg Replicas        | 11.22    | 2.71       | 2.0      |
| Max Replicas        | 20       | 3          | 2        |
| Avg CPU %           | 22.12    | 41.64      | 57.45    |
| Avg Latency (ms)    | 124.93   | 124.93     | 155.91   |
| Max Latency (ms)    | 223.34   | 223.34     | 991.56   |
| SLA Violations      | 0        | 0          | 1        |
| Total Cost          | 16160    | 3905       | 2870     |

- RL vs Reactive: 82.2% cost savings
- RL vs Predictive: 26.5% cost savings
- Note: With only 10k training steps the agent is under-trained.
  100k+ timesteps significantly improve latency and SLA compliance.

Integration with previous phases
---------------------------------
Phase 5 builds on all previous phases:

1. **Phase 1**: Application generates load for metrics
2. **Phase 2**: Infrastructure provides ASG, CloudWatch, ALB
3. **Phase 3**: Monitoring collects metrics continuously
4. **Phase 4**: Data collection + LSTM prediction pipeline
5. **Phase 5**: RL agent learns optimal scaling from experience

The RL pipeline:
- Prometheus/CloudWatch (Phase 3) → LSTM Predictor (Phase 4) → State Builder → RL Agent → K8s Controller
- Production metrics → Experience Buffer → Online Learner → Policy Update (continuous loop)

Dependencies
------------
Phase 5 adds two new Python dependencies (requirements-autoscaler.txt):

```
gymnasium>=0.29.0,<2.0        # RL environment framework
stable-baselines3>=2.2.0,<3.0 # PPO/DQN implementations
```

Both are lazy-imported so Phase 4 modules work without them installed.

CLI commands reference
----------------------
```bash
# Install dependencies
pip install -r requirements-autoscaler.txt

# Train a PPO policy (default)
python -m autoscaler.policy_training.trainer \
    --algorithm ppo \
    --timesteps 100000 \
    --output models/rl_policy

# Train a DQN policy
python -m autoscaler.policy_training.trainer \
    --algorithm dqn \
    --timesteps 50000 \
    --output models/rl_policy_dqn

# 3-way evaluation
python -m autoscaler.policy_training.evaluate \
    --policy-dir models/rl_policy \
    --pattern daily

# Production RL loop (dry run)
export K8S_DRY_RUN=true
python -m autoscaler.k8s_controller.rl_loop \
    --policy-dir models/rl_policy

# Production RL loop with online learning
export K8S_IN_CLUSTER=true
python -m autoscaler.k8s_controller.rl_loop \
    --policy-dir models/rl_policy \
    --enable-online-learning \
    --interval 30
```

Troubleshooting
---------------
1. **ImportError: gymnasium not found**:
   - Install RL dependencies: pip install -r requirements-autoscaler.txt
   - Phase 4 modules work without gymnasium (lazy imports)

2. **ImportError: stable_baselines3 not found**:
   - Install: pip install stable-baselines3>=2.2.0
   - Only needed for RL training and inference, not Phase 4

3. **Training converges too slowly**:
   - Increase timesteps (--timesteps 500000)
   - Adjust learning rate (RL_LEARNING_RATE=0.001)
   - Increase entropy coefficient (RL_ENT_COEF=0.05) for more exploration

4. **High SLA violations after training**:
   - Increase latency weight (RL_LATENCY_WEIGHT=2.0)
   - Decrease cost weight (RL_COST_WEIGHT=0.1)
   - Lower SLA threshold (RL_SLA_LATENCY_MS=300)
   - Train for more timesteps

5. **Policy oscillates in production**:
   - Increase oscillation penalty (RL_OSCILLATION_PENALTY=1.0)
   - Use deterministic=True in inference (default)
   - Enable cooldown in K8s controller

6. **Online learning degrades policy**:
   - Increase min_retrain_samples (RL_MIN_RETRAIN_SAMPLES=10000)
   - The learner evaluates new vs old before promoting
   - Check experience buffer for anomalous data
   - Backup policies are kept for manual rollback

7. **Out of memory during training**:
   - Reduce n_steps (RL_N_STEPS=1024)
   - Reduce batch_size (RL_BATCH_SIZE=32)
   - Reduce buffer_capacity (RL_BUFFER_CAPACITY=10000)

Deployment checklist
--------------------
Before deploying Phase 5:
- [ ] Phase 4 predictive pipeline is deployed and working
- [ ] LSTM model is trained and producing predictions
- [ ] requirements-autoscaler.txt dependencies installed
- [ ] RL policy trained (python -m autoscaler.policy_training.trainer)
- [ ] 3-way evaluation shows acceptable cost/latency trade-off
- [ ] K8S_DRY_RUN test passes without errors

After deploying Phase 5:
- [ ] RL control loop starts and loads policy
- [ ] Scaling decisions appear in logs
- [ ] Latency stays within SLA bounds
- [ ] Cost reduction observed vs reactive HPA
- [ ] Online learning (if enabled) records experience
- [ ] No excessive scaling oscillation
- [ ] Hot-reload works when new policy is trained

Design decisions and trade-offs
---------------------------------
1. **Discrete vs Continuous actions**: Chose Discrete(5) over continuous
   action space. Bounded pod deltas {-2,-1,0,+1,+2} prevent dangerous
   scaling jumps and are easier to reason about in production.

2. **PPO vs SAC/A2C**: PPO is the most stable on-policy algorithm for
   this problem size. SAC requires continuous actions; A2C is less sample
   efficient. DQN offered as lightweight alternative.

3. **Multi-objective reward vs constrained optimisation**: Weighted sum is
   simpler to tune and debug. Constraint-based (e.g., latency < SLA as hard
   constraint) would need Lagrangian methods – overkill for this scale.

4. **Traffic playlist vs domain randomisation**: 21 pre-generated patterns
   balance diversity with reproducibility. Full domain randomisation would
   make debugging harder.

5. **Online learning with evaluation gate**: New policies must beat the
   current policy on an eval environment before promotion. This prevents
   catastrophic forgetting from noisy production data.

6. **Lazy imports throughout**: gymnasium, stable-baselines3, torch, boto3,
   kubernetes all use lazy imports. Any module can be imported without
   installing unused dependencies.
