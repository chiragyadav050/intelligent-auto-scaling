"""Tests for multi-metric composite scorer."""

import pytest

from autoscaler.collector.base import MetricSnapshot
from autoscaler.config.settings import ScalingConfig
from autoscaler.multi_metric.scorer import CompositeScore, MetricScorer, MetricWeights
from tests.conftest import make_snapshot
from datetime import datetime, timezone


class TestMetricScorer:
    @pytest.fixture
    def scorer(self):
        return MetricScorer()

    def test_healthy_system_low_score(self, scorer, normal_snapshot):
        result = scorer.score(normal_snapshot)
        assert result.overall < 0.5
        assert result.recommendation == "maintain"

    def test_overloaded_system_high_score(self, scorer, spike_snapshot):
        result = scorer.score(spike_snapshot, error_rate=3.0)
        assert result.overall > 0.7
        assert result.recommendation == "scale_up"

    def test_idle_system_recommends_scale_down(self, scorer, low_load_snapshot):
        result = scorer.score(low_load_snapshot)
        assert result.overall < 0.3
        assert result.recommendation == "scale_down"

    def test_score_range_zero_to_one(self, scorer, normal_snapshot):
        result = scorer.score(normal_snapshot)
        assert 0.0 <= result.overall <= 1.0
        assert 0.0 <= result.cpu_score <= 1.0
        assert 0.0 <= result.memory_score <= 1.0
        assert 0.0 <= result.latency_score <= 1.0
        assert 0.0 <= result.error_rate_score <= 1.0

    def test_dominant_metric_is_string(self, scorer, normal_snapshot):
        result = scorer.score(normal_snapshot)
        assert isinstance(result.dominant_metric, str)
        assert result.dominant_metric in {
            "cpu", "memory", "request_rate", "latency", "error_rate", "pod_startup_time"
        }

    def test_custom_weights(self):
        scorer = MetricScorer(weights=MetricWeights(cpu=1.0, memory=0.0, request_rate=0.0, latency=0.0, error_rate=0.0, pod_startup_time=0.0))
        now = datetime.now(timezone.utc)
        snap = make_snapshot(now, cpu=90.0, memory=10.0, rps=10.0, latency=10.0)
        result = scorer.score(snap)
        assert result.dominant_metric == "cpu"

    def test_to_dict(self, scorer, normal_snapshot):
        result = scorer.score(normal_snapshot)
        d = result.to_dict()
        assert "overall" in d
        assert "dominant_metric" in d
        assert "recommendation" in d

    def test_error_rate_scoring(self, scorer):
        now = datetime.now(timezone.utc)
        snap = make_snapshot(now)
        low_err = scorer.score(snap, error_rate=0.05)
        high_err = scorer.score(snap, error_rate=5.0)
        assert high_err.error_rate_score > low_err.error_rate_score

    def test_latency_sla_sensitivity(self, scorer):
        now = datetime.now(timezone.utc)
        low_lat = make_snapshot(now, latency=100.0)
        high_lat = make_snapshot(now, latency=800.0)
        s1 = scorer.score(low_lat, sla_latency_ms=500.0)
        s2 = scorer.score(high_lat, sla_latency_ms=500.0)
        assert s2.latency_score > s1.latency_score
