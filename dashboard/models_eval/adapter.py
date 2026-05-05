"""Read & ingest ``reports/evaluation_report.json`` produced by
``autoscaler.policy_training.evaluate``.

The schema (observed in the live report) compares three strategies
(reactive, predictive, rl_agent) on the same simulated traffic pattern,
and includes pre-computed savings against the baselines:

    {
      "pattern": "daily",
      "duration_steps": 288,
      "strategies": {
        "reactive":   { ... metrics ... },
        "predictive": { ... metrics ... },
        "rl_agent":   { ... metrics ... }
      },
      "rl_vs_reactive":   { "cost_savings_pct": ..., "fewer_sla_violations": ... },
      "rl_vs_predictive": { ... }
    }

Each ingest fingerprints the policy artefacts so the dashboard can
group evaluations by deployed model version.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StrategyMetrics:
    name: str
    total_scaling_events: int
    avg_replicas: float
    avg_cpu: float
    avg_latency: float
    max_latency: float
    sla_violations: int
    total_cost: float
    over_provisioned_steps: int = 0
    under_provisioned_steps: int = 0


@dataclass(frozen=True)
class EvaluationSnapshot:
    pattern: str
    duration_steps: int
    strategies: tuple[StrategyMetrics, ...]
    rl_vs_reactive: Mapping[str, Any] = field(default_factory=dict)
    rl_vs_predictive: Mapping[str, Any] = field(default_factory=dict)
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def rl(self) -> Optional[StrategyMetrics]:
        return next((s for s in self.strategies if s.name == "rl_agent"), None)

    @property
    def cost_savings_pct(self) -> Optional[float]:
        v = self.rl_vs_reactive.get("cost_savings_pct")
        return float(v) if v is not None else None

    @property
    def total_sla_violations(self) -> int:
        return self.rl.sla_violations if self.rl else 0


# ---------------------------------------------------------------- parsing


def parse_evaluation_report(report: Mapping[str, Any]) -> EvaluationSnapshot:
    strategies_raw = report.get("strategies") or {}
    strategies = tuple(_strategy(name, data) for name, data in strategies_raw.items())
    return EvaluationSnapshot(
        pattern=str(report.get("pattern") or "unknown"),
        duration_steps=int(report.get("duration_steps", 0) or 0),
        strategies=strategies,
        rl_vs_reactive=dict(report.get("rl_vs_reactive") or {}),
        rl_vs_predictive=dict(report.get("rl_vs_predictive") or {}),
        raw=dict(report),
    )


def _strategy(name: str, data: Mapping[str, Any]) -> StrategyMetrics:
    def _f(k: str, default: float = 0.0) -> float:
        try:
            return float(data.get(k, default) or default)
        except (TypeError, ValueError):
            return default

    def _i(k: str, default: int = 0) -> int:
        try:
            return int(data.get(k, default) or default)
        except (TypeError, ValueError):
            return default

    return StrategyMetrics(
        name=str(data.get("name") or name),
        total_scaling_events=_i("total_scaling_events"),
        avg_replicas=_f("avg_replicas"),
        avg_cpu=_f("avg_cpu"),
        avg_latency=_f("avg_latency"),
        max_latency=_f("max_latency"),
        sla_violations=_i("sla_violations"),
        total_cost=_f("total_cost"),
        over_provisioned_steps=_i("over_provisioned_steps"),
        under_provisioned_steps=_i("under_provisioned_steps"),
    )


# ---------------------------------------------------------------- fingerprint


def fingerprint_policy(policy_dir: Path) -> Optional[str]:
    """SHA256 of the policy artefacts so each evaluation maps to a model version."""
    if not policy_dir.is_dir():
        return None
    digest = hashlib.sha256()
    parts = ["policy.zip", "agent_meta.json"]
    found_any = False
    for name in parts:
        p = policy_dir / name
        if not p.is_file():
            continue
        found_any = True
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
    return digest.hexdigest() if found_any else None


# ---------------------------------------------------------------- ingest


def ingest_evaluation_file(
    *,
    db_path: Path,
    report_path: Path,
    policy_dir: Optional[Path] = None,
    recorded_at: Optional[datetime] = None,
) -> int:
    """Parse ``report_path`` and insert one row into ``model_evaluations``.

    Returns the new row id.
    """
    if not report_path.is_file():
        raise FileNotFoundError(f"evaluation report not found: {report_path}")

    with report_path.open("r", encoding="utf-8") as fh:
        report = json.load(fh)

    snapshot = parse_evaluation_report(report)
    sha = fingerprint_policy(policy_dir) if policy_dir else None
    when = recorded_at or datetime.now(timezone.utc)

    conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=30.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO model_evaluations (
                recorded_at, model_sha, pattern, duration_steps,
                cost_savings_pct, sla_violations, avg_latency, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                when.astimezone(timezone.utc).isoformat(),
                sha,
                snapshot.pattern,
                snapshot.duration_steps,
                snapshot.cost_savings_pct,
                snapshot.total_sla_violations,
                snapshot.rl.avg_latency if snapshot.rl else None,
                json.dumps(snapshot.raw),
            ),
        )
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def list_evaluations(db_path: Path, limit: int = 50) -> Iterable[dict]:
    conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT id, recorded_at, model_sha, pattern, duration_steps,
                   cost_savings_pct, sla_violations, avg_latency, payload_json
            FROM model_evaluations
            ORDER BY recorded_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_evaluation(db_path: Path, eval_id: int) -> Optional[dict]:
    conn = sqlite3.connect(str(db_path), isolation_level=None, timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM model_evaluations WHERE id = ?", (eval_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
