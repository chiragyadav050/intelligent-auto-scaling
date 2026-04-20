"""State representation for the RL environment.

The state vector encodes everything the agent needs to make scaling
decisions: current cluster metrics, the LSTM prediction from Phase 4,
and recent scaling context.

State dimensions (10):
  [0] cpu_utilization       - current CPU %             (0-100)
  [1] memory_usage          - current memory %          (0-100)
  [2] request_rate          - normalized request rate    (0-1)
  [3] response_latency      - normalized latency        (0-1)
  [4] pod_count             - normalized pod count       (0-1)
  [5] predicted_cpu         - LSTM predicted CPU %       (0-100)
  [6] predicted_memory      - LSTM predicted memory %    (0-100)
  [7] predicted_request_rate - normalized predicted RPS  (0-1)
  [8] cpu_trend             - recent CPU rate of change  (-1 to 1)
  [9] latency_trend         - recent latency change     (-1 to 1)

All values are normalized to roughly [0, 1] for stable training.
"""

from collections import deque
from typing import Optional

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.predictor.result import PredictionResult


# Normalization constants (empirical maxes for clipping)
MAX_REQUEST_RATE = 1000.0
MAX_LATENCY_MS = 2000.0
MAX_PODS = 20

STATE_DIM = 10


class StateBuilder:
    """Convert raw metrics + predictions into a normalized state vector."""

    def __init__(self, max_pods: int = MAX_PODS):
        self._max_pods = max_pods
        self._cpu_history: deque = deque(maxlen=6)
        self._latency_history: deque = deque(maxlen=6)

    def build(
        self,
        snapshot: MetricSnapshot,
        prediction: Optional[PredictionResult] = None,
    ) -> np.ndarray:
        """Build a normalized state vector from metrics and prediction.

        Args:
            snapshot: Current cluster metrics
            prediction: LSTM prediction (None = zeros for predicted fields)

        Returns:
            np.ndarray of shape (STATE_DIM,), values in ~[0, 1]
        """
        self._cpu_history.append(snapshot.cpu_utilization)
        self._latency_history.append(snapshot.response_latency)

        # CPU and memory are already 0-100, normalize to 0-1
        cpu = np.clip(snapshot.cpu_utilization / 100.0, 0.0, 1.0)
        mem = np.clip(snapshot.memory_usage / 100.0, 0.0, 1.0)

        # Request rate and latency normalized by empirical max
        rps = np.clip(snapshot.request_rate / MAX_REQUEST_RATE, 0.0, 1.0)
        lat = np.clip(snapshot.response_latency / MAX_LATENCY_MS, 0.0, 1.0)

        # Pod count normalized
        pods = np.clip(snapshot.pod_count / self._max_pods, 0.0, 1.0)

        # Prediction features
        if prediction is not None:
            pred_cpu = np.clip(prediction.predicted_cpu / 100.0, 0.0, 1.0)
            pred_mem = np.clip(prediction.predicted_memory / 100.0, 0.0, 1.0)
            pred_rps = np.clip(
                prediction.predicted_request_rate / MAX_REQUEST_RATE, 0.0, 1.0
            )
        else:
            pred_cpu = cpu
            pred_mem = mem
            pred_rps = rps

        # Trends (rate of change over recent history)
        cpu_trend = self._compute_trend(self._cpu_history) / 100.0
        lat_trend = self._compute_trend(self._latency_history) / MAX_LATENCY_MS

        state = np.array(
            [
                cpu,
                mem,
                rps,
                lat,
                pods,
                pred_cpu,
                pred_mem,
                pred_rps,
                np.clip(cpu_trend, -1.0, 1.0),
                np.clip(lat_trend, -1.0, 1.0),
            ],
            dtype=np.float32,
        )

        return state

    def _compute_trend(self, history: deque) -> float:
        """Compute linear trend over recent values."""
        if len(history) < 2:
            return 0.0
        values = list(history)
        # Simple: difference between latest and oldest
        return (values[-1] - values[0]) / len(values)

    def reset(self) -> None:
        """Clear history between episodes."""
        self._cpu_history.clear()
        self._latency_history.clear()
