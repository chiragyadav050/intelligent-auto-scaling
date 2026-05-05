"""Command-line entrypoint: ``python -m dashboard``.

Phase 1 commands:
    init-db       create / migrate the SQLite db
    run           execute pytest, ingest the result
    show-latest   print a one-line summary of the most recent run
    list-runs     paginated history
    show-run ID   detail for one run (failures, slowest, coverage)
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Sequence

from dashboard.ingest.parser import build_payload
from dashboard.models_eval import ingest_evaluation_file, list_evaluations
from dashboard.runner.pytest_runner import (
    PytestRunner,
    RunOptions,
    default_pytest_args,
)
from dashboard.storage.repository import open_repository

DEFAULT_DB_PATH = Path("instance/dashboard.db")
DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[1]

logger = logging.getLogger("dashboard.cli")


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _fmt_dt(value: str | None) -> str:
    if not value:
        return "-"
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M:%S %Z").strip()
    except ValueError:
        return value


def _fmt_duration_ms(ms: int | None) -> str:
    if ms is None:
        return "-"
    seconds = ms / 1000
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes)}m{secs:05.2f}s"


# ----- subcommands ------------------------------------------------------ #


def cmd_init_db(args: argparse.Namespace) -> int:
    with open_repository(args.db) as repo:
        repo.init_schema()
    print(f"Initialised dashboard database at {args.db}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    repo_root = args.repo_root
    pytest_args = default_pytest_args(
        include_slow=args.include_slow,
        include_aws=args.include_aws,
        extra=tuple(args.pytest_args or ()),
    )
    options = RunOptions(
        repo_root=repo_root,
        timeout_seconds=args.timeout,
        pytest_args=pytest_args,
        enable_coverage=not args.no_coverage,
        keep_artifacts=args.keep_artifacts,
    )
    runner = PytestRunner(options)
    artifacts = runner.run()

    payload = build_payload(
        started_at=artifacts.started_at,
        finished_at=artifacts.finished_at,
        trigger=args.trigger,
        pytest_report=artifacts.pytest_report,
        coverage_report=artifacts.coverage_report,
        pytest_exit_code=(-1 if artifacts.timed_out else artifacts.exit_code),
        git_sha=artifacts.git_sha,
        notes="timeout" if artifacts.timed_out else None,
    )

    with open_repository(args.db) as repo:
        run_id = repo.insert_run(payload)

    summary = payload.summary
    cov_str = (
        f"{summary.coverage_pct:.2f}%"
        if summary.coverage_pct is not None
        else "n/a"
    )
    print(
        f"Run #{run_id}  status={summary.status}  "
        f"total={summary.total} passed={summary.passed} "
        f"failed={summary.failed} skipped={summary.skipped} errors={summary.errors}  "
        f"coverage={cov_str}"
    )
    print(f"Duration: {_fmt_duration_ms(summary.duration_ms)}")
    if artifacts.timed_out:
        print(f"NOTE: pytest exceeded the {args.timeout}s wall-clock timeout", file=sys.stderr)

    if args.print_pytest_output:
        print("\n----- pytest stdout -----")
        print(artifacts.stdout)
        if artifacts.stderr.strip():
            print("\n----- pytest stderr -----", file=sys.stderr)
            print(artifacts.stderr, file=sys.stderr)

    # Fail the CLI when the run failed so CI/scripts can react.
    return 0 if summary.status == "passed" else 1


def cmd_show_latest(args: argparse.Namespace) -> int:
    with open_repository(args.db) as repo:
        row = repo.latest_run()
    if row is None:
        print("No runs recorded yet.")
        return 0
    print(_format_run_row(dict(row)))
    return 0


def cmd_list_runs(args: argparse.Namespace) -> int:
    with open_repository(args.db) as repo:
        rows = repo.latest_runs(args.limit)
    if not rows:
        print("No runs recorded yet.")
        return 0
    header = f"{'ID':>4}  {'STATUS':<8}  {'STARTED':<24}  {'TOTAL':>5}  {'PASS':>5}  {'FAIL':>4}  {'SKIP':>4}  {'COV':>6}  {'DURATION':>9}"
    print(header)
    print("-" * len(header))
    for row in rows:
        d = dict(row)
        cov = f"{d['coverage_pct']:.1f}%" if d.get("coverage_pct") is not None else "n/a"
        print(
            f"{d['id']:>4}  {d['status']:<8}  {_fmt_dt(d['started_at']):<24}  "
            f"{d['total']:>5}  {d['passed']:>5}  {d['failed']:>4}  {d['skipped']:>4}  "
            f"{cov:>6}  {_fmt_duration_ms(d['duration_ms']):>9}"
        )
    return 0


def cmd_ingest_eval(args: argparse.Namespace) -> int:
    repo_root = DEFAULT_REPO_ROOT
    report_path = args.report or repo_root / "reports" / "evaluation_report.json"
    policy_dir = args.policy_dir or repo_root / "models" / "rl_policy"

    # Make sure the schema exists.
    with open_repository(args.db):
        pass

    eval_id = ingest_evaluation_file(
        db_path=args.db,
        report_path=report_path,
        policy_dir=policy_dir if policy_dir.exists() else None,
    )
    print(f"Ingested evaluation #{eval_id} from {report_path}")
    return 0


def cmd_list_evals(args: argparse.Namespace) -> int:
    rows = list(list_evaluations(args.db, limit=args.limit))
    if not rows:
        print("No evaluations recorded yet.")
        return 0
    header = f"{'ID':>4}  {'RECORDED':<28}  {'PATTERN':<10}  {'STEPS':>6}  {'SAVE':>7}  {'SLA':>4}  {'LAT(ms)':>9}  MODEL"
    print(header)
    print("-" * len(header))
    for r in rows:
        save = f"{r['cost_savings_pct']:+.1f}%" if r.get("cost_savings_pct") is not None else "-"
        lat = f"{r['avg_latency']:.1f}" if r.get("avg_latency") is not None else "-"
        model = (r.get("model_sha") or "-")[:12]
        print(
            f"{r['id']:>4}  {r['recorded_at']:<28}  {(r.get('pattern') or '-'):<10}  "
            f"{r.get('duration_steps', 0):>6}  {save:>7}  {r.get('sla_violations', 0):>4}  "
            f"{lat:>9}  {model}"
        )
    return 0


def cmd_show_run(args: argparse.Namespace) -> int:
    with open_repository(args.db) as repo:
        row = repo.get_run(args.run_id)
        if row is None:
            print(f"Run {args.run_id} not found.", file=sys.stderr)
            return 1
        results = repo.test_results_for_run(args.run_id)
        coverage = repo.coverage_for_run(args.run_id)
        slowest = repo.slowest_tests(args.run_id, limit=10)

    print(_format_run_row(dict(row)))
    print()
    failures = [dict(r) for r in results if r["outcome"] in ("failed", "error")]
    print(f"Failures ({len(failures)}):")
    for f in failures[:25]:
        print(f"  - {f['nodeid']}")
        if f["error_message"]:
            print(f"      {f['error_message'][:200]}")
    print()
    print("Slowest tests:")
    for t in slowest:
        d = dict(t)
        print(f"  {_fmt_duration_ms(d['duration_ms']):>9}  {d['outcome']:<7}  {d['nodeid']}")
    print()
    print(f"Per-module coverage ({len(coverage)} files):")
    for c in coverage[:25]:
        d = dict(c)
        print(f"  {d['percent']:>6.2f}%  {d['module_path']}")
    return 0


def _format_run_row(d: dict) -> str:
    cov = f"{d['coverage_pct']:.2f}%" if d.get("coverage_pct") is not None else "n/a"
    return (
        f"Run #{d['id']}  status={d['status']}  trigger={d['trigger']}\n"
        f"  started:   {_fmt_dt(d['started_at'])}\n"
        f"  finished:  {_fmt_dt(d['finished_at'])}\n"
        f"  duration:  {_fmt_duration_ms(d['duration_ms'])}\n"
        f"  totals:    total={d['total']} passed={d['passed']} "
        f"failed={d['failed']} skipped={d['skipped']} errors={d['errors']}\n"
        f"  coverage:  {cov}\n"
        f"  git_sha:   {d.get('git_sha') or 'n/a'}\n"
        f"  exit_code: {d.get('pytest_exit_code')}"
    )


# ----- arg parser ------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m dashboard",
        description="Automated testing dashboard CLI (Phase 1).",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"SQLite database path (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub_init = sub.add_parser("init-db", help="Create or migrate the SQLite database.")
    sub_init.set_defaults(func=cmd_init_db)

    sub_run = sub.add_parser("run", help="Run pytest and store the result.")
    sub_run.add_argument(
        "--repo-root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="Repository root pytest will run in.",
    )
    sub_run.add_argument(
        "--trigger",
        choices=("manual", "scheduled", "ci", "cli"),
        default="cli",
    )
    sub_run.add_argument("--timeout", type=int, default=1800, help="Wall-clock timeout (s).")
    sub_run.add_argument("--include-slow", action="store_true")
    sub_run.add_argument("--include-aws", action="store_true")
    sub_run.add_argument("--no-coverage", action="store_true")
    sub_run.add_argument("--keep-artifacts", action="store_true")
    sub_run.add_argument("--print-pytest-output", action="store_true")
    sub_run.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="Extra args passed through to pytest after `--`.",
    )
    sub_run.set_defaults(func=cmd_run)

    sub_latest = sub.add_parser("show-latest", help="Show the most recent run.")
    sub_latest.set_defaults(func=cmd_show_latest)

    sub_list = sub.add_parser("list-runs", help="List recent runs.")
    sub_list.add_argument("--limit", type=int, default=20)
    sub_list.set_defaults(func=cmd_list_runs)

    sub_show = sub.add_parser("show-run", help="Show one run in detail.")
    sub_show.add_argument("run_id", type=int)
    sub_show.set_defaults(func=cmd_show_run)

    sub_eval = sub.add_parser(
        "ingest-eval",
        help="Import reports/evaluation_report.json into the dashboard.",
    )
    sub_eval.add_argument("--report", type=Path, default=None)
    sub_eval.add_argument("--policy-dir", type=Path, default=None)
    sub_eval.set_defaults(func=cmd_ingest_eval)

    sub_list_evals = sub.add_parser("list-evals", help="List recent model evaluations.")
    sub_list_evals.add_argument("--limit", type=int, default=20)
    sub_list_evals.set_defaults(func=cmd_list_evals)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
