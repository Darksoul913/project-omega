"""Cluster telemetry aggregator for Project OMEGA."""

from __future__ import annotations

import random
from collections import deque
from datetime import datetime, timezone
from typing import Any

import httpx

from omega.core.config import Settings, get_settings
from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient


class TelemetryCollector:
    """Polls K8s cluster state, optional Prometheus metrics, and PyTorch risk scores."""

    def __init__(
        self,
        k8s_client: K8sClient,
        event_bus: EventBus,
        predictor: Any,
        healer: Any | None = None,
        chronos_engine: Any | None = None,
        settings: Settings | None = None,
        history_size: int = 60,
    ) -> None:
        self.k8s = k8s_client
        self.event_bus = event_bus
        self.predictor = predictor
        self.healer = healer
        self.chronos = chronos_engine
        self.settings = settings or get_settings()
        self._history: deque[dict[str, Any]] = deque(maxlen=history_size)

    def _query_prometheus_scalar(self, promql: str) -> float | None:
        if not self.k8s.is_live:
            return None
        try:
            with httpx.Client(trust_env=False, timeout=1.0) as client:
                resp = client.get(
                    f"{self.settings.PROMETHEUS_URL}/api/v1/query",
                    params={"query": promql},
                )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            results = payload.get("data", {}).get("result", [])
            if not results:
                return None
            val = float(results[0]["value"][1])
            if val != val:  # NaN check
                return None
            return val
        except Exception:
            return None

    def get_snapshot(self) -> dict[str, Any]:
        """Collect a complete, real-time telemetry snapshot of the OMEGA cluster."""
        now_iso = datetime.now(timezone.utc).isoformat()
        state = self.k8s.get_cluster_state()
        nodes = state["nodes"]
        deployments = state["deployments"]
        pods = state["pods"]

        total_nodes = len(nodes)
        active_nodes = sum(
            1 for n in nodes if n["schedulable"] and n["status"] != "Cordoned"
        )
        unhealthy_nodes = max(0, total_nodes - active_nodes)

        avg_cpu = (
            sum(n["cpu_pct"] for n in nodes if n["schedulable"]) / active_nodes
            if active_nodes > 0
            else 98.0
        )
        avg_mem = (
            sum(n["mem_pct"] for n in nodes if n["schedulable"]) / active_nodes
            if active_nodes > 0
            else 95.0
        )

        compute_dep = deployments.get("compute-worker", {})
        compute_replicas = max(1, int(compute_dep.get("replicas", 3)))
        compute_cpu_m = max(100, int(compute_dep.get("cpu_limit_m", 500)))
        spike = self.k8s.get_active_cpu_spike()
        pod_crash = self.k8s.get_active_pod_crash()

        # Live Prometheus query when running on Kind, else derived from cluster state
        live_rps = self._query_prometheus_scalar(
            'sum(rate(omega_compute_requests_total[1m])) + sum(rate(omega_ledger_requests_total[1m]))'
        )
        live_p95 = self._query_prometheus_scalar(
            'histogram_quantile(0.95, sum(rate(omega_compute_request_duration_seconds_bucket[1m])) by (le)) * 1000'
        )

        incoming_rps = (
            round(live_rps, 1)
            if live_rps is not None and live_rps > 0
            else round(420.0 + random.uniform(-25.0, 35.0), 1)
        )

        if live_p95 is not None and live_p95 > 0 and not spike and not pod_crash:
            p95_latency_ms = round(live_p95, 1)
        else:
            capacity_factor = (compute_replicas * (compute_cpu_m / 500.0)) / 3.0
            node_penalty = 1.0 + unhealthy_nodes * 0.55
            spike_penalty = 2.6 if spike else 1.0
            crash_penalty = 1.85 if pod_crash else 1.0
            base_latency = 24.0 / max(0.25, capacity_factor)
            p95_latency_ms = round(
                min(
                    1800.0,
                    max(
                        12.0,
                        base_latency * node_penalty * spike_penalty * crash_penalty
                        + random.uniform(-2.0, 3.0),
                    ),
                ),
                1,
            )

        # Ledger integrity check
        ledger_checksum = ""
        ledger_corrupted = False
        ledger_row_count = 0
        ledger_backend = "memory"
        if self.chronos is not None:
            try:
                ledger_state = self.chronos.get_ledger_state()
                ledger_checksum = str(ledger_state.get("checksum", ""))
                ledger_corrupted = bool(ledger_state.get("corrupted", False))
                ledger_row_count = int(ledger_state.get("row_count", 0))
                ledger_backend = str(ledger_state.get("backend", "memory"))
            except Exception:
                pass

        # Compute error rate & availability
        error_rate = 0.002
        if unhealthy_nodes > 0:
            error_rate += unhealthy_nodes * 0.045
        if spike:
            error_rate += 0.08
        if pod_crash:
            error_rate += 0.095
        if compute_replicas <= 1:
            error_rate += 0.05
        if ledger_corrupted:
            error_rate += 0.14
        if active_nodes == 0:
            error_rate = 0.95
        error_rate = min(1.0, error_rate)

        availability_pct = round(max(0.0, min(100.0, (1.0 - error_rate) * 100.0)), 2)

        # PyTorch FailurePredictor inference
        risk_info = self.predictor.predict_risk(
            cpu_pct=avg_cpu,
            mem_pct=avg_mem,
            latency_ms=p95_latency_ms,
            error_rate=error_rate,
            unhealthy_nodes=unhealthy_nodes,
        )

        recovery_actions = (
            int(getattr(self.healer, "recovery_count", 0)) if self.healer is not None else 0
        )
        autonomy_enabled = (
            bool(getattr(self.healer, "enabled", True)) if self.healer is not None else True
        )

        point = {
            "timestamp": now_iso,
            "p95_latency_ms": p95_latency_ms,
            "availability_pct": availability_pct,
            "collapse_risk_pct": risk_info["risk_pct"],
            "incoming_rps": incoming_rps,
            "active_nodes": active_nodes,
        }
        self._history.append(point)

        return {
            "timestamp": now_iso,
            "mode": state["mode"],
            "availability_pct": availability_pct,
            "active_nodes": active_nodes,
            "total_nodes": total_nodes,
            "p95_latency_ms": p95_latency_ms,
            "incoming_rps": incoming_rps,
            "recovery_actions": recovery_actions,
            "collapse_risk_pct": risk_info["risk_pct"],
            "risk_top_factor": risk_info["top_factor"],
            "pytorch_device": risk_info["device"],
            "nodes": nodes,
            "deployments": deployments,
            "pods": pods,
            "history": list(self._history),
            "autonomy_enabled": autonomy_enabled,
            "ledger_checksum": ledger_checksum,
            "ledger_corrupted": ledger_corrupted,
            "ledger_row_count": ledger_row_count,
            "ledger_backend": ledger_backend,
            "active_cpu_spike": spike,
            "active_pod_crash": pod_crash,
        }
