"""Tests for safety mechanisms: circuit breaker and safety guard."""

from datetime import datetime, timezone, timedelta

import pytest

from autoscaler.config.settings import SafetyConfig
from autoscaler.safety.circuit_breaker import (
    CircuitBreaker,
    CircuitState,
    SafetyGuard,
    ScalingSnapshot,
)
from autoscaler.scaling_engine.decision import ScalingAction, ScalingDecision


def _make_decision(action, current, desired, confidence=0.9):
    return ScalingDecision(
        timestamp=datetime.now(timezone.utc),
        action=action,
        current_replicas=current,
        desired_replicas=desired,
        predicted_cpu=70.0,
        predicted_memory=60.0,
        predicted_request_rate=500.0,
        confidence=confidence,
        reason="test",
        cooldown_remaining=0,
        suppressed=False,
    )


class TestCircuitBreaker:
    def test_starts_closed(self):
        cb = CircuitBreaker()
        assert cb.state == CircuitState.CLOSED

    def test_opens_after_threshold_failures(self):
        cb = CircuitBreaker(SafetyConfig(circuit_breaker_threshold=3))
        cb.record_failure()
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_success_decrements_failure_count(self):
        cb = CircuitBreaker(SafetyConfig(circuit_breaker_threshold=3))
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        cb.record_failure()
        assert cb.state == CircuitState.CLOSED

    def test_half_open_after_timeout(self):
        cb = CircuitBreaker(SafetyConfig(
            circuit_breaker_threshold=1,
            circuit_breaker_timeout_seconds=60,
        ))
        cb.record_failure()
        # Directly verify internal state is OPEN before timeout check
        assert cb._state == CircuitState.OPEN
        # Simulate timeout elapsed
        cb._last_state_change = datetime.now(timezone.utc) - timedelta(seconds=120)
        assert cb.state == CircuitState.HALF_OPEN

    def test_half_open_success_closes(self):
        cb = CircuitBreaker(SafetyConfig(circuit_breaker_threshold=1))
        cb.record_failure()
        cb._state = CircuitState.HALF_OPEN
        cb.record_success()
        assert cb.state == CircuitState.CLOSED

    def test_half_open_failure_reopens(self):
        cb = CircuitBreaker(SafetyConfig(circuit_breaker_threshold=1))
        cb._state = CircuitState.HALF_OPEN
        cb.record_failure()
        assert cb.state == CircuitState.OPEN

    def test_is_open(self):
        cb = CircuitBreaker(SafetyConfig(circuit_breaker_threshold=1))
        assert not cb.is_open()
        cb.record_failure()
        assert cb.is_open()


class TestSafetyGuard:
    @pytest.fixture
    def guard(self):
        return SafetyGuard(SafetyConfig(max_scale_step=5, max_error_rate_pct=5.0))

    def test_allows_normal_scaling(self, guard):
        decision = _make_decision(ScalingAction.SCALE_UP, current=5, desired=8)
        verdict = guard.check(decision)
        assert verdict.allowed is True
        assert verdict.clamped_delta == 3

    def test_clamps_large_delta(self, guard):
        decision = _make_decision(ScalingAction.SCALE_UP, current=5, desired=15)
        verdict = guard.check(decision)
        assert verdict.allowed is True
        assert verdict.clamped_delta == 5

    def test_clamps_large_scale_down(self, guard):
        decision = _make_decision(ScalingAction.SCALE_DOWN, current=15, desired=5)
        verdict = guard.check(decision)
        assert verdict.allowed is True
        assert verdict.clamped_delta == -5

    def test_blocks_when_circuit_open(self, guard):
        for _ in range(5):
            guard.record_scaling_failure()
        decision = _make_decision(ScalingAction.SCALE_UP, current=5, desired=8)
        verdict = guard.check(decision)
        assert verdict.allowed is False
        assert verdict.effective_action == ScalingAction.MAINTAIN

    def test_blocks_on_high_error_rate(self, guard):
        decision = _make_decision(ScalingAction.SCALE_UP, current=5, desired=8)
        verdict = guard.check(decision, current_error_rate=10.0)
        assert verdict.allowed is False

    def test_maintain_passes_through(self, guard):
        decision = _make_decision(ScalingAction.MAINTAIN, current=5, desired=5)
        verdict = guard.check(decision)
        assert verdict.allowed is True
        assert verdict.clamped_delta == 0

    def test_rollback_target(self, guard):
        snap = ScalingSnapshot(
            timestamp=datetime.now(timezone.utc),
            service="web",
            replicas=5,
            cpu_utilization=40.0,
            response_latency=100.0,
            error_rate=0.1,
        )
        guard.record_snapshot(snap)
        assert guard.get_rollback_target("web") == 5
        assert guard.get_rollback_target("unknown") is None

    def test_fallback_to_hpa(self, guard):
        assert not guard.should_fallback_to_hpa()
        for _ in range(5):
            guard.record_scaling_failure()
        assert guard.should_fallback_to_hpa()

    def test_record_success_recovers(self, guard):
        for _ in range(5):
            guard.record_scaling_failure()
        assert guard.circuit_state == CircuitState.OPEN
        guard._breaker._state = CircuitState.HALF_OPEN
        guard.record_scaling_success()
        assert guard.circuit_state == CircuitState.CLOSED
