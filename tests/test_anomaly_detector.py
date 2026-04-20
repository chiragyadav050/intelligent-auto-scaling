"""Tests for anomaly detection."""

from datetime import datetime, timezone, timedelta

import pytest

from autoscaler.anomaly_detection.detector import (
    AnomalyDetector,
    AnomalyType,
    MitigationAction,
    _RollingStats,
)
from autoscaler.config.settings import AnomalyConfig
from tests.conftest import make_snapshot


class TestRollingStats:
    def test_empty_stats(self):
        s = _RollingStats(10)
        assert s.count == 0
        assert s.mean() == 0.0
        assert s.std() == 0.0

    def test_mean_and_std(self):
        s = _RollingStats(100)
        for v in [10, 20, 30, 40, 50]:
            s.push(v)
        assert s.mean() == 30.0
        assert s.std() > 0

    def test_z_score_zero_std(self):
        s = _RollingStats(10)
        s.push(5.0)
        assert s.z_score(5.0) == 0.0

    def test_window_limit(self):
        s = _RollingStats(3)
        for v in [1, 2, 3, 4, 5]:
            s.push(v)
        assert s.count == 3
        assert s.values_list() == [3, 4, 5]


class TestAnomalyDetector:
    @pytest.fixture
    def detector(self):
        return AnomalyDetector(AnomalyConfig(
            window_size=60,
            z_score_threshold=3.0,
            cooldown_seconds=0,
        ))

    def _feed_normal(self, detector, n=20, base_time=None):
        """Feed n normal samples to build baseline with realistic variance."""
        import random
        rng = random.Random(42)
        base = base_time or datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(n):
            ts = base + timedelta(minutes=i)
            snap = make_snapshot(
                ts,
                cpu=40 + (i % 5),
                memory=50.0,
                rps=180.0 + rng.uniform(-30, 30),
                latency=90.0 + rng.uniform(-20, 20),
            )
            detector.ingest(snap)

    def test_no_anomaly_during_warmup(self, detector):
        ts = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(5):
            snap = make_snapshot(ts + timedelta(minutes=i), cpu=90.0, rps=9999.0)
            result = detector.ingest(snap)
            assert result == []

    def test_traffic_spike_detected(self, detector):
        self._feed_normal(detector)
        ts = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=1)
        spike = make_snapshot(ts, rps=5000.0)
        anomalies = detector.ingest(spike)
        types = {a.anomaly_type for a in anomalies}
        assert AnomalyType.TRAFFIC_SPIKE in types
        spike_anomaly = next(a for a in anomalies if a.anomaly_type == AnomalyType.TRAFFIC_SPIKE)
        assert spike_anomaly.mitigation == MitigationAction.SCALE_UP

    def test_cpu_anomaly_detected(self, detector):
        self._feed_normal(detector)
        ts = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=1)
        spike = make_snapshot(ts, cpu=99.0)
        anomalies = detector.ingest(spike)
        types = {a.anomaly_type for a in anomalies}
        assert AnomalyType.CPU_ANOMALY in types

    def test_memory_leak_detected(self, detector):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(30):
            ts = base + timedelta(minutes=i)
            snap = make_snapshot(ts, memory=30.0 + i * 2.0, cpu=40.0, rps=200.0, latency=100.0)
            detector.ingest(snap)
        anomalies_found = []
        for i in range(30, 50):
            ts = base + timedelta(minutes=i)
            snap = make_snapshot(ts, memory=30.0 + i * 2.0, cpu=40.0, rps=200.0, latency=100.0)
            anomalies_found.extend(detector.ingest(snap))
        leak_anomalies = [a for a in anomalies_found if a.anomaly_type == AnomalyType.MEMORY_LEAK]
        assert len(leak_anomalies) > 0

    def test_cooldown_suppresses_duplicate_alerts(self):
        detector = AnomalyDetector(AnomalyConfig(
            window_size=60,
            z_score_threshold=3.0,
            cooldown_seconds=600,
        ))
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for i in range(20):
            ts = base + timedelta(minutes=i)
            detector.ingest(make_snapshot(ts, rps=200.0))

        ts1 = base + timedelta(minutes=20)
        a1 = detector.ingest(make_snapshot(ts1, rps=5000.0))
        ts2 = base + timedelta(minutes=21)
        a2 = detector.ingest(make_snapshot(ts2, rps=5000.0))

        spike_a1 = [a for a in a1 if a.anomaly_type == AnomalyType.TRAFFIC_SPIKE]
        spike_a2 = [a for a in a2 if a.anomaly_type == AnomalyType.TRAFFIC_SPIKE]
        assert len(spike_a1) == 1
        assert len(spike_a2) == 0

    def test_normal_traffic_no_anomaly(self, detector):
        self._feed_normal(detector, n=30)
        ts = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=1)
        snap = make_snapshot(ts, cpu=43.0, rps=202.0, latency=105.0)
        assert detector.ingest(snap) == []

    def test_reset_clears_state(self, detector):
        self._feed_normal(detector)
        detector.reset()
        assert detector._cpu_stats.count == 0

    def test_anomaly_to_dict(self, detector):
        self._feed_normal(detector)
        ts = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(hours=1)
        anomalies = detector.ingest(make_snapshot(ts, rps=5000.0))
        if anomalies:
            d = anomalies[0].to_dict()
            assert "type" in d
            assert "severity" in d
            assert "z_score" in d


class TestIsolationForest:
    def test_fit_and_predict(self):
        import random
        rng = random.Random(42)
        detector = AnomalyDetector()
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        history = [
            make_snapshot(
                base + timedelta(minutes=i),
                cpu=40 + rng.uniform(-5, 10),
                memory=50 + rng.uniform(-5, 5),
                rps=200 + rng.uniform(-20, 20),
                latency=100 + rng.uniform(-10, 10),
            )
            for i in range(200)
        ]
        detector.fit_isolation_forest(history)
        assert detector._isolation_forest is not None

        normal = make_snapshot(base, cpu=45.0, memory=50.0, rps=200.0, latency=100.0)
        assert detector.predict_isolation_forest(normal) is False

        anomalous = make_snapshot(base, cpu=99.0, memory=99.0, rps=50000.0, latency=50000.0)
        assert detector.predict_isolation_forest(anomalous) is True

    def test_predict_without_fit_returns_false(self):
        detector = AnomalyDetector()
        snap = make_snapshot(datetime.now(timezone.utc))
        assert detector.predict_isolation_forest(snap) is False

    def test_fit_with_too_few_samples(self):
        detector = AnomalyDetector()
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        history = [make_snapshot(base + timedelta(minutes=i)) for i in range(10)]
        detector.fit_isolation_forest(history)
        assert detector._isolation_forest is None
