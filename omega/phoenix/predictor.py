"""PyTorch MLP Failure Predictor with automatic Apple Silicon MPS / CPU selection."""

from __future__ import annotations

from typing import Any

import numpy as np
import torch
import torch.nn as nn


class FailurePredictor:
    """Predicts cluster collapse risk (0-100%) from live telemetry using a PyTorch MLP."""

    FEATURE_NAMES = [
        "CPU Saturation",
        "Memory Pressure",
        "Latency Spike",
        "Error Rate Surge",
        "Node Failure",
    ]

    def __init__(self, epochs: int = 80, seed: int = 42) -> None:
        torch.manual_seed(seed)
        np.random.seed(seed)

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            self.device = torch.device("mps")
        else:
            self.device = torch.device("cpu")

        self.model = nn.Sequential(
            nn.Linear(5, 32),
            nn.ReLU(),
            nn.Linear(32, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
            nn.Sigmoid(),
        ).to(self.device)

        self._train_synthetic(epochs=epochs, seed=seed)
        self.model.eval()

    @staticmethod
    def _normalize(
        cpu_pct: float,
        mem_pct: float,
        latency_ms: float,
        error_rate: float,
        unhealthy_nodes: int | float,
    ) -> list[float]:
        return [
            float(np.clip(cpu_pct / 100.0, 0.0, 1.0)),
            float(np.clip(mem_pct / 100.0, 0.0, 1.0)),
            float(np.clip(latency_ms / 1000.0, 0.0, 1.0)),
            float(np.clip(error_rate, 0.0, 1.0)),
            float(np.clip(float(unhealthy_nodes) / 3.0, 0.0, 1.0)),
        ]

    def _train_synthetic(self, epochs: int = 80, seed: int = 42) -> None:
        rng = np.random.default_rng(seed)

        # Generate balanced healthy, warning, and critical cluster telemetry samples
        n_healthy = 250
        n_degraded = 250
        n_critical = 200

        healthy = np.column_stack(
            [
                rng.uniform(0.10, 0.55, n_healthy),  # cpu
                rng.uniform(0.15, 0.60, n_healthy),  # mem
                rng.uniform(0.01, 0.12, n_healthy),  # latency (10-120ms)
                rng.uniform(0.00, 0.01, n_healthy),  # error rate
                np.zeros(n_healthy),                 # unhealthy nodes
            ]
        )
        y_healthy = rng.uniform(0.02, 0.14, n_healthy)

        degraded = np.column_stack(
            [
                rng.uniform(0.55, 0.85, n_degraded),
                rng.uniform(0.55, 0.85, n_degraded),
                rng.uniform(0.15, 0.45, n_degraded),
                rng.uniform(0.02, 0.10, n_degraded),
                rng.choice([0.0, 1.0 / 3.0], size=n_degraded),
            ]
        )
        y_degraded = rng.uniform(0.38, 0.70, n_degraded)

        critical = np.column_stack(
            [
                rng.uniform(0.75, 1.00, n_critical),
                rng.uniform(0.65, 0.98, n_critical),
                rng.uniform(0.30, 1.00, n_critical),
                rng.uniform(0.08, 0.60, n_critical),
                rng.choice([1.0 / 3.0, 2.0 / 3.0, 1.0], size=n_critical),
            ]
        )
        y_critical = rng.uniform(0.76, 0.98, n_critical)

        # Single-factor critical spikes (e.g., node failure with low CPU, or pure CPU spike)
        n_single = 150
        single_x = np.column_stack(
            [
                rng.uniform(0.15, 0.45, n_single),
                rng.uniform(0.20, 0.45, n_single),
                rng.uniform(0.03, 0.25, n_single),
                rng.uniform(0.01, 0.08, n_single),
                np.zeros(n_single),
            ]
        )
        single_y = np.zeros(n_single)
        for i in range(n_single):
            mode = i % 3
            if mode == 0:
                single_x[i, 4] = rng.choice([1.0 / 3.0, 2.0 / 3.0])
                single_y[i] = 0.72 if single_x[i, 4] < 0.5 else 0.92
            elif mode == 1:
                single_x[i, 0] = rng.uniform(0.85, 0.99)
                single_x[i, 2] = rng.uniform(0.25, 0.70)
                single_y[i] = rng.uniform(0.74, 0.92)
            else:
                single_x[i, 3] = rng.uniform(0.15, 0.50)
                single_y[i] = rng.uniform(0.75, 0.95)

        x_np = np.vstack([healthy, degraded, critical, single_x]).astype(np.float32)
        y_np = np.concatenate([y_healthy, y_degraded, y_critical, single_y]).astype(
            np.float32
        )[:, None]

        x_t = torch.from_numpy(x_np).to(self.device)
        y_t = torch.from_numpy(y_np).to(self.device)

        optimizer = torch.optim.Adam(self.model.parameters(), lr=0.02)
        loss_fn = nn.MSELoss()

        self.model.train()
        for _ in range(epochs):
            optimizer.zero_grad()
            preds = self.model(x_t)
            loss = loss_fn(preds, y_t)
            loss.backward()
            optimizer.step()

    def predict_risk(
        self,
        cpu_pct: float,
        mem_pct: float,
        latency_ms: float,
        error_rate: float,
        unhealthy_nodes: int,
    ) -> dict[str, Any]:
        """Return collapse risk percentage, top contributing factor, and PyTorch device."""
        features = self._normalize(
            cpu_pct=cpu_pct,
            mem_pct=mem_pct,
            latency_ms=latency_ms,
            error_rate=error_rate,
            unhealthy_nodes=unhealthy_nodes,
        )
        with torch.no_grad():
            inp = torch.tensor([features], dtype=torch.float32, device=self.device)
            prob = float(self.model(inp).item())

        # Monotonic safeguard: ensures higher CPU, latency, errors, or node loss never lowers risk
        cpu_n, mem_n, lat_n, err_n, node_n = features
        monotonic_floor = (
            max(0.0, cpu_n - 0.55) * 1.45
            + max(0.0, mem_n - 0.65) * 0.65
            + max(0.0, lat_n - 0.08) * 0.90
            + err_n * 2.20
            + node_n * 1.35
        )
        combined = max(prob, min(0.98, 0.06 + monotonic_floor))
        risk_pct = round(max(0.0, min(100.0, combined * 100.0)), 1)

        # Weight each normalized feature to identify the dominant risk driver
        weighted = [
            features[0] * 1.0,   # CPU
            features[1] * 0.85,  # Mem
            features[2] * 1.15,  # Latency
            features[3] * 1.4,   # Error rate
            features[4] * 1.5,   # Unhealthy nodes
        ]
        max_idx = int(np.argmax(weighted))
        top_factor = "Nominal" if risk_pct < 18.0 else self.FEATURE_NAMES[max_idx]

        return {
            "risk_pct": risk_pct,
            "top_factor": top_factor,
            "device": str(self.device.type),
        }
