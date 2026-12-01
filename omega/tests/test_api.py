"""FastAPI TestClient tests for all Project OMEGA REST & WebSocket endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from omega.api.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "omega-brain"
    assert data["mode"] in {"simulated", "live_k8s"}
    assert data["snapshots_count"] >= 1


def test_state_endpoint(client: TestClient) -> None:
    resp = client.get("/api/state")
    assert resp.status_code == 200
    data = resp.json()
    assert "telemetry" in data
    assert "events" in data
    assert "snapshots_count" in data
    assert data["snapshots_count"] >= 1
    telemetry = data["telemetry"]
    for key in (
        "timestamp",
        "mode",
        "availability_pct",
        "active_nodes",
        "total_nodes",
        "p95_latency_ms",
        "collapse_risk_pct",
        "nodes",
        "deployments",
    ):
        assert key in telemetry


def test_websocket_telemetry(client: TestClient) -> None:
    with client.websocket_connect("/ws/telemetry") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "telemetry"
        assert "data" in msg
        assert "nodes" in msg["data"]


def test_phoenix_endpoints(client: TestClient) -> None:
    # Disable autonomy during manual chaos sequence so background loop doesn't race
    resp = client.post("/api/phoenix/autonomy", json={"enabled": False})
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False

    resp = client.post("/api/phoenix/chaos/kill-node", json={"node_name": "omega-worker-2"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post("/api/phoenix/chaos/crash-pod", json={"service": "compute-worker"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post(
        "/api/phoenix/chaos/cpu-spike",
        json={"service": "compute-worker", "duration_s": 5},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post("/api/phoenix/heal")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post("/api/phoenix/chaos/reset")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    resp = client.post("/api/phoenix/autonomy", json={"enabled": True})
    assert resp.status_code == 200
    assert resp.json()["enabled"] is True


def test_oracle_endpoints(client: TestClient) -> None:
    resp = client.post(
        "/api/oracle/simulate",
        json={"target_rps": 35000, "failed_nodes": ["omega-worker-3"]},
    )
    assert resp.status_code == 200
    sim = resp.json()
    assert sim["target_rps"] == 35000
    assert "predicted_p95_ms" in sim
    assert "recommended_spec" in sim

    apply_resp = client.post(
        "/api/oracle/apply-recommendation",
        json={"spec": sim["recommended_spec"]},
    )
    assert apply_resp.status_code == 200
    assert apply_resp.json()["ok"] is True


def test_morpheus_endpoints(client: TestClient) -> None:
    resp = client.post(
        "/api/morpheus/evolve",
        json={"target_rps": 20000, "generations": 4, "pop_size": 8},
    )
    assert resp.status_code == 200
    evo = resp.json()
    assert len(evo["generations"]) == 5
    assert evo["generations"][0]["generation"] == 0
    assert evo["generations"][-1]["generation"] == 4
    assert "winner" in evo

    deploy_resp = client.post(
        "/api/morpheus/deploy",
        json={"chromosome": evo["winner"]},
    )
    assert deploy_resp.status_code == 200
    assert deploy_resp.json()["ok"] is True


def test_chronos_endpoints(client: TestClient) -> None:
    # Disable autonomy to avoid automatic rollback while testing manual corrupt + diff + restore
    client.post("/api/phoenix/autonomy", json={"enabled": False})

    create_a = client.post("/api/chronos/snapshots", json={"label": "API Test Clean"})
    assert create_a.status_code == 200
    snap_a_id = create_a.json()["snapshot"]["id"]

    corrupt = client.post("/api/phoenix/chaos/corrupt")
    assert corrupt.status_code == 200
    assert corrupt.json()["ok"] is True

    create_b = client.post("/api/chronos/snapshots", json={"label": "API Test Corrupted"})
    assert create_b.status_code == 200
    snap_b_id = create_b.json()["snapshot"]["id"]

    list_resp = client.get("/api/chronos/snapshots")
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["count"] >= 2
    ids = {s["id"] for s in list_data["snapshots"]}
    assert snap_a_id in ids and snap_b_id in ids

    diff_resp = client.get("/api/chronos/diff", params={"id_a": snap_a_id, "id_b": snap_b_id})
    assert diff_resp.status_code == 200

    restore_resp = client.post(f"/api/chronos/restore/{snap_a_id}")
    assert restore_resp.status_code == 200
    assert restore_resp.json()["ok"] is True

    # Invalid snapshot id returns 404
    missing_resp = client.post("/api/chronos/restore/nonexistent-snap-id")
    assert missing_resp.status_code == 404

    client.post("/api/phoenix/autonomy", json={"enabled": True})
