"""Cost optimisation engine for infrastructure spending.

Estimates running costs, detects idle resources, and produces
recommendations for cost reduction while respecting SLA constraints.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from autoscaler.config.settings import CostConfig
from autoscaler.service_registry.registry import ServiceState
from autoscaler.utils.logging import get_logger

logger = get_logger("cost_optimizer")


@dataclass(frozen=True)
class CostBreakdown:
    """Hourly cost estimate for a single service."""
    service_name: str
    replicas: int
    cpu_cost: float
    memory_cost: float
    base_cost: float
    total_hourly: float

    @property
    def total_daily(self) -> float:
        return self.total_hourly * 24

    @property
    def total_monthly(self) -> float:
        return self.total_hourly * 24 * 30


class RecommendationType:
    SCALE_DOWN_IDLE = "scale_down_idle"
    CONSOLIDATE = "consolidate_workloads"
    SCHEDULE_BATCH = "schedule_batch_jobs"
    RIGHT_SIZE = "right_size_resources"


@dataclass(frozen=True)
class CostRecommendation:
    """A cost optimisation recommendation."""
    recommendation_type: str
    service_name: str
    description: str
    estimated_savings_hourly: float
    priority: int  # 1 = highest
    action: str  # e.g. "scale from 5 to 2 replicas"

    @property
    def estimated_savings_monthly(self) -> float:
        return self.estimated_savings_hourly * 24 * 30

    def to_dict(self) -> Dict:
        return {
            "type": self.recommendation_type,
            "service": self.service_name,
            "description": self.description,
            "savings_hourly": round(self.estimated_savings_hourly, 4),
            "savings_monthly": round(self.estimated_savings_monthly, 2),
            "priority": self.priority,
            "action": self.action,
        }


@dataclass(frozen=True)
class CostReport:
    """Full cost analysis report."""
    timestamp: datetime
    total_hourly_cost: float
    total_monthly_cost: float
    breakdowns: tuple  # tuple of CostBreakdown
    recommendations: tuple  # tuple of CostRecommendation
    potential_savings_hourly: float
    efficiency_score: float  # 0 = wasteful, 1 = fully efficient

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "total_hourly": round(self.total_hourly_cost, 4),
            "total_monthly": round(self.total_monthly_cost, 2),
            "potential_savings_monthly": round(self.potential_savings_hourly * 720, 2),
            "efficiency_score": round(self.efficiency_score, 3),
            "services": [
                {"name": b.service_name, "replicas": b.replicas,
                 "hourly": round(b.total_hourly, 4), "monthly": round(b.total_monthly, 2)}
                for b in self.breakdowns
            ],
            "recommendations": [r.to_dict() for r in self.recommendations],
        }


class CostOptimizer:
    """Estimates infrastructure cost and recommends savings.

    Tracks per-service spending, detects idle workloads, and suggests
    consolidation opportunities while respecting scaling constraints.
    """

    def __init__(self, config: Optional[CostConfig] = None) -> None:
        cfg = config or CostConfig()
        self._cpu_rate = cfg.cpu_cost_per_hour
        self._mem_rate = cfg.memory_cost_per_gb_hour
        self._pod_rate = cfg.pod_base_cost_per_hour
        self._idle_cpu = cfg.idle_cpu_threshold
        self._idle_minutes = cfg.idle_duration_minutes
        self._batch_start = cfg.batch_window_start_hour
        self._batch_end = cfg.batch_window_end_hour

        self._idle_tracking: Dict[str, int] = {}  # service → consecutive idle samples

    def estimate_cost(self, service: str, replicas: int) -> CostBreakdown:
        """Estimate hourly cost for a service at a given replica count."""
        cpu_cost = replicas * self._cpu_rate
        mem_cost = replicas * self._mem_rate
        base_cost = replicas * self._pod_rate
        return CostBreakdown(
            service_name=service,
            replicas=replicas,
            cpu_cost=cpu_cost,
            memory_cost=mem_cost,
            base_cost=base_cost,
            total_hourly=cpu_cost + mem_cost + base_cost,
        )

    def analyse(
        self,
        service_states: Dict[str, ServiceState],
        min_replicas: Optional[Dict[str, int]] = None,
    ) -> CostReport:
        """Full cost analysis across all services."""
        min_reps = min_replicas or {}
        breakdowns: List[CostBreakdown] = []
        recommendations: List[CostRecommendation] = []

        for name, state in service_states.items():
            bd = self.estimate_cost(name, state.current_replicas)
            breakdowns.append(bd)

            idle_recs = self._check_idle(name, state, min_reps.get(name, 2))
            recommendations.extend(idle_recs)

            consolidation = self._check_consolidation(name, state, min_reps.get(name, 2))
            if consolidation:
                recommendations.append(consolidation)

        batch_recs = self._check_batch_scheduling(service_states)
        recommendations.extend(batch_recs)

        total_hourly = sum(b.total_hourly for b in breakdowns)
        savings = sum(r.estimated_savings_hourly for r in recommendations)

        total_cpu = sum(s.cpu_utilization for s in service_states.values())
        count = max(len(service_states), 1)
        avg_util = total_cpu / count
        efficiency = min(1.0, avg_util / 70.0)

        report = CostReport(
            timestamp=datetime.now(timezone.utc),
            total_hourly_cost=total_hourly,
            total_monthly_cost=total_hourly * 720,
            breakdowns=tuple(breakdowns),
            recommendations=tuple(sorted(recommendations, key=lambda r: r.priority)),
            potential_savings_hourly=savings,
            efficiency_score=efficiency,
        )

        if recommendations:
            logger.info(
                "Cost analysis: $%.2f/month, %d recommendations, potential savings $%.2f/month",
                report.total_monthly_cost, len(recommendations),
                savings * 720,
            )

        return report

    def _check_idle(
        self, name: str, state: ServiceState, min_replicas: int,
    ) -> List[CostRecommendation]:
        if state.cpu_utilization < self._idle_cpu:
            self._idle_tracking[name] = self._idle_tracking.get(name, 0) + 1
        else:
            self._idle_tracking[name] = 0

        idle_samples = self._idle_tracking.get(name, 0)
        if idle_samples < 5 or state.current_replicas <= min_replicas:
            return []

        target = max(min_replicas, state.current_replicas // 2)
        if target >= state.current_replicas:
            return []

        saved_pods = state.current_replicas - target
        savings = saved_pods * (self._cpu_rate + self._mem_rate + self._pod_rate)

        return [CostRecommendation(
            recommendation_type=RecommendationType.SCALE_DOWN_IDLE,
            service_name=name,
            description=f"{name} idle ({state.cpu_utilization:.0f}% CPU) for {idle_samples} intervals",
            estimated_savings_hourly=savings,
            priority=2,
            action=f"Scale from {state.current_replicas} to {target} replicas",
        )]

    def _check_consolidation(
        self, name: str, state: ServiceState, min_replicas: int,
    ) -> Optional[CostRecommendation]:
        if state.current_replicas <= min_replicas:
            return None
        if state.cpu_utilization >= 30:
            return None

        optimal = max(
            min_replicas,
            round(state.current_replicas * state.cpu_utilization / 60.0),
        )
        if optimal >= state.current_replicas:
            return None

        saved = state.current_replicas - optimal
        savings = saved * (self._cpu_rate + self._mem_rate + self._pod_rate)
        return CostRecommendation(
            recommendation_type=RecommendationType.RIGHT_SIZE,
            service_name=name,
            description=f"{name} over-provisioned ({state.cpu_utilization:.0f}% CPU with {state.current_replicas} pods)",
            estimated_savings_hourly=savings,
            priority=3,
            action=f"Right-size from {state.current_replicas} to {optimal} replicas",
        )

    def _check_batch_scheduling(
        self, states: Dict[str, ServiceState],
    ) -> List[CostRecommendation]:
        now = datetime.now(timezone.utc)
        hour = now.hour
        if self._batch_start <= hour < self._batch_end:
            return []

        recs = []
        for name, state in states.items():
            if state.cpu_utilization < 20 and state.current_replicas > 2:
                recs.append(CostRecommendation(
                    recommendation_type=RecommendationType.SCHEDULE_BATCH,
                    service_name=name,
                    description=f"Consider scheduling batch jobs for {name} during {self._batch_start}:00-{self._batch_end}:00",
                    estimated_savings_hourly=0.0,
                    priority=4,
                    action=f"Move non-critical workloads to off-peak window",
                ))
        return recs
