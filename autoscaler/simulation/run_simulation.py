"""CLI for running scaling simulations."""

import argparse
import sys

from autoscaler.simulation.simulator import ScalingSimulator
from autoscaler.simulation.traffic import TrafficGenerator
from autoscaler.config.settings import ScalingConfig


def main():
    parser = argparse.ArgumentParser(description="Run scaling simulation")
    parser.add_argument(
        "--pattern",
        choices=["daily", "spike", "ramp", "csv"],
        default="daily",
        help="Traffic pattern to simulate",
    )
    parser.add_argument(
        "--csv",
        help="CSV file for 'csv' pattern",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=24,
        help="Duration in hours (default: 24)",
    )
    parser.add_argument(
        "--output",
        default="simulation_report.json",
        help="Output report path",
    )
    parser.add_argument(
        "--min-replicas",
        type=int,
        default=2,
    )
    parser.add_argument(
        "--max-replicas",
        type=int,
        default=20,
    )

    args = parser.parse_args()

    generator = TrafficGenerator()

    if args.pattern == "daily":
        traffic = generator.generate_daily_pattern(duration_hours=args.duration)
    elif args.pattern == "spike":
        traffic = generator.generate_spike_pattern(duration_hours=args.duration)
    elif args.pattern == "ramp":
        traffic = generator.generate_gradual_ramp(duration_hours=args.duration)
    elif args.pattern == "csv":
        if not args.csv:
            print("Error: --csv required for csv pattern")
            sys.exit(1)
        traffic = TrafficGenerator.from_csv(args.csv)
    else:
        print(f"Unknown pattern: {args.pattern}")
        sys.exit(1)

    config = ScalingConfig(
        min_replicas=args.min_replicas,
        max_replicas=args.max_replicas,
    )
    simulator = ScalingSimulator(scaling_config=config)
    report = simulator.run(traffic, pattern_name=args.pattern)

    report.print_report()
    report.save(args.output)


if __name__ == "__main__":
    main()
