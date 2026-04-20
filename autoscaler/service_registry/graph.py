"""Service dependency graph for coordinated scaling."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Set, Tuple


@dataclass(frozen=True)
class ServiceNode:
    """A service in the dependency graph."""
    name: str
    tier: int  # 0 = frontend, 1 = backend, 2 = data layer, etc.
    dependencies: FrozenSet[str] = frozenset()  # services this depends on


class DependencyGraph:
    """Directed acyclic graph of service dependencies.

    Edges point from dependent → dependency (A→B means A depends on B).
    Used to derive scaling order: dependencies scale before dependents.
    """

    def __init__(self) -> None:
        self._nodes: Dict[str, ServiceNode] = {}
        self._adjacency: Dict[str, Set[str]] = {}  # service → its dependencies
        self._reverse: Dict[str, Set[str]] = {}  # service → its dependents

    @property
    def services(self) -> List[str]:
        return list(self._nodes)

    def add_service(self, node: ServiceNode) -> None:
        self._nodes[node.name] = node
        self._adjacency.setdefault(node.name, set())
        self._reverse.setdefault(node.name, set())
        for dep in node.dependencies:
            self._adjacency[node.name].add(dep)
            self._reverse.setdefault(dep, set()).add(node.name)

    def remove_service(self, name: str) -> None:
        if name not in self._nodes:
            return
        for dep in self._adjacency.pop(name, set()):
            self._reverse.get(dep, set()).discard(name)
        for dependent in self._reverse.pop(name, set()):
            self._adjacency.get(dependent, set()).discard(name)
        del self._nodes[name]

    def get_dependencies(self, service: str) -> FrozenSet[str]:
        """Direct dependencies of a service."""
        return frozenset(self._adjacency.get(service, set()))

    def get_dependents(self, service: str) -> FrozenSet[str]:
        """Services that depend on this service."""
        return frozenset(self._reverse.get(service, set()))

    def get_transitive_dependencies(self, service: str) -> FrozenSet[str]:
        """All transitive dependencies (BFS)."""
        visited: Set[str] = set()
        queue = deque(self._adjacency.get(service, set()))
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            queue.extend(self._adjacency.get(current, set()) - visited)
        return frozenset(visited)

    def get_transitive_dependents(self, service: str) -> FrozenSet[str]:
        """All services transitively depending on this service."""
        visited: Set[str] = set()
        queue = deque(self._reverse.get(service, set()))
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            queue.extend(self._reverse.get(current, set()) - visited)
        return frozenset(visited)

    def topological_order(self) -> List[str]:
        """Return services in dependency-first order (Kahn's algorithm).

        Dependencies come before the services that need them.
        Raises ValueError on cycles.
        """
        in_degree = {name: len(deps) for name, deps in self._adjacency.items()}
        queue = deque(name for name, deg in in_degree.items() if deg == 0)
        result: List[str] = []

        while queue:
            node = queue.popleft()
            result.append(node)
            for dependent in self._reverse.get(node, set()):
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    queue.append(dependent)

        if len(result) != len(self._nodes):
            raise ValueError("Cycle detected in service dependency graph")
        return result

    def scaling_order(self, trigger_service: str) -> List[str]:
        """Compute the order in which services should scale when trigger_service scales.

        When a frontend scales up, its backend dependencies should scale first.
        Returns dependency-first ordering of affected services.
        """
        affected = self.get_transitive_dependencies(trigger_service)
        affected_with_trigger = affected | {trigger_service}

        full_topo = self.topological_order()
        return [s for s in full_topo if s in affected_with_trigger]

    def impact_set(self, service: str) -> FrozenSet[str]:
        """Services affected by a change in the given service.

        Includes both the service itself, its dependents (upstream impact),
        and its dependencies (downstream requirements).
        """
        return (
            frozenset({service})
            | self.get_transitive_dependents(service)
            | self.get_transitive_dependencies(service)
        )

    def to_dict(self) -> Dict:
        return {
            name: {
                "tier": node.tier,
                "dependencies": sorted(node.dependencies),
                "dependents": sorted(self._reverse.get(name, set())),
            }
            for name, node in self._nodes.items()
        }
