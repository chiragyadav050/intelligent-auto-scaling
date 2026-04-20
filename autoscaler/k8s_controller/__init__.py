"""Kubernetes integration for applying scaling decisions."""

from autoscaler.k8s_controller.controller import K8sScalingController

__all__ = ["K8sScalingController"]
