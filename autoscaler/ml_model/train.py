"""CLI training script for the prediction model."""

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from autoscaler.config.settings import load_config
from autoscaler.dataset_builder.builder import DatasetBuilder
from autoscaler.ml_model.factory import create_model
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


def train_from_csv(
    csv_path: str,
    model_dir: str = "models/latest",
    epochs: int = 100,
) -> dict:
    """Train a model from a CSV file."""
    config = load_config()

    builder = DatasetBuilder(config=config.dataset)
    dataset = builder.build_from_csv(csv_path)

    model = create_model(config.model)
    result = model.train(dataset)

    model.save(model_dir)

    evaluation = model.evaluate(dataset)

    report = {
        "training": {
            "train_loss": result.train_loss,
            "val_loss": result.val_loss,
            "epochs_trained": result.epochs_trained,
            "best_epoch": result.best_epoch,
        },
        "evaluation": {
            "mse": evaluation.mse,
            "rmse": evaluation.rmse,
            "mae": evaluation.mae,
            "mape": evaluation.mape,
            "r2": evaluation.r2,
            "per_target": evaluation.per_target,
        },
        "model_path": model_dir,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    report_path = Path(model_dir) / "training_report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    logger.info("Training complete. Report saved to %s", report_path)
    return report


def train_from_store(
    storage_dir: str = "data/metrics",
    model_dir: str = "models/latest",
    days: int = 7,
) -> dict:
    """Train a model from stored metrics."""
    config = load_config()

    builder = DatasetBuilder(config=config.dataset, storage_dir=storage_dir)

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)

    dataset = builder.build_from_store(start=start, end=end)

    model = create_model(config.model)
    result = model.train(dataset)
    model.save(model_dir)

    evaluation = model.evaluate(dataset)

    report = {
        "training": {
            "train_loss": result.train_loss,
            "val_loss": result.val_loss,
            "epochs_trained": result.epochs_trained,
            "best_epoch": result.best_epoch,
        },
        "evaluation": {
            "mse": evaluation.mse,
            "rmse": evaluation.rmse,
            "mae": evaluation.mae,
            "mape": evaluation.mape,
            "r2": evaluation.r2,
            "per_target": evaluation.per_target,
        },
        "model_path": model_dir,
        "data_range": {"start": start.isoformat(), "end": end.isoformat()},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    report_path = Path(model_dir) / "training_report.json"
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2)

    logger.info("Training complete. Report saved to %s", report_path)
    return report


def main():
    parser = argparse.ArgumentParser(description="Train workload prediction model")
    parser.add_argument(
        "--csv",
        help="Path to CSV file with preprocessed metrics",
    )
    parser.add_argument(
        "--storage-dir",
        default="data/metrics",
        help="Metrics storage directory (default: data/metrics)",
    )
    parser.add_argument(
        "--model-dir",
        default="models/latest",
        help="Directory to save trained model (default: models/latest)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Days of data to use for training (default: 7)",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        default=100,
        help="Max training epochs (default: 100)",
    )

    args = parser.parse_args()

    if args.csv:
        report = train_from_csv(args.csv, args.model_dir, args.epochs)
    else:
        report = train_from_store(args.storage_dir, args.model_dir, args.days)

    print("\n" + "=" * 60)
    print("Training Report")
    print("=" * 60)
    print(f"  Epochs trained: {report['training']['epochs_trained']}")
    print(f"  Best epoch:     {report['training']['best_epoch']}")
    print(f"  Train loss:     {report['training']['train_loss']:.6f}")
    print(f"  Val loss:       {report['training']['val_loss']:.6f}")
    print(f"  Test RMSE:      {report['evaluation']['rmse']:.6f}")
    print(f"  Test MAE:       {report['evaluation']['mae']:.6f}")
    print(f"  Test R2:        {report['evaluation']['r2']:.4f}")
    print(f"  Model saved to: {report['model_path']}")
    print("=" * 60)


if __name__ == "__main__":
    main()
