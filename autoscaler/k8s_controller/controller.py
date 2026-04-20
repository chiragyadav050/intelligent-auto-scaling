"""Kubernetes controller for applying scaling decisions."""

from datetime import datetime, timezone
from typing import Optional

from autoscaler.scaling_engine.decision import ScalingDecision, ScalingAction
from autoscaler.config.settings import KubernetesConfig
from autoscaler.utils.logging import get_logger

logger = get_logger(__name__)

try:
    from kubernetes import client, config as k8s_config

    K8S_AVAILABLE = True
except ImportError:
    K8S_AVAILABLE = False


class K8sScalingController:
    """Apply scaling decisions to a Kubernetes deployment.

    Supports both in-cluster and kubeconfig-based authentication.
    Has a dry_run mode for safe testing.
    """

    def __init__(self, config: Optional[KubernetesConfig] = None):
        self._config = config or KubernetesConfig()
        self._apps_api: Optional[object] = None
        self._core_api: Optional[object] = None

        if not K8S_AVAILABLE:
            logger.warning(
                "kubernetes package not installed. "
                "Install with: pip install kubernetes"
            )
            return

        self._init_client()

    def _init_client(self) -> None:
        """Initialize the Kubernetes API client."""
        try:
            if self._config.in_cluster:
                k8s_config.load_incluster_config()
            elif self._config.kubeconfig:
                k8s_config.load_kube_config(
                    config_file=self._config.kubeconfig
                )
            else:
                k8s_config.load_kube_config()

            self._apps_api = client.AppsV1Api()
            self._core_api = client.CoreV1Api()
            logger.info(
                "K8s client initialized: namespace=%s, deployment=%s, dry_run=%s",
                self._config.namespace,
                self._config.deployment_name,
                self._config.dry_run,
            )
        except Exception as e:
            logger.error("Failed to initialize K8s client: %s", e)

    def get_current_replicas(self) -> int:
        """Get the current replica count for the deployment."""
        if self._apps_api is None:
            logger.warning("K8s client not initialized")
            return 0

        try:
            deployment = self._apps_api.read_namespaced_deployment(
                name=self._config.deployment_name,
                namespace=self._config.namespace,
            )
            return deployment.spec.replicas or 0
        except Exception as e:
            logger.error("Failed to get replicas: %s", e)
            return 0

    def apply_decision(self, decision: ScalingDecision) -> bool:
        """Apply a scaling decision to the Kubernetes deployment.

        Returns True if the scaling was applied (or would be in dry_run).
        """
        if decision.suppressed or decision.action == ScalingAction.MAINTAIN:
            logger.info("No scaling action needed: %s", decision.reason)
            return False

        if self._apps_api is None:
            logger.error("K8s client not available, cannot apply scaling")
            return False

        target = decision.desired_replicas

        if self._config.dry_run:
            logger.info(
                "[DRY RUN] Would scale %s/%s from %d to %d replicas",
                self._config.namespace,
                self._config.deployment_name,
                decision.current_replicas,
                target,
            )
            return True

        try:
            body = {"spec": {"replicas": target}}
            self._apps_api.patch_namespaced_deployment_scale(
                name=self._config.deployment_name,
                namespace=self._config.namespace,
                body=body,
            )
            logger.info(
                "Scaled %s/%s from %d to %d replicas",
                self._config.namespace,
                self._config.deployment_name,
                decision.current_replicas,
                target,
            )
            return True
        except Exception as e:
            logger.error("Failed to scale deployment: %s", e)
            return False

    def get_pod_metrics(self) -> dict:
        """Get basic pod status information."""
        if self._core_api is None:
            return {"pods": 0, "ready": 0}

        try:
            pods = self._core_api.list_namespaced_pod(
                namespace=self._config.namespace,
                label_selector=f"app={self._config.deployment_name}",
            )
            total = len(pods.items)
            ready = sum(
                1
                for pod in pods.items
                if pod.status.phase == "Running"
                and all(
                    c.ready
                    for c in (pod.status.container_statuses or [])
                )
            )
            return {"pods": total, "ready": ready}
        except Exception as e:
            logger.error("Failed to get pod metrics: %s", e)
            return {"pods": 0, "ready": 0}

    def health_check(self) -> bool:
        """Check if the controller can reach the Kubernetes API."""
        if self._core_api is None:
            return False
        try:
            self._core_api.list_namespace(limit=1)
            return True
        except Exception:
            return False
