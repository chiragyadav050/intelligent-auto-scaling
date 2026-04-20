"""Tests for configuration system."""

import pytest

from autoscaler.config.settings import (
    AnomalyConfig,
    AutoscalerConfig,
    ClusterConfig,
    CostConfig,
    SafetyConfig,
    ScalingConfig,
    ServiceConfig,
    load_config,
)


class TestConfig:
    def test_load_config_returns_root(self):
        config = load_config()
        assert isinstance(config, AutoscalerConfig)

    def test_scaling_config_defaults(self):
        c = ScalingConfig()
        assert c.min_replicas == 2
        assert c.max_replicas == 20
        assert c.target_cpu == 70.0
        assert c.cooldown_seconds == 300

    def test_anomaly_config_defaults(self):
        c = AnomalyConfig()
        assert c.window_size == 60
        assert c.z_score_threshold == 3.0
        assert c.contamination == 0.05

    def test_cost_config_defaults(self):
        c = CostConfig()
        assert c.cpu_cost_per_hour == 0.05
        assert c.idle_cpu_threshold == 10.0

    def test_safety_config_defaults(self):
        c = SafetyConfig()
        assert c.max_scale_step == 5
        assert c.circuit_breaker_threshold == 3

    def test_cluster_config_defaults(self):
        c = ClusterConfig()
        assert c.bin_packing_strategy == "best_fit"
        assert c.fragmentation_threshold == 0.3

    def test_service_config_defaults(self):
        c = ServiceConfig()
        assert c.name == "web-app"
        assert c.min_replicas == 2

    def test_frozen_dataclasses(self):
        c = ScalingConfig()
        with pytest.raises(AttributeError):
            c.min_replicas = 99

    def test_root_config_has_all_subconfigs(self):
        config = load_config()
        assert hasattr(config, "collector")
        assert hasattr(config, "scaling")
        assert hasattr(config, "anomaly")
        assert hasattr(config, "cost")
        assert hasattr(config, "cluster")
        assert hasattr(config, "safety")
        assert hasattr(config, "multi_agent")
        assert hasattr(config, "control_plane")
