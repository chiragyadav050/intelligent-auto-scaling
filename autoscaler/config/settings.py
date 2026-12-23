"""
Central configuration for the autoscaler system.

All settings are loaded from environment variables with sensible defaults.
"""

from dataclasses import dataclass, field
from typing import List
import os


@dataclass(frozen=True)
class PrometheusConfig:
    """Prometheus connection settings."""
    url: str = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    query_timeout: int = int(os.getenv("PROMETHEUS_TIMEOUT", "30"))


@dataclass(frozen=True)
class CloudWatchConfig:
    """AWS CloudWatch settings."""
    region: str = os.getenv("AWS_REGION", "us-east-1")
    namespace: str = os.getenv("CW_NAMESPACE", "IntelligentAutoScaling")
    period: int = int(os.getenv("CW_PERIOD", "300"))  # 5 minutes


@dataclass(frozen=True)
class CollectorConfig:
    """Metrics collector settings."""
    source: str = os.getenv("METRICS_SOURCE", "prometheus")  # "prometheus" or "cloudwatch"
    scrape_interval: int = int(os.getenv("SCRAPE_INTERVAL", "60"))
    metrics: tuple = (
        "cpu_utilization",
        "memory_usage",
        "request_rate",
        "network_in",
        "network_out",
        "pod_count",
        "response_latency",
    )
    prometheus: PrometheusConfig = field(default_factory=PrometheusConfig)
    cloudwatch: CloudWatchConfig = field(default_factory=CloudWatchConfig)


@dataclass(frozen=True)
class DatasetConfig:
    """Dataset builder settings."""
    lookback_minutes: int = int(os.getenv("LOOKBACK_MINUTES", "60"))
    prediction_horizon_minutes: int = int(os.getenv("PREDICTION_HORIZON", "15"))
    sequence_length: int = int(os.getenv("SEQUENCE_LENGTH", "12"))  # 12 * 5min = 60min
    train_split: float = float(os.getenv("TRAIN_SPLIT", "0.8"))
    val_split: float = float(os.getenv("VAL_SPLIT", "0.1"))
    feature_columns: tuple = (
        "cpu_utilization",
        "memory_usage",
        "request_rate",
        "network_in",
        "network_out",
        "pod_count",
        "hour",
        "day_of_week",
        "is_weekend",
    )


@dataclass(frozen=True)
class ModelConfig:
    """ML model training settings."""
    model_type: str = os.getenv("MODEL_TYPE", "lstm")  # "lstm", "xgboost", "transformer"
    hidden_size: int = int(os.getenv("HIDDEN_SIZE", "64"))
    num_layers: int = int(os.getenv("NUM_LAYERS", "2"))
    dropout: float = float(os.getenv("DROPOUT", "0.2"))
    learning_rate: float = float(os.getenv("LEARNING_RATE", "0.001"))
    batch_size: int = int(os.getenv("BATCH_SIZE", "32"))
    epochs: int = int(os.getenv("EPOCHS", "100"))
    early_stopping_patience: int = int(os.getenv("EARLY_STOPPING_PATIENCE", "10"))
    model_dir: str = os.getenv("MODEL_DIR", "models/")


@dataclass(frozen=True)
class ScalingConfig:
    """Scaling decision engine settings."""
    min_replicas: int = int(os.getenv("MIN_REPLICAS", "2"))
    max_replicas: int = int(os.getenv("MAX_REPLICAS", "20"))
    target_cpu: float = float(os.getenv("TARGET_CPU", "70.0"))
    target_memory: float = float(os.getenv("TARGET_MEMORY", "80.0"))
    scale_up_threshold: float = float(os.getenv("SCALE_UP_THRESHOLD", "0.8"))
    scale_down_threshold: float = float(os.getenv("SCALE_DOWN_THRESHOLD", "0.3"))
    cooldown_seconds: int = int(os.getenv("COOLDOWN_SECONDS", "300"))
    safety_margin: float = float(os.getenv("SAFETY_MARGIN", "0.2"))  # 20% headroom
    oscillation_window: int = int(os.getenv("OSCILLATION_WINDOW", "5"))
    stabilization_seconds: int = int(os.getenv("STABILIZATION_SECONDS", "300"))


@dataclass(frozen=True)
class KubernetesConfig:
    """Kubernetes integration settings."""
    namespace: str = os.getenv("K8S_NAMESPACE", "default")
    deployment_name: str = os.getenv("K8S_DEPLOYMENT", "web-app")
    kubeconfig: str = os.getenv("KUBECONFIG", "")
    in_cluster: bool = os.getenv("K8S_IN_CLUSTER", "false").lower() == "true"
    dry_run: bool = os.getenv("K8S_DRY_RUN", "true").lower() == "true"


@dataclass(frozen=True)
class RLConfig:
    """Reinforcement learning settings (Phase 5)."""
    algorithm: str = os.getenv("RL_ALGORITHM", "ppo")  # "ppo" or "dqn"
    learning_rate: float = float(os.getenv("RL_LEARNING_RATE", "0.0003"))
    gamma: float = float(os.getenv("RL_GAMMA", "0.99"))
    n_steps: int = int(os.getenv("RL_N_STEPS", "2048"))
    batch_size: int = int(os.getenv("RL_BATCH_SIZE", "64"))
    n_epochs: int = int(os.getenv("RL_N_EPOCHS", "10"))
    total_timesteps: int = int(os.getenv("RL_TOTAL_TIMESTEPS", "100000"))
    ent_coef: float = float(os.getenv("RL_ENT_COEF", "0.01"))
    clip_range: float = float(os.getenv("RL_CLIP_RANGE", "0.2"))
    # Reward weights
    latency_weight: float = float(os.getenv("RL_LATENCY_WEIGHT", "1.0"))
    efficiency_weight: float = float(os.getenv("RL_EFFICIENCY_WEIGHT", "0.5"))
    cost_weight: float = float(os.getenv("RL_COST_WEIGHT", "0.3"))
    oscillation_penalty: float = float(os.getenv("RL_OSCILLATION_PENALTY", "0.5"))
    # Environment
    # Traces are recorded as CPU % on 2 pods. Scaling them up makes the peak
    # need ~10+ pods, so the agent has a real scaling problem to solve.
    load_scale: float = float(os.getenv("RL_LOAD_SCALE", "4.0"))
    sla_latency_ms: float = float(os.getenv("RL_SLA_LATENCY_MS", "500.0"))
    optimal_cpu_low: float = float(os.getenv("RL_OPTIMAL_CPU_LOW", "60.0"))
    optimal_cpu_high: float = float(os.getenv("RL_OPTIMAL_CPU_HIGH", "75.0"))
    # Experience buffer
    buffer_capacity: int = int(os.getenv("RL_BUFFER_CAPACITY", "50000"))
    retrain_interval_steps: int = int(os.getenv("RL_RETRAIN_INTERVAL", "10000"))
    min_retrain_samples: int = int(os.getenv("RL_MIN_RETRAIN_SAMPLES", "5000"))
    policy_dir: str = os.getenv("RL_POLICY_DIR", "models/rl_policy")


@dataclass(frozen=True)
class ServiceConfig:
    """Per-service scaling policy (Phase 6)."""
    name: str = os.getenv("SERVICE_NAME", "web-app")
    min_replicas: int = int(os.getenv("SERVICE_MIN_REPLICAS", "2"))
    max_replicas: int = int(os.getenv("SERVICE_MAX_REPLICAS", "20"))
    target_cpu: float = float(os.getenv("SERVICE_TARGET_CPU", "70.0"))
    target_memory: float = float(os.getenv("SERVICE_TARGET_MEMORY", "80.0"))
    priority: int = int(os.getenv("SERVICE_PRIORITY", "1"))  # higher = scale first
    sla_latency_ms: float = float(os.getenv("SERVICE_SLA_MS", "500.0"))


@dataclass(frozen=True)
class AnomalyConfig:
    """Anomaly detection settings (Phase 6)."""
    enabled: bool = os.getenv("ANOMALY_ENABLED", "true").lower() == "true"
    window_size: int = int(os.getenv("ANOMALY_WINDOW", "60"))  # lookback samples
    contamination: float = float(os.getenv("ANOMALY_CONTAMINATION", "0.05"))
    z_score_threshold: float = float(os.getenv("ANOMALY_Z_THRESHOLD", "3.0"))
    latency_spike_factor: float = float(os.getenv("ANOMALY_LATENCY_SPIKE", "2.0"))
    memory_leak_slope: float = float(os.getenv("ANOMALY_MEM_LEAK_SLOPE", "0.5"))
    cooldown_seconds: int = int(os.getenv("ANOMALY_COOLDOWN", "120"))


@dataclass(frozen=True)
class CostConfig:
    """Cost optimization settings (Phase 6)."""
    cpu_cost_per_hour: float = float(os.getenv("COST_CPU_HOUR", "0.05"))
    memory_cost_per_gb_hour: float = float(os.getenv("COST_MEM_GB_HOUR", "0.01"))
    pod_base_cost_per_hour: float = float(os.getenv("COST_POD_HOUR", "0.02"))
    idle_cpu_threshold: float = float(os.getenv("COST_IDLE_CPU", "10.0"))
    idle_duration_minutes: int = int(os.getenv("COST_IDLE_MINUTES", "30"))
    batch_window_start_hour: int = int(os.getenv("COST_BATCH_START", "2"))  # 2 AM
    batch_window_end_hour: int = int(os.getenv("COST_BATCH_END", "6"))  # 6 AM


@dataclass(frozen=True)
class ClusterConfig:
    """Cluster-level optimization settings (Phase 6)."""
    node_cpu_capacity: float = float(os.getenv("CLUSTER_NODE_CPU", "4000.0"))  # millicores
    node_memory_capacity_mb: float = float(os.getenv("CLUSTER_NODE_MEM_MB", "8192.0"))
    fragmentation_threshold: float = float(os.getenv("CLUSTER_FRAG_THRESHOLD", "0.3"))
    bin_packing_strategy: str = os.getenv("CLUSTER_BIN_PACK", "best_fit")  # best_fit, first_fit
    rebalance_interval_minutes: int = int(os.getenv("CLUSTER_REBALANCE_MIN", "15"))


@dataclass(frozen=True)
class MultiAgentConfig:
    """Multi-agent RL settings (Phase 6)."""
    shared_reward_weight: float = float(os.getenv("MA_SHARED_REWARD", "0.3"))
    communication_dim: int = int(os.getenv("MA_COMM_DIM", "8"))
    coordination_penalty: float = float(os.getenv("MA_COORD_PENALTY", "0.2"))
    agent_policy_dir: str = os.getenv("MA_POLICY_DIR", "models/multi_agent")


@dataclass(frozen=True)
class ControlPlaneConfig:
    """Distributed control plane settings (Phase 6)."""
    backend: str = os.getenv("CP_BACKEND", "redis")  # "redis" or "kafka"
    redis_url: str = os.getenv("CP_REDIS_URL", "redis://localhost:6379/0")
    kafka_brokers: str = os.getenv("CP_KAFKA_BROKERS", "localhost:9092")
    channel_prefix: str = os.getenv("CP_CHANNEL_PREFIX", "autoscaler")
    heartbeat_seconds: int = int(os.getenv("CP_HEARTBEAT", "10"))


@dataclass(frozen=True)
class SafetyConfig:
    """Production safety settings (Phase 6)."""
    max_scale_step: int = int(os.getenv("SAFETY_MAX_STEP", "5"))
    circuit_breaker_threshold: int = int(os.getenv("SAFETY_CB_THRESHOLD", "3"))
    circuit_breaker_timeout_seconds: int = int(os.getenv("SAFETY_CB_TIMEOUT", "300"))
    rollback_window_seconds: int = int(os.getenv("SAFETY_ROLLBACK_WINDOW", "600"))
    fallback_to_hpa: bool = os.getenv("SAFETY_FALLBACK_HPA", "true").lower() == "true"
    max_error_rate_pct: float = float(os.getenv("SAFETY_MAX_ERROR_PCT", "5.0"))
    health_check_interval: int = int(os.getenv("SAFETY_HC_INTERVAL", "30"))


@dataclass(frozen=True)
class AutoscalerConfig:
    """Root configuration combining all sub-configs."""
    collector: CollectorConfig = field(default_factory=CollectorConfig)
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    model: ModelConfig = field(default_factory=ModelConfig)
    scaling: ScalingConfig = field(default_factory=ScalingConfig)
    kubernetes: KubernetesConfig = field(default_factory=KubernetesConfig)
    rl: RLConfig = field(default_factory=RLConfig)
    # Phase 6
    anomaly: AnomalyConfig = field(default_factory=AnomalyConfig)
    cost: CostConfig = field(default_factory=CostConfig)
    cluster: ClusterConfig = field(default_factory=ClusterConfig)
    multi_agent: MultiAgentConfig = field(default_factory=MultiAgentConfig)
    control_plane: ControlPlaneConfig = field(default_factory=ControlPlaneConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)


def load_config() -> AutoscalerConfig:
    """Load configuration from environment variables."""
    return AutoscalerConfig()
