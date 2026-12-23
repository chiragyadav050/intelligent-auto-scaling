"""Compare scaling strategies on held-out traffic.

Every strategy runs in the same ``KubeScalingEnv``: same load, same latency
model, same one-step decision delay. Traces use noise seeds and shapes that
are not in the training playlist.

Strategies
  static_min   never scales (2 replicas) - catches a policy that does nothing
  static_peak  smallest fixed fleet with no SLA violation on the test set,
               chosen with hindsight
  threshold    +1 above 70% CPU, -1 below 30% (3-step cooldown)
  hpa          Kubernetes HPA formula, ceil(pods * utilisation / 70%), with
               5-minute scale-down stabilisation
  rl_agent     trained policy

Cost is reported in pod-hours. It is simulated, not a cloud bill.
"""

import argparse
import json
import math
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import RLConfig, ScalingConfig, load_config
from autoscaler.rl_environment.env import ACTION_MAP, KubeScalingEnv
from autoscaler.simulation.traffic import TrafficGenerator

STEP_HOURS = 5 / 60
TEST_SEED = 20_000  # training uses < 10_000
VALIDATION_SEED = 16_000

Trace = Tuple[str, List[MetricSnapshot]]
# policy(observation, info) -> target pod count
Policy = Callable[[np.ndarray, Dict[str, Any]], int]


def heldout_traces(seed: int = TEST_SEED, per_pattern: int = 10) -> List[Trace]:
    """Randomised daily, spike and ramp traces."""
    rng = np.random.default_rng(seed)
    gen = TrafficGenerator()
    traces: List[Trace] = []
    for i in range(per_pattern):
        traces.append(("daily", gen.generate_daily_pattern(
            base_cpu=float(rng.uniform(15, 35)),
            peak_cpu=float(rng.uniform(65, 95)),
            peak_hour=int(rng.integers(8, 21)),
            seed=seed + i,
        )))
        traces.append(("spike", gen.generate_spike_pattern(
            duration_hours=8,
            spike_cpu=float(rng.uniform(70, 95)),
            spike_start_hour=float(rng.uniform(1, 6)),
            spike_duration_minutes=int(rng.integers(20, 75)),
            seed=seed + 1000 + i,
        )))
        traces.append(("ramp", gen.generate_gradual_ramp(
            duration_hours=6,
            end_cpu=float(rng.uniform(65, 95)),
            seed=seed + 2000 + i,
        )))
    return traces


def static_policy(pods: int) -> Policy:
    return lambda obs, info: pods


def threshold_policy(up: float = 70.0, down: float = 30.0, cooldown: int = 3) -> Policy:
    since = cooldown

    def decide(obs: np.ndarray, info: Dict[str, Any]) -> int:
        nonlocal since
        since += 1
        pods, cpu = info["pod_count"], info["effective_cpu"]
        if since < cooldown or down <= cpu <= up:
            return pods
        since = 0
        return pods + (1 if cpu > up else -1)

    return decide


def hpa_policy(
    target: float = 70.0, tolerance: float = 0.1, stabilization: int = 2
) -> Policy:
    """Kubernetes HPA algorithm on max(CPU, memory).

    Like the default 5-minute scale-down stabilisation, it uses the highest
    recommendation of the last ``stabilization`` 5-minute steps.
    """
    recent: deque = deque(maxlen=stabilization)

    def decide(obs: np.ndarray, info: Dict[str, Any]) -> int:
        pods = info["pod_count"]
        ratio = max(info["effective_cpu"], info["effective_memory"]) / target
        want = pods if abs(ratio - 1.0) <= tolerance else math.ceil(pods * ratio)
        recent.append(want)
        return max(recent) if want < pods else want

    return decide


def agent_policy(agent: Any) -> Policy:
    def decide(obs: np.ndarray, info: Dict[str, Any]) -> int:
        action, _ = agent.predict(obs, deterministic=True)
        return info["pod_count"] + ACTION_MAP[int(action)]

    return decide


def run_policy(
    name: str,
    make_policy: Callable[[], Policy],
    traces: List[Trace],
    rl_config: Optional[RLConfig] = None,
    scaling_config: Optional[ScalingConfig] = None,
) -> Dict[str, Any]:
    """Run one strategy over every trace and aggregate the metrics."""
    cfg = rl_config or RLConfig()
    pods: List[int] = []
    cpu: List[float] = []
    lat: List[float] = []
    ups = downs = 0
    reward = 0.0
    for _, traffic in traces:
        env = KubeScalingEnv(traffic, rl_config=cfg, scaling_config=scaling_config)
        policy = make_policy()
        obs, info = env.reset()
        while True:
            obs, r, done, _, nxt = env.step_to(policy(obs, info))
            if done:
                break
            info = nxt
            reward += r
            ups += info["action_delta"] > 0
            downs += info["action_delta"] < 0
            pods.append(info["pod_count"])
            cpu.append(info["effective_cpu"])
            lat.append(info["effective_latency"])
    violations = int(np.sum(np.array(lat) > cfg.sla_latency_ms))
    return {
        "name": name,
        "total_scaling_events": int(ups + downs),
        "scale_up_events": int(ups),
        "scale_down_events": int(downs),
        "avg_replicas": round(float(np.mean(pods)), 2),
        "max_replicas": int(max(pods)),
        "avg_cpu": round(float(np.mean(cpu)), 2),
        "avg_latency": round(float(np.mean(lat)), 2),
        "p95_latency": round(float(np.percentile(lat, 95)), 2),
        "max_latency": round(float(max(lat)), 2),
        "sla_violations": violations,
        "sla_violation_pct": round(100 * violations / len(lat), 2),
        "over_provisioned_steps": int(np.sum(np.array(cpu) < 20)),
        "under_provisioned_steps": int(np.sum(np.array(cpu) > 90)),
        "total_cost": round(float(np.sum(pods)) * STEP_HOURS, 1),
        "avg_reward": round(reward / len(lat), 4),
    }


def compare_strategies(
    traces: List[Trace],
    policy_dir: str,
    rl_config: Optional[RLConfig] = None,
    scaling_config: Optional[ScalingConfig] = None,
    pattern_name: str = "all",
) -> Dict[str, Any]:
    from autoscaler.rl_agent.agent import ScalingAgent

    cfg = rl_config or RLConfig()
    sc = scaling_config or ScalingConfig()

    def run(name: str, make: Callable[[], Policy]) -> Dict[str, Any]:
        return run_policy(name, make, traces, cfg, sc)

    agent = ScalingAgent.from_pretrained(
        policy_dir, env=KubeScalingEnv(traces[0][1], rl_config=cfg, scaling_config=sc),
        config=cfg,
    )
    results = {"static_min": run("static_min", lambda: static_policy(sc.min_replicas))}
    for n in range(sc.min_replicas, sc.max_replicas + 1):
        peak = run("static_peak", lambda: static_policy(n))
        if peak["sla_violations"] == 0:
            break
    results["static_peak"] = peak
    results["threshold"] = run("threshold", threshold_policy)
    results["hpa"] = run("hpa", hpa_policy)
    results["rl_agent"] = run("rl_agent", lambda: agent_policy(agent))

    rl = results["rl_agent"]

    def versus(base: Dict[str, Any]) -> Dict[str, Any]:
        def pct(key: str) -> float:
            return round(100 * (base[key] - rl[key]) / base[key], 1) if base[key] else 0.0

        return {
            "cost_savings_pct": pct("total_cost"),
            "latency_improvement_pct": pct("avg_latency"),
            "fewer_sla_violations": base["sla_violations"] - rl["sla_violations"],
            "fewer_scaling_events": base["total_scaling_events"] - rl["total_scaling_events"],
        }

    return {
        "pattern": pattern_name,
        "traces": len(traces),
        "duration_steps": sum(len(t) - 1 for _, t in traces),
        "cost_unit": "pod-hours",
        "strategies": results,
        # "reactive" = the threshold autoscaler (key read by the dashboard)
        "rl_vs_reactive": versus(results["threshold"]),
        "rl_vs_hpa": versus(results["hpa"]),
        "rl_vs_static_peak": versus(results["static_peak"]),
    }


def print_comparison(report: Dict[str, Any]) -> None:
    print(f"\n{report['pattern']}: {report['traces']} held-out traces, "
          f"{report['duration_steps']} steps")
    print(f"{'Strategy':<12} {'Avg pods':>9} {'Pod-hours':>10} {'SLA viol.':>10} "
          f"{'p95 ms':>8} {'Events':>7} {'Reward':>8}")
    for s in report["strategies"].values():
        print(f"{s['name']:<12} {s['avg_replicas']:>9} {s['total_cost']:>10} "
              f"{s['sla_violation_pct']:>9}% {s['p95_latency']:>8} "
              f"{s['total_scaling_events']:>7} {s['avg_reward']:>8}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--policy-dir", default="models/rl_policy")
    parser.add_argument("--pattern", choices=["all", "daily", "spike", "ramp"], default="all")
    parser.add_argument("--output", default="evaluation_report.json")
    args = parser.parse_args()
    config = load_config()

    traces = [t for t in heldout_traces() if args.pattern in ("all", t[0])]
    report = compare_strategies(
        traces, args.policy_dir, config.rl, config.scaling, args.pattern
    )
    print_comparison(report)
    Path(args.output).write_text(json.dumps(report, indent=2))
    print(f"\nReport saved to {args.output}")


if __name__ == "__main__":
    main()
