"""Snapshot storage (MinIO S3 + local JSON fallback) and PostgreSQL/in-memory Ledger backend."""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from omega.core.config import Settings, get_settings

DEFAULT_LEDGER_ROWS: list[dict[str, Any]] = [
    {"id": 1, "account": "omega-treasury", "amount": 100000.0, "note": "VERIFIED", "created_at": "2026-01-01T00:00:00+00:00"},
    {"id": 2, "account": "compute-pool-a", "amount": 24500.0, "note": "VERIFIED", "created_at": "2026-01-01T00:00:00+00:00"},
    {"id": 3, "account": "compute-pool-b", "amount": 18750.0, "note": "VERIFIED", "created_at": "2026-01-01T00:00:00+00:00"},
    {"id": 4, "account": "oracle-sim-credits", "amount": 9200.0, "note": "VERIFIED", "created_at": "2026-01-01T00:00:00+00:00"},
    {"id": 5, "account": "chronos-vault", "amount": 50000.0, "note": "VERIFIED", "created_at": "2026-01-01T00:00:00+00:00"},
]


def compute_ledger_checksum(rows: list[dict[str, Any]]) -> str:
    """Compute a deterministic SHA-256 checksum over ordered ledger rows."""
    canonical = json.dumps(rows, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LedgerBackend:
    """Connects to PostgreSQL `omega_ledger` if reachable, else uses an in-memory ledger."""

    def __init__(self, settings: Settings | None = None, force_memory: bool = False) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.RLock()
        self.is_postgres: bool = False
        self._rows: list[dict[str, Any]] = copy.deepcopy(DEFAULT_LEDGER_ROWS)
        self._corrupted: bool = False

        if not force_memory:
            self._probe_postgres()

    def _connect(self) -> Any:
        import psycopg2

        return psycopg2.connect(self.settings.POSTGRES_DSN, connect_timeout=2)

    def _probe_postgres(self) -> None:
        try:
            conn = self._connect()
            with conn:
                with conn.cursor() as cur:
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
                    cur.execute("SELECT COUNT(*) FROM omega_ledger")
                    cnt = cur.fetchone()[0]
                    if cnt == 0:
                        for r in DEFAULT_LEDGER_ROWS:
                            cur.execute(
                                "INSERT INTO omega_ledger (account, amount, note, created_at) VALUES (%s, %s, %s, %s)",
                                (r["account"], r["amount"], r["note"], r["created_at"]),
                            )
            conn.close()
            self.is_postgres = True
        except Exception:
            self.is_postgres = False

    def get_state(self) -> dict[str, Any]:
        """Return current ledger rows, row_count, sha256 checksum, and corruption flag."""
        if self.is_postgres:
            try:
                conn = self._connect()
                with conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT * FROM omega_ledger ORDER BY 1 ASC")
                        cols = [desc[0] for desc in cur.description]
                        raw_rows = cur.fetchall()
                conn.close()
                rows = [
                    {col: val for col, val in zip(cols, row)} for row in raw_rows
                ]
                corrupted = len(rows) == 0 or any(
                    "CORRUPT" in str(v).upper() for r in rows for v in r.values()
                )
                return {
                    "backend": "postgres",
                    "row_count": len(rows),
                    "checksum": compute_ledger_checksum(rows),
                    "corrupted": corrupted,
                    "rows": rows,
                }
            except Exception:
                # Fall back to memory if PG temporarily drops
                pass

        with self._lock:
            rows = copy.deepcopy(self._rows)
            corrupted = self._corrupted or len(rows) == 0 or any(
                "CORRUPT" in str(v).upper() for r in rows for v in r.values()
            )
            return {
                "backend": "memory",
                "row_count": len(rows),
                "checksum": compute_ledger_checksum(rows),
                "corrupted": corrupted,
                "rows": rows,
            }

    def corrupt(self) -> dict[str, Any]:
        """Corrupt ledger data (for CHAOS / CHRONOS time-travel demo)."""
        if self.is_postgres:
            try:
                conn = self._connect()
                with conn:
                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM omega_ledger WHERE id % 2 = 0")
                        cur.execute(
                            "INSERT INTO omega_ledger (account, amount, note, created_at) VALUES (%s, %s, %s, %s)",
                            ("CORRUPTED_ENTRY", -999999.0, "CORRUPTED", "2026-01-01T00:00:00+00:00"),
                        )
                conn.close()
                return self.get_state()
            except Exception:
                pass

        with self._lock:
            # Drop even rows and inject a corrupted sentinel record
            self._rows = [r for r in self._rows if int(r.get("id", 0)) % 2 != 0]
            self._rows.append(
                {
                    "id": 9999,
                    "account": "CORRUPTED_ENTRY",
                    "amount": -999999,
                    "status": "CORRUPTED",
                }
            )
            self._corrupted = True
            return self.get_state()

    def restore_rows(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Atomically restore the ledger to an exact list of rows from a snapshot."""
        if self.is_postgres:
            try:
                conn = self._connect()
                with conn:
                    with conn.cursor() as cur:
                        cur.execute("TRUNCATE TABLE omega_ledger RESTART IDENTITY")
                        for r in rows:
                            cols = [k for k in r.keys() if k != "id"]
                            if cols:
                                placeholders = ", ".join(["%s"] * len(cols))
                                col_names = ", ".join(cols)
                                cur.execute(
                                    f"INSERT INTO omega_ledger ({col_names}) VALUES ({placeholders})",
                                    [r[c] for c in cols],
                                )
                conn.close()
                return self.get_state()
            except Exception:
                pass

        with self._lock:
            self._rows = copy.deepcopy(rows)
            self._corrupted = False
            return self.get_state()


class SnapshotStore:
    """Stores atomic OMEGA snapshots in MinIO S3 with automatic local JSON fallback."""

    def __init__(
        self,
        settings: Settings | None = None,
        storage_dir: str | Path | None = None,
        force_local: bool = False,
    ) -> None:
        self.settings = settings or get_settings()
        self.local_dir = Path(storage_dir or self.settings.LOCAL_SNAPSHOT_DIR)
        self.local_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cache: dict[str, dict[str, Any]] = {}

        self.is_minio: bool = False
        self._s3: Any = None
        if not force_local:
            self._probe_minio()

    def _probe_minio(self) -> None:
        try:
            import boto3
            from botocore.config import Config

            s3 = boto3.client(
                "s3",
                endpoint_url=self.settings.MINIO_ENDPOINT,
                aws_access_key_id=self.settings.MINIO_ACCESS_KEY,
                aws_secret_access_key=self.settings.MINIO_SECRET_KEY,
                region_name="us-east-1",
                config=Config(
                    connect_timeout=1,
                    read_timeout=2,
                    retries={"max_attempts": 1},
                ),
            )
            buckets = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
            if self.settings.MINIO_BUCKET not in buckets:
                s3.create_bucket(Bucket=self.settings.MINIO_BUCKET)
            self._s3 = s3
            self.is_minio = True
        except Exception:
            self.is_minio = False
            self._s3 = None

    @property
    def backend_name(self) -> str:
        return "minio" if self.is_minio else "local"

    def save(self, snapshot: dict[str, Any]) -> str:
        """Persist snapshot to MinIO (if reachable) and local JSON store."""
        snap_id = snapshot["id"]
        payload = json.dumps(snapshot, indent=2, default=str)

        with self._lock:
            self._cache[snap_id] = copy.deepcopy(snapshot)
            (self.local_dir / f"{snap_id}.json").write_text(payload, encoding="utf-8")

        if self.is_minio and self._s3 is not None:
            try:
                self._s3.put_object(
                    Bucket=self.settings.MINIO_BUCKET,
                    Key=f"{snap_id}.json",
                    Body=payload.encode("utf-8"),
                    ContentType="application/json",
                )
                return "minio"
            except Exception:
                return "local"
        return "local"

    def get(self, snapshot_id: str) -> dict[str, Any] | None:
        """Retrieve a full snapshot by ID."""
        with self._lock:
            if snapshot_id in self._cache:
                return copy.deepcopy(self._cache[snapshot_id])

        if self.is_minio and self._s3 is not None:
            try:
                obj = self._s3.get_object(
                    Bucket=self.settings.MINIO_BUCKET,
                    Key=f"{snapshot_id}.json",
                )
                data = json.loads(obj["Body"].read().decode("utf-8"))
                with self._lock:
                    self._cache[snapshot_id] = copy.deepcopy(data)
                return data
            except Exception:
                pass

        path = self.local_dir / f"{snapshot_id}.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            with self._lock:
                self._cache[snapshot_id] = copy.deepcopy(data)
            return data
        return None

    def list_all(self) -> list[dict[str, Any]]:
        """List all stored snapshots ordered chronologically by timestamp."""
        with self._lock:
            items = [copy.deepcopy(v) for v in self._cache.values()]
        items.sort(key=lambda s: s.get("timestamp", ""))
        return items
