"""Tests for multi-service registry."""

from datetime import datetime, timezone

import pytest

from autoscaler.config.settings import ServiceConfig
from autoscaler.service_registry.registry import (
    CoordinatedScalingPlan,
    ServiceRegistry,
    ServiceState,
)


def _service_config(name, min_r=2, max_r=20):
    return ServiceConfig(name=name, min_replicas=min_r, max_replicas=max_r)


def _state(name, replicas=5, cpu=50.0):
    return ServiceState(
        name=name,
        current_replicas=replicas,
        cpu_utilization=cpu,
        memory_usage=50.0,
        request_rate=200.0,
        response_latency=100.0,
    )


class TestServiceRegistry:
    @pytest.fixture
    def registry(self):
        r = ServiceRegistry()
        r.register(_service_config("database"), tier=2)
        r.register(_service_config("backend"), tier=1, dependencies=frozenset({"database"}))
        r.register(_service_config("frontend"), tier=0, dependencies=frozenset({"backend"}))
        for name in ["database", "backend", "frontend"]:
            r.update_state(_state(name))
        return r

    def test_register_and_list(self, registry):
        assert set(registry.service_names) == {"frontend", "backend", "database"}

    def test_deregister(self, registry):
        registry.deregister("frontend")
        assert "frontend" not in registry.service_names

    def test_get_policy(self, registry):
        p = registry.get_policy("backend")
        assert p is not None
        assert p.name == "backend"

    def test_get_state(self, registry):
        s = registry.get_state("frontend")
        assert s is not None
        assert s.current_replicas == 5

    def test_update_state(self, registry):
        new_state = _state("frontend", replicas=10, cpu=80.0)
        registry.update_state(new_state)
        assert registry.get_state("frontend").current_replicas == 10

    def test_coordinated_scaling_plan(self, registry):
        plan = registry.plan_coordinated_scaling("frontend", desired_replicas=10, reason="high load")
        assert plan.trigger_service == "frontend"
        service_names = [s for s, _, _ in plan.steps]
        assert "frontend" in service_names

    def test_plan_respects_max_replicas(self, registry):
        plan = registry.plan_coordinated_scaling("frontend", desired_replicas=100)
        for _, _, desired in plan.steps:
            assert desired <= 20

    def test_plan_respects_min_replicas(self, registry):
        plan = registry.plan_coordinated_scaling("frontend", desired_replicas=1)
        for svc, _, desired in plan.steps:
            if svc == "frontend":
                assert desired >= 2

    def test_plan_to_dict(self, registry):
        plan = registry.plan_coordinated_scaling("frontend", desired_replicas=10)
        d = plan.to_dict()
        assert "trigger_service" in d
        assert "steps" in d
        assert "total_delta" in d

    def test_get_all_states(self, registry):
        states = registry.get_all_states()
        assert len(states) == 3

    def test_registry_to_dict(self, registry):
        d = registry.to_dict()
        assert "services" in d
        assert "graph" in d
