"""CLI entry point for the Phase 6 orchestrator."""

from __future__ import annotations

import argparse
import sys

from autoscaler.config.settings import ServiceConfig, load_config
from autoscaler.control_plane.orchestrator import Orchestrator
from autoscaler.utils.logging import get_logger

logger = get_logger("orchestrator_main")


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 6: AI Cloud Optimizer Orchestrator")
    parser.add_argument("--interval", type=int, default=60, help="Loop interval in seconds")
    parser.add_argument("--model-path", type=str, default="", help="LSTM model path (Phase 4)")
    parser.add_argument("--policy-dir", type=str, default="", help="RL policy directory (Phase 5)")
    parser.add_argument("--services", nargs="*", default=["web-app"], help="Services to manage")
    args = parser.parse_args()

    config = load_config()
    orchestrator = Orchestrator(config=config)

    for svc_name in args.services:
        svc_config = ServiceConfig(name=svc_name)
        orchestrator.register_service(svc_config)

    if args.model_path:
        orchestrator.init_predictor(args.model_path)
    if args.policy_dir:
        orchestrator.init_rl_service(args.policy_dir)

    if not config.kubernetes.dry_run:
        orchestrator.init_k8s()

    logger.info(
        "Starting orchestrator: services=%s, interval=%ds",
        args.services, args.interval,
    )
    orchestrator.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
