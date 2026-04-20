"""Autoencoder-based anomaly detection for multivariate metrics.

Learns a compressed representation of normal behaviour, then flags
inputs with high reconstruction error as anomalous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.utils.logging import get_logger

logger = get_logger("anomaly_autoencoder")

# Lazy torch import
_TORCH_AVAILABLE = False


def _check_torch():
    global _TORCH_AVAILABLE
    try:
        import torch  # noqa: F401
        _TORCH_AVAILABLE = True
    except ImportError:
        _TORCH_AVAILABLE = False
    return _TORCH_AVAILABLE


@dataclass(frozen=True)
class AnomalyScore:
    """Reconstruction-based anomaly score for a single snapshot."""
    reconstruction_error: float
    threshold: float
    is_anomalous: bool
    feature_errors: Dict[str, float]

    def to_dict(self) -> Dict:
        return {
            "reconstruction_error": round(self.reconstruction_error, 6),
            "threshold": round(self.threshold, 6),
            "is_anomalous": self.is_anomalous,
            "feature_errors": {k: round(v, 6) for k, v in self.feature_errors.items()},
        }


FEATURE_NAMES = ("cpu_utilization", "memory_usage", "request_rate", "response_latency")


def _snapshot_to_vector(snap: MetricSnapshot) -> np.ndarray:
    return np.array([
        snap.cpu_utilization / 100.0,
        snap.memory_usage / 100.0,
        min(snap.request_rate / 1000.0, 1.0),
        min(snap.response_latency / 2000.0, 1.0),
    ], dtype=np.float32)


class MetricsAutoencoder:
    """Autoencoder for anomaly detection on infrastructure metrics.

    Architecture: 4 → 8 → 3 → 8 → 4 (bottleneck = 3).
    Trained on normal traffic data; high reconstruction error = anomaly.
    """

    def __init__(self, threshold_percentile: float = 95.0) -> None:
        self._threshold_percentile = threshold_percentile
        self._threshold: float = 0.1
        self._model = None
        self._trained = False

    @property
    def is_trained(self) -> bool:
        return self._trained

    def train(
        self,
        history: Sequence[MetricSnapshot],
        epochs: int = 50,
        lr: float = 0.001,
    ) -> Dict[str, float]:
        """Train the autoencoder on historical (assumed normal) data."""
        if not _check_torch():
            logger.warning("PyTorch not available — autoencoder disabled")
            return {"status": "skipped", "reason": "torch not installed"}

        import torch
        import torch.nn as nn

        if len(history) < 50:
            return {"status": "skipped", "reason": "insufficient data"}

        X = np.array([_snapshot_to_vector(s) for s in history])
        X_tensor = torch.from_numpy(X)

        model = nn.Sequential(
            nn.Linear(4, 8), nn.ReLU(),
            nn.Linear(8, 3), nn.ReLU(),
            nn.Linear(3, 8), nn.ReLU(),
            nn.Linear(8, 4), nn.Sigmoid(),
        )

        optimizer = torch.optim.Adam(model.parameters(), lr=lr)
        loss_fn = nn.MSELoss()

        model.train()
        final_loss = 0.0
        for epoch in range(epochs):
            output = model(X_tensor)
            loss = loss_fn(output, X_tensor)
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            final_loss = loss.item()

        model.eval()
        with torch.no_grad():
            reconstructed = model(X_tensor)
            errors = torch.mean((X_tensor - reconstructed) ** 2, dim=1).numpy()

        self._threshold = float(np.percentile(errors, self._threshold_percentile))
        self._model = model
        self._trained = True

        logger.info(
            "Autoencoder trained: %d samples, %d epochs, loss=%.6f, threshold=%.6f",
            len(history), epochs, final_loss, self._threshold,
        )
        return {
            "status": "trained",
            "samples": len(history),
            "epochs": epochs,
            "final_loss": final_loss,
            "threshold": self._threshold,
        }

    def score(self, snapshot: MetricSnapshot) -> AnomalyScore:
        """Score a single snapshot using reconstruction error."""
        if not self._trained or self._model is None:
            return AnomalyScore(
                reconstruction_error=0.0,
                threshold=self._threshold,
                is_anomalous=False,
                feature_errors={},
            )

        import torch

        x = _snapshot_to_vector(snapshot)
        x_tensor = torch.from_numpy(x).unsqueeze(0)

        with torch.no_grad():
            reconstructed = self._model(x_tensor).squeeze(0).numpy()

        per_feature = (x - reconstructed) ** 2
        total_error = float(np.mean(per_feature))

        feature_errs = {
            FEATURE_NAMES[i]: float(per_feature[i])
            for i in range(len(FEATURE_NAMES))
        }

        return AnomalyScore(
            reconstruction_error=total_error,
            threshold=self._threshold,
            is_anomalous=total_error > self._threshold,
            feature_errors=feature_errs,
        )

    def score_batch(self, snapshots: Sequence[MetricSnapshot]) -> List[AnomalyScore]:
        return [self.score(s) for s in snapshots]
