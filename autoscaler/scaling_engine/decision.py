"""Scaling decision data structures."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, Optional


class ScalingAction(Enum):
    """Possible scaling actions."""
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    MAINTAIN = "maintain"


@dataclass(frozen=True)
class ScalingDecision:
    """A scaling decision with full reasoning."""
    timestamp: datetime
    action: ScalingAction
    current_replicas: int
    desired_replicas: int
    predicted_cpu: float
    predicted_memory: float
    predicted_request_rate: float
    confidence: float
    reason: str
    cooldown_remaining: int  # seconds until next scaling allowed
    suppressed: bool  # True if decision was suppressed by cooldown/oscillation

    @property
    def delta(self) -> int:
        return self.desired_replicas - self.current_replicas

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "action": self.action.value,
            "current_replicas": self.current_replicas,
            "desired_replicas": self.desired_replicas,
            "delta": self.delta,
            "predicted_cpu": round(self.predicted_cpu, 2),
            "predicted_memory": round(self.predicted_memory, 2),
            "predicted_request_rate": round(self.predicted_request_rate, 2),
            "confidence": round(self.confidence, 3),
            "reason": self.reason,
            "cooldown_remaining": self.cooldown_remaining,
            "suppressed": self.suppressed,
        }
