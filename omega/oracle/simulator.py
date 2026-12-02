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
            scenario_p95 = scenario_pt["predicted_p95_ms"]
            baseline_p95 = baseline_pt["predicted_p95_ms"]
            # Node failures can never outperform a healthy baseline at identical RPS
            if failed and scenario_p95 < baseline_p95:
                scenario_p95 = round(baseline_p95 + len(failed) * 10.5, 1)
            latency_series.append(
                {
                    "rps": rps,
                    "p95_ms": scenario_p95,
                    "baseline_p95_ms": baseline_p95,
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
            "current_spec": spec,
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

    def auto_predict(
        self,
        predictor: Any | None = None,
        surge_rps: int = 25000,
    ) -> dict[str, Any]:
        """Automatically score all live worker nodes to identify the highest-risk node,
        then simulate its failure under a traffic surge inside the SimPy Digital Twin."""
        state = self.k8s.get_cluster_state()
        nodes = state.get("nodes", [])
        if not nodes:
            return self.simulate(target_rps=surge_rps, failed_nodes=[])

        all_pods = state.get("pods", [])
        total_pods_cluster = max(1, sum(len(n.get("pods", [])) for n in nodes))
        compute_dep = state.get("deployments", {}).get("compute-worker", {})
        cpu_limit_m = max(100, int(compute_dep.get("cpu_limit_m", 500)))

        node_scores: list[dict[str, Any]] = []
        for n in nodes:
            base_cpu = float(n.get("cpu_pct", 20.0))
            base_mem = float(n.get("mem_pct", 25.0))
            pod_names = n.get("pods", [])
            pod_cnt = len(pod_names)
            is_cordoned = not n.get("schedulable", True) or n.get("status") == "Cordoned"

            # Project node load under `surge_rps` proportional to its workload pod share
            workload_pods = sum(
                1 for p in pod_names if "compute" in str(p) or "ledger" in str(p)
            )
            traffic_share = (workload_pods + 0.35 * pod_cnt) / max(1.0, total_pods_cluster)
            node_rps = surge_rps * traffic_share
            node_cap_rps = max(1200.0, max(1, workload_pods) * (cpu_limit_m / 500.0) * 2400.0)
            load_ratio = node_rps / node_cap_rps

            proj_cpu = min(99.0, base_cpu + load_ratio * 24.0)
            proj_mem = min(97.0, base_mem + load_ratio * 11.0)
            proj_latency_ms = min(
                1800.0,
                22.0 + pod_cnt * 6.0 + (load_ratio ** 1.4) * 95.0,
            )
            proj_err = min(
                0.75,
                (0.08 if is_cordoned else 0.002) + max(0.0, load_ratio - 0.85) * 0.14,
            )

            if predictor is not None:
                pred = predictor.predict_risk(
                    cpu_pct=proj_cpu,
                    mem_pct=proj_mem,
                    latency_ms=proj_latency_ms,
                    error_rate=proj_err,
                    unhealthy_nodes=1 if is_cordoned else 0,
                )
                score = float(pred.get("risk_pct", 0.0))
                top_factor = str(pred.get("top_factor", "CPU Saturation"))
            else:
                score = round(min(99.0, proj_cpu * 0.65 + proj_mem * 0.25 + pod_cnt * 3.5), 1)
                top_factor = "CPU Saturation"

            composite = score + workload_pods * 1.8 + pod_cnt * 0.8 + proj_cpu * 0.1
            node_scores.append(
                {
                    "node": n["name"],
                    "risk_pct": round(score, 1),
                    "cpu_pct": round(proj_cpu, 1),
                    "mem_pct": round(proj_mem, 1),
                    "pod_count": pod_cnt,
                    "status": n.get("status", "Ready"),
                    "top_factor": top_factor,
                    "_composite": composite,
                }
            )

        node_scores.sort(key=lambda item: -item["_composite"])
        target = node_scores[0]
        predicted_node = target["node"]
        reason = (
            f"Projected @ {surge_rps:,} RPS: {target['cpu_pct']}% CPU, {target['mem_pct']}% RAM, "
            f"{target['pod_count']} pods · {target['top_factor']}"
        )

        # Clean internal sort key before returning
        clean_scores = [{k: v for k, v in s.items() if k != "_composite"} for s in node_scores]

        sim = self.simulate(target_rps=surge_rps, failed_nodes=[predicted_node])
        sim["auto_prediction"] = {
            "predicted_failing_node": predicted_node,
            "node_risk_pct": target["risk_pct"],
            "reason": reason,
            "surge_rps": surge_rps,
            "node_scores": clean_scores,
        }

        self.event_bus.emit(
            "ORACLE",
            "WARN" if sim["sla_breach"] else "OK",
            (
                f"Auto-Predict flagged {predicted_node} (risk {target['risk_pct']}%) as most vulnerable -> "
                f"failover @ {surge_rps:,} RPS yields p95={sim['predicted_p95_ms']}ms"
            ),
            meta={"predicted_node": predicted_node, "risk_pct": target["risk_pct"]},
        )
        return sim
