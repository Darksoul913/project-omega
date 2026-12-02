"""FastAPI REST + WebSocket Control Plane for Project OMEGA (omega-brain)."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from omega.api.schemas import (
    AutonomyRequest,
    CpuSpikeRequest,
    CrashPodRequest,
    HealthResponse,
    KillNodeRequest,
    MorpheusDeployRequest,
    MorpheusEvolveRequest,
    OracleApplyRequest,
    OracleSimulateRequest,
    SnapshotCreateRequest,
)
from omega.chronos.time_travel import ChronosEngine
from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient
from omega.core.telemetry import TelemetryCollector
from omega.morpheus.evolver import MorpheusEvolver
from omega.oracle.simulator import OracleSimulator
from omega.phoenix.chaos import ChaosEngine
from omega.phoenix.healer import AutonomousHealer
from omega.phoenix.predictor import FailurePredictor

logger = logging.getLogger("omega.api")


class OmegaRuntime:
    """Holds all live OMEGA engines, WebSocket subscribers, and background loops."""

    def __init__(self) -> None:
        self.event_bus = EventBus()
        self.k8s = K8sClient()
        self.predictor = FailurePredictor()
        self.chronos = ChronosEngine(self.k8s, self.event_bus)
        self.chaos = ChaosEngine(self.k8s, self.event_bus, chronos_engine=self.chronos)
        self.healer = AutonomousHealer(self.k8s, self.event_bus, self.predictor, self.chronos)
        self.oracle = OracleSimulator(self.k8s, self.event_bus)
        self.morpheus = MorpheusEvolver(self.k8s, self.oracle, self.event_bus)

        # Support optional extra kwargs on TelemetryCollector if provided by engines
        sig = inspect.signature(TelemetryCollector.__init__)
        tc_kwargs: dict[str, Any] = {}
        if "healer" in sig.parameters:
            tc_kwargs["healer"] = self.healer
        if "chronos_engine" in sig.parameters:
            tc_kwargs["chronos_engine"] = self.chronos
        elif "chronos" in sig.parameters:
            tc_kwargs["chronos"] = self.chronos
        self.telemetry = TelemetryCollector(self.k8s, self.event_bus, self.predictor, **tc_kwargs)

        self.latest_morpheus: dict[str, Any] | None = None
        self.latest_oracle: dict[str, Any] | None = None
        self.ws_clients: set[WebSocket] = set()
        self._telemetry_task: asyncio.Task[None] | None = None
        self._event_task: asyncio.Task[None] | None = None
        self._event_queue: asyncio.Queue[dict[str, Any]] | None = None

    def get_enriched_snapshot(self) -> dict[str, Any]:
        """Return telemetry snapshot enriched with live healer & ledger metadata."""
        snapshot = dict(self.telemetry.get_snapshot())
        snapshot["autonomy_enabled"] = bool(getattr(self.healer, "enabled", True))
        snapshot["recovery_actions"] = int(
            getattr(self.healer, "recovery_count", snapshot.get("recovery_actions", 0))
        )
        snapshot["recovery_history"] = list(getattr(self.healer, "history", []))
        try:
            ledger = self.chronos.get_ledger_state()
            snapshot["ledger_checksum"] = ledger.get("checksum", snapshot.get("ledger_checksum", ""))
            snapshot["ledger_row_count"] = ledger.get("row_count", snapshot.get("ledger_row_count", 0))
            snapshot["ledger_corrupted"] = bool(ledger.get("corrupted", snapshot.get("ledger_corrupted", False)))
            snapshot["ledger_backend"] = ledger.get("backend", snapshot.get("ledger_backend", "memory"))
        except Exception:
            pass
        return snapshot

    async def broadcast(self, payload: dict[str, Any]) -> None:
        """Broadcast a JSON message to all connected WebSocket clients."""
        if not self.ws_clients:
            return
        disconnected: list[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(payload)
            except Exception:
                disconnected.append(ws)
        for ws in disconnected:
            self.ws_clients.discard(ws)

    def _probe_live_workloads(self) -> None:
        """Send lightweight real probes through omega-gateway so Prometheus/Grafana stream live data."""
        if not getattr(self.k8s, "is_live", False):
            return
        try:
            import httpx

            gw = self.k8s._settings.GATEWAY_URL
            with httpx.Client(trust_env=False, timeout=1.0) as client:
                client.post(f"{gw}/compute", json={"iterations": 2500})
                client.get(f"{gw}/ledger/records")
        except Exception:
            pass

    async def _telemetry_loop(self) -> None:
        """Poll telemetry every 2 seconds, probe live workloads, run autonomous healing, and broadcast."""
        while True:
            try:
                await asyncio.to_thread(self._probe_live_workloads)
                snapshot = await asyncio.to_thread(self.get_enriched_snapshot)
                if getattr(self.healer, "enabled", False):
                    action = await asyncio.to_thread(self.healer.evaluate_and_heal, snapshot)
                    if action:
                        snapshot = await asyncio.to_thread(self.get_enriched_snapshot)
                await self.broadcast({"type": "telemetry", "data": snapshot})
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Telemetry loop error: %s", exc)
            await asyncio.sleep(2.0)

    async def _event_loop(self) -> None:
        """Forward EventBus events to all connected WebSocket clients."""
        self._event_queue = self.event_bus.subscribe()
        try:
            while True:
                evt = await self._event_queue.get()
                await self.broadcast({"type": "event", "data": evt})
        except asyncio.CancelledError:
            pass
        finally:
            if self._event_queue is not None:
                self.event_bus.unsubscribe(self._event_queue)
                self._event_queue = None

    async def start(self) -> None:
        """Take initial baseline snapshot and start background async tasks."""
        try:
            self.chronos.take_snapshot("Baseline Healthy")
        except Exception as exc:
            logger.warning("Failed to take initial baseline snapshot: %s", exc)

        self.event_bus.emit(
            "OMEGA",
            "OK",
            f"Control plane initialized in {self.k8s.mode} mode (PyTorch: {getattr(self.predictor, 'device', 'cpu')})",
        )
        self._event_task = asyncio.create_task(self._event_loop())
        self._telemetry_task = asyncio.create_task(self._telemetry_loop())

    async def stop(self) -> None:
        """Stop background async tasks gracefully."""
        for task in (self._telemetry_task, self._event_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._telemetry_task = None
        self._event_task = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime = OmegaRuntime()
    app.state.runtime = runtime
    await runtime.start()
    try:
        yield
    finally:
        await runtime.stop()


app = FastAPI(
    title="OMEGA // Autonomous Cloud Control Plane",
    version="1.0.0",
    description="REST + WebSocket control plane for PHOENIX, ORACLE, MORPHEUS, and CHRONOS.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_runtime() -> OmegaRuntime:
    runtime = getattr(app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="OMEGA runtime is not initialized")
    return runtime


# ---------------------------------------------------------------------------
# Health, State & Live WebSocket
# ---------------------------------------------------------------------------


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    rt = _get_runtime()
    snapshots = rt.chronos.list_snapshots()
    return HealthResponse(
        status="ok",
        service="omega-brain",
        mode=str(getattr(rt.k8s, "mode", "simulated")),
        pytorch_device=str(getattr(rt.predictor, "device", "cpu")),
        autonomy_enabled=bool(getattr(rt.healer, "enabled", True)),
        snapshots_count=len(snapshots),
    )


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    rt = _get_runtime()
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    events = rt.event_bus.recent(limit=80)
    snapshots = rt.chronos.list_snapshots()
    ledger = rt.chronos.get_ledger_state()
    return {
        "telemetry": snapshot,
        "events": events,
        "snapshots_count": len(snapshots),
        "snapshots": snapshots,
        "latest_morpheus": rt.latest_morpheus,
        "latest_oracle": rt.latest_oracle,
        "autonomy_enabled": bool(getattr(rt.healer, "enabled", True)),
        "recovery_history": list(getattr(rt.healer, "history", [])),
        "ledger": ledger,
    }


@app.websocket("/ws/telemetry")
async def ws_telemetry(websocket: WebSocket) -> None:
    rt = _get_runtime()
    await websocket.accept()
    rt.ws_clients.add(websocket)
    try:
        snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
        await websocket.send_json({"type": "telemetry", "data": snapshot})
        while True:
            # Keep connection alive; ignore client pings/messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        rt.ws_clients.discard(websocket)


# ---------------------------------------------------------------------------
# PHOENIX — Chaos Engineering & Autonomous Self-Healing
# ---------------------------------------------------------------------------


@app.post("/api/phoenix/chaos/kill-node")
async def phoenix_kill_node(req: KillNodeRequest) -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.defer_auto_heal(12.0)
    result = await asyncio.to_thread(rt.chaos.kill_node, req.node_name)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/chaos/crash-pod")
async def phoenix_crash_pod(req: CrashPodRequest) -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.defer_auto_heal(12.0)
    result = await asyncio.to_thread(rt.chaos.crash_pod, req.service)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/chaos/cpu-spike")
async def phoenix_cpu_spike(req: CpuSpikeRequest) -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.defer_auto_heal(12.0)
    result = await asyncio.to_thread(rt.chaos.inject_cpu_spike, req.service, req.duration_s)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/chaos/corrupt")
async def phoenix_corrupt() -> dict[str, Any]:
    rt = _get_runtime()
    # Give 60s so user can inspect Corrupted Ledger in CHRONOS & run Time-Travel Restore
    rt.healer.defer_auto_heal(60.0)
    result = await asyncio.to_thread(rt.chaos.corrupt_system)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/chaos/reset")
async def phoenix_reset() -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.clear_grace()
    result = await asyncio.to_thread(rt.chaos.recover_all_nodes)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/heal")
async def phoenix_heal() -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.clear_grace()
    result = await asyncio.to_thread(rt.healer.execute_recovery, "manual")
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


@app.post("/api/phoenix/deschedule")
async def phoenix_deschedule() -> dict[str, Any]:
    rt = _get_runtime()
    result = await asyncio.to_thread(rt.k8s.deschedule_rebalance, 2)
    if result.get("rebalanced"):
        rt.event_bus.emit(
            "PHOENIX",
            "OK",
            (
                f"Descheduler (LowNodeUtilization): evicted {len(result.get('evicted_pods', []))} pod(s) "
                f"from {', '.join(result.get('source_nodes', []))} -> "
                f"{', '.join(result.get('underutilized_nodes', []))}"
            ),
            meta=result,
        )
    else:
        rt.event_bus.emit(
            "PHOENIX",
            "INFO",
            f"Descheduler check: no eviction needed ({result.get('reason', 'balanced')})",
            meta=result,
        )
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {
        "ok": True,
        "result": result,
        "message": (
            f"Descheduler evicted {len(result.get('evicted_pods', []))} pod(s) onto {', '.join(result.get('underutilized_nodes', []))}"
            if result.get("rebalanced")
            else f"Cluster already balanced ({result.get('reason', 'no skew')})"
        ),
        "telemetry": snapshot,
    }


@app.post("/api/phoenix/autonomy")
async def phoenix_autonomy(req: AutonomyRequest) -> dict[str, Any]:
    rt = _get_runtime()
    rt.healer.enabled = req.enabled
    if req.enabled:
        rt.healer.clear_grace()
    state_label = "ENABLED" if req.enabled else "DISABLED"
    rt.event_bus.emit("PHOENIX", "INFO", f"Autonomous self-healing loop {state_label}")
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "enabled": rt.healer.enabled, "telemetry": snapshot}


# ---------------------------------------------------------------------------
# ORACLE — SimPy Digital Twin Forecasting
# ---------------------------------------------------------------------------


@app.post("/api/oracle/simulate")
async def oracle_simulate(req: OracleSimulateRequest) -> dict[str, Any]:
    rt = _get_runtime()
    result = await asyncio.to_thread(
        rt.oracle.simulate,
        req.target_rps,
        req.failed_nodes,
    )
    rt.latest_oracle = result
    return result


@app.post("/api/oracle/auto-predict")
async def oracle_auto_predict(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    rt = _get_runtime()
    surge_rps = int((payload or {}).get("target_rps") or 25000)
    surge_rps = max(100, min(100000, surge_rps))
    result = await asyncio.to_thread(rt.oracle.auto_predict, rt.predictor, surge_rps)
    rt.latest_oracle = result
    return result


@app.post("/api/oracle/apply-recommendation")
async def oracle_apply_recommendation(req: OracleApplyRequest) -> dict[str, Any]:
    rt = _get_runtime()
    spec = req.spec
    worker_replicas = int(spec.get("worker_replicas", 3))
    ledger_replicas = int(spec.get("ledger_replicas", 2))
    cpu_limit_m = int(spec.get("cpu_limit_m", 500))
    mem_limit_mb = int(spec.get("mem_limit_mb", 512))
    hpa_cpu_target = int(spec.get("hpa_cpu_target", 70))

    worker_res = await asyncio.to_thread(
        rt.k8s.patch_deployment,
        "compute-worker",
        worker_replicas,
        cpu_limit_m,
        mem_limit_mb,
        hpa_cpu_target,
    )
    ledger_res = await asyncio.to_thread(
        rt.k8s.patch_deployment,
        "stateful-ledger",
        ledger_replicas,
        cpu_limit_m,
        mem_limit_mb,
        hpa_cpu_target,
    )
    rt.event_bus.emit(
        "ORACLE",
        "OK",
        f"Applied recommended scaling: compute-worker={worker_replicas}, stateful-ledger={ledger_replicas}, cpu={cpu_limit_m}m",
        meta={"spec": spec},
    )
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {
        "ok": True,
        "applied": {
            "compute-worker": worker_res,
            "stateful-ledger": ledger_res,
        },
        "telemetry": snapshot,
    }


# ---------------------------------------------------------------------------
# MORPHEUS — DEAP Evolutionary Architecture
# ---------------------------------------------------------------------------


@app.post("/api/morpheus/evolve")
async def morpheus_evolve(req: MorpheusEvolveRequest) -> dict[str, Any]:
    rt = _get_runtime()
    result = await asyncio.to_thread(
        rt.morpheus.evolve,
        req.target_rps,
        req.generations,
        req.pop_size,
    )
    rt.latest_morpheus = result
    return result


@app.post("/api/morpheus/deploy")
async def morpheus_deploy(req: MorpheusDeployRequest) -> dict[str, Any]:
    rt = _get_runtime()
    result = await asyncio.to_thread(rt.morpheus.deploy_chromosome, req.chromosome)
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


# ---------------------------------------------------------------------------
# CHRONOS — Atomic Snapshots & Time-Travel Restore
# ---------------------------------------------------------------------------


@app.get("/api/chronos/snapshots")
async def chronos_list_snapshots() -> dict[str, Any]:
    rt = _get_runtime()
    snapshots = await asyncio.to_thread(rt.chronos.list_snapshots)
    ledger = await asyncio.to_thread(rt.chronos.get_ledger_state)
    return {
        "snapshots": snapshots,
        "count": len(snapshots),
        "ledger": ledger,
    }


@app.post("/api/chronos/snapshots")
async def chronos_create_snapshot(req: SnapshotCreateRequest) -> dict[str, Any]:
    rt = _get_runtime()
    snapshot = await asyncio.to_thread(rt.chronos.take_snapshot, req.label)
    return {"ok": True, "snapshot": snapshot}


@app.get("/api/chronos/diff")
async def chronos_diff(
    id_a: str = Query(..., description="First snapshot ID"),
    id_b: str = Query(..., description="Second snapshot ID"),
) -> dict[str, Any]:
    rt = _get_runtime()
    try:
        result = await asyncio.to_thread(rt.chronos.diff_snapshots, id_a, id_b)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(result, dict) and result.get("ok") is False and "not found" in str(result.get("error", "")).lower():
        raise HTTPException(status_code=404, detail=str(result.get("error", "Snapshot not found")))
    return result


@app.post("/api/chronos/restore/{snapshot_id}")
async def chronos_restore(snapshot_id: str) -> dict[str, Any]:
    rt = _get_runtime()
    try:
        result = await asyncio.to_thread(rt.chronos.restore_snapshot, snapshot_id)
    except (KeyError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(result, dict) and result.get("ok") is False and "not found" in str(result.get("error", "")).lower():
        raise HTTPException(status_code=404, detail=str(result.get("error", "Snapshot not found")))
    snapshot = await asyncio.to_thread(rt.get_enriched_snapshot)
    await rt.broadcast({"type": "telemetry", "data": snapshot})
    return {"ok": True, "result": result, "telemetry": snapshot}


if __name__ == "__main__":
    uvicorn.run("omega.api.main:app", host="0.0.0.0", port=8000, reload=False)
