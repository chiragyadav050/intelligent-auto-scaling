"""Tests for service dependency graph."""

import pytest

from autoscaler.service_registry.graph import DependencyGraph, ServiceNode


@pytest.fixture
def three_tier_graph():
    """Frontend → Backend → Database dependency chain."""
    g = DependencyGraph()
    g.add_service(ServiceNode(name="database", tier=2))
    g.add_service(ServiceNode(name="backend", tier=1, dependencies=frozenset({"database"})))
    g.add_service(ServiceNode(name="frontend", tier=0, dependencies=frozenset({"backend"})))
    return g


class TestDependencyGraph:
    def test_add_service_tracks_nodes(self, three_tier_graph):
        assert set(three_tier_graph.services) == {"frontend", "backend", "database"}

    def test_get_dependencies(self, three_tier_graph):
        assert three_tier_graph.get_dependencies("frontend") == frozenset({"backend"})
        assert three_tier_graph.get_dependencies("database") == frozenset()

    def test_get_dependents(self, three_tier_graph):
        assert three_tier_graph.get_dependents("database") == frozenset({"backend"})
        assert three_tier_graph.get_dependents("frontend") == frozenset()

    def test_transitive_dependencies(self, three_tier_graph):
        assert three_tier_graph.get_transitive_dependencies("frontend") == frozenset(
            {"backend", "database"}
        )

    def test_transitive_dependents(self, three_tier_graph):
        assert three_tier_graph.get_transitive_dependents("database") == frozenset(
            {"backend", "frontend"}
        )

    def test_topological_order_dependencies_first(self, three_tier_graph):
        order = three_tier_graph.topological_order()
        assert order.index("database") < order.index("backend")
        assert order.index("backend") < order.index("frontend")

    def test_scaling_order_includes_trigger_and_deps(self, three_tier_graph):
        order = three_tier_graph.scaling_order("frontend")
        assert "frontend" in order
        assert "backend" in order
        assert "database" in order
        assert order.index("database") < order.index("frontend")

    def test_impact_set(self, three_tier_graph):
        impact = three_tier_graph.impact_set("backend")
        assert impact == frozenset({"frontend", "backend", "database"})

    def test_remove_service(self, three_tier_graph):
        three_tier_graph.remove_service("backend")
        assert "backend" not in three_tier_graph.services
        assert three_tier_graph.get_dependencies("frontend") == frozenset()

    def test_cycle_detection(self):
        g = DependencyGraph()
        g.add_service(ServiceNode(name="a", tier=0, dependencies=frozenset({"b"})))
        g.add_service(ServiceNode(name="b", tier=0, dependencies=frozenset({"a"})))
        with pytest.raises(ValueError, match="Cycle detected"):
            g.topological_order()

    def test_empty_graph(self):
        g = DependencyGraph()
        assert g.topological_order() == []
        assert g.services == []

    def test_single_service_no_deps(self):
        g = DependencyGraph()
        g.add_service(ServiceNode(name="solo", tier=0))
        assert g.topological_order() == ["solo"]
        assert g.scaling_order("solo") == ["solo"]

    def test_to_dict(self, three_tier_graph):
        d = three_tier_graph.to_dict()
        assert "frontend" in d
        assert d["frontend"]["tier"] == 0
        assert "backend" in d["frontend"]["dependencies"]
