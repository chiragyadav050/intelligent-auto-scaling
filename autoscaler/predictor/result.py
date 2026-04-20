"""Prediction result data structures."""

from dataclasses import dataclass
from datetime import datetime
from typing import Dict


@dataclass(frozen=True)
class PredictionResult:
    """Result of a workload prediction."""
    timestamp: datetime
    prediction_horizon_minutes: int
    predicted_cpu: float
    predicted_memory: float
    predicted_request_rate: float
    confidence: float  # 0-1 based on recent model accuracy

    def to_dict(self) -> Dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "prediction_horizon_minutes": self.prediction_horizon_minutes,
            "predicted_cpu": round(self.predicted_cpu, 2),
            "predicted_memory": round(self.predicted_memory, 2),
            "predicted_request_rate": round(self.predicted_request_rate, 2),
            "confidence": round(self.confidence, 3),
        }

    @property
    def predicted_load(self) -> float:
        """Composite load score (0-100) combining all metrics."""
        return max(self.predicted_cpu, self.predicted_memory)
