"""Chaos Engineering Engine for Project OMEGA (PHOENIX)."""

from __future__ import annotations

from typing import Any

import httpx

from omega.core.config import Settings, get_settings
from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient


class ChaosEngine:
    """Injects controlled infrastructure, pod, CPU, and data faults into OMEGA."""

    def __init__(
        self,
        k8s_client: K8sClient,
        event_bus: EventBus,
        chronos_engine: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.k8s = k8s_client
        self.event_bus = event_bus
        self.chronos = chronos_engine
        self.settings = settings or get_settings()

    def kill_node(self, node_name: str = "omega-worker-2") -> dict[str, Any]:
        """Cordon and drain a worker node to simulate sudden node failure."""
        result = self.k8s.cordon_and_drain_node(node_name)
        level = "WARN" if result.get("ok") else "ERROR"
        self.event_bus.emit(
            "PHOENIX",
            level,
            f"CHAOS: Cordoned & drained node {node_name} (evicted {len(result.get('evicted_pods', []))} pods)",
            meta=result,
        )
        return result

    def crash_pod(self, service: str = "compute-worker") -> dict[str, Any]:
        """Terminate a pod belonging to `service` to test self-healing restart."""
        result = self.k8s.delete_pod(service)
        pod_name = str(result.get("deleted_pod", service))
        pod_node = str(result.get("node", ""))
        self.k8s.set_pod_crash(service=service, pod_name=pod_name, node=pod_node, duration_s=12)
        level = "WARN" if result.get("ok") else "ERROR"
        self.event_bus.emit(
            "PHOENIX",
            level,
            f"CHAOS: Crashed pod {pod_name} in service {service} (recovery in progress)",
            meta=result,
        )
        return result

    def inject_cpu_spike(
        self, service: str = "compute-worker", duration_s: int = 20
    ) -> dict[str, Any]:
        """Inject a sustained CPU spike into `service` for `duration_s` seconds."""
        spike = self.k8s.set_cpu_spike(service=service, duration_s=duration_s)

        # If running against live K8s gateway, also trigger real workload CPU burn
        gateway_triggered = False
        if self.k8s.is_live:
            try:
                with httpx.Client(trust_env=False, timeout=1.5) as client:
                    resp = client.post(
                        f"{self.settings.GATEWAY_URL}/compute/fault/cpu-stress",
                        json={"duration_s": duration_s},
                    )
                gateway_triggered = resp.status_code < 400
            except Exception:
                gateway_triggered = False

        result = {
            "ok": True,
            "service": service,
            "duration_s": duration_s,
            "gateway_triggered": gateway_triggered,
            "spike": spike,
        }
        self.event_bus.emit(
            "PHOENIX",
            "WARN",
            f"CHAOS: Injected {duration_s}s CPU saturation spike on {service}",
            meta=result,
        )
        return result

    def corrupt_system(self) -> dict[str, Any]:
        """Corrupt PostgreSQL/ledger state AND degrade compute-worker replicas to 1."""
        ledger_res: dict[str, Any] = {"ok": False, "detail": "chronos not attached"}
        if self.chronos is not None:
            ledger_res = self.chronos.corrupt_ledger()

        dep_res = self.k8s.patch_deployment(
            name="compute-worker",
            replicas=1,
            cpu_limit_m=200,
            mem_limit_mb=128,
            hpa_cpu_target=85,
        )

        result = {
            "ok": bool(dep_res.get("ok")),
            "ledger": ledger_res,
            "deployment": dep_res,
        }
        self.event_bus.emit(
            "PHOENIX",
            "ERROR",
            "CHAOS: Corrupted stateful-ledger DB and degraded compute-worker to 1 replica (200m CPU)",
            meta=result,
        )
        return result

    def recover_all_nodes(self) -> dict[str, Any]:
        """Uncordon all nodes, clear CPU spikes, and restore healthy baseline state."""
        cluster_res = self.k8s.reset_baseline()
        ledger_restored = False
        if self.chronos is not None:
            try:
                state = self.chronos.get_ledger_state()
                if state.get("corrupted"):
                    snaps = self.chronos.list_snapshots()
                    healthy_snaps = [s for s in snaps if not s.get("corrupted", False)]
                    if healthy_snaps:
                        self.chronos.restore_snapshot(healthy_snaps[0]["id"])
                        ledger_restored = True
            except Exception:
                pass

        result = {
            "ok": True,
            "cluster": cluster_res,
            "ledger_restored": ledger_restored,
        }
        self.event_bus.emit(
            "PHOENIX",
            "OK",
            "Cluster reset: all worker nodes uncordoned and healthy baseline restored",
            meta=result,
        )
        return result
