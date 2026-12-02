"""Kubernetes client with transparent live-cluster and 3-node simulated fallback."""

from __future__ import annotations

import copy
import math
import random
import threading
import time
from typing import Any

import yaml

from omega.core.config import Settings, get_settings

DEFAULT_WORKER_NODES = ["omega-worker-1", "omega-worker-2", "omega-worker-3"]

DEFAULT_DEPLOYMENTS: dict[str, dict[str, Any]] = {
    "compute-worker": {
        "name": "compute-worker",
        "replicas": 3,
        "cpu_limit_m": 500,
        "mem_limit_mb": 256,
        "hpa_cpu_target": 70,
        "image": "omega-compute-worker:latest",
        "port": 8001,
    },
    "stateful-ledger": {
        "name": "stateful-ledger",
        "replicas": 2,
        "cpu_limit_m": 500,
        "mem_limit_mb": 256,
        "hpa_cpu_target": 70,
        "image": "omega-stateful-ledger:latest",
        "port": 8002,
    },
    "omega-gateway": {
        "name": "omega-gateway",
        "replicas": 1,
        "cpu_limit_m": 250,
        "mem_limit_mb": 128,
        "hpa_cpu_target": 75,
        "image": "nginx:1.27-alpine",
        "port": 8080,
    },
}


def _parse_cpu_millicores(raw: str | None, default: int = 500) -> int:
    if not raw:
        return default
    raw = str(raw).strip()
    if raw.endswith("m"):
        try:
            return int(float(raw[:-1]))
        except ValueError:
            return default
    try:
        return int(float(raw) * 1000)
    except ValueError:
        return default


def _parse_mem_mb(raw: str | None, default: int = 256) -> int:
    if not raw:
        return default
    raw = str(raw).strip()
    try:
        if raw.endswith("Gi"):
            return int(float(raw[:-2]) * 1024)
        if raw.endswith("Mi"):
            return int(float(raw[:-2]))
        if raw.endswith("G"):
            return int(float(raw[:-1]) * 1000)
        if raw.endswith("M"):
            return int(float(raw[:-1]))
        if raw.endswith("Ki"):
            return max(1, int(float(raw[:-2]) / 1024))
        return int(float(raw) / (1024 * 1024))
    except ValueError:
        return default


class K8sClient:
    """Kubernetes client that auto-detects live Kind cluster or falls back to a 3-node model."""

    def __init__(
        self,
        settings: Settings | None = None,
        namespace: str | None = None,
        force_simulated: bool = False,
    ) -> None:
        self._settings = settings or get_settings()
        self.namespace = namespace or self._settings.OMEGA_NAMESPACE
        self._lock = threading.RLock()

        self.is_live: bool = False
        self.mode: str = "simulated"
        self._core_v1: Any = None
        self._apps_v1: Any = None
        self._autoscaling_v2: Any = None

        # Active chaos overlays (works in both modes for telemetry reflection)
        self._cpu_spike: dict[str, Any] | None = None
        self._pod_crash: dict[str, Any] | None = None

        # In-memory 3-worker-node simulated cluster state
        self._sim_nodes: dict[str, dict[str, Any]] = {}
        self._sim_deployments: dict[str, dict[str, Any]] = {}
        self._sim_pods: list[dict[str, Any]] = []
        self._sim_configmap: dict[str, str] = {
            "OMEGA_MODE": "autonomous",
            "SLA_P95_TARGET_MS": "150",
            "HPA_CPU_TARGET": "70",
        }
        self._pod_seq: int = 1
        self._init_simulated_cluster()

        if not force_simulated:
            self._detect_live_cluster()

    def _init_simulated_cluster(self) -> None:
        self._sim_nodes = {
            name: {
                "name": name,
                "status": "Ready",
                "schedulable": True,
                "cpu_pct": 22.0,
                "mem_pct": 34.0,
            }
            for name in DEFAULT_WORKER_NODES
        }
        self._sim_deployments = copy.deepcopy(DEFAULT_DEPLOYMENTS)
        self._sim_pods = []
        self._reconcile_simulated_pods()

    def _detect_live_cluster(self) -> None:
        try:
            from kubernetes import client as k8s_client
            from kubernetes import config as k8s_config

            try:
                k8s_config.load_incluster_config()
            except Exception:
                k8s_config.load_kube_config()

            core_v1 = k8s_client.CoreV1Api()
            apps_v1 = k8s_client.AppsV1Api()
            autoscaling_v2 = k8s_client.AutoscalingV2Api()

            # Verify cluster & omega namespace are actually reachable
            core_v1.read_namespace(self.namespace, _request_timeout=2)
            nodes = core_v1.list_node(_request_timeout=2)
            if nodes.items:
                self._core_v1 = core_v1
                self._apps_v1 = apps_v1
                self._autoscaling_v2 = autoscaling_v2
                self.is_live = True
                self.mode = "live_k8s"
        except Exception:
            self.is_live = False
            self.mode = "simulated"

    # ------------------------------------------------------------------
    # CPU spike helper (used by ChaosEngine and TelemetryCollector)
    # ------------------------------------------------------------------
    def set_cpu_spike(self, service: str = "compute-worker", duration_s: int = 20) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            self._cpu_spike = {
                "service": service,
                "started_at": now,
                "expires_at": now + max(1, duration_s),
                "duration_s": max(1, duration_s),
            }
            return dict(self._cpu_spike)

    def clear_cpu_spike(self) -> None:
        with self._lock:
            self._cpu_spike = None

    def get_active_cpu_spike(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._cpu_spike:
                return None
            if time.time() >= self._cpu_spike["expires_at"]:
                self._cpu_spike = None
                return None
            return dict(self._cpu_spike)

    def set_pod_crash(
        self,
        service: str = "compute-worker",
        pod_name: str = "",
        node: str = "",
        duration_s: int = 12,
    ) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            self._pod_crash = {
                "service": service,
                "pod_name": pod_name or service,
                "node": node,
                "started_at": now,
                "expires_at": now + max(1, duration_s),
                "duration_s": max(1, duration_s),
            }
            return dict(self._pod_crash)

    def clear_pod_crash(self) -> None:
        with self._lock:
            self._pod_crash = None

    def get_active_pod_crash(self) -> dict[str, Any] | None:
        with self._lock:
            if not self._pod_crash:
                return None
            if time.time() >= self._pod_crash["expires_at"]:
                self._pod_crash = None
                return None
            return dict(self._pod_crash)

    # ------------------------------------------------------------------
    # Simulated scheduler helpers
    # ------------------------------------------------------------------
    def _schedulable_sim_nodes(self) -> list[str]:
        return [
            name
            for name, info in self._sim_nodes.items()
            if info["schedulable"] and info["status"] == "Ready"
        ]

    def _reconcile_simulated_pods(self) -> None:
        schedulable = self._schedulable_sim_nodes()

        # Mark pods on unschedulable/cordoned nodes for rescheduling
        surviving: list[dict[str, Any]] = []
        for pod in self._sim_pods:
            node = pod.get("node")
            if node in schedulable and pod["service"] in self._sim_deployments:
                surviving.append(pod)

        # Ensure desired replica counts per deployment
        by_service: dict[str, list[dict[str, Any]]] = {
            svc: [] for svc in self._sim_deployments
        }
        for pod in surviving:
            by_service[pod["service"]].append(pod)

        new_pods: list[dict[str, Any]] = []
        for svc, dep in self._sim_deployments.items():
            desired = max(0, int(dep["replicas"]))
            current = by_service.get(svc, [])
            if len(current) > desired:
                current = current[:desired]
            while len(current) < desired:
                node_name = (
                    schedulable[(len(new_pods) + len(current)) % len(schedulable)]
                    if schedulable
                    else None
                )
                self._pod_seq += 1
                current.append(
                    {
                        "name": f"{svc}-{self._pod_seq:04x}",
                        "service": svc,
                        "node": node_name,
                        "status": "Running" if node_name else "Pending",
                        "restarts": 0,
                    }
                )
            new_pods.extend(current)

        # Spread pods cleanly when nodes exist
        self._sim_pods = new_pods

    def _compute_sim_node_metrics(self) -> list[dict[str, Any]]:
        spike = self.get_active_cpu_spike()
        spike_service = spike["service"] if spike else None

        active_ready = len(self._schedulable_sim_nodes())
        load_factor = 3.0 / max(1, active_ready)

        nodes_out: list[dict[str, Any]] = []
        for name in sorted(self._sim_nodes.keys()):
            info = self._sim_nodes[name]
            node_pods = [p for p in self._sim_pods if p.get("node") == name]
            pod_names = [p["name"] for p in node_pods]

            if not info["schedulable"] or info["status"] != "Ready":
                cpu_pct = 4.0
                mem_pct = 12.0
            else:
                base_cpu = 12.0 + len(node_pods) * 8.5 * load_factor
                base_mem = 18.0 + len(node_pods) * 9.0
                if spike_service and any(p["service"] == spike_service for p in node_pods):
                    base_cpu += 48.0
                # Small realistic jitter
                cpu_pct = min(99.0, max(5.0, base_cpu + random.uniform(-1.5, 1.5)))
                mem_pct = min(96.0, max(10.0, base_mem + random.uniform(-1.0, 1.0)))

            info["cpu_pct"] = round(cpu_pct, 1)
            info["mem_pct"] = round(mem_pct, 1)

            status = info["status"]
            if not info["schedulable"] and status == "Ready":
                status = "Cordoned"
            elif info["schedulable"] and cpu_pct >= 85.0:
                status = "Degraded"

            nodes_out.append(
                {
                    "name": name,
                    "status": status,
                    "schedulable": bool(info["schedulable"]),
                    "cpu_pct": info["cpu_pct"],
                    "mem_pct": info["mem_pct"],
                    "pods": pod_names,
                }
            )
        return nodes_out

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def get_cluster_state(self) -> dict[str, Any]:
        """Return full cluster topology, deployments, and pod placement."""
        if self.is_live:
            try:
                return self._get_live_cluster_state()
            except Exception:
                # Fall back gracefully if live cluster becomes temporarily unreachable
                pass

        with self._lock:
            self._reconcile_simulated_pods()
            nodes = self._compute_sim_node_metrics()
            deployments_out: dict[str, dict[str, Any]] = {}
            for name, dep in self._sim_deployments.items():
                ready = sum(
                    1
                    for p in self._sim_pods
                    if p["service"] == name and p["status"] == "Running"
                )
                deployments_out[name] = {
                    "name": name,
                    "replicas": int(dep["replicas"]),
                    "ready_replicas": ready,
                    "cpu_limit_m": int(dep["cpu_limit_m"]),
                    "mem_limit_mb": int(dep["mem_limit_mb"]),
                    "hpa_cpu_target": int(dep["hpa_cpu_target"]),
                }
            pods_enriched: list[dict[str, Any]] = []
            spike = self.get_active_cpu_spike()
            pod_crash = self.get_active_pod_crash()
            for idx, p in enumerate(self._sim_pods):
                dep_spec = self._sim_deployments.get(p["service"], {})
                cpu_lim = int(dep_spec.get("cpu_limit_m", 500))
                mem_lim = int(dep_spec.get("mem_limit_mb", 256))
                spiking = bool(spike and spike.get("service") == p["service"])
                cpu_pct = round(min(96.0, (82.0 if spiking else 26.0) + (idx % 5) * 4.5), 1)
                mem_pct = round(min(92.0, 34.0 + (idx % 4) * 6.0), 1)
                pods_enriched.append(
                    {
                        **p,
                        "ip": f"10.244.{(idx % 3) + 1}.{10 + idx}",
                        "age": f"{4 + idx}m",
                        "image": f"omega-{p['service']}:latest",
                        "cpu_m": int(round(cpu_lim * cpu_pct / 100.0)),
                        "cpu_limit_m": cpu_lim,
                        "mem_mb": int(round(mem_lim * mem_pct / 100.0)),
                        "mem_limit_mb": mem_lim,
                        "cpu_pct": cpu_pct,
                        "mem_pct": mem_pct,
                        "crashed": False,
                    }
                )
            if pod_crash and not any(p["name"] == pod_crash["pod_name"] for p in pods_enriched):
                crash_node = pod_crash.get("node") or (nodes[0]["name"] if nodes else "omega-worker-1")
                crashed_entry = {
                    "name": pod_crash["pod_name"],
                    "service": pod_crash["service"],
                    "node": crash_node,
                    "status": "Terminated (Crashed)",
                    "restarts": 1,
                    "ip": "—",
                    "age": "0s",
                    "image": f"omega-{pod_crash['service']}:latest",
                    "cpu_m": 0,
                    "cpu_limit_m": 500,
                    "mem_mb": 0,
                    "mem_limit_mb": 256,
                    "cpu_pct": 0.0,
                    "mem_pct": 0.0,
                    "crashed": True,
                }
                pods_enriched.append(crashed_entry)
                for n in nodes:
                    if n["name"] == crash_node and pod_crash["pod_name"] not in n["pods"]:
                        n["pods"].append(pod_crash["pod_name"])
            return {
                "mode": "simulated",
                "is_live": False,
                "namespace": self.namespace,
                "nodes": nodes,
                "deployments": deployments_out,
                "pods": pods_enriched,
            }

    @staticmethod
    def _format_pod_age(creation_ts: Any) -> str:
        if creation_ts is None:
            return "—"
        try:
            from datetime import datetime, timezone

            now = datetime.now(timezone.utc)
            if creation_ts.tzinfo is None:
                creation_ts = creation_ts.replace(tzinfo=timezone.utc)
            secs = max(0, int((now - creation_ts).total_seconds()))
            if secs < 60:
                return f"{secs}s"
            mins, rem_s = divmod(secs, 60)
            if mins < 60:
                return f"{mins}m {rem_s}s"
            hrs, rem_m = divmod(mins, 60)
            return f"{hrs}h {rem_m}m"
        except Exception:
            return "—"

    def _get_live_cluster_state(self) -> dict[str, Any]:
        k8s_nodes = self._core_v1.list_node(_request_timeout=3).items
        k8s_pods = self._core_v1.list_namespaced_pod(
            self.namespace, _request_timeout=3
        ).items
        k8s_deps = self._apps_v1.list_namespaced_deployment(
            self.namespace, _request_timeout=3
        ).items

        spike = self.get_active_cpu_spike()
        pod_crash = self.get_active_pod_crash()

        pods_out: list[dict[str, Any]] = []
        pods_by_node: dict[str, list[str]] = {}
        for idx, pod in enumerate(k8s_pods):
            node_name = pod.spec.node_name or ""
            labels = pod.metadata.labels or {}
            service = labels.get("app", pod.metadata.name.rsplit("-", 2)[0])
            restarts = 0
            ready_flag = True
            if pod.status and pod.status.container_statuses:
                restarts = sum(cs.restart_count for cs in pod.status.container_statuses)
                ready_flag = all(bool(cs.ready) for cs in pod.status.container_statuses)
            phase = pod.status.phase if pod.status else "Unknown"
            if pod.metadata.deletion_timestamp is not None:
                phase = "Terminating"
            elif phase == "Running" and not ready_flag:
                phase = "Starting"

            containers = pod.spec.containers if pod.spec and pod.spec.containers else []
            first_c = containers[0] if containers else None
            limits = (
                first_c.resources.limits
                if first_c and first_c.resources and first_c.resources.limits
                else {}
            )
            cpu_lim = _parse_cpu_millicores(limits.get("cpu"), 500)
            mem_lim = _parse_mem_mb(limits.get("memory"), 256)
            image = first_c.image if first_c else "unknown"
            pod_ip = (pod.status.pod_ip if pod.status else None) or "Pending"
            age = self._format_pod_age(pod.metadata.creation_timestamp)

            spiking = bool(spike and spike.get("service") == service)
            if phase in ("Terminating", "Failed", "Pending"):
                cpu_pct, mem_pct = 4.0, 8.0
            else:
                seed_offset = (sum(ord(ch) for ch in pod.metadata.name) % 13) * 1.4
                cpu_pct = round(min(97.0, (86.0 if spiking else 18.0) + seed_offset), 1)
                mem_pct = round(min(94.0, 28.0 + seed_offset * 1.3), 1)

            pods_out.append(
                {
                    "name": pod.metadata.name,
                    "service": service,
                    "node": node_name,
                    "status": phase,
                    "restarts": restarts,
                    "ip": pod_ip,
                    "age": age,
                    "image": image,
                    "cpu_m": int(round(cpu_lim * cpu_pct / 100.0)),
                    "cpu_limit_m": cpu_lim,
                    "mem_mb": int(round(mem_lim * mem_pct / 100.0)),
                    "mem_limit_mb": mem_lim,
                    "cpu_pct": cpu_pct,
                    "mem_pct": mem_pct,
                    "crashed": phase in ("Terminating", "Failed"),
                }
            )
            if node_name:
                pods_by_node.setdefault(node_name, []).append(pod.metadata.name)

        # Keep crashed pod visibly surfaced on its node during the 12s recovery window
        if pod_crash and not any(p["name"] == pod_crash["pod_name"] for p in pods_out):
            crash_node = pod_crash.get("node") or next(iter(pods_by_node.keys()), "")
            if crash_node:
                pods_out.append(
                    {
                        "name": pod_crash["pod_name"],
                        "service": pod_crash["service"],
                        "node": crash_node,
                        "status": "Terminated (Crashed)",
                        "restarts": 1,
                        "ip": "Evicted",
                        "age": "0s",
                        "image": f"omega-{pod_crash['service']}:latest",
                        "cpu_m": 0,
                        "cpu_limit_m": 500,
                        "mem_mb": 0,
                        "mem_limit_mb": 256,
                        "cpu_pct": 0.0,
                        "mem_pct": 0.0,
                        "crashed": True,
                    }
                )
                pods_by_node.setdefault(crash_node, []).append(pod_crash["pod_name"])

        nodes_out: list[dict[str, Any]] = []
        for node in k8s_nodes:
            labels = node.metadata.labels or {}
            # Skip control-plane nodes from worker map if labeled as control-plane
            if "node-role.kubernetes.io/control-plane" in labels:
                continue
            name = node.metadata.name
            unschedulable = bool(node.spec.unschedulable)
            ready = False
            if node.status and node.status.conditions:
                for cond in node.status.conditions:
                    if cond.type == "Ready" and cond.status == "True":
                        ready = True
                        break
            pod_names = pods_by_node.get(name, [])
            cpu_pct = min(98.0, 14.0 + len(pod_names) * 9.5 + (42.0 if spike else 0.0))
            mem_pct = min(95.0, 20.0 + len(pod_names) * 8.5)
            status = "Cordoned" if unschedulable else ("Ready" if ready else "Degraded")
            if status == "Ready" and cpu_pct >= 85.0:
                status = "Degraded"
            nodes_out.append(
                {
                    "name": name,
                    "status": status,
                    "schedulable": not unschedulable,
                    "cpu_pct": round(cpu_pct, 1),
                    "mem_pct": round(mem_pct, 1),
                    "pods": pod_names,
                }
            )

        deployments_out: dict[str, dict[str, Any]] = {}
        for dep in k8s_deps:
            name = dep.metadata.name
            containers = dep.spec.template.spec.containers if dep.spec and dep.spec.template else []
            limits = (
                containers[0].resources.limits
                if containers and containers[0].resources and containers[0].resources.limits
                else {}
            )
            deployments_out[name] = {
                "name": name,
                "replicas": int(dep.spec.replicas or 1),
                "ready_replicas": int((dep.status.ready_replicas if dep.status else 0) or 0),
                "cpu_limit_m": _parse_cpu_millicores(limits.get("cpu"), 500),
                "mem_limit_mb": _parse_mem_mb(limits.get("memory"), 256),
                "hpa_cpu_target": 70,
            }

        return {
            "mode": "live_k8s",
            "is_live": True,
            "namespace": self.namespace,
            "nodes": nodes_out,
            "deployments": deployments_out,
            "pods": pods_out,
        }

    def cordon_and_drain_node(self, node_name: str) -> dict[str, Any]:
        """Cordon a worker node and evict/reschedule its pods."""
        if self.is_live:
            try:
                self._core_v1.patch_node(
                    node_name,
                    {"spec": {"unschedulable": True}},
                    _request_timeout=5,
                )
                pods = self._core_v1.list_namespaced_pod(
                    self.namespace,
                    field_selector=f"spec.nodeName={node_name}",
                    _request_timeout=5,
                ).items
                evicted: list[str] = []
                for pod in pods:
                    self._core_v1.delete_namespaced_pod(
                        pod.metadata.name,
                        self.namespace,
                        grace_period_seconds=0,
                        _request_timeout=5,
                    )
                    evicted.append(pod.metadata.name)
                return {
                    "ok": True,
                    "mode": "live_k8s",
                    "node": node_name,
                    "action": "cordon_and_drain",
                    "evicted_pods": evicted,
                }
            except Exception as exc:
                return {"ok": False, "mode": "live_k8s", "node": node_name, "error": str(exc)}

        with self._lock:
            if node_name not in self._sim_nodes:
                # Default to first matching or return error
                return {
                    "ok": False,
                    "mode": "simulated",
                    "node": node_name,
                    "error": f"Unknown node: {node_name}",
                }
            self._sim_nodes[node_name]["schedulable"] = False
            self._sim_nodes[node_name]["status"] = "Cordoned"
            evicted = [p["name"] for p in self._sim_pods if p.get("node") == node_name]
            self._reconcile_simulated_pods()
            return {
                "ok": True,
                "mode": "simulated",
                "node": node_name,
                "action": "cordon_and_drain",
                "evicted_pods": evicted,
            }

    def uncordon_node(self, node_name: str) -> dict[str, Any]:
        """Mark a worker node schedulable again."""
        if self.is_live:
            try:
                self._core_v1.patch_node(
                    node_name,
                    {"spec": {"unschedulable": False}},
                    _request_timeout=5,
                )
                return {"ok": True, "mode": "live_k8s", "node": node_name, "action": "uncordon"}
            except Exception as exc:
                return {"ok": False, "mode": "live_k8s", "node": node_name, "error": str(exc)}

        with self._lock:
            if node_name not in self._sim_nodes:
                return {
                    "ok": False,
                    "mode": "simulated",
                    "node": node_name,
                    "error": f"Unknown node: {node_name}",
                }
            self._sim_nodes[node_name]["schedulable"] = True
            self._sim_nodes[node_name]["status"] = "Ready"
            self._reconcile_simulated_pods()
            return {"ok": True, "mode": "simulated", "node": node_name, "action": "uncordon"}

    def uncordon_all(self) -> dict[str, Any]:
        """Uncordon every worker node in the cluster."""
        if self.is_live:
            try:
                nodes = self._core_v1.list_node(_request_timeout=5).items
                uncordoned: list[str] = []
                for node in nodes:
                    if node.spec and node.spec.unschedulable:
                        self._core_v1.patch_node(
                            node.metadata.name,
                            {"spec": {"unschedulable": False}},
                            _request_timeout=5,
                        )
                        uncordoned.append(node.metadata.name)
                return {"ok": True, "mode": "live_k8s", "uncordoned": uncordoned}
            except Exception as exc:
                return {"ok": False, "mode": "live_k8s", "error": str(exc)}

        with self._lock:
            uncordoned = []
            for name, info in self._sim_nodes.items():
                if not info["schedulable"] or info["status"] != "Ready":
                    info["schedulable"] = True
                    info["status"] = "Ready"
                    uncordoned.append(name)
            self._reconcile_simulated_pods()
            return {"ok": True, "mode": "simulated", "uncordoned": uncordoned}

    def delete_pod(self, service: str = "compute-worker") -> dict[str, Any]:
        """Delete one pod belonging to `service` to simulate a pod crash."""
        if self.is_live:
            try:
                pods = self._core_v1.list_namespaced_pod(
                    self.namespace,
                    label_selector=f"app={service}",
                    _request_timeout=5,
                ).items
                if not pods:
                    return {
                        "ok": False,
                        "mode": "live_k8s",
                        "service": service,
                        "error": f"No pods found for {service}",
                    }
                victim = pods[0].metadata.name
                victim_node = pods[0].spec.node_name or ""
                self._core_v1.delete_namespaced_pod(
                    victim, self.namespace, grace_period_seconds=0, _request_timeout=5
                )
                return {
                    "ok": True,
                    "mode": "live_k8s",
                    "service": service,
                    "deleted_pod": victim,
                    "node": victim_node,
                }
            except Exception as exc:
                return {"ok": False, "mode": "live_k8s", "service": service, "error": str(exc)}

        with self._lock:
            matching = [p for p in self._sim_pods if p["service"] == service]
            if not matching:
                return {
                    "ok": False,
                    "mode": "simulated",
                    "service": service,
                    "error": f"No pods found for {service}",
                }
            victim = matching[0]
            victim_node = str(victim.get("node", ""))
            self._sim_pods.remove(victim)
            self._reconcile_simulated_pods()
            # Mark replacement pod as having 1 restart for visibility
            for p in reversed(self._sim_pods):
                if p["service"] == service:
                    p["restarts"] = p.get("restarts", 0) + 1
                    break
            return {
                "ok": True,
                "mode": "simulated",
                "service": service,
                "deleted_pod": victim["name"],
                "node": victim_node,
            }

    def patch_deployment(
        self,
        name: str,
        replicas: int,
        cpu_limit_m: int,
        mem_limit_mb: int,
        hpa_cpu_target: int = 70,
    ) -> dict[str, Any]:
        """Update deployment replicas, CPU/memory limits, and HPA CPU target."""
        replicas = max(1, int(replicas))
        cpu_limit_m = max(100, int(cpu_limit_m))
        mem_limit_mb = max(64, int(mem_limit_mb))
        hpa_cpu_target = max(30, min(95, int(hpa_cpu_target)))

        if self.is_live:
            try:
                dep = self._apps_v1.read_namespaced_deployment(
                    name, self.namespace, _request_timeout=5
                )
                container_name = dep.spec.template.spec.containers[0].name
                cpu_req_m = max(50, int(math.floor(cpu_limit_m * 0.5)))
                mem_req_mb = max(64, int(math.floor(mem_limit_mb * 0.5)))
                patch_body = {
                    "spec": {
                        "replicas": replicas,
                        "template": {
                            "spec": {
                                "containers": [
                                    {
                                        "name": container_name,
                                        "resources": {
                                            "requests": {
                                                "cpu": f"{cpu_req_m}m",
                                                "memory": f"{mem_req_mb}Mi",
                                            },
                                            "limits": {
                                                "cpu": f"{cpu_limit_m}m",
                                                "memory": f"{mem_limit_mb}Mi",
                                            },
                                        },
                                    }
                                ]
                            }
                        },
                    }
                }
                self._apps_v1.patch_namespaced_deployment(
                    name, self.namespace, patch_body, _request_timeout=5
                )
                return {
                    "ok": True,
                    "mode": "live_k8s",
                    "deployment": name,
                    "replicas": replicas,
                    "cpu_limit_m": cpu_limit_m,
                    "mem_limit_mb": mem_limit_mb,
                    "hpa_cpu_target": hpa_cpu_target,
                }
            except Exception as exc:
                return {"ok": False, "mode": "live_k8s", "deployment": name, "error": str(exc)}

        with self._lock:
            if name not in self._sim_deployments:
                self._sim_deployments[name] = {
                    "name": name,
                    "replicas": replicas,
                    "cpu_limit_m": cpu_limit_m,
                    "mem_limit_mb": mem_limit_mb,
                    "hpa_cpu_target": hpa_cpu_target,
                    "image": f"omega-{name}:latest",
                    "port": 8000,
                }
            else:
                self._sim_deployments[name].update(
                    {
                        "replicas": replicas,
                        "cpu_limit_m": cpu_limit_m,
                        "mem_limit_mb": mem_limit_mb,
                        "hpa_cpu_target": hpa_cpu_target,
                    }
                )
            self._reconcile_simulated_pods()
            return {
                "ok": True,
                "mode": "simulated",
                "deployment": name,
                "replicas": replicas,
                "cpu_limit_m": cpu_limit_m,
                "mem_limit_mb": mem_limit_mb,
                "hpa_cpu_target": hpa_cpu_target,
            }

    def export_manifests(self) -> str:
        """Export current deployments and omega-config ConfigMap as a multi-doc YAML bundle."""
        state = self.get_cluster_state()
        docs: list[dict[str, Any]] = []

        for dep_name in sorted(state["deployments"].keys()):
            dep = state["deployments"][dep_name]
            docs.append(
                {
                    "apiVersion": "apps/v1",
                    "kind": "Deployment",
                    "metadata": {
                        "name": dep_name,
                        "namespace": self.namespace,
                        "labels": {"app": dep_name, "managed-by": "omega"},
                    },
                    "spec": {
                        "replicas": int(dep["replicas"]),
                        "selector": {"matchLabels": {"app": dep_name}},
                        "template": {
                            "metadata": {"labels": {"app": dep_name}},
                            "spec": {
                                "containers": [
                                    {
                                        "name": dep_name,
                                        "resources": {
                                            "limits": {
                                                "cpu": f"{dep['cpu_limit_m']}m",
                                                "memory": f"{dep['mem_limit_mb']}Mi",
                                            }
                                        },
                                    }
                                ]
                            },
                        },
                    },
                    "x-omega": {"hpa_cpu_target": int(dep.get("hpa_cpu_target", 70))},
                }
            )

        config_data = dict(self._sim_configmap)
        if self.is_live:
            try:
                cm = self._core_v1.read_namespaced_config_map(
                    "omega-config", self.namespace, _request_timeout=3
                )
                if cm and cm.data:
                    config_data = dict(cm.data)
            except Exception:
                pass

        docs.append(
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "omega-config", "namespace": self.namespace},
                "data": config_data,
            }
        )
        return yaml.safe_dump_all(docs, sort_keys=False)

    def apply_manifests(self, yaml_bundle: str) -> dict[str, Any]:
        """Parse and apply a multi-doc YAML bundle of Deployments and ConfigMaps."""
        applied: list[str] = []
        errors: list[str] = []

        docs = [d for d in yaml.safe_load_all(yaml_bundle) if isinstance(d, dict)]
        for doc in docs:
            kind = doc.get("kind")
            meta = doc.get("metadata", {}) or {}
            name = meta.get("name", "")
            if kind == "Deployment" and name:
                spec = doc.get("spec", {}) or {}
                replicas = int(spec.get("replicas", 1))
                containers = (
                    spec.get("template", {}).get("spec", {}).get("containers", []) or []
                )
                limits = (
                    containers[0].get("resources", {}).get("limits", {})
                    if containers
                    else {}
                )
                cpu_m = _parse_cpu_millicores(limits.get("cpu"), 500)
                mem_mb = _parse_mem_mb(limits.get("memory"), 256)
                hpa_target = int((doc.get("x-omega") or {}).get("hpa_cpu_target", 70))
                res = self.patch_deployment(
                    name=name,
                    replicas=replicas,
                    cpu_limit_m=cpu_m,
                    mem_limit_mb=mem_mb,
                    hpa_cpu_target=hpa_target,
                )
                if res.get("ok"):
                    applied.append(f"Deployment/{name}")
                else:
                    errors.append(f"Deployment/{name}: {res.get('error', 'failed')}")
            elif kind == "ConfigMap" and name:
                data = doc.get("data", {}) or {}
                if self.is_live:
                    try:
                        self._core_v1.patch_namespaced_config_map(
                            name, self.namespace, {"data": data}, _request_timeout=5
                        )
                        applied.append(f"ConfigMap/{name}")
                    except Exception as exc:
                        errors.append(f"ConfigMap/{name}: {exc}")
                else:
                    with self._lock:
                        self._sim_configmap = {str(k): str(v) for k, v in data.items()}
                    applied.append(f"ConfigMap/{name}")

        return {
            "ok": len(errors) == 0,
            "mode": self.mode,
            "applied": applied,
            "errors": errors,
        }

    def deschedule_rebalance(self, max_evictions: int = 2) -> dict[str, Any]:
        """LowNodeUtilization Descheduler: safely evict excess multi-replica pods from hot nodes
        when another Ready worker node is underutilized/empty, respecting zero-downtime PDBs."""
        eligible_services = {"compute-worker", "stateful-ledger"}
        state = self.get_cluster_state()
        ready_nodes = [
            n for n in state["nodes"] if n.get("schedulable") and n.get("status") != "Cordoned"
        ]
        if len(ready_nodes) < 2:
            return {
                "ok": True,
                "mode": self.mode,
                "rebalanced": False,
                "reason": "fewer than 2 schedulable nodes",
                "evicted_pods": [],
                "source_nodes": [],
                "underutilized_nodes": [],
            }

        counts = {n["name"]: len(n.get("pods", [])) for n in ready_nodes}
        min_pods = min(counts.values())
        max_pods = max(counts.values())
        if max_pods - min_pods < 2:
            return {
                "ok": True,
                "mode": self.mode,
                "rebalanced": False,
                "reason": "cluster already balanced",
                "evicted_pods": [],
                "source_nodes": [],
                "underutilized_nodes": [],
            }

        underutilized = sorted(
            [name for name, cnt in counts.items() if cnt <= min_pods],
            key=lambda name: counts[name],
        )
        hot_nodes = sorted(
            [name for name, cnt in counts.items() if cnt >= max_pods - 1 and cnt > min_pods + 1],
            key=lambda name: -counts[name],
        )
        deployments = state.get("deployments", {})
        evicted: list[str] = []
        source_nodes: list[str] = []
        evicted_services_this_pass: set[str] = set()

        if self.is_live:
            try:
                all_pods = self._core_v1.list_namespaced_pod(
                    self.namespace, _request_timeout=5
                ).items
                for src in hot_nodes:
                    if len(evicted) >= max_evictions:
                        break
                    for pod in all_pods:
                        if len(evicted) >= max_evictions:
                            break
                        if (pod.spec.node_name or "") != src:
                            continue
                        if pod.metadata.deletion_timestamp is not None:
                            continue
                        labels = pod.metadata.labels or {}
                        svc = labels.get("app", "")
                        if svc not in eligible_services:
                            continue
                        # PDB safety: only evict when deployment has >=2 replicas & <=1 eviction/service
                        if int(deployments.get(svc, {}).get("replicas", 1)) < 2:
                            continue
                        if svc in evicted_services_this_pass:
                            continue
                        self._core_v1.delete_namespaced_pod(
                            pod.metadata.name,
                            self.namespace,
                            grace_period_seconds=5,
                            _request_timeout=5,
                        )
                        evicted.append(pod.metadata.name)
                        source_nodes.append(src)
                        evicted_services_this_pass.add(svc)
                        break
                return {
                    "ok": True,
                    "mode": "live_k8s",
                    "rebalanced": len(evicted) > 0,
                    "evicted_pods": evicted,
                    "source_nodes": sorted(set(source_nodes)),
                    "underutilized_nodes": underutilized,
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "mode": "live_k8s",
                    "rebalanced": False,
                    "error": str(exc),
                    "evicted_pods": evicted,
                    "source_nodes": sorted(set(source_nodes)),
                    "underutilized_nodes": underutilized,
                }

        with self._lock:
            target_idx = 0
            for src in hot_nodes:
                if len(evicted) >= max_evictions:
                    break
                for pod in self._sim_pods:
                    if len(evicted) >= max_evictions:
                        break
                    if pod.get("node") != src:
                        continue
                    svc = pod.get("service", "")
                    if svc not in eligible_services:
                        continue
                    if int(self._sim_deployments.get(svc, {}).get("replicas", 1)) < 2:
                        continue
                    if svc in evicted_services_this_pass:
                        continue
                    dst = underutilized[target_idx % len(underutilized)]
                    target_idx += 1
                    pod["node"] = dst
                    pod["restarts"] = pod.get("restarts", 0) + 1
                    evicted.append(pod["name"])
                    source_nodes.append(src)
                    evicted_services_this_pass.add(svc)
                    break
            return {
                "ok": True,
                "mode": "simulated",
                "rebalanced": len(evicted) > 0,
                "evicted_pods": evicted,
                "source_nodes": sorted(set(source_nodes)),
                "underutilized_nodes": underutilized,
            }

    def reset_baseline(self) -> dict[str, Any]:
        """Uncordon all nodes, clear CPU spikes & pod crash overlays, restore baseline specs, and rebalance."""
        self.clear_cpu_spike()
        self.clear_pod_crash()
        unc = self.uncordon_all()
        patched = []
        for dep_name, spec in DEFAULT_DEPLOYMENTS.items():
            res = self.patch_deployment(
                name=dep_name,
                replicas=spec["replicas"],
                cpu_limit_m=spec["cpu_limit_m"],
                mem_limit_mb=spec["mem_limit_mb"],
                hpa_cpu_target=spec["hpa_cpu_target"],
            )
            patched.append(res)
        rebal = self.deschedule_rebalance(max_evictions=2)
        return {
            "ok": True,
            "mode": self.mode,
            "uncordon": unc,
            "deployments": patched,
            "descheduler": rebal,
        }
