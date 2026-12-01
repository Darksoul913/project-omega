"""Unit tests for Project OMEGA stateful-ledger workload."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

_APP_PATH = Path(__file__).resolve().parent / "app.py"
_SPEC = importlib.util.spec_from_file_location("omega_stateful_ledger_app", _APP_PATH)
assert _SPEC and _SPEC.loader
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)


def _fresh_client() -> TestClient:
    _MOD.store = _MOD.LedgerStore(database_url="")
    return TestClient(_MOD.app)


def test_health_and_seed_records() -> None:
    client = _fresh_client()
    health = client.get("/health")
    assert health.status_code == 200
    hdata = health.json()
    assert hdata["status"] == "ok"
    assert hdata["service"] == "stateful-ledger"
    assert hdata["backend"] == "sqlite"
    assert hdata["records_count"] == 5

    records = client.get("/records")
    assert records.status_code == 200
    assert records.json()["count"] == 5


def test_create_record_updates_checksum() -> None:
    client = _fresh_client()
    before = client.get("/checksum").json()
    assert before["row_count"] == 5
    assert len(before["sha256"]) == 64

    created = client.post(
        "/records",
        json={"account": "omega-demo", "amount": 420.5, "note": "viva-tx"},
    )
    assert created.status_code == 201
    assert created.json()["record"]["account"] == "omega-demo"

    after = client.get("/checksum").json()
    assert after["row_count"] == 6
    assert after["sha256"] != before["sha256"]


def test_fault_corrupt_changes_ledger_state() -> None:
    client = _fresh_client()
    before = client.get("/checksum").json()

    resp = client.post("/fault/corrupt", json={"mode": "tamper_and_delete"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "corrupted"
    assert data["deleted_rows"] > 0
    assert data["tampered_rows"] > 0

    after = client.get("/checksum").json()
    assert after["row_count"] < before["row_count"]
    assert after["sha256"] != before["sha256"]


def test_metrics_exposes_prometheus_series() -> None:
    client = _fresh_client()
    client.get("/records")
    resp = client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    assert "omega_ledger_requests_total" in body
    assert "omega_ledger_request_duration_seconds" in body
    assert "omega_ledger_records_total" in body
