"""Multi-service registry with dependency graph and coordinated scaling."""

from autoscaler.service_registry.registry import ServiceRegistry
from autoscaler.service_registry.graph import DependencyGraph

__all__ = ["ServiceRegistry", "DependencyGraph"]
