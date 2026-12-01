"""ORACLE Simulator — forecasts cluster behavior under traffic spikes and node failures."""

from __future__ import annotations

from typing import Any

from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient
from omega.oracle.twin import DigitalTwin


class OracleSimulator:
    """High-level interface to the SimPy Digital Twin backed by live cluster state."""

    def __init__(self, k8s_client: K8sClient, event_bus: EventBus) -> None:
        self.k8s = k8s_client
        self.event_bus = event_bus
        self.twin = DigitalTwin(seed=42)

    def _current_spec_and_nodes(
        self, overrides: dict[str, Any] | None = None
    ) -> tuple[list[str], dict[str, int]]:
        state = self.k8s.get_cluster_state()
        nodes = [n["name"] for n in state["nodes"]] or [
            "omega-worker-1",
            "omega-worker-2",
            "omega-worker-3",
        ]
        compute = state["deployments"].get("compute-worker", {})
        ledger = state["deployments"].get("stateful-ledger", {})

        spec = {
            "worker_replicas": int(compute.get("replicas", 3)),
            "ledger_replicas": int(ledger.get("replicas", 2)),
            "cpu_limit_m": int(compute.get("cpu_limit_m", 500)),
            "mem_limit_mb": int(compute.get("mem_limit_mb", 256)),
            "hpa_cpu_target": int(compute.get("hpa_cpu_target", 70)),
        }
        if overrides:
            for k in spec:
                if k in overrides and overrides[k] is not None:
                    spec[k] = int(overrides[k])
        return nodes, spec

    def evaluate_spec(
        self,
        target_rps: int,
        spec: dict[str, Any],
        failed_nodes: list[str] | None = None,
        sample_requests: int = 80,
    ) -> dict[str, Any]:
        """Fast single-point Digital Twin evaluation (used by MORPHEUS GA)."""
        nodes, merged_spec = self._current_spec_and_nodes(overrides=spec)
        return self.twin.run(
            target_rps=target_rps,
            nodes=nodes,
            failed_nodes=failed_nodes or [],
            worker_replicas=merged_spec["worker_replicas"],
            ledger_replicas=merged_spec["ledger_replicas"],
            cpu_limit_m=merged_spec["cpu_limit_m"],
            mem_limit_mb=merged_spec["mem_limit_mb"],
            hpa_cpu_target=merged_spec["hpa_cpu_target"],
            sample_requests=sample_requests,
        )

    def simulate(
        self,
        target_rps: int,
        failed_nodes: list[str] | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Simulate `target_rps` with optional `failed_nodes` and deployment `overrides`."""
        failed = list(failed_nodes or [])
        target_rps = max(100, int(target_rps))
        nodes, spec = self._current_spec_and_nodes(overrides=overrides)

        # Main target simulation
        result = self.twin.run(
            target_rps=target_rps,
            nodes=nodes,
            failed_nodes=failed,
            worker_replicas=spec["worker_replicas"],
            ledger_replicas=spec["ledger_replicas"],
            cpu_limit_m=spec["cpu_limit_m"],
            mem_limit_mb=spec["mem_limit_mb"],
            hpa_cpu_target=spec["hpa_cpu_target"],
            sample_requests=140,
        )

        # Build latency curve across RPS sweep (baseline healthy vs scenario)
        max_sweep = max(target_rps, 5000)
        sweep_points = sorted(
            set(
                [
                    100,
                    int(max_sweep * 0.15),
                    int(max_sweep * 0.30),
                    int(max_sweep * 0.50),
                    int(max_sweep * 0.70),
                    int(max_sweep * 0.85),
                    target_rps,
                    max_sweep,
                ]
            )
        )
        latency_series: list[dict[str, Any]] = []
        for rps in sweep_points:
            if rps <= 0:
                continue
            scenario_pt = self.twin.run(
                target_rps=rps,
                nodes=nodes,
                failed_nodes=failed,
                worker_replicas=spec["worker_replicas"],
                ledger_replicas=spec["ledger_replicas"],
                cpu_limit_m=spec["cpu_limit_m"],
                mem_limit_mb=spec["mem_limit_mb"],
                hpa_cpu_target=spec["hpa_cpu_target"],
                sample_requests=80,
            )
            baseline_pt = self.twin.run(
                target_rps=rps,
                nodes=nodes,
                failed_nodes=[],
                worker_replicas=spec["worker_replicas"],
                ledger_replicas=spec["ledger_replicas"],
                cpu_limit_m=spec["cpu_limit_m"],
                mem_limit_mb=spec["mem_limit_mb"],
                hpa_cpu_target=spec["hpa_cpu_target"],
                sample_requests=80,
            )
            latency_series.append(
                {
                    "rps": rps,
                    "p95_ms": scenario_pt["predicted_p95_ms"],
                    "baseline_p95_ms": baseline_pt["predicted_p95_ms"],
                }
            )

        active_count = max(1, len([n for n in nodes if n not in set(failed)]))
        recommended_spec = self.twin.recommend_spec(
            target_rps=target_rps, active_node_count=active_count
        )

        output = {
            "target_rps": target_rps,
            "failed_nodes": failed,
            "predicted_p95_ms": result["predicted_p95_ms"],
            "predicted_availability_pct": result["predicted_availability_pct"],
            "queue_depth": result["queue_depth"],
            "bottleneck_node": result["bottleneck_node"],
            "sla_breach": result["sla_breach"],
            "latency_series": latency_series,
            "recommended_spec": recommended_spec,
        }

        level = "WARN" if output["sla_breach"] else "OK"
        self.event_bus.emit(
            "ORACLE",
            level,
            (
                f"Digital Twin @ {target_rps:,} RPS"
                f"{f' (failed: {failed})' if failed else ''}: "
                f"p95={output['predicted_p95_ms']}ms, avail={output['predicted_availability_pct']}%, "
                f"SLA breach={output['sla_breach']}"
            ),
            meta={"target_rps": target_rps, "sla_breach": output["sla_breach"]},
        )
        return output
