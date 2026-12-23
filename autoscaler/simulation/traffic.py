"""Traffic pattern generation for simulation."""

import math
from datetime import datetime, timezone, timedelta
from typing import List

import numpy as np

from autoscaler.collector.base import MetricSnapshot
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)


class TrafficGenerator:
    """Generate realistic traffic patterns for simulation testing."""

    def generate_daily_pattern(
        self,
        duration_hours: int = 24,
        base_cpu: float = 30.0,
        peak_cpu: float = 85.0,
        peak_hour: int = 14,
        noise_level: float = 5.0,
        interval_minutes: int = 5,
        seed: int = 42,
    ) -> List[MetricSnapshot]:
        """Generate a daily sinusoidal traffic pattern.

        Simulates typical web traffic: low at night, peak in afternoon.
        """
        snapshots = []
        n_points = (duration_hours * 60) // interval_minutes
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        rng = np.random.default_rng(seed)

        for i in range(n_points):
            ts = start + timedelta(minutes=i * interval_minutes)
            hour = ts.hour + ts.minute / 60.0

            # Sinusoidal pattern centered on peak_hour
            phase = 2 * math.pi * (hour - peak_hour + 6) / 24
            load_factor = (1 + math.sin(phase)) / 2  # 0-1

            cpu = base_cpu + (peak_cpu - base_cpu) * load_factor
            cpu += rng.normal(0, noise_level)
            cpu = max(5.0, min(100.0, cpu))

            memory = cpu * 0.8 + rng.normal(0, 3)
            memory = max(10.0, min(100.0, memory))

            rps = load_factor * 500 + rng.normal(0, 20)
            rps = max(0, rps)

            snapshots.append(MetricSnapshot(
                timestamp=ts,
                cpu_utilization=cpu,
                memory_usage=memory,
                request_rate=rps,
                network_in=rps * 1024 * 5,
                network_out=rps * 1024 * 20,
                pod_count=max(2, int(cpu / 25)),
                response_latency=50 + load_factor * 150 + rng.normal(0, 10),
            ))

        logger.info("Generated %d snapshots for %dh daily pattern", len(snapshots), duration_hours)
        return snapshots

    def generate_spike_pattern(
        self,
        duration_hours: int = 6,
        base_cpu: float = 25.0,
        spike_cpu: float = 95.0,
        spike_start_hour: float = 2.0,
        spike_duration_minutes: int = 30,
        interval_minutes: int = 5,
        seed: int = 42,
    ) -> List[MetricSnapshot]:
        """Generate a sudden traffic spike pattern.

        Tests how well the system handles unexpected load bursts.
        """
        snapshots = []
        n_points = (duration_hours * 60) // interval_minutes
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        rng = np.random.default_rng(seed)

        spike_start_min = int(spike_start_hour * 60)
        spike_end_min = spike_start_min + spike_duration_minutes

        for i in range(n_points):
            ts = start + timedelta(minutes=i * interval_minutes)
            current_min = i * interval_minutes

            # Base load with sudden spike
            if spike_start_min <= current_min <= spike_end_min:
                # Ramp up/down within the spike
                progress = (current_min - spike_start_min) / spike_duration_minutes
                if progress < 0.2:
                    factor = progress / 0.2  # Fast ramp up
                elif progress > 0.8:
                    factor = (1.0 - progress) / 0.2  # Fast ramp down
                else:
                    factor = 1.0
                cpu = base_cpu + (spike_cpu - base_cpu) * factor
            else:
                cpu = base_cpu + rng.normal(0, 3)

            cpu = max(5.0, min(100.0, cpu))
            memory = cpu * 0.75 + rng.normal(0, 2)
            rps = (cpu / 100) * 800 + rng.normal(0, 15)

            snapshots.append(MetricSnapshot(
                timestamp=ts,
                cpu_utilization=cpu,
                memory_usage=max(10.0, min(100.0, memory)),
                request_rate=max(0, rps),
                network_in=max(0, rps) * 1024 * 5,
                network_out=max(0, rps) * 1024 * 20,
                pod_count=max(2, int(cpu / 25)),
                response_latency=50 + (cpu / 100) * 200 + rng.normal(0, 10),
            ))

        logger.info("Generated %d snapshots for spike pattern", len(snapshots))
        return snapshots

    def generate_gradual_ramp(
        self,
        duration_hours: int = 4,
        start_cpu: float = 20.0,
        end_cpu: float = 90.0,
        interval_minutes: int = 5,
        seed: int = 42,
    ) -> List[MetricSnapshot]:
        """Generate a gradual linear ramp-up in traffic."""
        snapshots = []
        n_points = (duration_hours * 60) // interval_minutes
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        rng = np.random.default_rng(seed)

        for i in range(n_points):
            ts = start + timedelta(minutes=i * interval_minutes)
            progress = i / max(1, n_points - 1)

            cpu = start_cpu + (end_cpu - start_cpu) * progress + rng.normal(0, 3)
            cpu = max(5.0, min(100.0, cpu))
            memory = cpu * 0.8 + rng.normal(0, 2)
            rps = progress * 600 + rng.normal(0, 10)

            snapshots.append(MetricSnapshot(
                timestamp=ts,
                cpu_utilization=cpu,
                memory_usage=max(10.0, min(100.0, memory)),
                request_rate=max(0, rps),
                network_in=max(0, rps) * 1024 * 5,
                network_out=max(0, rps) * 1024 * 20,
                pod_count=max(2, int(cpu / 25)),
                response_latency=50 + progress * 150 + rng.normal(0, 10),
            ))

        logger.info("Generated %d snapshots for gradual ramp", len(snapshots))
        return snapshots

    @staticmethod
    def from_csv(csv_path: str) -> List[MetricSnapshot]:
        """Load historical traffic from a CSV file."""
        import pandas as pd

        df = pd.read_csv(csv_path)
        df["timestamp"] = pd.to_datetime(df["timestamp"])

        snapshots = []
        for _, row in df.iterrows():
            snapshots.append(MetricSnapshot(
                timestamp=row["timestamp"].to_pydatetime(),
                cpu_utilization=float(row.get("cpu_utilization", row.get("CPUUtilization", 0))),
                memory_usage=float(row.get("memory_usage", row.get("mem_used_percent", 0))),
                request_rate=float(row.get("request_rate", row.get("RequestCount", 0))),
                network_in=float(row.get("network_in", row.get("NetworkIn", 0))),
                network_out=float(row.get("network_out", row.get("NetworkOut", 0))),
                pod_count=int(row.get("pod_count", 2)),
                response_latency=float(row.get("response_latency", 0)),
            ))

        logger.info("Loaded %d snapshots from %s", len(snapshots), csv_path)
        return snapshots
