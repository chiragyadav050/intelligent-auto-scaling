"""Multi-service registry with per-service scaling policies."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Dict, FrozenSet, List, Optional

from autoscaler.config.settings import ServiceConfig
from autoscaler.service_registry.graph import DependencyGraph, ServiceNode
from autoscaler.utils.logging import get_logger

logger = get_logger("service_registry")


@dataclass(frozen=True)
class ServiceState:
    """Current runtime state of a managed service."""
    name: str
    current_replicas: int
    cpu_utilization: float
    memory_usage: float
    request_rate: float
    response_latency: float
    error_rate: float = 0.0
    last_scaled: Optional[datetime] = None


@dataclass(frozen=True)
class CoordinatedScalingPlan:
    """A coordinated scaling plan across multiple services."""
    timestamp: datetime
    trigger_service: str
    trigger_reason: str
    steps: tuple  # tuple of (service_name, current_replicas, desired_replicas)

    @property
    def total_delta(self) -> int:
        return sum(desired - current for _, current, desired in self.steps)

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "trigger_service": self.trigger_service,
            "trigger_reason": self.trigger_reason,
            "steps": [
                {"service": s, "current": c, "desired": d}
                for s, c, d in self.steps
            ],
            "total_delta": self.total_delta,
        }


class ServiceRegistry:
    """Manages multiple services with dependency-aware scaling.

    Each service has its own scaling policy (ServiceConfig) and is connected
    through a DependencyGraph. The registry produces CoordinatedScalingPlans
    that respect dependency ordering.
    """

    def __init__(self) -> None:
        self._policies: Dict[str, ServiceConfig] = {}
        self._states: Dict[str, ServiceState] = {}
        self._graph = DependencyGraph()

    @property
    def graph(self) -> DependencyGraph:
        return self._graph

    @property
    def service_names(self) -> List[str]:
        return list(self._policies)

    def register(
        self,
        config: ServiceConfig,
        tier: int = 0,
        dependencies: FrozenSet[str] = frozenset(),
    ) -> None:
        """Register a service with its scaling policy and dependencies."""
        self._policies[config.name] = config
        self._graph.add_service(
            ServiceNode(name=config.name, tier=tier, dependencies=dependencies)
        )
        logger.info(
            "Registered service %s (tier=%d, deps=%s)",
            config.name, tier, sorted(dependencies),
        )

    def deregister(self, name: str) -> None:
        self._policies.pop(name, None)
        self._states.pop(name, None)
        self._graph.remove_service(name)

    def get_policy(self, name: str) -> Optional[ServiceConfig]:
        return self._policies.get(name)

    def update_state(self, state: ServiceState) -> None:
        self._states[state.name] = state

    def get_state(self, name: str) -> Optional[ServiceState]:
        return self._states.get(name)

    def plan_coordinated_scaling(
        self,
        trigger_service: str,
        desired_replicas: int,
        reason: str = "",
    ) -> CoordinatedScalingPlan:
        """Create a coordinated scaling plan triggered by one service.

        When a service needs to scale, its dependencies may also need adjustment.
        The plan orders scaling steps so dependencies scale before dependents.
        """
        scaling_order = self._graph.scaling_order(trigger_service)
        trigger_state = self._states.get(trigger_service)
        trigger_current = trigger_state.current_replicas if trigger_state else 0

        steps = []
        for svc_name in scaling_order:
            policy = self._policies.get(svc_name)
            state = self._states.get(svc_name)
            if not policy or not state:
                continue

            if svc_name == trigger_service:
                clamped = max(policy.min_replicas, min(policy.max_replicas, desired_replicas))
                steps.append((svc_name, state.current_replicas, clamped))
            else:
                dep_desired = self._estimate_dependency_replicas(
                    svc_name, trigger_service, trigger_current, desired_replicas,
                )
                clamped = max(policy.min_replicas, min(policy.max_replicas, dep_desired))
                if clamped != state.current_replicas:
                    steps.append((svc_name, state.current_replicas, clamped))

        return CoordinatedScalingPlan(
            timestamp=datetime.now(timezone.utc),
            trigger_service=trigger_service,
            trigger_reason=reason,
            steps=tuple(steps),
        )

    def _estimate_dependency_replicas(
        self,
        dep_service: str,
        trigger_service: str,
        trigger_current: int,
        trigger_desired: int,
    ) -> int:
        """Estimate how a dependency should scale based on the trigger's change.

        Simple proportional model: if frontend doubles, backend should scale
        proportionally based on current ratio.
        """
        dep_state = self._states.get(dep_service)
        if not dep_state or trigger_current == 0:
            return dep_state.current_replicas if dep_state else 2

        ratio = trigger_desired / max(1, trigger_current)
        return max(1, round(dep_state.current_replicas * ratio))

    def get_all_states(self) -> Dict[str, ServiceState]:
        return dict(self._states)

    def to_dict(self) -> Dict:
        return {
            "services": {
                name: {
                    "policy": {
                        "min_replicas": p.min_replicas,
                        "max_replicas": p.max_replicas,
                        "target_cpu": p.target_cpu,
                        "priority": p.priority,
                    },
                    "state": self._states[name].cpu_utilization
                    if name in self._states else None,
                }
                for name, p in self._policies.items()
            },
            "graph": self._graph.to_dict(),
        }
