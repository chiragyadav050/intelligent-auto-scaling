"""Production safety mechanisms: circuit breakers, rollback, fallback.

Protects the system from cascading failures by limiting scaling actions
when the system is unstable, and falling back to standard HPA when
AI-driven scaling produces errors.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Deque, Dict, List, Optional

from autoscaler.config.settings import SafetyConfig
from autoscaler.scaling_engine.decision import ScalingAction, ScalingDecision
from autoscaler.utils.logging import get_logger

logger = get_logger("safety")


class CircuitState(Enum):
    CLOSED = "closed"      # normal operation
    OPEN = "open"          # failures detected, blocking actions
    HALF_OPEN = "half_open"  # testing if system recovered


@dataclass(frozen=True)
class ScalingSnapshot:
    """A point-in-time record for rollback."""
    timestamp: datetime
    service: str
    replicas: int
    cpu_utilization: float
    response_latency: float
    error_rate: float


@dataclass(frozen=True)
class SafetyVerdict:
    """Result of a safety check on a proposed scaling action."""
    allowed: bool
    original_action: ScalingAction
    effective_action: ScalingAction
    reason: str
    circuit_state: CircuitState
    clamped_delta: int  # delta after safety clamping

    def to_dict(self) -> Dict:
        return {
            "allowed": self.allowed,
            "original": self.original_action.value,
            "effective": self.effective_action.value,
            "reason": self.reason,
            "circuit": self.circuit_state.value,
            "clamped_delta": self.clamped_delta,
        }


class CircuitBreaker:
    """Circuit breaker for scaling operations.

    Tracks consecutive failures and transitions between states:
    CLOSED → (threshold failures) → OPEN → (timeout) → HALF_OPEN → test → CLOSED
    """

    def __init__(self, config: Optional[SafetyConfig] = None) -> None:
        cfg = config or SafetyConfig()
        self._threshold = cfg.circuit_breaker_threshold
        self._timeout = cfg.circuit_breaker_timeout_seconds

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure: Optional[datetime] = None
        self._last_state_change: Optional[datetime] = None

    @property
    def state(self) -> CircuitState:
        now = datetime.now(timezone.utc)
        if self._state == CircuitState.OPEN and self._last_state_change:
            elapsed = (now - self._last_state_change).total_seconds()
            if elapsed >= self._timeout:
                self._state = CircuitState.HALF_OPEN
                logger.info("Circuit breaker → HALF_OPEN (timeout elapsed)")
        return self._state

    def record_success(self) -> None:
        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._last_state_change = datetime.now(timezone.utc)
            logger.info("Circuit breaker → CLOSED (success in half-open)")
        elif self._state == CircuitState.CLOSED:
            self._failure_count = max(0, self._failure_count - 1)

    def record_failure(self) -> None:
        now = datetime.now(timezone.utc)
        self._failure_count += 1
        self._last_failure = now

        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.OPEN
            self._last_state_change = now
            logger.warning("Circuit breaker → OPEN (failure in half-open)")
        elif self._state == CircuitState.CLOSED and self._failure_count >= self._threshold:
            self._state = CircuitState.OPEN
            self._last_state_change = now
            logger.warning(
                "Circuit breaker → OPEN (%d consecutive failures)",
                self._failure_count,
            )

    def is_open(self) -> bool:
        return self.state == CircuitState.OPEN


class SafetyGuard:
    """Production safety layer wrapping all scaling decisions.

    Enforces maximum scaling step limits, circuit breaker patterns,
    rollback capability, and fallback to standard HPA.
    """

    def __init__(self, config: Optional[SafetyConfig] = None) -> None:
        cfg = config or SafetyConfig()
        self._max_step = cfg.max_scale_step
        self._max_error_rate = cfg.max_error_rate_pct
        self._rollback_window = cfg.rollback_window_seconds
        self._fallback_hpa = cfg.fallback_to_hpa

        self._breaker = CircuitBreaker(cfg)
        self._history: Deque[ScalingSnapshot] = deque(maxlen=100)
        self._last_good_replicas: Dict[str, int] = {}

    @property
    def circuit_state(self) -> CircuitState:
        return self._breaker.state

    def record_snapshot(self, snap: ScalingSnapshot) -> None:
        """Record a system state snapshot for rollback."""
        self._history.append(snap)
        if snap.error_rate < self._max_error_rate:
            self._last_good_replicas[snap.service] = snap.replicas

    def check(
        self,
        decision: ScalingDecision,
        current_error_rate: float = 0.0,
    ) -> SafetyVerdict:
        """Evaluate a scaling decision against safety constraints."""
        if self._breaker.is_open():
            return SafetyVerdict(
                allowed=False,
                original_action=decision.action,
                effective_action=ScalingAction.MAINTAIN,
                reason="Circuit breaker OPEN — blocking scaling",
                circuit_state=self._breaker.state,
                clamped_delta=0,
            )

        if current_error_rate > self._max_error_rate:
            self._breaker.record_failure()
            return SafetyVerdict(
                allowed=False,
                original_action=decision.action,
                effective_action=ScalingAction.MAINTAIN,
                reason=f"Error rate {current_error_rate:.1f}% exceeds {self._max_error_rate}%",
                circuit_state=self._breaker.state,
                clamped_delta=0,
            )

        raw_delta = decision.delta
        clamped = max(-self._max_step, min(self._max_step, raw_delta))

        if clamped != raw_delta:
            effective_action = decision.action
            if clamped == 0:
                effective_action = ScalingAction.MAINTAIN
            return SafetyVerdict(
                allowed=True,
                original_action=decision.action,
                effective_action=effective_action,
                reason=f"Delta clamped from {raw_delta} to {clamped} (max step {self._max_step})",
                circuit_state=self._breaker.state,
                clamped_delta=clamped,
            )

        return SafetyVerdict(
            allowed=True,
            original_action=decision.action,
            effective_action=decision.action,
            reason="Passed all safety checks",
            circuit_state=self._breaker.state,
            clamped_delta=clamped,
        )

    def get_rollback_target(self, service: str) -> Optional[int]:
        """Get the last known good replica count for rollback."""
        return self._last_good_replicas.get(service)

    def record_scaling_success(self) -> None:
        self._breaker.record_success()

    def record_scaling_failure(self) -> None:
        self._breaker.record_failure()

    def should_fallback_to_hpa(self) -> bool:
        """Whether the system should fall back to standard HPA."""
        return self._fallback_hpa and self._breaker.is_open()

    def get_history(self, last_n: int = 10) -> List[ScalingSnapshot]:
        return list(self._history)[-last_n:]
