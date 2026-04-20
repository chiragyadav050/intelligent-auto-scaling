"""LSTM-based time-series prediction model."""

import json
from pathlib import Path
from typing import Optional

import numpy as np

from autoscaler.ml_model.base import BasePredictor, TrainingResult
from autoscaler.dataset_builder.sequences import TimeSeriesDataset
from autoscaler.config.settings import ModelConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

try:
    import torch
    import torch.nn as nn
    from torch.utils.data import DataLoader, TensorDataset

    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False


def _build_lstm_network(
    input_size: int,
    hidden_size: int,
    num_layers: int,
    output_size: int,
    dropout: float,
):
    """Build the LSTM network. Only callable when torch is available."""
    if not TORCH_AVAILABLE:
        raise ImportError("PyTorch is required. Install with: pip install torch")

    class LSTMNetwork(nn.Module):
        def __init__(self):
            super().__init__()
            self.lstm = nn.LSTM(
                input_size=input_size,
                hidden_size=hidden_size,
                num_layers=num_layers,
                batch_first=True,
                dropout=dropout if num_layers > 1 else 0.0,
            )
            self.dropout = nn.Dropout(dropout)
            self.fc = nn.Sequential(
                nn.Linear(hidden_size, hidden_size // 2),
                nn.ReLU(),
                nn.Dropout(dropout),
                nn.Linear(hidden_size // 2, output_size),
            )

        def forward(self, x):
            lstm_out, _ = self.lstm(x)
            last_hidden = lstm_out[:, -1, :]
            return self.fc(self.dropout(last_hidden))

    return LSTMNetwork()


class LSTMPredictor(BasePredictor):
    """LSTM predictor for workload forecasting."""

    def __init__(self, config: Optional[ModelConfig] = None):
        if not TORCH_AVAILABLE:
            raise ImportError(
                "PyTorch is required for LSTM model. Install with: pip install torch"
            )

        self._config = config or ModelConfig()
        self._model = None
        self._device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self._metadata: dict = {}

    def _build_model(self, input_size: int, output_size: int):
        """Build the LSTM network."""
        model = _build_lstm_network(
            input_size=input_size,
            hidden_size=self._config.hidden_size,
            num_layers=self._config.num_layers,
            output_size=output_size,
            dropout=self._config.dropout,
        )
        return model.to(self._device)

    def train(self, dataset: TimeSeriesDataset) -> TrainingResult:
        """Train the LSTM model."""
        n_features = dataset.X_train.shape[2]
        n_targets = dataset.y_train.shape[1]

        self._model = self._build_model(n_features, n_targets)
        self._metadata = {
            "feature_names": dataset.feature_names,
            "target_names": dataset.target_names,
            "n_features": n_features,
            "n_targets": n_targets,
        }

        # Create data loaders
        train_loader = self._make_loader(dataset.X_train, dataset.y_train, shuffle=True)
        val_loader = self._make_loader(dataset.X_val, dataset.y_val, shuffle=False)

        optimizer = torch.optim.Adam(
            self._model.parameters(), lr=self._config.learning_rate
        )
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, mode="min", patience=5, factor=0.5
        )
        criterion = nn.MSELoss()

        best_val_loss = float("inf")
        best_epoch = 0
        best_state = None
        patience_counter = 0
        train_loss = float("inf")

        logger.info(
            "Training LSTM: features=%d, targets=%d, device=%s",
            n_features,
            n_targets,
            self._device,
        )

        for epoch in range(self._config.epochs):
            # Training
            self._model.train()
            train_losses = []
            for X_batch, y_batch in train_loader:
                X_batch = X_batch.to(self._device)
                y_batch = y_batch.to(self._device)

                optimizer.zero_grad()
                predictions = self._model(X_batch)
                loss = criterion(predictions, y_batch)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self._model.parameters(), max_norm=1.0)
                optimizer.step()
                train_losses.append(loss.item())

            # Validation
            val_loss = self._validate(val_loader, criterion)
            train_loss = float(np.mean(train_losses))

            scheduler.step(val_loss)

            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_epoch = epoch
                best_state = {k: v.clone() for k, v in self._model.state_dict().items()}
                patience_counter = 0
            else:
                patience_counter += 1

            if (epoch + 1) % 10 == 0:
                logger.info(
                    "Epoch %d/%d - train_loss: %.6f, val_loss: %.6f",
                    epoch + 1,
                    self._config.epochs,
                    train_loss,
                    val_loss,
                )

            if patience_counter >= self._config.early_stopping_patience:
                logger.info("Early stopping at epoch %d", epoch + 1)
                break

        # Restore best model
        if best_state is not None:
            self._model.load_state_dict(best_state)

        # Final evaluation
        eval_result = self.evaluate(dataset)

        return TrainingResult(
            train_loss=train_loss,
            val_loss=best_val_loss,
            epochs_trained=epoch + 1,
            best_epoch=best_epoch + 1,
            metrics={
                "test_mse": eval_result.mse,
                "test_rmse": eval_result.rmse,
                "test_mae": eval_result.mae,
                "test_mape": eval_result.mape,
                "test_r2": eval_result.r2,
            },
        )

    def _make_loader(self, X: np.ndarray, y: np.ndarray, shuffle: bool):
        """Create a PyTorch DataLoader."""
        X_tensor = torch.FloatTensor(X)
        y_tensor = torch.FloatTensor(y)
        ds = TensorDataset(X_tensor, y_tensor)
        return DataLoader(ds, batch_size=self._config.batch_size, shuffle=shuffle)

    def _validate(self, loader, criterion) -> float:
        """Run validation pass."""
        self._model.eval()
        losses = []
        with torch.no_grad():
            for X_batch, y_batch in loader:
                X_batch = X_batch.to(self._device)
                y_batch = y_batch.to(self._device)
                predictions = self._model(X_batch)
                loss = criterion(predictions, y_batch)
                losses.append(loss.item())
        return float(np.mean(losses)) if losses else float("inf")

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Generate predictions."""
        if self._model is None:
            raise RuntimeError("Model not trained or loaded")

        self._model.eval()
        X_tensor = torch.FloatTensor(X).to(self._device)

        with torch.no_grad():
            predictions = self._model(X_tensor)

        return predictions.cpu().numpy()

    def save(self, path: str) -> None:
        """Save model weights and metadata."""
        if self._model is None:
            raise RuntimeError("No model to save")

        save_dir = Path(path)
        save_dir.mkdir(parents=True, exist_ok=True)

        torch.save(self._model.state_dict(), save_dir / "model.pt")

        with open(save_dir / "metadata.json", "w") as f:
            json.dump(self._metadata, f, indent=2)

        with open(save_dir / "config.json", "w") as f:
            json.dump({
                "hidden_size": self._config.hidden_size,
                "num_layers": self._config.num_layers,
                "dropout": self._config.dropout,
            }, f, indent=2)

        logger.info("Model saved to %s", path)

    def load(self, path: str) -> None:
        """Load model weights and metadata."""
        load_dir = Path(path)

        with open(load_dir / "metadata.json") as f:
            self._metadata = json.load(f)

        with open(load_dir / "config.json") as f:
            model_config = json.load(f)

        self._model = _build_lstm_network(
            input_size=self._metadata["n_features"],
            hidden_size=model_config["hidden_size"],
            num_layers=model_config["num_layers"],
            output_size=self._metadata["n_targets"],
            dropout=model_config["dropout"],
        ).to(self._device)

        self._model.load_state_dict(
            torch.load(load_dir / "model.pt", map_location=self._device, weights_only=True)
        )
        self._model.eval()

        logger.info("Model loaded from %s", path)
