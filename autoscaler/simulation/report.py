"""Simulation reporting and comparison."""

import json
from dataclasses import dataclass, field
from typing import Dict, List

from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StrategyMetrics:
    """Metrics collected for a single scaling strategy."""
    name: str
    total_scaling_events: int = 0
    scale_up_events: int = 0
    scale_down_events: int = 0
    avg_replicas: float = 0.0
    max_replicas: int = 0
    avg_cpu_utilization: float = 0.0
    avg_response_latency: float = 0.0
    max_response_latency: float = 0.0
    sla_violations: int = 0  # Latency > threshold
    over_provisioned_minutes: int = 0  # CPU < 20%
    under_provisioned_minutes: int = 0  # CPU > 90%
    total_cost_units: float = 0.0  # replica-minutes

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "total_scaling_events": self.total_scaling_events,
            "scale_up_events": self.scale_up_events,
            "scale_down_events": self.scale_down_events,
            "avg_replicas": round(self.avg_replicas, 2),
            "max_replicas": self.max_replicas,
            "avg_cpu_utilization": round(self.avg_cpu_utilization, 2),
            "avg_response_latency": round(self.avg_response_latency, 2),
            "max_response_latency": round(self.max_response_latency, 2),
            "sla_violations": self.sla_violations,
            "over_provisioned_minutes": self.over_provisioned_minutes,
            "under_provisioned_minutes": self.under_provisioned_minutes,
            "total_cost_units": round(self.total_cost_units, 2),
        }


@dataclass
class SimulationReport:
    """Comparison report between reactive and predictive scaling."""
    reactive: StrategyMetrics = field(default_factory=lambda: StrategyMetrics("reactive"))
    predictive: StrategyMetrics = field(default_factory=lambda: StrategyMetrics("predictive"))
    duration_minutes: int = 0
    traffic_pattern: str = ""

    def summary(self) -> Dict:
        """Generate comparative summary."""
        r = self.reactive
        p = self.predictive

        cost_savings = 0.0
        if r.total_cost_units > 0:
            cost_savings = ((r.total_cost_units - p.total_cost_units) / r.total_cost_units) * 100

        latency_improvement = 0.0
        if r.avg_response_latency > 0:
            latency_improvement = (
                (r.avg_response_latency - p.avg_response_latency) / r.avg_response_latency
            ) * 100

        return {
            "duration_minutes": self.duration_minutes,
            "traffic_pattern": self.traffic_pattern,
            "reactive": r.to_dict(),
            "predictive": p.to_dict(),
            "comparison": {
                "cost_savings_pct": round(cost_savings, 1),
                "latency_improvement_pct": round(latency_improvement, 1),
                "fewer_sla_violations": r.sla_violations - p.sla_violations,
                "fewer_scaling_events": r.total_scaling_events - p.total_scaling_events,
                "less_under_provisioned_min": (
                    r.under_provisioned_minutes - p.under_provisioned_minutes
                ),
            },
        }

    def print_report(self) -> None:
        """Print a human-readable comparison report."""
        s = self.summary()

        print("\n" + "=" * 70)
        print("SIMULATION REPORT: Reactive vs Predictive Scaling")
        print("=" * 70)
        print(f"Duration: {s['duration_minutes']} minutes")
        print(f"Traffic Pattern: {s['traffic_pattern']}")
        print("-" * 70)
        print(f"{'Metric':<35} {'Reactive':>15} {'Predictive':>15}")
        print("-" * 70)

        r, p = s["reactive"], s["predictive"]
        rows = [
            ("Scaling Events", r["total_scaling_events"], p["total_scaling_events"]),
            ("Avg Replicas", r["avg_replicas"], p["avg_replicas"]),
            ("Max Replicas", r["max_replicas"], p["max_replicas"]),
            ("Avg CPU %", r["avg_cpu_utilization"], p["avg_cpu_utilization"]),
            ("Avg Latency (ms)", r["avg_response_latency"], p["avg_response_latency"]),
            ("Max Latency (ms)", r["max_response_latency"], p["max_response_latency"]),
            ("SLA Violations", r["sla_violations"], p["sla_violations"]),
            ("Under-provisioned (min)", r["under_provisioned_minutes"], p["under_provisioned_minutes"]),
            ("Over-provisioned (min)", r["over_provisioned_minutes"], p["over_provisioned_minutes"]),
            ("Cost (replica-min)", r["total_cost_units"], p["total_cost_units"]),
        ]

        for label, rv, pv in rows:
            print(f"{label:<35} {rv:>15} {pv:>15}")

        c = s["comparison"]
        print("-" * 70)
        print("IMPROVEMENTS (Predictive vs Reactive):")
        print(f"  Cost Savings:           {c['cost_savings_pct']:+.1f}%")
        print(f"  Latency Improvement:    {c['latency_improvement_pct']:+.1f}%")
        print(f"  Fewer SLA Violations:   {c['fewer_sla_violations']:+d}")
        print(f"  Fewer Scaling Events:   {c['fewer_scaling_events']:+d}")
        print("=" * 70)

    def save(self, path: str) -> None:
        """Save report to JSON."""
        with open(path, "w") as f:
            json.dump(self.summary(), f, indent=2)
        logger.info("Report saved to %s", path)
