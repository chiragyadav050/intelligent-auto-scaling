"""Cluster-level resource optimization.

Analyses pod placement, node utilisation, and resource fragmentation
to recommend better workload distribution.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence

from autoscaler.config.settings import ClusterConfig
from autoscaler.utils.logging import get_logger

logger = get_logger("cluster_optimizer")


@dataclass(frozen=True)
class PodResource:
    """Resource request/limit for a single pod."""
    name: str
    namespace: str
    node: str
    cpu_request_m: float  # millicores
    cpu_limit_m: float
    memory_request_mb: float
    memory_limit_mb: float
    cpu_usage_m: float  # actual usage
    memory_usage_mb: float


@dataclass(frozen=True)
class NodeStatus:
    """Resource status of a cluster node."""
    name: str
    cpu_capacity_m: float
    memory_capacity_mb: float
    cpu_allocatable_m: float
    memory_allocatable_mb: float
    cpu_requested_m: float
    memory_requested_mb: float
    cpu_used_m: float
    memory_used_mb: float
    pod_count: int

    @property
    def cpu_utilization(self) -> float:
        if self.cpu_allocatable_m <= 0:
            return 0.0
        return (self.cpu_used_m / self.cpu_allocatable_m) * 100.0

    @property
    def memory_utilization(self) -> float:
        if self.memory_allocatable_mb <= 0:
            return 0.0
        return (self.memory_used_mb / self.memory_allocatable_mb) * 100.0

    @property
    def cpu_free_m(self) -> float:
        return max(0.0, self.cpu_allocatable_m - self.cpu_requested_m)

    @property
    def memory_free_mb(self) -> float:
        return max(0.0, self.memory_allocatable_mb - self.memory_requested_mb)


@dataclass(frozen=True)
class PlacementSuggestion:
    """A suggestion to move a pod to a better node."""
    pod_name: str
    current_node: str
    suggested_node: str
    reason: str
    estimated_improvement_pct: float


@dataclass(frozen=True)
class ClusterReport:
    """Cluster optimisation analysis report."""
    timestamp: datetime
    total_nodes: int
    total_pods: int
    avg_cpu_utilization: float
    avg_memory_utilization: float
    fragmentation_score: float  # 0 = perfect packing, 1 = fully fragmented
    imbalance_score: float  # 0 = perfectly balanced, 1 = all load on one node
    suggestions: tuple  # tuple of PlacementSuggestion
    idle_nodes: tuple  # tuple of node names with < 10% utilisation
    overloaded_nodes: tuple  # tuple of node names with > 85% utilisation

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "total_nodes": self.total_nodes,
            "total_pods": self.total_pods,
            "avg_cpu_utilization": round(self.avg_cpu_utilization, 2),
            "avg_memory_utilization": round(self.avg_memory_utilization, 2),
            "fragmentation_score": round(self.fragmentation_score, 4),
            "imbalance_score": round(self.imbalance_score, 4),
            "suggestions": [
                {
                    "pod": s.pod_name, "from": s.current_node,
                    "to": s.suggested_node, "reason": s.reason,
                }
                for s in self.suggestions
            ],
            "idle_nodes": list(self.idle_nodes),
            "overloaded_nodes": list(self.overloaded_nodes),
        }


class ClusterOptimizer:
    """Analyses cluster state and recommends resource placement improvements.

    Uses bin-packing heuristics (best-fit or first-fit) to suggest pod
    movements that reduce fragmentation and balance node utilisation.
    """

    def __init__(self, config: Optional[ClusterConfig] = None) -> None:
        cfg = config or ClusterConfig()
        self._strategy = cfg.bin_packing_strategy
        self._frag_threshold = cfg.fragmentation_threshold

    def analyse(
        self,
        nodes: Sequence[NodeStatus],
        pods: Sequence[PodResource],
    ) -> ClusterReport:
        """Produce a full cluster optimisation report."""
        if not nodes:
            return self._empty_report()

        avg_cpu = sum(n.cpu_utilization for n in nodes) / len(nodes)
        avg_mem = sum(n.memory_utilization for n in nodes) / len(nodes)
        frag = self._compute_fragmentation(nodes)
        imbalance = self._compute_imbalance(nodes)

        idle = tuple(n.name for n in nodes if n.cpu_utilization < 10 and n.memory_utilization < 10)
        overloaded = tuple(n.name for n in nodes if n.cpu_utilization > 85 or n.memory_utilization > 85)

        suggestions = self._generate_suggestions(nodes, pods)

        report = ClusterReport(
            timestamp=datetime.now(timezone.utc),
            total_nodes=len(nodes),
            total_pods=len(pods),
            avg_cpu_utilization=avg_cpu,
            avg_memory_utilization=avg_mem,
            fragmentation_score=frag,
            imbalance_score=imbalance,
            suggestions=tuple(suggestions),
            idle_nodes=idle,
            overloaded_nodes=overloaded,
        )

        if frag > self._frag_threshold:
            logger.warning(
                "Cluster fragmentation %.2f exceeds threshold %.2f",
                frag, self._frag_threshold,
            )

        return report

    def _compute_fragmentation(self, nodes: Sequence[NodeStatus]) -> float:
        """Fragmentation = ratio of wasted allocatable resources.

        If nodes have free CPU/memory that is too small for any typical pod,
        those fragments are wasted. We approximate by measuring how unevenly
        free resources are distributed vs total free.
        """
        total_free_cpu = sum(n.cpu_free_m for n in nodes)
        total_free_mem = sum(n.memory_free_mb for n in nodes)
        if total_free_cpu <= 0 and total_free_mem <= 0:
            return 0.0

        usable_nodes = [n for n in nodes if n.cpu_free_m >= 100 and n.memory_free_mb >= 128]
        usable_cpu = sum(n.cpu_free_m for n in usable_nodes)
        usable_mem = sum(n.memory_free_mb for n in usable_nodes)

        cpu_frag = 1.0 - (usable_cpu / max(total_free_cpu, 1e-9))
        mem_frag = 1.0 - (usable_mem / max(total_free_mem, 1e-9))
        return (cpu_frag + mem_frag) / 2.0

    def _compute_imbalance(self, nodes: Sequence[NodeStatus]) -> float:
        """Imbalance score using coefficient of variation of CPU utilisation."""
        utils = [n.cpu_utilization for n in nodes]
        if not utils:
            return 0.0
        mean_u = sum(utils) / len(utils)
        if mean_u < 1e-9:
            return 0.0
        variance = sum((u - mean_u) ** 2 for u in utils) / len(utils)
        cv = (variance ** 0.5) / mean_u
        return min(1.0, cv)

    def _generate_suggestions(
        self,
        nodes: Sequence[NodeStatus],
        pods: Sequence[PodResource],
    ) -> List[PlacementSuggestion]:
        """Suggest pod moves from overloaded to under-utilised nodes."""
        suggestions: List[PlacementSuggestion] = []
        node_map = {n.name: n for n in nodes}

        overloaded = [n for n in nodes if n.cpu_utilization > 80]
        underloaded = sorted(
            [n for n in nodes if n.cpu_utilization < 50],
            key=lambda n: n.cpu_utilization,
        )

        if not overloaded or not underloaded:
            return suggestions

        for pod in pods:
            src = node_map.get(pod.node)
            if not src or src.cpu_utilization <= 80:
                continue

            target = self._find_best_target(pod, underloaded)
            if target and target.name != pod.node:
                improvement = min(
                    20.0,
                    (src.cpu_utilization - 70) * (pod.cpu_request_m / max(src.cpu_allocatable_m, 1)),
                )
                suggestions.append(PlacementSuggestion(
                    pod_name=pod.name,
                    current_node=pod.node,
                    suggested_node=target.name,
                    reason=f"Relieve {src.name} ({src.cpu_utilization:.0f}% CPU)",
                    estimated_improvement_pct=round(improvement, 1),
                ))

            if len(suggestions) >= 10:
                break

        return suggestions

    def _find_best_target(
        self, pod: PodResource, candidates: Sequence[NodeStatus],
    ) -> Optional[NodeStatus]:
        """Find the best node for a pod using the configured strategy."""
        best: Optional[NodeStatus] = None
        best_remaining = float("inf")

        for node in candidates:
            if node.cpu_free_m < pod.cpu_request_m:
                continue
            if node.memory_free_mb < pod.memory_request_mb:
                continue

            if self._strategy == "first_fit":
                return node

            remaining = node.cpu_free_m - pod.cpu_request_m
            if remaining < best_remaining:
                best = node
                best_remaining = remaining

        return best

    def _empty_report(self) -> ClusterReport:
        return ClusterReport(
            timestamp=datetime.now(timezone.utc),
            total_nodes=0, total_pods=0,
            avg_cpu_utilization=0.0, avg_memory_utilization=0.0,
            fragmentation_score=0.0, imbalance_score=0.0,
            suggestions=(), idle_nodes=(), overloaded_nodes=(),
        )
