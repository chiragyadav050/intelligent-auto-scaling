"""Simulation system for benchmarking scaling strategies."""

from autoscaler.simulation.simulator import ScalingSimulator
from autoscaler.simulation.traffic import TrafficGenerator
from autoscaler.simulation.report import SimulationReport

__all__ = ["ScalingSimulator", "TrafficGenerator", "SimulationReport"]
