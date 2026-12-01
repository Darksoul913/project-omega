"""Unit tests for Project OMEGA compute-worker workload."""

from __future__ import annotations

import importlib.util
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

_APP_PATH = Path(__file__).resolve().parent / "app.py"
_SPEC = importlib.util.spec_from_file_location("omega_compute_worker_app", _APP_PATH)
assert _SPEC and _SPEC.loader
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

client = TestClient(_MOD.app)


def test_health() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "compute-worker"


def test_compute_default_and_custom() -> None:
    resp = client.post("/compute", json={"iterations": 500, "payload": "unit-test"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["iterations"] == 500
    assert len(data["digest"]) == 16
    assert data["duration_ms"] >= 0


def test_metrics_exposes_prometheus_series() -> None:
    client.post("/compute", json={"iterations": 100})
    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "omega_compute_requests_total" in body
    assert "omega_compute_request_duration_seconds" in body
    assert "omega_compute_cpu_stress_active" in body


def test_fault_cpu_stress() -> None:
    resp = client.post("/fault/cpu-stress", json={"duration_s": 0.2, "workers": 1})
    assert resp.status_code == 200
    assert resp.json()["status"] == "stress_started"
    time.sleep(0.35)
    health = client.get("/health").json()
    assert health["cpu_stress_active"] is False


def test_fault_crash_invokes_os_exit(monkeypatch) -> None:
    captured: list[int] = []
    monkeypatch.setattr(os, "_exit", lambda code: captured.append(code))
    resp = client.post("/fault/crash")
    assert resp.status_code == 200
    assert captured == [1]
