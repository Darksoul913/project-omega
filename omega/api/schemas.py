"""Pydantic request and response schemas for the OMEGA Control Plane API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class KillNodeRequest(BaseModel):
    node_name: str = Field(default="omega-worker-2", description="Target Kubernetes worker node name")


class CrashPodRequest(BaseModel):
    service: str = Field(default="compute-worker", description="Target service/deployment name")


class CpuSpikeRequest(BaseModel):
    service: str = Field(default="compute-worker", description="Target service/deployment name")
    duration_s: int = Field(default=20, ge=1, le=300, description="Duration of CPU spike in seconds")


class AutonomyRequest(BaseModel):
    enabled: bool = Field(..., description="Enable or disable autonomous PHOENIX self-healing")


class OracleSimulateRequest(BaseModel):
    target_rps: int = Field(default=10000, ge=1, le=1_000_000, description="Simulated incoming RPS")
    failed_nodes: list[str] = Field(default_factory=list, description="List of simulated failed worker nodes")


class OracleApplyRequest(BaseModel):
    spec: dict[str, Any] = Field(..., description="Recommended deployment specification from ORACLE")


class MorpheusEvolveRequest(BaseModel):
    target_rps: int = Field(default=25000, ge=100, le=1_000_000, description="Target RPS for evolution fitness")
    generations: int = Field(default=8, ge=1, le=50, description="Number of evolutionary generations")
    pop_size: int = Field(default=16, ge=4, le=100, description="Population size per generation")


class MorpheusDeployRequest(BaseModel):
    chromosome: dict[str, Any] = Field(..., description="Winning MORPHEUS chromosome specification")


class SnapshotCreateRequest(BaseModel):
    label: str = Field(default="manual", min_length=1, max_length=120, description="Snapshot label")


class HealthResponse(BaseModel):
    status: str
    service: str
    mode: str
    pytorch_device: str
    autonomy_enabled: bool
    snapshots_count: int
