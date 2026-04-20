"""Real-time prediction service using trained models."""

import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
from sklearn.preprocessing import MinMaxScaler

from autoscaler.collector.base import MetricSnapshot
from autoscaler.dataset_builder.features import FeatureEngineer
from autoscaler.ml_model.base import BasePredictor
from autoscaler.ml_model.factory import create_model
from autoscaler.predictor.result import PredictionResult
from autoscaler.config.settings import AutoscalerConfig, load_config
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class PredictionService:
    """Service that maintains a rolling window of metrics and generates predictions."""

    def __init__(
        self,
        model_path: str,
        config: Optional[AutoscalerConfig] = None,
    ):
        self._config = config or load_config()
        self._feature_eng = FeatureEngineer()
        self._seq_len = self._config.dataset.sequence_length
        self._horizon = self._config.dataset.prediction_horizon_minutes

        # Rolling buffer of recent snapshots
        self._buffer: deque = deque(maxlen=self._seq_len + 50)

        # Load model and metadata
        self._model = create_model(self._config.model)
        self._model.load(model_path)

        model_dir = Path(model_path)
        with open(model_dir / "metadata.json") as f:
            self._metadata = json.load(f)

        # Load scaler (reconstructed from training data range)
        self._scaler: Optional[MinMaxScaler] = None
        scaler_path = model_dir / "scaler.json"
        if scaler_path.exists():
            self._load_scaler(scaler_path)

        # Track prediction accuracy for confidence scoring
        self._recent_errors: deque = deque(maxlen=20)

        logger.info(
            "PredictionService initialized: model=%s, seq_len=%d, horizon=%dmin",
            model_path,
            self._seq_len,
            self._horizon,
        )

    def _load_scaler(self, path: Path) -> None:
        """Load scaler parameters."""
        with open(path) as f:
            scaler_data = json.load(f)
        self._scaler = MinMaxScaler()
        self._scaler.min_ = np.array(scaler_data["min_"])
        self._scaler.scale_ = np.array(scaler_data["scale_"])
        self._scaler.data_min_ = np.array(scaler_data["data_min_"])
        self._scaler.data_max_ = np.array(scaler_data["data_max_"])
        self._scaler.data_range_ = np.array(scaler_data["data_range_"])
        self._scaler.n_features_in_ = scaler_data["n_features_in_"]

    def ingest(self, snapshot: MetricSnapshot) -> None:
        """Add a new metrics snapshot to the rolling buffer."""
        self._buffer.append(snapshot)

    def predict(self) -> Optional[PredictionResult]:
        """Generate a prediction from the current buffer.

        Returns None if insufficient data in buffer.
        """
        if len(self._buffer) < self._seq_len:
            logger.warning(
                "Insufficient data: %d/%d snapshots",
                len(self._buffer),
                self._seq_len,
            )
            return None

        # Build DataFrame from buffer
        recent = list(self._buffer)[-self._seq_len:]
        df = pd.DataFrame([s.to_dict() for s in recent])
        df["timestamp"] = pd.to_datetime(df["timestamp"])

        # Apply feature engineering
        df = self._feature_eng.transform(df)

        # Select feature columns matching training
        feature_names = self._metadata["feature_names"]
        available = [c for c in feature_names if c in df.columns]

        if len(available) < len(feature_names):
            missing = set(feature_names) - set(available)
            logger.warning("Missing features (will zero-fill): %s", missing)
            for col in missing:
                df[col] = 0.0

        data = df[feature_names].values.astype(np.float32)

        # Scale
        if self._scaler is not None:
            data = self._scaler.transform(data)

        # Reshape for model: (1, seq_len, n_features)
        X = data[-self._seq_len:].reshape(1, self._seq_len, -1)

        # Predict
        raw_prediction = self._model.predict(X)[0]

        # Inverse scale the prediction targets
        target_names = self._metadata["target_names"]
        if self._scaler is not None:
            # Build a dummy full-feature row to inverse transform
            dummy = np.zeros((1, len(feature_names)))
            for i, tname in enumerate(target_names):
                idx = feature_names.index(tname)
                dummy[0, idx] = raw_prediction[i]
            unscaled = self._scaler.inverse_transform(dummy)[0]
            pred_values = {
                tname: unscaled[feature_names.index(tname)]
                for tname in target_names
            }
        else:
            pred_values = {
                tname: float(raw_prediction[i])
                for i, tname in enumerate(target_names)
            }

        confidence = self._compute_confidence()

        return PredictionResult(
            timestamp=datetime.now(timezone.utc),
            prediction_horizon_minutes=self._horizon,
            predicted_cpu=max(0.0, min(100.0, pred_values.get("cpu_utilization", 0.0))),
            predicted_memory=max(0.0, min(100.0, pred_values.get("memory_usage", 0.0))),
            predicted_request_rate=max(0.0, pred_values.get("request_rate", 0.0)),
            confidence=confidence,
        )

    def update_accuracy(self, predicted: PredictionResult, actual: MetricSnapshot) -> None:
        """Track prediction accuracy for confidence scoring."""
        error = abs(predicted.predicted_cpu - actual.cpu_utilization) / 100.0
        self._recent_errors.append(error)

    def _compute_confidence(self) -> float:
        """Compute confidence score based on recent prediction accuracy."""
        if not self._recent_errors:
            return 0.7  # Default confidence when no history

        avg_error = float(np.mean(list(self._recent_errors)))
        # Convert error (0-1) to confidence (0-1), clamp
        return max(0.1, min(1.0, 1.0 - avg_error))
