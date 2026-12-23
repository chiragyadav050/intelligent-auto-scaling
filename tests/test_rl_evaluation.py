"""Guards against the evaluation bugs fixed in Dec 2026.

The first published policy never scaled, and looked good only because the
reactive baseline ignored its own replica count and traffic fitted 2 pods.
"""

from pathlib import Path

import pytest

pytest.importorskip("stable_baselines3")

from autoscaler.policy_training import evaluate as ev  # noqa: E402

POLICY_DIR = Path(__file__).resolve().parents[1] / "models" / "rl_policy"


@pytest.fixture(scope="module")
def report():
    return ev.compare_strategies(ev.heldout_traces(per_pattern=3), str(POLICY_DIR))


def test_load_requires_scaling(report):
    assert report["strategies"]["static_min"]["sla_violation_pct"] > 20


def test_agent_actually_scales(report):
    rl = report["strategies"]["rl_agent"]
    assert rl["scale_up_events"] > 0 and rl["scale_down_events"] > 0
    assert rl["max_replicas"] > rl["avg_replicas"] > 2


def test_agent_beats_doing_nothing(report):
    s = report["strategies"]
    assert s["rl_agent"]["sla_violations"] < s["static_min"]["sla_violations"] / 5


def test_threshold_baseline_scales_back_down():
    trace = [t for t in ev.heldout_traces(per_pattern=1) if t[0] == "daily"]
    result = ev.run_policy("threshold", ev.threshold_policy, trace)
    assert result["scale_down_events"] > 0
    assert result["max_replicas"] < 20


def test_test_seeds_are_not_training_seeds():
    assert ev.TEST_SEED >= 10_000 and ev.VALIDATION_SEED >= 10_000
