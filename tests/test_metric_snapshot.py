"""Tests for MetricSnapshot and PredictionResult data structures."""

from datetime import datetime, timezone

import pytest

from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult


class TestMetricSnapshot:
    def test_to_dict(self, normal_snapshot):
        d = normal_snapshot.to_dict()
        assert d["cpu_utilization"] == 45.0
        assert d["pod_count"] == 5.0
        assert "timestamp" in d

    def test_from_dict_roundtrip(self, normal_snapshot):
        d = normal_snapshot.to_dict()
        restored = MetricSnapshot.from_dict(d)
        assert restored.cpu_utilization == normal_snapshot.cpu_utilization
        assert restored.pod_count == normal_snapshot.pod_count
        assert restored.response_latency == normal_snapshot.response_latency

    def test_frozen(self, normal_snapshot):
        with pytest.raises(AttributeError):
            normal_snapshot.cpu_utilization = 99.0


class TestPredictionResult:
    @pytest.fixture
    def prediction(self):
        return PredictionResult(
            timestamp=datetime.now(timezone.utc),
            prediction_horizon_minutes=15,
            predicted_cpu=75.0,
            predicted_memory=60.0,
            predicted_request_rate=500.0,
            confidence=0.85,
        )

    def test_predicted_load(self, prediction):
        assert prediction.predicted_load == 75.0

    def test_to_dict(self, prediction):
        d = prediction.to_dict()
        assert d["predicted_cpu"] == 75.0
        assert d["confidence"] == 0.85

    def test_frozen(self, prediction):
        with pytest.raises(AttributeError):
            prediction.predicted_cpu = 99.0
