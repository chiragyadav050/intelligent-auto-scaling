"""Tests for the scaling decision engine."""

from datetime import datetime, timezone

from autoscaler.config.settings import ScalingConfig
from autoscaler.predictor.result import PredictionResult
from autoscaler.scaling_engine.decision import ScalingAction, ScalingDecision
from autoscaler.scaling_engine.engine import ScalingEngine


def _prediction(cpu=70.0, memory=60.0, rps=500.0, confidence=0.9):
    return PredictionResult(
        timestamp=datetime.now(timezone.utc),
        prediction_horizon_minutes=15,
        predicted_cpu=cpu,
        predicted_memory=memory,
        predicted_request_rate=rps,
        confidence=confidence,
    )


class TestScalingEngine:
    def test_scale_up_on_high_cpu(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        pred = _prediction(cpu=95.0)
        decision = engine.decide(pred, current_replicas=5)
        assert decision.action == ScalingAction.SCALE_UP
        assert decision.desired_replicas > 5

    def test_scale_down_on_low_load(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        pred = _prediction(cpu=20.0, memory=15.0)
        decision = engine.decide(pred, current_replicas=10)
        assert decision.action == ScalingAction.SCALE_DOWN
        assert decision.desired_replicas < 10

    def test_maintain_on_stable_load(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        # CPU at 55% with target 70% and 20% safety margin: ceil(5 * 55/70 * 1.2) = 5
        pred = _prediction(cpu=55.0, memory=50.0)
        decision = engine.decide(pred, current_replicas=5)
        assert decision.action == ScalingAction.MAINTAIN

    def test_cooldown_suppresses_scaling(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=600))
        pred = _prediction(cpu=95.0)
        d1 = engine.decide(pred, current_replicas=5)
        assert d1.action == ScalingAction.SCALE_UP
        d2 = engine.decide(pred, current_replicas=d1.desired_replicas)
        assert d2.suppressed is True

    def test_respects_min_replicas(self):
        engine = ScalingEngine(ScalingConfig(min_replicas=3, cooldown_seconds=0))
        pred = _prediction(cpu=5.0, memory=5.0)
        decision = engine.decide(pred, current_replicas=10)
        assert decision.desired_replicas >= 3

    def test_respects_max_replicas(self):
        engine = ScalingEngine(ScalingConfig(max_replicas=10, cooldown_seconds=0))
        pred = _prediction(cpu=99.0, memory=99.0)
        decision = engine.decide(pred, current_replicas=8)
        assert decision.desired_replicas <= 10

    def test_low_confidence_biases_toward_current(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        high_conf = engine.decide(_prediction(cpu=95.0, confidence=0.95), current_replicas=5)
        low_conf = engine.decide(_prediction(cpu=95.0, confidence=0.2), current_replicas=5)
        assert low_conf.desired_replicas <= high_conf.desired_replicas

    def test_very_low_confidence_suppressed(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        pred = _prediction(cpu=95.0, confidence=0.1)
        decision = engine.decide(pred, current_replicas=5)
        assert decision.suppressed is True

    def test_decision_delta_property(self):
        d = ScalingDecision(
            timestamp=datetime.now(timezone.utc),
            action=ScalingAction.SCALE_UP,
            current_replicas=5,
            desired_replicas=8,
            predicted_cpu=80.0,
            predicted_memory=60.0,
            predicted_request_rate=500.0,
            confidence=0.9,
            reason="test",
            cooldown_remaining=0,
            suppressed=False,
        )
        assert d.delta == 3

    def test_decision_to_dict(self):
        d = ScalingDecision(
            timestamp=datetime.now(timezone.utc),
            action=ScalingAction.MAINTAIN,
            current_replicas=5,
            desired_replicas=5,
            predicted_cpu=50.0,
            predicted_memory=50.0,
            predicted_request_rate=200.0,
            confidence=0.8,
            reason="stable",
            cooldown_remaining=0,
            suppressed=False,
        )
        result = d.to_dict()
        assert result["action"] == "maintain"
        assert result["delta"] == 0

    def test_recent_decisions_tracked(self):
        engine = ScalingEngine(ScalingConfig(cooldown_seconds=0))
        engine.decide(_prediction(cpu=95.0), current_replicas=5)
        assert len(engine.recent_decisions) == 1
