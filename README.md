# Project OMEGA — Predictive, Self-Evolving & Autonomous Cloud Infrastructure

![Cost: $0 Local](https://img.shields.io/badge/Cost-%240%20Open--Source-34C759?style=flat-square)
![Kubernetes: 4-Node Kind](https://img.shields.io/badge/Kubernetes-4--Node%20Kind-0071E3?style=flat-square)
![PyTorch: MPS / CPU](https://img.shields.io/badge/PyTorch-MPS%20%2F%20CPU-EE4C2C?style=flat-square)
![UI: Apple Glassmorphism](https://img.shields.io/badge/UI-Light%20Glassmorphism%20%2B%20OpenMotion-5856D6?style=flat-square)
![Python: 3.12](https://img.shields.io/badge/Python-3.12%20%2B%20uv-3776AB?style=flat-square)

**Project OMEGA** is a 100% **$0 local-first autonomous cloud platform** built for Apple Silicon (Colima + 4-node Kind Kubernetes cluster) that unifies four research-grade cloud paradigms into a single live, Apple-inspired light-mode glassmorphic Mission Control plane powered by [`open-motion`](https://github.com/Yuan-ManX/open-motion) UI primitives:

1. **PHOENIX (Autonomous Self-Healing, Chaos & Descheduler)** — PyTorch failure-collapse predictor (MPS/CPU) + contextual bandit RL healer + PDB-safe `LowNodeUtilization` Descheduler that detects node/pod degradation, injects controlled faults (node drain, pod crash, CPU spike, DB corruption), and autonomously drains, reschedules, rebalances, scales, or rolls back workloads.
2. **ORACLE (Predictive Digital Twin & Auto-Predict)** — SimPy discrete-event replica of the live Kubernetes topology with PyTorch-powered **Auto-Predict Highest-Risk Failure** (projecting per-node CPU/RAM/latency risk at your chosen Target RPS) and counterfactual 100 → 100,000 RPS spike forecasting *before* touching production.
3. **MORPHEUS (Self-Evolving Architecture)** — DEAP genetic algorithm that treats cluster configurations (`worker_replicas`, `ledger_replicas`, `cpu_limit_m`, `mem_limit_mb`, `hpa_cpu_target`) as chromosomes, evolves them inside ORACLE's Digital Twin, and deploys the winning topology to live Kubernetes.
4. **CHRONOS (Time-Traveling Cloud)** — Atomic snapshots of Kubernetes manifests + PostgreSQL `omega_ledger` state + SHA-256 integrity checksums stored in MinIO S3 (with local fallback), supporting visual timeline scrubbing, state diffing, and point-in-time restoration.

---

## System Architecture

```mermaid
flowchart TB
    UI["OMEGA Mission Control\nReact + Vite + Recharts + Framer Motion\n(:5173)"]
    BRAIN["OMEGA Brain Control Plane\nFastAPI + WebSockets (:8000)"]

    subgraph PILLARS["Autonomous Intelligence Engines"]
        PHOENIX["PHOENIX\nPyTorch Predictor + RL Healer + Chaos"]
        ORACLE["ORACLE\nSimPy Digital Twin Simulator"]
        MORPHEUS["MORPHEUS\nDEAP Genetic Architecture Evolver"]
        CHRONOS["CHRONOS\nAtomic Snapshots & Time-Travel"]
    end

    subgraph KIND["4-Node Kind Cluster (omega-cluster on Colima — $0 Local)"]
        GW["Nginx omega-gateway\n(:8080 -> NodePort 30080)"]
        CW["compute-worker (3 replicas)\nSpread across omega-worker-1..3 (:8001)"]
        SL["stateful-ledger (2 replicas)\nPostgreSQL-backed (:8002)"]
        PG["PostgreSQL 16\n(:5432 -> NodePort 30432)"]
        MINIO["MinIO S3 Vault\n(:9000/:9001 -> 30091/30092)"]
        PROM["Prometheus\n(:9090 -> NodePort 30090)"]
        GRAF["Grafana\n(:3000 -> NodePort 30030)"]
    end

    UI <-->|REST + WS /ws/telemetry| BRAIN
    BRAIN --> PILLARS
    PHOENIX & MORPHEUS & CHRONOS -->|Kubernetes API| KIND
    CHRONOS -->|S3 Snapshots| MINIO
    CHRONOS -->|SQL Dump / Restore| PG
    BRAIN -->|PromQL| PROM
    GW --> CW & SL
    SL --> PG
    PROM --> CW & SL
    GRAF --> PROM
```

---

## Repository Structure

```text
.
├── cluster/
│   └── kind-config.yaml              # 1 control-plane + 3 labeled workers + port mappings
├── k8s/
│   ├── 00-namespace-rbac.yaml        # omega namespace + omega-admin ServiceAccount & RBAC
│   ├── 01-data-layer.yaml            # PostgreSQL 16 + MinIO S3
│   ├── 02-workloads.yaml             # compute-worker, stateful-ledger, omega-config, Nginx gateway
│   └── 03-observability.yaml         # Prometheus + Grafana (anonymous iframe embed enabled)
├── workloads/
│   ├── compute-worker/               # FastAPI :8001 (/health, /metrics, /compute, /fault/*)
│   └── stateful-ledger/              # FastAPI :8002 (/health, /metrics, /records, /checksum, /fault/corrupt)
├── monitoring/
│   ├── prometheus/prometheus.yml     # Scrape config for OMEGA namespace pods & services
│   └── grafana/                      # Auto-provisioned datasource & OMEGA dashboard JSON
├── omega/
│   ├── core/                         # Config, EventBus, K8sClient (live + simulated fallback), Telemetry
│   ├── phoenix/                      # PyTorch FailurePredictor, ChaosEngine, RL AutonomousHealer
│   ├── oracle/                       # SimPy DigitalTwin & OracleSimulator
│   ├── morpheus/                     # DEAP MorpheusEvolver
│   ├── chronos/                      # MinIO/local atomic snapshots & point-in-time restore
│   ├── api/                          # FastAPI Control Plane + WebSocket /ws/telemetry
│   └── tests/                        # Pytest suite for all engines & REST endpoints
├── frontend/                         # OMEGA Mission Control React + Tailwind + Recharts UI
├── loadgen/
│   └── locustfile.py                 # Locust load generator targeting http://localhost:8080
├── start-omega.sh                    # One-click full-stack launcher (Cluster + Brain + UI)
└── scripts/
    ├── omega-up.sh                   # $0 Kind cluster + workload bootstrap
    └── omega-down.sh                 # Clean cluster teardown
```

---

## $0 Local Setup (Apple Silicon / macOS)

### Prerequisites
- **Colima** + **Docker CLI** (`brew install colima docker kubectl kind`)
- **Python 3.12** + **`uv`** (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- **Node.js 20+** (`brew install node`)

### One-Click Launch (Recommended)
Run everything — 4-node Kind cluster, PostgreSQL, MinIO, Prometheus, Grafana, microservices, OMEGA Brain (`:8000`), and Mission Control UI (`:5173`) — with a single command:
```bash
./start-omega.sh
```
Press `Ctrl+C` to stop the local servers (keeps the Kind cluster warm), or run `./start-omega.sh --down` for a full teardown.

### Manual Step-by-Step Launch
#### 1. Boot the 4-Node Kubernetes Cluster
```bash
./scripts/omega-up.sh
```
This script installs `kind` if missing, starts Colima, provisions `omega-cluster` (1 control-plane + `omega-worker-1..3`), builds and loads `omega-compute-worker:latest` and `omega-stateful-ledger:latest`, applies all `k8s/` manifests, and waits for readiness.

| Service | Local URL | Credentials |
| :--- | :--- | :--- |
| **OMEGA Mission Control** | `http://localhost:5173` | — |
| **OMEGA Brain API** | `http://localhost:8000/docs` | — |
| **Nginx OMEGA Gateway** | `http://localhost:8080` | — |
| **Grafana Dashboard** | `http://localhost:3000` | Anonymous Viewer enabled |
| **Prometheus** | `http://localhost:9090` | — |
| **MinIO S3 Console** | `http://localhost:9001` | `omegaadmin` / `omegaadmin123` |
| **PostgreSQL 16** | `localhost:5432/omega` | `omega` / `omega123` |

### 2. Start the OMEGA Brain Control Plane
```bash
uv sync
uv run uvicorn omega.api.main:app --reload --port 8000
```
> **Offline / Simulated Mode:** If the Kind cluster is not running, `K8sClient` automatically falls back to an accurate in-memory 3-worker-node model (`SIMULATED` badge in Mission Control) so every engine, chart, and test runs seamlessly anywhere.

### 3. Start Mission Control UI
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

### 4. Optional: Drive Live Load with Locust
```bash
uv run --with locust locust -f loadgen/locustfile.py --host http://localhost:8080
```

### 5. Run Verification Test Suites
```bash
uv run pytest workloads/
uv run pytest omega/tests/
cd frontend && npm run build
```

### 6. Teardown
```bash
./scripts/omega-down.sh
```

---

## Step-by-Step Live Viva Demo Script (5 Minutes)

1. **Baseline & Live Topology (0:00 – 0:45)**
   - Open `http://localhost:5173` (`OMEGA // Autonomous Cloud`).
   - Point out the top KPI bar (`~100%` Service Availability, `3 / 3` Active Nodes, live p95 latency, PyTorch device badge `MPS` / `CPU`) and the 3-node Kubernetes map (`omega-cluster-worker`, `worker2`, `worker3`). Hover any pod pill to show its frosted-glass live telemetry popover (full name, IP, age, CPU/RAM usage & limits, restarts).
   - Mention that CHRONOS automatically captured a `"Baseline Healthy"` snapshot on startup.

2. **PHOENIX — Kill a Live Worker Node, Deschedule & Self-Heal (0:45 – 1:45)**
   - Open the **PHOENIX** tab.
   - Click **Kill Worker Node** (`omega-cluster-worker2`). Watch it flip to `Cordoned`, pods drain to healthy nodes, and PyTorch Collapse Risk spike in real time.
   - Click **Execute Autonomous Recovery** (or watch the RL healer trigger after the 12s observation window): the node is uncordoned, the **LowNodeUtilization Descheduler** safely rebalances excess pods onto the recovered node, and availability returns to `~100%`.

3. **ORACLE — Auto-Predict & Forecast a 50,000 RPS Traffic Spike (1:45 – 2:45)**
   - Open the **ORACLE** tab, drag **Target Ingress Load** to `50,000 RPS`, and click **Auto-Predict Highest-Risk Failure** (scores every live node at `50,000 RPS` with PyTorch, flags the most vulnerable node automatically, and runs the SimPy failover simulation).
   - Show the predicted vs. baseline latency curve, bottleneck node, SLA breach warning, and side-by-side **Current → Recommended** specification.
   - Click **Apply Recommended Scaling** to proactively scale Kubernetes before the traffic hits.

4. **MORPHEUS — Evolve Optimal Architecture via Genetic Algorithm (2:45 – 3:45)**
   - Open the **MORPHEUS** tab.
   - Set `Target RPS = 25000`, `Generations = 10`, `Population = 16`, and click **Evolve Architecture**.
   - Show the live **Generation Fitness & Latency Evolution** chart converging across generations and compare the Baseline vs. Winning Chromosome spec table.
   - Click **Deploy Winning Architecture to Live K8s** to patch live deployments.

5. **CHRONOS — Corrupt DB + Config & Time-Travel Restore (3:45 – 4:45)**
   - Open the **CHRONOS** tab and note the healthy `omega_ledger` row count and SHA-256 checksum.
   - Switch to **PHOENIX** and click **Corrupt DB & Config** (wipes/tampers `omega_ledger` rows and degrades `compute-worker` to 1 replica).
   - Return to **CHRONOS**: show the changed SHA-256 checksum and inspect the **Snapshot Diff** against `"Baseline Healthy"`.
   - Scrub the **Timeline Slider** back to `"Baseline Healthy"` and click **Time-Travel Restore**. Watch both the Kubernetes deployment spec and the PostgreSQL ledger SHA-256 checksum return identically to the baseline.

6. **Observability Wrap-Up (4:45 – 5:00)**
   - Open the **Observability** tab to show the live embedded Grafana dashboard (`http://localhost:3000`) scraping real Prometheus metrics from `compute-worker` and `stateful-ledger`.
