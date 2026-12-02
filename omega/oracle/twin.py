"""SimPy Discrete-Event Digital Twin of the Project OMEGA Kubernetes cluster."""

from __future__ import annotations

import math
import random
from typing import Any

import numpy as np
import simpy


class DigitalTwin:
    """Discrete-event simulation of OMEGA worker nodes, pod pools, and request queues."""

    NODE_CPU_CAPACITY_M = 4000  # 4 vCPU per worker node
    SLA_P95_MS = 150.0

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed

    def run(
        self,
        target_rps: int,
        nodes: list[str],
        failed_nodes: list[str] | None = None,
        worker_replicas: int = 3,
        ledger_replicas: int = 2,
        cpu_limit_m: int = 500,
        mem_limit_mb: int = 256,
        hpa_cpu_target: int = 70,
        sample_requests: int = 120,
    ) -> dict[str, Any]:
        """Run a SimPy discrete-event simulation and return latency, queue, and availability KPIs."""
        # Common Random Numbers: seed depends only on RPS so baseline vs failure comparisons are fair
        rng = random.Random(self.seed + int(target_rps) * 31)
        failed_set = set(failed_nodes or [])
        active_nodes = [n for n in nodes if n not in failed_set]

        if not active_nodes:
            return {
                "predicted_p95_ms": 2500.0,
                "predicted_availability_pct": 0.0,
                "queue_depth": int(target_rps),
                "bottleneck_node": "none (all nodes failed)",
                "sla_breach": True,
                "avg_utilization": 1.0,
            }

        target_rps = max(1, int(target_rps))
        worker_replicas = max(1, int(worker_replicas))
        ledger_replicas = max(1, int(ledger_replicas))
        cpu_limit_m = max(100, int(cpu_limit_m))
        mem_limit_mb = max(64, int(mem_limit_mb))
        hpa_cpu_target = max(35, min(90, int(hpa_cpu_target)))

        # Distribute worker pods across active nodes
        pods_per_node: dict[str, int] = {n: 0 for n in active_nodes}
        for i in range(worker_replicas):
            pods_per_node[active_nodes[i % len(active_nodes)]] += 1

        # Effective throughput capacity per node (in RPS)
        # Losing worker nodes reduces fault-domain parallelism and introduces shared-core contention
        hpa_headroom = 1.0 + max(0.0, (70 - hpa_cpu_target) * 0.004)
        mem_factor = 1.0 if mem_limit_mb >= 256 else 0.85
        node_health_ratio = len(active_nodes) / max(1, len(nodes))
        contention_factor = node_health_ratio ** 0.75
        node_capacity_rps: dict[str, float] = {}
        for n in active_nodes:
            pod_cnt = max(1, pods_per_node[n])
            allocated_cpu_m = min(self.NODE_CPU_CAPACITY_M, pod_cnt * cpu_limit_m)
            node_capacity_rps[n] = (
                (allocated_cpu_m / 500.0) * 2200.0 * hpa_headroom * mem_factor * contention_factor
            )

        total_worker_cap = sum(node_capacity_rps.values())
        ledger_cap_rps = ledger_replicas * 3800.0 * (cpu_limit_m / 500.0) ** 0.5 * contention_factor
        effective_cluster_cap = min(total_worker_cap, ledger_cap_rps * 1.45)

        # Build SimPy discrete-event environment
        env = simpy.Environment()
        # Concurrency slots per node proportional to allocated pods
        node_resources: dict[str, simpy.Resource] = {
            n: simpy.Resource(env, capacity=max(1, pods_per_node[n] * 2))
            for n in active_nodes
        }
        node_peak_queue: dict[str, int] = {n: 0 for n in active_nodes}
        node_wait_totals: dict[str, float] = {n: 0.0 for n in active_nodes}

        latencies_ms: list[float] = []
        dropped = 0

        # Scale inter-arrival & service times into SimPy time units (ms)
        rho = target_rps / max(1.0, effective_cluster_cap)
        total_slots = sum(r.capacity for r in node_resources.values())

        # Base service time per request in ms (compute + ledger roundtrip + failover rerouting overhead)
        compute_base_ms = 11.0 * (500.0 / cpu_limit_m) ** 0.35
        ledger_base_ms = 6.0 + (4.0 / max(1, ledger_replicas))
        failover_overhead_ms = len(failed_set) * 14.0
        mean_service_ms = (compute_base_ms + ledger_base_ms) / max(0.45, contention_factor) + failover_overhead_ms

        # Set inter-arrival time so simulated utilization matches cluster rho
        inter_arrival_ms = mean_service_ms / max(0.05, rho * total_slots)

        def handle_request(req_id: int, chosen_node: str) -> Any:
            nonlocal dropped
            res = node_resources[chosen_node]
            q_len = len(res.queue)
            if q_len > node_peak_queue[chosen_node]:
                node_peak_queue[chosen_node] = q_len

            arrival = env.now
            with res.request() as req:
                yield req
                wait = env.now - arrival
                node_wait_totals[chosen_node] += wait

                # Service time jitter + contention penalty when memory is tight
                svc = rng.expovariate(1.0 / mean_service_ms)
                svc = min(svc, mean_service_ms * 4.5)
                yield env.timeout(svc)

                total_ms = wait + svc
                # Add network / gateway overhead
                total_ms += rng.uniform(2.0, 5.5)
                latencies_ms.append(total_ms)
                if total_ms > 1200.0:
                    dropped += 1

        def arrival_generator() -> Any:
            # Slight deterministic traffic imbalance across nodes so bottleneck node is realistic
            weights = [1.0 + (0.12 if i == 0 else 0.0) for i in range(len(active_nodes))]
            for i in range(sample_requests):
                chosen = rng.choices(active_nodes, weights=weights, k=1)[0]
                env.process(handle_request(i, chosen))
                yield env.timeout(rng.expovariate(1.0 / max(0.05, inter_arrival_ms)))

        env.process(arrival_generator())
        env.run()

        if not latencies_ms:
            p95_ms = 1500.0
        else:
            p95_ms = float(np.percentile(latencies_ms, 95))

        # When overloaded (rho > 1.0), finite sample window underestimates steady-state queue tail;
        # blend in M/M/c overload amplification so extreme spikes (25k-100k RPS) are physically accurate.
        if rho > 0.95:
            overload_penalty = (rho - 0.95) * 185.0 * (1.0 + 0.25 * len(failed_set))
            p95_ms += overload_penalty

        p95_ms = round(min(3000.0, max(10.0, p95_ms)), 1)

        # Bottleneck node is the one with highest combined wait + peak queue
        bottleneck_node = max(
            active_nodes,
            key=lambda n: (node_wait_totals[n] + node_peak_queue[n] * 15.0, -node_capacity_rps[n]),
        )

        # Scaled real-world queue depth estimate
        sim_peak_q = max(node_peak_queue.values()) if node_peak_queue else 0
        est_queue_depth = int(
            sim_peak_q + max(0.0, (target_rps - effective_cluster_cap) * 0.04)
        )

        drop_ratio = dropped / max(1, sample_requests)
        overload_err = max(0.0, (rho - 1.05) * 0.14)
        avail_pct = round(
            max(0.0, min(100.0, (1.0 - min(0.98, drop_ratio + overload_err)) * 100.0)),
            2,
        )

        sla_breach = bool(p95_ms > self.SLA_P95_MS or avail_pct < 99.0)

        return {
            "predicted_p95_ms": p95_ms,
            "predicted_availability_pct": avail_pct,
            "queue_depth": est_queue_depth,
            "bottleneck_node": bottleneck_node,
            "sla_breach": sla_breach,
            "avg_utilization": round(min(2.5, rho), 3),
        }

    @staticmethod
    def recommend_spec(target_rps: int, active_node_count: int = 3) -> dict[str, int]:
        """Compute a recommended Kubernetes deployment spec to keep p95 under SLA."""
        active_node_count = max(1, active_node_count)
        # Target utilization ~0.60 to keep p95 well below 150ms
        required_units = max(1.0, target_rps / 1600.0)
        worker_replicas = int(max(3, min(12, math.ceil(required_units * 0.6))))
        cpu_limit_m = int(
            max(350, min(1500, math.ceil((required_units / worker_replicas) * 550 / 50) * 50))
        )
        ledger_replicas = int(max(2, min(6, math.ceil(target_rps / 9000.0))))
        mem_limit_mb = 512 if target_rps >= 15000 else 256
        hpa_cpu_target = 55 if target_rps >= 20000 else 65

        return {
            "worker_replicas": worker_replicas,
            "ledger_replicas": ledger_replicas,
            "cpu_limit_m": cpu_limit_m,
            "mem_limit_mb": mem_limit_mb,
            "hpa_cpu_target": hpa_cpu_target,
        }
