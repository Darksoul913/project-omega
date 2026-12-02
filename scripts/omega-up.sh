#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

CLUSTER_NAME="omega-cluster"
NAMESPACE="omega"

echo "==> [1/7] Checking prerequisites (kind, kubectl, docker/colima)..."
if ! command -v kind >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    echo "    Installing kind via Homebrew..."
    brew install kind
  else
    echo "ERROR: 'kind' is not installed and Homebrew is unavailable. Install kind first." >&2
    exit 1
  fi
fi

if ! command -v kubectl >/dev/null 2>&1; then
  echo "ERROR: 'kubectl' is not installed. Install via 'brew install kubectl'." >&2
  exit 1
fi

if command -v colima >/dev/null 2>&1; then
  if ! colima status >/dev/null 2>&1; then
    echo "    Starting Colima VM for Apple Silicon (6 CPU, 12GB RAM)..."
    colima start --cpu 6 --memory 12 --disk 40
  else
    echo "    Colima is already running."
  fi
  echo "    Ensuring Colima inotify limits support 4-node Kind cluster..."
  colima ssh -- sudo sysctl -w fs.inotify.max_user_instances=1024 fs.inotify.max_user_watches=524288 >/dev/null 2>&1 || true
fi

if ! docker info >/dev/null 2>&1; then
  echo "ERROR: Docker daemon is not reachable. Start Colima or Docker Desktop first." >&2
  exit 1
fi

echo "==> [2/7] Creating 4-node Kind cluster '${CLUSTER_NAME}'..."
if kind get clusters 2>/dev/null | grep -qx "${CLUSTER_NAME}"; then
  echo "    Cluster '${CLUSTER_NAME}' already exists; reusing it."
else
  kind create cluster --config cluster/kind-config.yaml
fi
kubectl cluster-info --context "kind-${CLUSTER_NAME}" >/dev/null

echo "==> [3/7] Building OMEGA workload images..."
docker build -t omega-compute-worker:latest ./workloads/compute-worker
docker build -t omega-stateful-ledger:latest ./workloads/stateful-ledger

echo "==> [4/7] Loading workload images into Kind cluster..."
kind load docker-image omega-compute-worker:latest --name "${CLUSTER_NAME}"
kind load docker-image omega-stateful-ledger:latest --name "${CLUSTER_NAME}"

echo "==> [5/7] Applying namespace, RBAC, and Grafana dashboard ConfigMap..."
kubectl apply -f k8s/00-namespace-rbac.yaml
kubectl create configmap grafana-dashboard \
  --from-file=omega.json=monitoring/grafana/dashboards/omega.json \
  -n "${NAMESPACE}" --dry-run=client -o yaml | kubectl apply -f -

echo "==> [6/7] Deploying data layer, workloads, gateway, and observability..."
kubectl apply -f k8s/01-data-layer.yaml
kubectl apply -f k8s/02-workloads.yaml
kubectl apply -f k8s/03-observability.yaml

echo "==> [7/7] Waiting for all OMEGA deployments to become ready..."
for deploy in postgres minio compute-worker stateful-ledger omega-gateway prometheus grafana; do
  echo "    Waiting for deployment/${deploy}..."
  kubectl rollout status "deployment/${deploy}" -n "${NAMESPACE}" --timeout=180s
done

echo ""
echo "=================================================================="
echo "  Project OMEGA 4-Node Kubernetes Cluster is LIVE!"
echo "=================================================================="
kubectl get nodes -o wide
echo ""
kubectl get pods,svc -n "${NAMESPACE}"
echo ""
echo "Endpoints:"
echo "  OMEGA Gateway     : http://localhost:8080  (/health, /compute, /ledger/records)"
echo "  Prometheus        : http://localhost:9090"
echo "  Grafana           : http://localhost:3000"
echo "  MinIO S3 API      : http://localhost:9000  (Console: http://localhost:9001)"
echo "  PostgreSQL        : postgresql://omega:omega123@localhost:5432/omega"
echo ""
echo "Next steps:"
echo "  1. Start OMEGA Brain : uv run uvicorn omega.api.main:app --reload --port 8000"
echo "  2. Start Mission UI  : cd frontend && npm run dev"
echo "=================================================================="
