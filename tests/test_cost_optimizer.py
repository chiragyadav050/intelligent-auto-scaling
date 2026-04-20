"""Tests for cost optimization engine."""

from datetime import datetime, timezone

import pytest

from autoscaler.config.settings import CostConfig
from autoscaler.cost_optimizer.engine import CostOptimizer, RecommendationType
from autoscaler.service_registry.registry import ServiceState


def _state(name, replicas=5, cpu=50.0, memory=50.0, rps=200.0, latency=100.0, error=0.0):
    return ServiceState(
        name=name,
        current_replicas=replicas,
        cpu_utilization=cpu,
        memory_usage=memory,
        request_rate=rps,
        response_latency=latency,
        error_rate=error,
    )


class TestCostOptimizer:
    @pytest.fixture
    def optimizer(self):
        return CostOptimizer()

    def test_estimate_cost(self, optimizer):
        bd = optimizer.estimate_cost("web", 5)
        assert bd.service_name == "web"
        assert bd.replicas == 5
        assert bd.total_hourly > 0
        assert bd.total_daily == bd.total_hourly * 24
        assert bd.total_monthly == bd.total_hourly * 24 * 30

    def test_analyse_healthy_services(self, optimizer):
        states = {
            "web": _state("web", replicas=5, cpu=60.0),
            "api": _state("api", replicas=3, cpu=55.0),
        }
        report = optimizer.analyse(states)
        assert report.total_hourly_cost > 0
        assert report.total_monthly_cost == report.total_hourly_cost * 720
        assert 0 <= report.efficiency_score <= 1.0

    def test_idle_detection_requires_consecutive_samples(self, optimizer):
        states = {"idle-svc": _state("idle-svc", replicas=10, cpu=5.0)}
        for _ in range(4):
            report = optimizer.analyse(states)
        idle_recs = [r for r in report.recommendations if r.recommendation_type == RecommendationType.SCALE_DOWN_IDLE]
        assert len(idle_recs) == 0

        report = optimizer.analyse(states)
        idle_recs = [r for r in report.recommendations if r.recommendation_type == RecommendationType.SCALE_DOWN_IDLE]
        assert len(idle_recs) == 1
        assert idle_recs[0].estimated_savings_hourly > 0

    def test_over_provisioned_detected(self, optimizer):
        states = {"over": _state("over", replicas=10, cpu=10.0)}
        report = optimizer.analyse(states)
        right_size = [r for r in report.recommendations if r.recommendation_type == RecommendationType.RIGHT_SIZE]
        assert len(right_size) == 1

    def test_no_recommendations_for_well_utilized(self, optimizer):
        states = {"good": _state("good", replicas=5, cpu=65.0)}
        report = optimizer.analyse(states)
        recs = [r for r in report.recommendations
                if r.recommendation_type in (RecommendationType.SCALE_DOWN_IDLE, RecommendationType.RIGHT_SIZE)]
        assert len(recs) == 0

    def test_min_replicas_respected(self, optimizer):
        states = {"svc": _state("svc", replicas=3, cpu=5.0)}
        for _ in range(10):
            report = optimizer.analyse(states, min_replicas={"svc": 3})
        idle_recs = [r for r in report.recommendations if r.recommendation_type == RecommendationType.SCALE_DOWN_IDLE]
        assert len(idle_recs) == 0

    def test_report_to_dict(self, optimizer):
        states = {"web": _state("web")}
        report = optimizer.analyse(states)
        d = report.to_dict()
        assert "total_hourly" in d
        assert "services" in d
        assert "recommendations" in d

    def test_recommendation_to_dict(self, optimizer):
        states = {"over": _state("over", replicas=10, cpu=10.0)}
        report = optimizer.analyse(states)
        for rec in report.recommendations:
            d = rec.to_dict()
            assert "type" in d
            assert "savings_monthly" in d
