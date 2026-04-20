"""3-way policy evaluation: Reactive vs Predictive vs RL.

Runs all three scaling strategies on the same traffic trace and
produces a side-by-side comparison report.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.simulation.traffic import TrafficGenerator
from autoscaler.simulation.simulator import ReactiveScaler, SLA_LATENCY_MS
from autoscaler.scaling_engine.engine import ScalingEngine
from autoscaler.predictor.result import PredictionResult
from autoscaler.rl_environment.env import ACTION_MAP, KubeScalingEnv
from autoscaler.rl_environment.state import StateBuilder
from autoscaler.config.settings import RLConfig, ScalingConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StrategyResult:
    """Metrics for a single strategy."""
    name: str
    total_scaling_events: int = 0
    scale_up_events: int = 0
    scale_down_events: int = 0
    avg_replicas: float = 0.0
    max_replicas: int = 0
    avg_cpu: float = 0.0
    avg_latency: float = 0.0
    max_latency: float = 0.0
    sla_violations: int = 0
    over_provisioned_steps: int = 0
    under_provisioned_steps: int = 0
    total_cost: float = 0.0  # replica-steps

    def to_dict(self) -> Dict:
        return {k: v for k, v in self.__dict__.items()}


def _effective_cpu(raw_cpu: float, pods: int) -> float:
    base = 2
    return float(np.clip(raw_cpu * (base / max(1, pods)), 0, 100))


def _simulate_latency(cpu_pct: float, base_lat: float) -> float:
    if cpu_pct >= 95:
        return base_lat * 5.0
    elif cpu_pct >= 80:
        return base_lat * (1.0 + (cpu_pct - 80) / 10.0)
    return base_lat


def _run_reactive(
    traffic: List[MetricSnapshot],
    config: ScalingConfig,
    interval: int = 5,
) -> StrategyResult:
    """Simulate reactive HPA scaling."""
    scaler = ReactiveScaler(
        scale_up_threshold=config.target_cpu,
        scale_down_threshold=config.scale_down_threshold * 100,
        min_replicas=config.min_replicas,
        max_replicas=config.max_replicas,
    )
    result = StrategyResult(name="reactive")
    replicas = config.min_replicas
    replica_hist, cpu_hist, lat_hist = [], [], []

    for snap in traffic:
        prev = replicas
        replicas = scaler.decide(snap, replicas)
        if replicas > prev:
            result.scale_up_events += 1
            result.total_scaling_events += 1
        elif replicas < prev:
            result.scale_down_events += 1
            result.total_scaling_events += 1

        eff_cpu = _effective_cpu(snap.cpu_utilization, replicas)
        lat = _simulate_latency(eff_cpu, snap.response_latency)

        replica_hist.append(replicas)
        cpu_hist.append(eff_cpu)
        lat_hist.append(lat)

        if lat > SLA_LATENCY_MS:
            result.sla_violations += 1
        if eff_cpu < 20:
            result.over_provisioned_steps += 1
        if eff_cpu > 90:
            result.under_provisioned_steps += 1
        result.total_cost += replicas * interval

    result.avg_replicas = round(float(np.mean(replica_hist)), 2)
    result.max_replicas = max(replica_hist)
    result.avg_cpu = round(float(np.mean(cpu_hist)), 2)
    result.avg_latency = round(float(np.mean(lat_hist)), 2)
    result.max_latency = round(float(np.max(lat_hist)), 2)
    return result


def _run_predictive(
    traffic: List[MetricSnapshot],
    config: ScalingConfig,
    interval: int = 5,
) -> StrategyResult:
    """Simulate Phase 4 predictive scaling."""
    engine = ScalingEngine(config=config)
    result = StrategyResult(name="predictive")
    replicas = config.min_replicas
    replica_hist, cpu_hist, lat_hist = [], [], []

    # Generate lookahead predictions
    horizon = 3
    for i, snap in enumerate(traffic):
        future_idx = min(i + horizon, len(traffic) - 1)
        future = traffic[future_idx]
        pred = PredictionResult(
            timestamp=snap.timestamp,
            prediction_horizon_minutes=horizon * 5,
            predicted_cpu=future.cpu_utilization,
            predicted_memory=future.memory_usage,
            predicted_request_rate=future.request_rate,
            confidence=0.85,
        )

        decision = engine.decide(pred, replicas)
        prev = replicas
        if not decision.suppressed:
            replicas = decision.desired_replicas

        if replicas > prev:
            result.scale_up_events += 1
            result.total_scaling_events += 1
        elif replicas < prev:
            result.scale_down_events += 1
            result.total_scaling_events += 1

        eff_cpu = _effective_cpu(snap.cpu_utilization, replicas)
        lat = _simulate_latency(eff_cpu, snap.response_latency)

        replica_hist.append(replicas)
        cpu_hist.append(eff_cpu)
        lat_hist.append(lat)

        if lat > SLA_LATENCY_MS:
            result.sla_violations += 1
        if eff_cpu < 20:
            result.over_provisioned_steps += 1
        if eff_cpu > 90:
            result.under_provisioned_steps += 1
        result.total_cost += replicas * interval

    result.avg_replicas = round(float(np.mean(replica_hist)), 2)
    result.max_replicas = max(replica_hist)
    result.avg_cpu = round(float(np.mean(cpu_hist)), 2)
    result.avg_latency = round(float(np.mean(lat_hist)), 2)
    result.max_latency = round(float(np.max(lat_hist)), 2)
    return result


def _run_rl(
    traffic: List[MetricSnapshot],
    policy_dir: str,
    rl_config: RLConfig,
    scaling_config: ScalingConfig,
    interval: int = 5,
) -> StrategyResult:
    """Simulate RL policy scaling."""
    from autoscaler.rl_agent.agent import ScalingAgent

    env = KubeScalingEnv(
        traffic=traffic,
        rl_config=rl_config,
        scaling_config=scaling_config,
    )

    agent = ScalingAgent(env=env, config=rl_config)
    try:
        agent.load(policy_dir)
    except Exception as e:
        logger.error("Failed to load RL policy: %s", e)
        raise

    result = StrategyResult(name="rl_agent")

    obs, info = env.reset()
    replicas = scaling_config.min_replicas
    replica_hist, cpu_hist, lat_hist = [], [], []
    done = False
    step_idx = 0

    while not done:
        action, _ = agent.predict(obs, deterministic=True)
        obs, reward, terminated, truncated, info = env.step(action)
        done = terminated or truncated

        if done:
            break

        pods = info.get("pod_count", replicas)
        prev = replicas
        replicas = pods

        if replicas > prev:
            result.scale_up_events += 1
            result.total_scaling_events += 1
        elif replicas < prev:
            result.scale_down_events += 1
            result.total_scaling_events += 1

        eff_cpu = info.get("effective_cpu", 50.0)
        lat = info.get("effective_latency", 100.0)

        replica_hist.append(replicas)
        cpu_hist.append(eff_cpu)
        lat_hist.append(lat)

        if lat > SLA_LATENCY_MS:
            result.sla_violations += 1
        if eff_cpu < 20:
            result.over_provisioned_steps += 1
        if eff_cpu > 90:
            result.under_provisioned_steps += 1
        result.total_cost += replicas * interval

    if replica_hist:
        result.avg_replicas = round(float(np.mean(replica_hist)), 2)
        result.max_replicas = max(replica_hist)
        result.avg_cpu = round(float(np.mean(cpu_hist)), 2)
        result.avg_latency = round(float(np.mean(lat_hist)), 2)
        result.max_latency = round(float(np.max(lat_hist)), 2)

    return result


def compare_strategies(
    traffic: List[MetricSnapshot],
    policy_dir: str,
    rl_config: Optional[RLConfig] = None,
    scaling_config: Optional[ScalingConfig] = None,
    pattern_name: str = "custom",
) -> Dict[str, Any]:
    """Run all three strategies and produce comparison report."""
    rl_cfg = rl_config or RLConfig()
    sc_cfg = scaling_config or ScalingConfig()

    logger.info("Running 3-way comparison on '%s' (%d steps)", pattern_name, len(traffic))

    reactive = _run_reactive(traffic, sc_cfg)
    predictive = _run_predictive(traffic, sc_cfg)
    rl = _run_rl(traffic, policy_dir, rl_cfg, sc_cfg)

    # Compute improvements
    def pct_change(old: float, new: float) -> float:
        if old == 0:
            return 0.0
        return round(((old - new) / old) * 100, 1)

    report = {
        "pattern": pattern_name,
        "duration_steps": len(traffic),
        "strategies": {
            "reactive": reactive.to_dict(),
            "predictive": predictive.to_dict(),
            "rl_agent": rl.to_dict(),
        },
        "rl_vs_reactive": {
            "cost_savings_pct": pct_change(reactive.total_cost, rl.total_cost),
            "latency_improvement_pct": pct_change(reactive.avg_latency, rl.avg_latency),
            "fewer_sla_violations": reactive.sla_violations - rl.sla_violations,
            "fewer_scaling_events": reactive.total_scaling_events - rl.total_scaling_events,
        },
        "rl_vs_predictive": {
            "cost_savings_pct": pct_change(predictive.total_cost, rl.total_cost),
            "latency_improvement_pct": pct_change(predictive.avg_latency, rl.avg_latency),
            "fewer_sla_violations": predictive.sla_violations - rl.sla_violations,
            "fewer_scaling_events": predictive.total_scaling_events - rl.total_scaling_events,
        },
    }
    return report


def print_comparison(report: Dict[str, Any]) -> None:
    """Print the 3-way comparison report."""
    strats = report["strategies"]
    r = strats["reactive"]
    p = strats["predictive"]
    a = strats["rl_agent"]

    print("\n" + "=" * 80)
    print("3-WAY COMPARISON: Reactive vs Predictive vs RL Agent")
    print("=" * 80)
    print(f"Traffic pattern: {report['pattern']} ({report['duration_steps']} steps)")
    print("-" * 80)
    header = f"{'Metric':<30} {'Reactive':>14} {'Predictive':>14} {'RL Agent':>14}"
    print(header)
    print("-" * 80)

    rows = [
        ("Scaling Events", "total_scaling_events"),
        ("Avg Replicas", "avg_replicas"),
        ("Max Replicas", "max_replicas"),
        ("Avg CPU %", "avg_cpu"),
        ("Avg Latency (ms)", "avg_latency"),
        ("Max Latency (ms)", "max_latency"),
        ("SLA Violations", "sla_violations"),
        ("Under-provisioned", "under_provisioned_steps"),
        ("Over-provisioned", "over_provisioned_steps"),
        ("Total Cost", "total_cost"),
    ]

    for label, key in rows:
        print(f"{label:<30} {r[key]:>14} {p[key]:>14} {a[key]:>14}")

    print("-" * 80)
    rv = report["rl_vs_reactive"]
    pv = report["rl_vs_predictive"]
    print("RL vs Reactive:")
    print(f"  Cost savings:     {rv['cost_savings_pct']:+.1f}%")
    print(f"  Latency improve:  {rv['latency_improvement_pct']:+.1f}%")
    print(f"  Fewer SLA viols:  {rv['fewer_sla_violations']:+d}")
    print()
    print("RL vs Predictive:")
    print(f"  Cost savings:     {pv['cost_savings_pct']:+.1f}%")
    print(f"  Latency improve:  {pv['latency_improvement_pct']:+.1f}%")
    print(f"  Fewer SLA viols:  {pv['fewer_sla_violations']:+d}")
    print("=" * 80)


def main():
    import argparse
    from autoscaler.config.settings import load_config

    parser = argparse.ArgumentParser(
        description="Compare Reactive vs Predictive vs RL scaling"
    )
    parser.add_argument(
        "--policy-dir",
        default="models/rl_policy",
        help="Trained RL policy directory",
    )
    parser.add_argument(
        "--pattern",
        choices=["daily", "spike", "ramp"],
        default="daily",
    )
    parser.add_argument(
        "--output",
        default="evaluation_report.json",
    )

    args = parser.parse_args()
    config = load_config()

    gen = TrafficGenerator()
    if args.pattern == "daily":
        traffic = gen.generate_daily_pattern(duration_hours=24)
    elif args.pattern == "spike":
        traffic = gen.generate_spike_pattern(duration_hours=8)
    else:
        traffic = gen.generate_gradual_ramp(duration_hours=6)

    report = compare_strategies(
        traffic=traffic,
        policy_dir=args.policy_dir,
        rl_config=config.rl,
        scaling_config=config.scaling,
        pattern_name=args.pattern,
    )

    print_comparison(report)

    with open(args.output, "w") as f:
        json.dump(report, f, indent=2)
    print(f"\nReport saved to {args.output}")


if __name__ == "__main__":
    main()
