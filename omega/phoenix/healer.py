"""Autonomous RL Healer using a PyTorch Q-Network / Contextual Bandit (PHOENIX)."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import numpy as np
import torch
import torch.nn as nn

from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient


class AutonomousHealer:
    """Selects and executes Kubernetes & CHRONOS recovery actions via a PyTorch Q-network."""

    ACTIONS = [
        "scale_out",
        "reschedule_pods",
        "uncordon_node",
        "chronos_rollback",
    ]

    def __init__(
        self,
        k8s_client: K8sClient,
        event_bus: EventBus,
        predictor: Any,
        chronos_engine: Any | None = None,
        cooldown_s: float = 4.0,
        seed: int = 42,
    ) -> None:
        self.k8s = k8s_client
        self.event_bus = event_bus
        self.predictor = predictor
        self.chronos = chronos_engine

        self.enabled: bool = True
        self.recovery_count: int = 0
        self.history: list[dict[str, Any]] = []
        self._cooldown_s = cooldown_s
        self._last_heal_ts: float = 0.0
        self._grace_until: float = 0.0

        torch.manual_seed(seed)
        np.random.seed(seed)

        self.device = getattr(
            predictor,
            "device",
            torch.device("mps")
            if hasattr(torch.backends, "mps") and torch.backends.mps.is_available()
            else torch.device("cpu"),
        )

        # 6 state features -> 4 recovery action Q-values
        # [cpu_norm, mem_norm, latency_norm, error_norm, unhealthy_nodes_norm, ledger_corrupted]
        self.q_net = nn.Sequential(
            nn.Linear(6, 24),
            nn.ReLU(),
            nn.Linear(24, 16),
            nn.ReLU(),
            nn.Linear(16, len(self.ACTIONS)),
        ).to(self.device)

        self._pretrain_q_network(seed=seed)
        self.q_net.eval()

    def _pretrain_q_network(self, seed: int = 42) -> None:
        """Pre-train the contextual bandit Q-network on optimal SRE remediation mappings."""
        rng = np.random.default_rng(seed)
        xs = []
        ys = []

        # 0: scale_out -> high CPU / high latency, all nodes healthy, ledger ok
        for _ in range(80):
            xs.append(
                [
                    rng.uniform(0.75, 1.0),
                    rng.uniform(0.30, 0.70),
                    rng.uniform(0.25, 0.90),
                    rng.uniform(0.02, 0.15),
                    0.0,
                    0.0,
                ]
            )
            ys.append([1.0, 0.3, 0.1, 0.1])

        # 1: reschedule_pods -> degraded replicas / moderate error rate, nodes healthy, ledger ok
        for _ in range(80):
            xs.append(
                [
                    rng.uniform(0.20, 0.65),
                    rng.uniform(0.20, 0.65),
                    rng.uniform(0.15, 0.45),
                    rng.uniform(0.04, 0.20),
                    0.0,
                    0.0,
                ]
            )
            ys.append([0.4, 1.0, 0.2, 0.1])

        # 2: uncordon_node -> unhealthy/cordoned nodes > 0, ledger ok
        for _ in range(80):
            xs.append(
                [
                    rng.uniform(0.20, 0.90),
                    rng.uniform(0.20, 0.85),
                    rng.uniform(0.10, 0.80),
                    rng.uniform(0.03, 0.40),
                    rng.choice([1.0 / 3.0, 2.0 / 3.0, 1.0]),
                    0.0,
                ]
            )
            ys.append([0.2, 0.4, 1.0, 0.1])

        # 3: chronos_rollback -> ledger corrupted
        for _ in range(80):
            xs.append(
                [
                    rng.uniform(0.15, 0.90),
                    rng.uniform(0.15, 0.85),
                    rng.uniform(0.10, 0.90),
                    rng.uniform(0.10, 0.60),
                    rng.choice([0.0, 1.0 / 3.0]),
                    1.0,
                ]
            )
            ys.append([0.1, 0.1, 0.2, 1.0])

        x_t = torch.tensor(xs, dtype=torch.float32, device=self.device)
        y_t = torch.tensor(ys, dtype=torch.float32, device=self.device)

        opt = torch.optim.Adam(self.q_net.parameters(), lr=0.02)
        loss_fn = nn.MSELoss()
        self.q_net.train()
        for _ in range(100):
            opt.zero_grad()
            loss = loss_fn(self.q_net(x_t), y_t)
            loss.backward()
            opt.step()

    def _select_action(self, state_vec: list[float]) -> tuple[str, dict[str, float]]:
        with torch.no_grad():
            t = torch.tensor([state_vec], dtype=torch.float32, device=self.device)
            q_vals = self.q_net(t).squeeze(0).cpu().numpy().tolist()

        q_map = {
            act: round(float(val), 3) for act, val in zip(self.ACTIONS, q_vals)
        }
        best_idx = int(np.argmax(q_vals))
        action = self.ACTIONS[best_idx]

        # Deterministic safety override for unambiguous hard faults
        if state_vec[5] >= 0.5:
            action = "chronos_rollback"
        elif state_vec[4] > 0.0:
            action = "uncordon_node"

        return action, q_map

    def _build_state_vector(
        self, telemetry_snapshot: dict[str, Any] | None = None
    ) -> tuple[list[float], dict[str, Any]]:
        cluster = self.k8s.get_cluster_state()
        nodes = cluster["nodes"]
        total_nodes = max(1, len(nodes))
        cordoned_nodes = [
            n["name"] for n in nodes if not n["schedulable"] or n["status"] == "Cordoned"
        ]
        active = [n for n in nodes if n["schedulable"]]
        avg_cpu = sum(n["cpu_pct"] for n in active) / len(active) if active else 98.0
        avg_mem = sum(n["mem_pct"] for n in active) / len(active) if active else 95.0

        latency_ms = (
            float(telemetry_snapshot.get("p95_latency_ms", 45.0))
            if telemetry_snapshot
            else 45.0
        )
        avail = (
            float(telemetry_snapshot.get("availability_pct", 99.8))
            if telemetry_snapshot
            else 99.8
        )
        error_rate = max(0.0, min(1.0, (100.0 - avail) / 100.0))

        ledger_corrupted = False
        if self.chronos is not None:
            try:
                ledger_corrupted = bool(self.chronos.get_ledger_state().get("corrupted", False))
            except Exception:
                pass

        vec = [
            float(np.clip(avg_cpu / 100.0, 0.0, 1.0)),
            float(np.clip(avg_mem / 100.0, 0.0, 1.0)),
            float(np.clip(latency_ms / 1000.0, 0.0, 1.0)),
            float(np.clip(error_rate, 0.0, 1.0)),
            float(np.clip(len(cordoned_nodes) / float(total_nodes), 0.0, 1.0)),
            1.0 if ledger_corrupted else 0.0,
        ]
        context = {
            "cordoned_nodes": cordoned_nodes,
            "ledger_corrupted": ledger_corrupted,
            "avg_cpu": avg_cpu,
            "cluster": cluster,
        }
        return vec, context

    def _run_descheduler(self, max_evictions: int = 2) -> str:
        """Invoke LowNodeUtilization descheduler if a Ready node is underutilized/empty."""
        rebal = self.k8s.deschedule_rebalance(max_evictions=max_evictions)
        if rebal.get("rebalanced"):
            evicted = rebal.get("evicted_pods", [])
            dsts = rebal.get("underutilized_nodes", [])
            srcs = rebal.get("source_nodes", [])
            msg = (
                f"Descheduler (LowNodeUtilization): evicted {len(evicted)} excess pod(s) "
                f"from {', '.join(srcs)} to rebalance onto {', '.join(dsts)}"
            )
            self.event_bus.emit("PHOENIX", "OK", msg, meta=rebal)
            return f" + {msg}"
        return ""

    def _apply_action(self, action: str, context: dict[str, Any]) -> dict[str, Any]:
        if action == "uncordon_node":
            res = self.k8s.uncordon_all()
            desched_note = self._run_descheduler(max_evictions=2)
            return {
                "action": action,
                "detail": f"Uncordoned nodes: {res.get('uncordoned', [])}{desched_note}",
                "result": res,
            }

        if action == "chronos_rollback" and self.chronos is not None:
            snaps = self.chronos.list_snapshots()
            healthy = [s for s in snaps if not s.get("corrupted", False)]
            if healthy:
                target = healthy[-1]
                res = self.chronos.restore_snapshot(target["id"])
                return {
                    "action": action,
                    "detail": f"Rolled back to healthy snapshot {target['id']} ({target.get('label', '')})",
                    "result": res,
                }
            # Fallback if no snapshot exists yet
            res = self.k8s.reset_baseline()
            return {"action": action, "detail": "Reset baseline (no prior snapshot)", "result": res}

        if action == "scale_out":
            self.k8s.clear_cpu_spike()
            self.k8s.clear_pod_crash()
            dep = context["cluster"]["deployments"].get("compute-worker", {})
            new_replicas = max(4, min(12, int(dep.get("replicas", 3)) + 1))
            new_cpu = max(650, int(dep.get("cpu_limit_m", 500)))
            new_mem = max(256, int(dep.get("mem_limit_mb", 256)))
            res = self.k8s.patch_deployment(
                name="compute-worker",
                replicas=new_replicas,
                cpu_limit_m=new_cpu,
                mem_limit_mb=new_mem,
                hpa_cpu_target=65,
            )
            desched_note = self._run_descheduler(max_evictions=2)
            return {
                "action": action,
                "detail": f"Scaled compute-worker to {new_replicas} replicas ({new_cpu}m CPU) & mitigated spike{desched_note}",
                "result": res,
            }

        # Default: reschedule_pods
        self.k8s.clear_cpu_spike()
        self.k8s.clear_pod_crash()
        dep = context["cluster"]["deployments"].get("compute-worker", {})
        target_replicas = max(3, int(dep.get("replicas", 3)))
        res = self.k8s.patch_deployment(
            name="compute-worker",
            replicas=target_replicas,
            cpu_limit_m=max(500, int(dep.get("cpu_limit_m", 500))),
            mem_limit_mb=max(256, int(dep.get("mem_limit_mb", 256))),
            hpa_cpu_target=70,
        )
        desched_note = self._run_descheduler(max_evictions=2)
        return {
            "action": "reschedule_pods",
            "detail": f"Rebalanced and restored compute-worker to {target_replicas} healthy pods{desched_note}",
            "result": res,
        }

    def execute_recovery(
        self,
        reason: str = "manual",
        telemetry_snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an immediate RL-selected autonomous recovery action."""
        state_vec, context = self._build_state_vector(telemetry_snapshot)
        action, q_values = self._select_action(state_vec)
        outcome = self._apply_action(action, context)

        self.recovery_count += 1
        self._last_heal_ts = time.time()

        record: dict[str, Any] = {
            "id": f"heal-{self.recovery_count:04d}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "reason": reason,
            "action": outcome["action"],
            "detail": outcome["detail"],
            "q_values": q_values,
            "recovery_count": self.recovery_count,
            "ok": True,
        }
        self.history.append(record)
        if len(self.history) > 100:
            self.history = self.history[-100:]

        self.event_bus.emit(
            "PHOENIX",
            "OK",
            f"Autonomous RL Healer executed [{outcome['action']}]: {outcome['detail']}",
            meta={"reason": reason, "q_values": q_values},
        )
        return record

    def defer_auto_heal(self, seconds: float = 12.0) -> None:
        """Pause automatic healing briefly after manual chaos so users can observe the fault."""
        self._grace_until = max(self._grace_until, time.time() + max(0.0, seconds))

    def clear_grace(self) -> None:
        self._grace_until = 0.0

    def evaluate_and_heal(self, telemetry_snapshot: dict[str, Any]) -> dict[str, Any] | None:
        """Evaluate live telemetry and trigger healing if thresholds are breached."""
        if not self.enabled:
            return None

        now = time.time()
        if now < self._grace_until:
            return None
        if now - self._last_heal_ts < self._cooldown_s:
            return None

        risk_pct = float(telemetry_snapshot.get("collapse_risk_pct", 0.0))
        active_nodes = int(telemetry_snapshot.get("active_nodes", 3))
        total_nodes = int(telemetry_snapshot.get("total_nodes", 3))
        avail_pct = float(telemetry_snapshot.get("availability_pct", 100.0))
        deployments = telemetry_snapshot.get("deployments", {}) or {}
        compute_replicas = int(deployments.get("compute-worker", {}).get("replicas", 3))

        ledger_corrupted = False
        if self.chronos is not None:
            try:
                ledger_corrupted = bool(self.chronos.get_ledger_state().get("corrupted", False))
            except Exception:
                pass

        nodes = telemetry_snapshot.get("nodes", []) or []
        ready_pod_counts = [
            len(n.get("pods", []))
            for n in nodes
            if n.get("schedulable", True) and n.get("status") != "Cordoned"
        ]
        severe_imbalance = (
            len(ready_pod_counts) >= 2
            and min(ready_pod_counts) == 0
            and max(ready_pod_counts) >= 4
        )

        needs_heal = (
            risk_pct >= 55.0
            or active_nodes < total_nodes
            or avail_pct < 95.0
            or compute_replicas <= 1
            or ledger_corrupted
            or severe_imbalance
        )
        if not needs_heal:
            return None

        reason = (
            "ledger_corruption"
            if ledger_corrupted
            else (
                "node_failure"
                if active_nodes < total_nodes
                else (
                    "low_node_utilization_imbalance"
                    if severe_imbalance and risk_pct < 55.0
                    else f"high_collapse_risk ({risk_pct:.1f}%)"
                )
            )
        )
        return self.execute_recovery(reason=reason, telemetry_snapshot=telemetry_snapshot)
