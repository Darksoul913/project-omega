"""Project OMEGA — Stateful Ledger Microservice (Port 8002).

Manages the `omega_ledger` table in PostgreSQL (configured via `DATABASE_URL`)
with an automatic in-memory SQLite fallback for offline unit tests. Provides
deterministic SHA-256 checksums and a controlled corruption fault endpoint for
the CHRONOS time-travel recovery demo.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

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

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional in lightweight test envs
    psycopg2 = None  # type: ignore[assignment]
    RealDictCursor = None  # type: ignore[assignment]

app = FastAPI(title="OMEGA Stateful Ledger", version="1.0.0")

if _HAS_PROM:
    REGISTRY = CollectorRegistry()

    REQUEST_COUNT = Counter(
        "omega_ledger_requests_total",
        "Total HTTP requests handled by stateful-ledger",
        ["endpoint", "status"],
        registry=REGISTRY,
    )
    REQUEST_LATENCY = Histogram(
        "omega_ledger_request_duration_seconds",
        "Request duration in seconds for stateful-ledger",
        ["endpoint"],
        buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
        registry=REGISTRY,
    )
    LEDGER_RECORDS = Gauge(
        "omega_ledger_records_total",
        "Current row count in omega_ledger table",
        registry=REGISTRY,
    )
    CORRUPTION_EVENTS = Counter(
        "omega_ledger_corruptions_total",
        "Number of chaos corruption faults injected into omega_ledger",
        registry=REGISTRY,
    )

    def _render_metrics() -> bytes:
        return generate_latest(REGISTRY)

else:  # pragma: no cover - minimal Prometheus text exposition fallback
    class _FallbackLabeledCounter:
        def __init__(self, name: str) -> None:
            self.name = name
            self.values: dict[tuple[tuple[str, str], ...], float] = {}
            self._cur: tuple[tuple[str, str], ...] = ()

        def labels(self, **kwargs: str) -> "_FallbackLabeledCounter":
            self._cur = tuple(sorted(kwargs.items()))
            return self

        def inc(self, amount: float = 1.0) -> None:
            self.values[self._cur] = self.values.get(self._cur, 0.0) + amount

    class _FallbackHistogram:
        def __init__(self, name: str) -> None:
            self.name = name
            self.counts: dict[tuple[tuple[str, str], ...], int] = {}
            self._cur: tuple[tuple[str, str], ...] = ()

        def labels(self, **kwargs: str) -> "_FallbackHistogram":
            self._cur = tuple(sorted(kwargs.items()))
            return self

        def observe(self, value: float) -> None:
            self.counts[self._cur] = self.counts.get(self._cur, 0) + 1

    class _FallbackScalar:
        def __init__(self, name: str) -> None:
            self.name = name
            self.value = 0.0

        def set(self, value: float) -> None:
            self.value = float(value)

        def inc(self, amount: float = 1.0) -> None:
            self.value += amount

    REQUEST_COUNT = _FallbackLabeledCounter("omega_ledger_requests_total")  # type: ignore[assignment]
    REQUEST_LATENCY = _FallbackHistogram("omega_ledger_request_duration_seconds")  # type: ignore[assignment]
    LEDGER_RECORDS = _FallbackScalar("omega_ledger_records_total")  # type: ignore[assignment]
    CORRUPTION_EVENTS = _FallbackScalar("omega_ledger_corruptions_total")  # type: ignore[assignment]

    def _render_metrics() -> bytes:
        lines = [
            "# TYPE omega_ledger_requests_total counter",
            *[
                f'omega_ledger_requests_total{{{",".join(f"{k}=\"{v}\"" for k, v in kvs)}}} {val}'
                for kvs, val in REQUEST_COUNT.values.items()
            ],
            "# TYPE omega_ledger_request_duration_seconds histogram",
            *[
                f'omega_ledger_request_duration_seconds_count{{{",".join(f"{k}=\"{v}\"" for k, v in kvs)}}} {cnt}'
                for kvs, cnt in REQUEST_LATENCY.counts.items()
            ],
            "# TYPE omega_ledger_records_total gauge",
            f"omega_ledger_records_total {LEDGER_RECORDS.value}",
            "# TYPE omega_ledger_corruptions_total counter",
            f"omega_ledger_corruptions_total {CORRUPTION_EVENTS.value}",
        ]
        return ("\n".join(lines) + "\n").encode("utf-8")

BASELINE_SEED = [
    ("treasury-core", 10000.00, "Genesis reserve allocation"),
    ("cluster-compute", 2500.50, "Worker pool capacity credit"),
    ("chronos-vault", 1500.00, "Snapshot storage escrow"),
    ("phoenix-ops", 750.25, "Autonomous healing budget"),
    ("morpheus-lab", 1200.00, "Evolutionary compute quota"),
]


class RecordCreate(BaseModel):
    account: str = Field(..., min_length=1, max_length=128)
    amount: float
    note: str = Field(default="", max_length=512)


class CorruptRequest(BaseModel):
    mode: str = Field(default="tamper_and_delete", pattern="^(tamper_and_delete|tamper|delete_half|wipe)$")


class LedgerStore:
    """PostgreSQL-backed ledger store with transparent SQLite fallback."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        self._lock = threading.Lock()
        self.backend = "sqlite"
        self._pg_url: Optional[str] = None
        self._sqlite_conn: Optional[sqlite3.Connection] = None

        dsn = database_url if database_url is not None else os.getenv("DATABASE_URL", "")
        if dsn and psycopg2 is not None:
            try:
                conn = psycopg2.connect(dsn, connect_timeout=3)
                conn.close()
                self._pg_url = dsn
                self.backend = "postgres"
            except Exception:
                self.backend = "sqlite"

        if self.backend == "sqlite":
            self._sqlite_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._sqlite_conn.row_factory = sqlite3.Row

        self._init_schema_and_seed()

    def _pg_connect(self):
        assert self._pg_url is not None and psycopg2 is not None
        return psycopg2.connect(self._pg_url, cursor_factory=RealDictCursor)

    def _init_schema_and_seed(self) -> None:
        with self._lock:
            if self.backend == "postgres":
                with self._pg_connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS omega_ledger (
                            id SERIAL PRIMARY KEY,
                            account TEXT NOT NULL,
                            amount DOUBLE PRECISION NOT NULL,
                            note TEXT NOT NULL DEFAULT '',
                            created_at TEXT NOT NULL DEFAULT ''
                        )
                        """
                    )
                    cur.execute("ALTER TABLE omega_ledger ADD COLUMN IF NOT EXISTS note TEXT NOT NULL DEFAULT ''")
                    cur.execute("ALTER TABLE omega_ledger ADD COLUMN IF NOT EXISTS created_at TEXT NOT NULL DEFAULT ''")
                    cur.execute("SELECT COUNT(*) AS cnt FROM omega_ledger")
                    count = int(cur.fetchone()["cnt"])
                    if count == 0:
                        now = datetime.now(timezone.utc).isoformat()
                        for account, amount, note in BASELINE_SEED:
                            cur.execute(
                                "INSERT INTO omega_ledger (account, amount, note, created_at) VALUES (%s, %s, %s, %s)",
                                (account, amount, note, now),
                            )
                    conn.commit()
            else:
                assert self._sqlite_conn is not None
                cur = self._sqlite_conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS omega_ledger (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        account TEXT NOT NULL,
                        amount REAL NOT NULL,
                        note TEXT NOT NULL DEFAULT '',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute("SELECT COUNT(*) FROM omega_ledger")
                count = int(cur.fetchone()[0])
                if count == 0:
                    now = datetime.now(timezone.utc).isoformat()
                    cur.executemany(
                        "INSERT INTO omega_ledger (account, amount, note, created_at) VALUES (?, ?, ?, ?)",
                        [(a, amt, n, now) for a, amt, n in BASELINE_SEED],
                    )
                self._sqlite_conn.commit()
        LEDGER_RECORDS.set(len(self.list_records()))

    def list_records(self) -> list[dict[str, Any]]:
        with self._lock:
            if self.backend == "postgres":
                with self._pg_connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT id, account, amount, note, created_at FROM omega_ledger ORDER BY id ASC"
                    )
                    rows = [dict(r) for r in cur.fetchall()]
            else:
                assert self._sqlite_conn is not None
                cur = self._sqlite_conn.cursor()
                cur.execute(
                    "SELECT id, account, amount, note, created_at FROM omega_ledger ORDER BY id ASC"
                )
                rows = [dict(r) for r in cur.fetchall()]
        LEDGER_RECORDS.set(len(rows))
        return rows

    def create_record(self, account: str, amount: float, note: str = "") -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            if self.backend == "postgres":
                with self._pg_connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO omega_ledger (account, amount, note, created_at)
                        VALUES (%s, %s, %s, %s)
                        RETURNING id, account, amount, note, created_at
                        """,
                        (account, amount, note, now),
                    )
                    record = dict(cur.fetchone())
                    conn.commit()
            else:
                assert self._sqlite_conn is not None
                cur = self._sqlite_conn.cursor()
                cur.execute(
                    "INSERT INTO omega_ledger (account, amount, note, created_at) VALUES (?, ?, ?, ?)",
                    (account, amount, note, now),
                )
                row_id = cur.lastrowid
                self._sqlite_conn.commit()
                record = {
                    "id": row_id,
                    "account": account,
                    "amount": amount,
                    "note": note,
                    "created_at": now,
                }
        LEDGER_RECORDS.inc()
        return record

    def checksum(self) -> dict[str, Any]:
        rows = self.list_records()
        canonical = "\n".join(
            f"{r['id']}|{r['account']}|{float(r['amount']):.4f}|{r['note']}" for r in rows
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return {
            "row_count": len(rows),
            "sha256": digest,
            "backend": self.backend,
        }

    def corrupt(self, mode: str = "tamper_and_delete") -> dict[str, Any]:
        rows = self.list_records()
        deleted = 0
        tampered = 0
        with self._lock:
            if self.backend == "postgres":
                with self._pg_connect() as conn, conn.cursor() as cur:
                    if mode == "wipe":
                        cur.execute("DELETE FROM omega_ledger")
                        deleted = len(rows)
                    else:
                        if mode in ("delete_half", "tamper_and_delete") and len(rows) > 1:
                            ids_to_delete = [r["id"] for r in rows[len(rows) // 2 :]]
                            cur.execute(
                                "DELETE FROM omega_ledger WHERE id = ANY(%s)",
                                (ids_to_delete,),
                            )
                            deleted = len(ids_to_delete)
                        if mode in ("tamper", "tamper_and_delete"):
                            cur.execute(
                                "UPDATE omega_ledger SET amount = -99999.99, note = 'CORRUPTED_BY_OMEGA_CHAOS'"
                            )
                            tampered = cur.rowcount
                    conn.commit()
            else:
                assert self._sqlite_conn is not None
                cur = self._sqlite_conn.cursor()
                if mode == "wipe":
                    cur.execute("DELETE FROM omega_ledger")
                    deleted = len(rows)
                else:
                    if mode in ("delete_half", "tamper_and_delete") and len(rows) > 1:
                        ids_to_delete = [r["id"] for r in rows[len(rows) // 2 :]]
                        placeholders = ",".join("?" for _ in ids_to_delete)
                        cur.execute(
                            f"DELETE FROM omega_ledger WHERE id IN ({placeholders})",
                            ids_to_delete,
                        )
                        deleted = len(ids_to_delete)
                    if mode in ("tamper", "tamper_and_delete"):
                        cur.execute(
                            "UPDATE omega_ledger SET amount = -99999.99, note = 'CORRUPTED_BY_OMEGA_CHAOS'"
                        )
                        tampered = cur.rowcount
                self._sqlite_conn.commit()
        CORRUPTION_EVENTS.inc()
        new_checksum = self.checksum()
        return {
            "status": "corrupted",
            "mode": mode,
            "deleted_rows": deleted,
            "tampered_rows": tampered,
            "checksum": new_checksum,
        }


store = LedgerStore()


@app.get("/health")
def health() -> dict[str, Any]:
    start = time.perf_counter()
    rows = store.list_records()
    REQUEST_COUNT.labels(endpoint="/health", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/health").observe(time.perf_counter() - start)
    return {
        "status": "ok",
        "service": "stateful-ledger",
        "backend": store.backend,
        "records_count": len(rows),
        "pod": os.getenv("HOSTNAME", "local"),
    }


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=_render_metrics(), media_type=CONTENT_TYPE_LATEST)


@app.get("/records")
def get_records() -> dict[str, Any]:
    start = time.perf_counter()
    rows = store.list_records()
    REQUEST_COUNT.labels(endpoint="/records", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/records").observe(time.perf_counter() - start)
    return {"records": rows, "count": len(rows), "backend": store.backend}


@app.post("/records", status_code=201)
def post_record(payload: RecordCreate) -> dict[str, Any]:
    start = time.perf_counter()
    record = store.create_record(payload.account, payload.amount, payload.note)
    REQUEST_COUNT.labels(endpoint="/records", status="201").inc()
    REQUEST_LATENCY.labels(endpoint="/records").observe(time.perf_counter() - start)
    return {"status": "created", "record": record}


@app.get("/checksum")
def get_checksum() -> dict[str, Any]:
    start = time.perf_counter()
    result = store.checksum()
    REQUEST_COUNT.labels(endpoint="/checksum", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/checksum").observe(time.perf_counter() - start)
    return result


@app.post("/fault/corrupt")
def fault_corrupt(req: Optional[CorruptRequest] = None) -> dict[str, Any]:
    start = time.perf_counter()
    body = req or CorruptRequest()
    result = store.corrupt(mode=body.mode)
    REQUEST_COUNT.labels(endpoint="/fault/corrupt", status="200").inc()
    REQUEST_LATENCY.labels(endpoint="/fault/corrupt").observe(time.perf_counter() - start)
    return result
