"""CHRONOS Time-Travel Engine — Atomic Snapshot, Diff, and Instant Rollback."""

from __future__ import annotations

import difflib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from omega.chronos.snapshots import LedgerBackend, SnapshotStore
from omega.core.config import Settings, get_settings
from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient


class ChronosEngine:
    """Captures atomic cluster + ledger snapshots and performs instant time-travel restores."""

    def __init__(
        self,
        k8s_client: K8sClient,
        event_bus: EventBus,
        settings: Settings | None = None,
        storage_dir: str | Path | None = None,
    ) -> None:
        self.k8s = k8s_client
        self.event_bus = event_bus
        self.settings = settings or get_settings()
        self.store = SnapshotStore(settings=self.settings, storage_dir=storage_dir)
        self.ledger = LedgerBackend(settings=self.settings)
        self._seq = 0

    def get_ledger_state(self) -> dict[str, Any]:
        """Return current PostgreSQL / in-memory ledger state and SHA-256 checksum."""
        return self.ledger.get_state()

    def corrupt_ledger(self) -> dict[str, Any]:
        """Corrupt the ledger state (used by CHAOS for the CHRONOS recovery demo)."""
        state = self.ledger.corrupt()
        self.event_bus.emit(
            "CHRONOS",
            "ERROR",
            f"Ledger integrity compromised! rows={state['row_count']}, checksum={state['checksum'][:12]}...",
            meta={"row_count": state["row_count"], "checksum": state["checksum"]},
        )
        return state

    def take_snapshot(self, label: str = "manual") -> dict[str, Any]:
        """Capture an atomic snapshot of K8s manifests, ledger DB rows/checksum, and cluster KPIs."""
        self._seq += 1
        snap_id = f"snap-{self._seq:03d}-{uuid.uuid4().hex[:6]}"
        now_iso = datetime.now(timezone.utc).isoformat()

        cluster = self.k8s.get_cluster_state()
        manifests_yaml = self.k8s.export_manifests()
        ledger_state = self.ledger.get_state()

        nodes = cluster["nodes"]
        active_nodes = sum(1 for n in nodes if n["schedulable"] and n["status"] != "Cordoned")
        compute = cluster["deployments"].get("compute-worker", {})
        ledger_dep = cluster["deployments"].get("stateful-ledger", {})

        kpis = {
            "active_nodes": active_nodes,
            "total_nodes": len(nodes),
            "compute_replicas": int(compute.get("replicas", 3)),
            "ledger_replicas": int(ledger_dep.get("replicas", 2)),
            "cpu_limit_m": int(compute.get("cpu_limit_m", 500)),
            "mem_limit_mb": int(compute.get("mem_limit_mb", 256)),
            "hpa_cpu_target": int(compute.get("hpa_cpu_target", 70)),
        }

        snapshot: dict[str, Any] = {
            "id": snap_id,
            "timestamp": now_iso,
            "label": label or "manual",
            "manifests_yaml": manifests_yaml,
            "ledger": {
                "backend": ledger_state["backend"],
                "row_count": ledger_state["row_count"],
                "checksum": ledger_state["checksum"],
                "corrupted": ledger_state["corrupted"],
                "rows": ledger_state["rows"],
            },
            "row_count": ledger_state["row_count"],
            "checksum": ledger_state["checksum"],
            "corrupted": ledger_state["corrupted"],
            "kpis": kpis,
            "storage_backend": self.store.backend_name,
        }

        backend_used = self.store.save(snapshot)
        snapshot["storage_backend"] = backend_used

        self.event_bus.emit(
            "CHRONOS",
            "OK",
            (
                f"Captured snapshot {snap_id} ('{snapshot['label']}') -> {backend_used} | "
                f"rows={snapshot['row_count']}, sha256={snapshot['checksum'][:12]}..."
            ),
            meta={"snapshot_id": snap_id, "label": snapshot["label"], "backend": backend_used},
        )
        return self._summary(snapshot)

    @staticmethod
    def _summary(snapshot: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": snapshot["id"],
            "timestamp": snapshot["timestamp"],
            "label": snapshot["label"],
            "row_count": snapshot["row_count"],
            "checksum": snapshot["checksum"],
            "corrupted": snapshot["corrupted"],
            "kpis": snapshot["kpis"],
            "storage_backend": snapshot["storage_backend"],
        }

    def list_snapshots(self) -> list[dict[str, Any]]:
        """Return chronological list of all snapshots."""
        return [self._summary(s) for s in self.store.list_all()]

    def diff_snapshots(self, id_a: str, id_b: str) -> dict[str, Any]:
        """Compute manifest YAML diff, ledger checksum diff, and KPI delta between two snapshots."""
        snap_a = self.store.get(id_a)
        snap_b = self.store.get(id_b)
        if not snap_a or not snap_b:
            missing = [sid for sid, obj in [(id_a, snap_a), (id_b, snap_b)] if not obj]
            return {"ok": False, "error": f"Snapshot(s) not found: {missing}"}

        yaml_a = snap_a.get("manifests_yaml", "").splitlines()
        yaml_b = snap_b.get("manifests_yaml", "").splitlines()
        manifest_diff = list(
            difflib.unified_diff(
                yaml_a,
                yaml_b,
                fromfile=f"{id_a} ({snap_a.get('label', '')})",
                tofile=f"{id_b} ({snap_b.get('label', '')})",
                lineterm="",
            )
        )

        kpis_a = snap_a.get("kpis", {})
        kpis_b = snap_b.get("kpis", {})
        kpi_changes: dict[str, dict[str, Any]] = {}
        for k in sorted(set(kpis_a.keys()) | set(kpis_b.keys())):
            if kpis_a.get(k) != kpis_b.get(k):
                kpi_changes[k] = {"from": kpis_a.get(k), "to": kpis_b.get(k)}

        return {
            "ok": True,
            "id_a": id_a,
            "id_b": id_b,
            "label_a": snap_a.get("label", ""),
            "label_b": snap_b.get("label", ""),
            "manifest_diff": "\n".join(manifest_diff),
            "manifest_changed": len(manifest_diff) > 0,
            "ledger_changed": snap_a.get("checksum") != snap_b.get("checksum"),
            "checksum_a": snap_a.get("checksum", ""),
            "checksum_b": snap_b.get("checksum", ""),
            "row_count_a": snap_a.get("row_count", 0),
            "row_count_b": snap_b.get("row_count", 0),
            "kpi_changes": kpi_changes,
        }

    def restore_snapshot(self, snapshot_id: str) -> dict[str, Any]:
        """Atomically roll back K8s manifests, node state, and ledger DB to `snapshot_id`."""
        snap = self.store.get(snapshot_id)
        if not snap:
            return {"ok": False, "error": f"Snapshot not found: {snapshot_id}"}

        before_ledger = self.ledger.get_state()

        # Clear any active CPU spike and restore nodes if snapshot had full node availability
        self.k8s.clear_cpu_spike()
        kpis = snap.get("kpis", {})
        if kpis.get("active_nodes", 3) >= kpis.get("total_nodes", 3):
            self.k8s.uncordon_all()

        # Apply K8s manifests from snapshot
        manifest_res = self.k8s.apply_manifests(snap.get("manifests_yaml", ""))

        # Restore exact ledger rows
        rows = snap.get("ledger", {}).get("rows", [])
        after_ledger = self.ledger.restore_rows(rows)

        checksum_verified = after_ledger["checksum"] == snap["checksum"]

        result = {
            "ok": bool(manifest_res.get("ok")) and checksum_verified,
            "snapshot_id": snapshot_id,
            "label": snap.get("label", ""),
            "manifests_applied": manifest_res.get("applied", []),
            "checksum_before": before_ledger["checksum"],
            "checksum_after": after_ledger["checksum"],
            "row_count_after": after_ledger["row_count"],
            "checksum_verified": checksum_verified,
        }

        self.event_bus.emit(
            "CHRONOS",
            "OK" if result["ok"] else "WARN",
            (
                f"TIME-TRAVEL RESTORE -> {snapshot_id} ('{snap.get('label', '')}'): "
                f"{len(result['manifests_applied'])} manifests applied, "
                f"ledger sha256={after_ledger['checksum'][:12]}... (verified={checksum_verified})"
            ),
            meta=result,
        )
        return result
