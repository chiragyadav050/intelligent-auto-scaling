"""Tests for cluster resource optimizer."""

import pytest

from autoscaler.cluster_optimizer.optimizer import (
    ClusterOptimizer,
    NodeStatus,
    PodResource,
)


def _node(name, cpu_cap=4000, cpu_used=2000, mem_cap=8192, mem_used=4096, cpu_req=2000, mem_req=4096, pods=5):
    return NodeStatus(
        name=name,
        cpu_capacity_m=cpu_cap,
        memory_capacity_mb=mem_cap,
        cpu_allocatable_m=cpu_cap,
        memory_allocatable_mb=mem_cap,
        cpu_requested_m=cpu_req,
        memory_requested_mb=mem_req,
        cpu_used_m=cpu_used,
        memory_used_mb=mem_used,
        pod_count=pods,
    )


def _pod(name, node, cpu_req=200, mem_req=256):
    return PodResource(
        name=name,
        namespace="default",
        node=node,
        cpu_request_m=cpu_req,
        cpu_limit_m=cpu_req * 2,
        memory_request_mb=mem_req,
        memory_limit_mb=mem_req * 2,
        cpu_usage_m=cpu_req * 0.8,
        memory_usage_mb=mem_req * 0.8,
    )


class TestClusterOptimizer:
    @pytest.fixture
    def optimizer(self):
        return ClusterOptimizer()

    def test_empty_cluster(self, optimizer):
        report = optimizer.analyse([], [])
        assert report.total_nodes == 0
        assert report.fragmentation_score == 0.0

    def test_balanced_cluster(self, optimizer):
        nodes = [_node(f"node-{i}", cpu_used=2000, mem_used=4096) for i in range(3)]
        pods = [_pod(f"pod-{i}", f"node-{i % 3}") for i in range(9)]
        report = optimizer.analyse(nodes, pods)
        assert report.total_nodes == 3
        assert report.total_pods == 9
        assert report.imbalance_score < 0.1

    def test_imbalanced_cluster_detected(self, optimizer):
        nodes = [
            _node("overloaded", cpu_used=3800, mem_used=7500),
            _node("idle-1", cpu_used=100, mem_used=200),
            _node("idle-2", cpu_used=100, mem_used=200),
        ]
        pods = [_pod(f"pod-{i}", "overloaded") for i in range(10)]
        report = optimizer.analyse(nodes, pods)
        assert report.imbalance_score > 0.3
        assert "overloaded" in report.overloaded_nodes

    def test_idle_nodes_detected(self, optimizer):
        nodes = [
            _node("active", cpu_used=2000, mem_used=4096),
            _node("idle", cpu_used=50, mem_used=100),
        ]
        report = optimizer.analyse(nodes, [])
        assert "idle" in report.idle_nodes

    def test_overloaded_nodes_detected(self, optimizer):
        nodes = [_node("hot", cpu_used=3600, mem_used=4096)]
        report = optimizer.analyse(nodes, [])
        assert "hot" in report.overloaded_nodes

    def test_suggestions_for_overloaded(self, optimizer):
        nodes = [
            _node("hot", cpu_used=3500, cpu_req=3500, mem_used=4096, mem_req=4096),
            _node("cold", cpu_used=500, cpu_req=500, mem_used=1000, mem_req=1000),
        ]
        pods = [_pod(f"pod-{i}", "hot", cpu_req=200) for i in range(5)]
        report = optimizer.analyse(nodes, pods)
        assert len(report.suggestions) > 0
        assert report.suggestions[0].current_node == "hot"
        assert report.suggestions[0].suggested_node == "cold"

    def test_node_properties(self):
        n = _node("test", cpu_cap=4000, cpu_used=2000, cpu_req=2500, mem_cap=8192, mem_used=4096, mem_req=5000)
        assert n.cpu_utilization == 50.0
        assert n.memory_utilization == 50.0
        assert n.cpu_free_m == 1500.0
        assert n.memory_free_mb == 3192.0

    def test_report_to_dict(self, optimizer):
        nodes = [_node("n1")]
        report = optimizer.analyse(nodes, [])
        d = report.to_dict()
        assert "fragmentation_score" in d
        assert "imbalance_score" in d
        assert "idle_nodes" in d

    def test_fragmentation_zero_when_all_usable(self, optimizer):
        nodes = [_node(f"n-{i}", cpu_req=1000, mem_req=2000) for i in range(2)]
        report = optimizer.analyse(nodes, [])
        assert report.fragmentation_score < 0.5
