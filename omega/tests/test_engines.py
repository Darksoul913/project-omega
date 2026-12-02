"""Unit & integration tests for all Project OMEGA core engines."""

from __future__ import annotations

import pytest

from omega.chronos.time_travel import ChronosEngine
from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient
from omega.core.telemetry import TelemetryCollector
from omega.morpheus.evolver import MorpheusEvolver
from omega.oracle.simulator import OracleSimulator
from omega.phoenix.chaos import ChaosEngine
from omega.phoenix.healer import AutonomousHealer
from omega.phoenix.predictor import FailurePredictor


@pytest.fixture(scope="module")
def predictor() -> FailurePredictor:
    return FailurePredictor()


def test_failure_predictor_inference_and_escalation(predictor: FailurePredictor) -> None:
    healthy = predictor.predict_risk(
        cpu_pct=22.0,
        mem_pct=35.0,
        latency_ms=18.0,
        error_rate=0.0,
        unhealthy_nodes=0,
    )
    degraded = predictor.predict_risk(
        cpu_pct=94.0,
        mem_pct=91.0,
        latency_ms=420.0,
        error_rate=0.25,
        unhealthy_nodes=2,
    )

    assert "risk_pct" in healthy and "top_factor" in healthy and "device" in healthy
    assert 0.0 <= healthy["risk_pct"] <= 100.0
    assert 0.0 <= degraded["risk_pct"] <= 100.0
    assert degraded["risk_pct"] > healthy["risk_pct"], (
        f"Expected degraded risk ({degraded['risk_pct']}) > healthy risk ({healthy['risk_pct']})"
    )
    assert degraded["risk_pct"] >= 50.0
    assert healthy["device"] in {"mps", "cpu", "cuda"}


def test_oracle_simulator_spike_forecasting() -> None:
    bus = EventBus()
    k8s = K8sClient()
    oracle = OracleSimulator(k8s, bus)

    low_load = oracle.simulate(target_rps=100, failed_nodes=[])
    high_load = oracle.simulate(target_rps=50000, failed_nodes=["omega-worker-2"])

    for result in (low_load, high_load):
        assert "predicted_p95_ms" in result
        assert "predicted_availability_pct" in result
        assert "queue_depth" in result
        assert "bottleneck_node" in result
        assert "sla_breach" in result
        assert "latency_series" in result and len(result["latency_series"]) > 0
        assert "recommended_spec" in result
        spec = result["recommended_spec"]
        for key in ("worker_replicas", "ledger_replicas", "cpu_limit_m", "mem_limit_mb", "hpa_cpu_target"):
            assert key in spec

    assert high_load["predicted_p95_ms"] > low_load["predicted_p95_ms"]
    assert high_load["sla_breach"] is True


def test_oracle_auto_predict(predictor: FailurePredictor) -> None:
    bus = EventBus()
    k8s = K8sClient(force_simulated=True)
    oracle = OracleSimulator(k8s, bus)

    res = oracle.auto_predict(predictor=predictor, surge_rps=25000)
    assert "auto_prediction" in res
    ap = res["auto_prediction"]
    assert ap["predicted_failing_node"] in {"omega-worker-1", "omega-worker-2", "omega-worker-3"}
    assert len(ap["node_scores"]) == 3
    assert "current_spec" in res and "recommended_spec" in res


def test_morpheus_evolver_multi_generation_convergence() -> None:
    bus = EventBus()
    k8s = K8sClient()
    oracle = OracleSimulator(k8s, bus)
    morpheus = MorpheusEvolver(k8s, oracle, bus)

    result = morpheus.evolve(target_rps=25000, generations=5, pop_size=10)

    assert "generations" in result and len(result["generations"]) == 6
    assert result["generations"][0]["generation"] == 0
    assert result["generations"][-1]["generation"] == 5
    assert "baseline" in result
    assert "winner" in result

    winner = result["winner"]
    for key in (
        "worker_replicas",
        "ledger_replicas",
        "cpu_limit_m",
        "mem_limit_mb",
        "hpa_cpu_target",
        "predicted_p95_ms",
        "cost_index",
        "latency_improvement_pct",
    ):
        assert key in winner

    # Fitness should be non-decreasing across generations (elitism / hall-of-fame or best tracking)
    first_best = result["generations"][0]["best_fitness"]
    last_best = result["generations"][-1]["best_fitness"]
    assert last_best >= first_best - 1e-6

    deploy_res = morpheus.deploy_chromosome(winner)
    assert deploy_res is not None
    state = k8s.get_cluster_state()
    assert state["deployments"]["compute-worker"]["replicas"] == int(winner["worker_replicas"])


def test_chronos_snapshot_corrupt_diff_restore() -> None:
    bus = EventBus()
    k8s = K8sClient()
    chronos = ChronosEngine(k8s, bus)

    baseline_ledger = chronos.get_ledger_state()
    snap_a = chronos.take_snapshot("Clean Baseline")
    assert snap_a["id"]
    assert snap_a["label"] == "Clean Baseline"

    # Corrupt ledger and degrade deployment
    corrupt_res = chronos.corrupt_ledger()
    assert corrupt_res is not None
    k8s.patch_deployment("compute-worker", replicas=1, cpu_limit_m=200, mem_limit_mb=256, hpa_cpu_target=80)

    corrupted_ledger = chronos.get_ledger_state()
    assert corrupted_ledger["checksum"] != baseline_ledger["checksum"] or (
        corrupted_ledger["row_count"] != baseline_ledger["row_count"]
    )

    snap_b = chronos.take_snapshot("After Corruption")
    assert snap_b["id"] != snap_a["id"]

    diff = chronos.diff_snapshots(snap_a["id"], snap_b["id"])
    assert diff is not None

    restore_res = chronos.restore_snapshot(snap_a["id"])
    assert restore_res is not None

    restored_ledger = chronos.get_ledger_state()
    assert restored_ledger["checksum"] == baseline_ledger["checksum"]
    assert restored_ledger["row_count"] == baseline_ledger["row_count"]


def test_phoenix_chaos_and_autonomous_healer(predictor: FailurePredictor) -> None:
    bus = EventBus()
    k8s = K8sClient()
    chronos = ChronosEngine(k8s, bus)
    chronos.take_snapshot("Pre-Chaos Healthy")
    chaos = ChaosEngine(k8s, bus, chronos_engine=chronos)
    healer = AutonomousHealer(k8s, bus, predictor, chronos)
    telemetry = TelemetryCollector(k8s, bus, predictor)

    # Kill a worker node
    kill_res = chaos.kill_node("omega-worker-2")
    assert kill_res is not None

    state_after_kill = k8s.get_cluster_state()
    node_map = {n["name"]: n for n in state_after_kill["nodes"]}
    assert node_map["omega-worker-2"]["schedulable"] is False or node_map["omega-worker-2"]["status"] != "Ready"

    snap_degraded = telemetry.get_snapshot()
    assert snap_degraded["active_nodes"] < snap_degraded["total_nodes"]

    # Execute autonomous recovery
    before_count = healer.recovery_count
    recovery = healer.execute_recovery(reason="test_node_drain")
    assert recovery is not None
    assert healer.recovery_count >= before_count + 1
    assert len(healer.history) >= 1

    # Reset all nodes back to healthy
    chaos.recover_all_nodes()
    state_after_reset = k8s.get_cluster_state()
    assert all(n["schedulable"] is True for n in state_after_reset["nodes"])


def test_phoenix_descheduler_rebalances_empty_node() -> None:
    k8s = K8sClient(force_simulated=True)
    for pod in k8s._sim_pods:
        if pod["node"] == "omega-worker-2":
            pod["node"] = "omega-worker-1"

    before = {n["name"]: len(n["pods"]) for n in k8s.get_cluster_state()["nodes"]}
    assert before["omega-worker-2"] == 0

    res = k8s.deschedule_rebalance(max_evictions=2)
    assert res["ok"] is True
    assert res["rebalanced"] is True
    assert len(res["evicted_pods"]) >= 1
    assert "omega-worker-2" in res["underutilized_nodes"]

    after = {n["name"]: len(n["pods"]) for n in k8s.get_cluster_state()["nodes"]}
    assert after["omega-worker-2"] >= 1
