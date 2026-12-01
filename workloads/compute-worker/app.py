"""Project OMEGA — Stateless Compute Worker Microservice (Port 8001).

Exposes configurable CPU compute, Prometheus telemetry, and controlled chaos
fault-injection endpoints (CPU stress & hard pod crash) for PHOENIX & MORPHEUS.
"""

from __future__ import annotations

import hashlib
import math
import os
import threading
import time
from typing import Optional

from fastapi import FastAPI, Response
from pydantic import BaseModel, Field

try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        CollectorRegistry,
        Counter,
        Gauge,
        Histogram,
        generate_latest,
    )

    _HAS_PROM = True
except ImportError:  # pragma: no cover - fallback when running tests without prometheus-client
    _HAS_PROM = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

app = FastAPI(title="OMEGA Compute Worker", version="1.0.0")

if _HAS_PROM:
    # Dedicated registry avoids metric name collisions during in-process unit tests
    REGISTRY = CollectorRegistry()

    REQUEST_COUNT = Counter(
        "omega_compute_requests_total",
        "Total HTTP requests handled by compute-worker",
        ["endpoint", "status"],
        registry=REGISTRY,
    )
    REQUEST_LATENCY = Histogram(
        "omega_compute_request_duration_seconds",
        "Request duration in seconds for compute-worker",
        ["endpoint"],
        buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
        registry=REGISTRY,
    )
    CPU_STRESS_ACTIVE = Gauge(
        "omega_compute_cpu_stress_active",
        "1 when artificial CPU stress fault is active, else 0",
        registry=REGISTRY,
    )

    def _render_metrics() -> bytes:
        return generate_latest(REGISTRY)

else:  # pragma: no cover - minimal Prometheus text exposition fallback
    class _FallbackCounter:
        def __init__(self, name: str) -> None:
            self.name = name
            self.values: dict[tuple[tuple[str, str], ...], float] = {}

        def labels(self, **kwargs: str) -> "_FallbackCounter":
            key = tuple(sorted(kwargs.items()))
            self._cur = key
            return self

        def inc(self, amount: float = 1.0) -> None:
            self.values[self._cur] = self.values.get(self._cur, 0.0) + amount

    class _FallbackHistogram:
        def __init__(self, name: str) -> None:
            self.name = name
            self.counts: dict[tuple[tuple[str, str], ...], int] = {}
            self.sums: dict[tuple[tuple[str, str], ...], float] = {}

        def labels(self, **kwargs: str) -> "_FallbackHistogram":
            self._cur = tuple(sorted(kwargs.items()))
            return self

        def observe(self, value: float) -> None:
            self.counts[self._cur] = self.counts.get(self._cur, 0) + 1
            self.sums[self._cur] = self.sums.get(self._cur, 0.0) + value

    class _FallbackGauge:
        def __init__(self, name: str) -> None:
            self.name = name
            self.value = 0.0

        def set(self, value: float) -> None:
            self.value = float(value)

    REQUEST_COUNT = _FallbackCounter("omega_compute_requests_total")  # type: ignore[assignment]
    REQUEST_LATENCY = _FallbackHistogram("omega_compute_request_duration_seconds")  # type: ignore[assignment]
    CPU_STRESS_ACTIVE = _FallbackGauge("omega_compute_cpu_stress_active")  # type: ignore[assignment]

    def _render_metrics() -> bytes:
        lines = [
            "# TYPE omega_compute_requests_total counter",
            *[
                f'omega_compute_requests_total{{{",".join(f"{k}=\"{v}\"" for k, v in kvs)}}} {val}'
                for kvs, val in REQUEST_COUNT.values.items()
            ],
            "# TYPE omega_compute_request_duration_seconds histogram",
            *[
                f'omega_compute_request_duration_seconds_count{{{",".join(f"{k}=\"{v}\"" for k, v in kvs)}}} {cnt}'
                for kvs, cnt in REQUEST_LATENCY.counts.items()
            ],
            "# TYPE omega_compute_cpu_stress_active gauge",
            f"omega_compute_cpu_stress_active {CPU_STRESS_ACTIVE.value}",
        ]
        return ("\n".join(lines) + "\n").encode("utf-8")

_stress_lock = threading.Lock()
_active_stress_threads = 0


class ComputeRequest(BaseModel):
    iterations: int = Field(default=25000, ge=1, le=2_000_000)
    payload: str = Field(default="omega-task")


class CpuStressRequest(BaseModel):
    duration_s: float = Field(default=10.0, gt=0.0, le=120.0)
    workers: int = Field(default=1, ge=1, le=4)


def _burn_cpu(duration_s: float) -> None:
    global _active_stress_threads
    with _stress_lock:
        _active_stress_threads += 1
        CPU_STRESS_ACTIVE.set(1)
    try:
        deadline = time.monotonic() + duration_s
        acc = 0.0
        while time.monotonic() < deadline:
            acc += math.sqrt(12345.6789) * math.sin(acc + 1.0)
    finally:
        with _stress_lock:
            _active_stress_threads = max(0, _active_stress_threads - 1)
            CPU_STRESS_ACTIVE.set(1 if _active_stress_threads > 0 else 0)


@app.get("/health")
def health() -> dict:
    start = time.perf_counter()
    res = {
        "status": "ok",
        "service": "compute-worker",
        "pod": os.getenv("HOSTNAME", "local"),
        "node": os.getenv("NODE_NAME", "local"),
        "cpu_stress_active": _active_stress_threads > 0,
    }
    REQUEST_COUNT.labels(endpoint="/health", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/health").observe(time.perf_counter() - start)
    return res


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=_render_metrics(), media_type=CONTENT_TYPE_LATEST)


@app.post("/compute")
def compute(req: Optional[ComputeRequest] = None) -> dict:
    start = time.perf_counter()
    body = req or ComputeRequest()

    acc = 0.0
    for i in range(1, body.iterations + 1):
        acc += math.sqrt(i) * 0.0001
    digest = hashlib.sha256(f"{body.payload}:{body.iterations}:{acc:.6f}".encode()).hexdigest()

    elapsed = time.perf_counter() - start
    REQUEST_COUNT.labels(endpoint="/compute", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/compute").observe(elapsed)

    return {
        "status": "ok",
        "iterations": body.iterations,
        "duration_ms": round(elapsed * 1000, 3),
        "digest": digest[:16],
        "pod": os.getenv("HOSTNAME", "local"),
        "node": os.getenv("NODE_NAME", "local"),
    }


@app.post("/fault/cpu-stress")
def fault_cpu_stress(req: Optional[CpuStressRequest] = None) -> dict:
    start = time.perf_counter()
    body = req or CpuStressRequest()

    for _ in range(body.workers):
        t = threading.Thread(target=_burn_cpu, args=(body.duration_s,), daemon=True)
        t.start()

    REQUEST_COUNT.labels(endpoint="/fault/cpu-stress", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/fault/cpu-stress").observe(time.perf_counter() - start)

    return {
        "status": "stress_started",
        "duration_s": body.duration_s,
        "workers": body.workers,
        "pod": os.getenv("HOSTNAME", "local"),
    }


@app.post("/fault/crash")
def fault_crash() -> dict:
    REQUEST_COUNT.labels(endpoint="/fault/crash", status="500").inc()
    os._exit(1)
    return {"status": "crashing", "exit_code": 1}
