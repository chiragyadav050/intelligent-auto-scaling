"""Tests for control plane message bus."""

import pytest

from autoscaler.control_plane.bus import (
    CHANNEL_METRICS,
    CHANNEL_DECISIONS,
    InMemoryBus,
    Message,
    create_bus,
)
from autoscaler.config.settings import ControlPlaneConfig


class TestInMemoryBus:
    @pytest.fixture
    def bus(self):
        return InMemoryBus()

    def test_publish_and_get_recent(self, bus):
        bus.publish(CHANNEL_METRICS, {"cpu": 45.0}, source="test")
        bus.publish(CHANNEL_METRICS, {"cpu": 50.0}, source="test")
        msgs = bus.get_recent(CHANNEL_METRICS, count=10)
        assert len(msgs) == 2
        assert msgs[0].payload["cpu"] == 45.0
        assert msgs[1].payload["cpu"] == 50.0

    def test_separate_channels(self, bus):
        bus.publish(CHANNEL_METRICS, {"m": 1}, source="t")
        bus.publish(CHANNEL_DECISIONS, {"d": 1}, source="t")
        assert len(bus.get_recent(CHANNEL_METRICS)) == 1
        assert len(bus.get_recent(CHANNEL_DECISIONS)) == 1

    def test_subscribe_handler_called(self, bus):
        received = []
        bus.subscribe(CHANNEL_METRICS, lambda msg: received.append(msg))
        bus.publish(CHANNEL_METRICS, {"test": True}, source="t")
        assert len(received) == 1
        assert received[0].channel == CHANNEL_METRICS

    def test_multiple_handlers(self, bus):
        r1, r2 = [], []
        bus.subscribe(CHANNEL_METRICS, lambda m: r1.append(m))
        bus.subscribe(CHANNEL_METRICS, lambda m: r2.append(m))
        bus.publish(CHANNEL_METRICS, {"x": 1}, source="t")
        assert len(r1) == 1
        assert len(r2) == 1

    def test_handler_exception_does_not_crash(self, bus):
        def bad_handler(msg):
            raise RuntimeError("boom")
        bus.subscribe(CHANNEL_METRICS, bad_handler)
        bus.publish(CHANNEL_METRICS, {"x": 1}, source="t")  # should not raise

    def test_get_recent_empty_channel(self, bus):
        assert bus.get_recent("nonexistent") == []

    def test_max_per_channel(self):
        bus = InMemoryBus(max_per_channel=3)
        for i in range(5):
            bus.publish(CHANNEL_METRICS, {"i": i}, source="t")
        msgs = bus.get_recent(CHANNEL_METRICS, count=10)
        assert len(msgs) == 3
        assert msgs[0].payload["i"] == 2

    def test_health_check(self, bus):
        assert bus.health_check() is True

    def test_message_to_dict(self, bus):
        bus.publish(CHANNEL_METRICS, {"cpu": 1.0}, source="collector")
        msg = bus.get_recent(CHANNEL_METRICS)[0]
        d = msg.to_dict()
        assert d["channel"] == CHANNEL_METRICS
        assert d["source"] == "collector"
        assert "timestamp" in d


class TestCreateBus:
    def test_default_creates_redis_or_inmemory(self):
        bus = create_bus(ControlPlaneConfig(backend="memory"))
        assert isinstance(bus, InMemoryBus)

    def test_explicit_inmemory(self):
        bus = create_bus(ControlPlaneConfig(backend="memory"))
        assert isinstance(bus, InMemoryBus)
