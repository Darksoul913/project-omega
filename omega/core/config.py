"""Configuration settings for Project OMEGA."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Environment-backed runtime settings for Project OMEGA."""

    OMEGA_NAMESPACE: str = os.getenv("OMEGA_NAMESPACE", "omega")
    PROMETHEUS_URL: str = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
    POSTGRES_DSN: str = os.getenv(
        "POSTGRES_DSN", "postgresql://omega:omega123@localhost:5432/omega"
    )
    MINIO_ENDPOINT: str = os.getenv("MINIO_ENDPOINT", "http://localhost:9000")
    MINIO_ACCESS_KEY: str = os.getenv("MINIO_ACCESS_KEY", "omegaadmin")
    MINIO_SECRET_KEY: str = os.getenv("MINIO_SECRET_KEY", "omegaadmin123")
    MINIO_BUCKET: str = os.getenv("MINIO_BUCKET", "omega-snapshots")
    GATEWAY_URL: str = os.getenv("GATEWAY_URL", "http://localhost:8080")
    LOCAL_SNAPSHOT_DIR: str = os.getenv("LOCAL_SNAPSHOT_DIR", ".omega_snapshots")


def get_settings() -> Settings:
    """Return a fresh Settings instance reading current environment variables."""
    return Settings(
        OMEGA_NAMESPACE=os.getenv("OMEGA_NAMESPACE", "omega"),
        PROMETHEUS_URL=os.getenv("PROMETHEUS_URL", "http://localhost:9090"),
        POSTGRES_DSN=os.getenv(
            "POSTGRES_DSN", "postgresql://omega:omega123@localhost:5432/omega"
        ),
        MINIO_ENDPOINT=os.getenv("MINIO_ENDPOINT", "http://localhost:9000"),
        MINIO_ACCESS_KEY=os.getenv("MINIO_ACCESS_KEY", "omegaadmin"),
        MINIO_SECRET_KEY=os.getenv("MINIO_SECRET_KEY", "omegaadmin123"),
        MINIO_BUCKET=os.getenv("MINIO_BUCKET", "omega-snapshots"),
        GATEWAY_URL=os.getenv("GATEWAY_URL", "http://localhost:8080"),
        LOCAL_SNAPSHOT_DIR=os.getenv("LOCAL_SNAPSHOT_DIR", ".omega_snapshots"),
    )


settings = get_settings()
