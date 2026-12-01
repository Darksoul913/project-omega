"""Project OMEGA — Locust Load Generator.

Targets the Nginx OMEGA Gateway at http://localhost:8080 to drive realistic
mixed compute and stateful-ledger traffic during PHOENIX, ORACLE, MORPHEUS,
and CHRONOS demonstrations.

Run:
    locust -f loadgen/locustfile.py --host http://localhost:8080
"""

from __future__ import annotations

import random
from locust import HttpUser, between, task


class OmegaGatewayUser(HttpUser):
    host = "http://localhost:8080"
    wait_time = between(0.1, 0.5)

    @task(5)
    def run_compute(self) -> None:
        iterations = random.choice([10000, 25000, 50000])
        self.client.post(
            "/compute",
            json={"iterations": iterations, "payload": "locust-load"},
            name="POST /compute",
        )

    @task(3)
    def list_ledger_records(self) -> None:
        self.client.get("/ledger/records", name="GET /ledger/records")

    @task(1)
    def write_ledger_record(self) -> None:
        account = random.choice(["alpha-node", "beta-node", "gamma-node", "omega-ops"])
        amount = round(random.uniform(10.0, 500.0), 2)
        self.client.post(
            "/ledger/records",
            json={"account": account, "amount": amount, "note": "locust-tx"},
            name="POST /ledger/records",
        )

    @task(1)
    def verify_ledger_checksum(self) -> None:
        self.client.get("/ledger/checksum", name="GET /ledger/checksum")
