#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

BRAIN_PID=""
UI_PID=""
LOG_DIR="${ROOT_DIR}/.omega_logs"
mkdir -p "$LOG_DIR"

cleanup() {
  echo ""
  echo "==> Shutting down OMEGA Brain and Mission Control UI..."
  [[ -n "$UI_PID" ]] && kill "$UI_PID" 2>/dev/null || true
  [[ -n "$BRAIN_PID" ]] && kill "$BRAIN_PID" 2>/dev/null || true
  wait "$UI_PID" "$BRAIN_PID" 2>/dev/null || true
  echo "==> Local servers stopped. (Run './scripts/omega-down.sh' to also delete the Kind cluster.)"
}
trap cleanup INT TERM EXIT

if [[ "${1:-}" == "--down" || "${1:-}" == "--stop" ]]; then
  echo "==> Stopping local OMEGA servers and tearing down Kind cluster..."
  lsof -ti:8000 | xargs kill -9 2>/dev/null || true
  lsof -ti:5173 | xargs kill -9 2>/dev/null || true
  ./scripts/omega-down.sh
  trap - INT TERM EXIT
  exit 0
fi

echo "=================================================================="
echo "  PROJECT OMEGA — Full-Stack One-Click Launcher"
echo "=================================================================="

echo ""
echo "==> [Step 1/4] Bringing up 4-node Kind Kubernetes cluster & workloads..."
./scripts/omega-up.sh

echo ""
echo "==> [Step 2/4] Ensuring Python (uv) & Frontend (npm) dependencies..."
if [[ ! -d "${ROOT_DIR}/.venv" ]]; then
  uv sync
fi
if [[ ! -d "${ROOT_DIR}/frontend/node_modules" ]]; then
  npm --prefix frontend install
fi

echo ""
echo "==> [Step 3/4] Starting OMEGA Brain (FastAPI + PyTorch + SimPy + DEAP) on :8000..."
lsof -ti:8000 | xargs kill -9 2>/dev/null || true
uv run uvicorn omega.api.main:app --host 0.0.0.0 --port 8000 \
  >"${LOG_DIR}/omega-brain.log" 2>&1 &
BRAIN_PID=$!

for i in $(seq 1 40); do
  if curl -fsS http://localhost:8000/api/health >/dev/null 2>&1; then
    echo "    OMEGA Brain is healthy at http://localhost:8000"
    break
  fi
  if ! kill -0 "$BRAIN_PID" 2>/dev/null; then
    echo "ERROR: OMEGA Brain exited early. Check ${LOG_DIR}/omega-brain.log" >&2
    tail -n 30 "${LOG_DIR}/omega-brain.log" >&2 || true
    exit 1
  fi
  sleep 1
done

echo ""
echo "==> [Step 4/4] Starting OMEGA Mission Control UI on :5173..."
lsof -ti:5173 | xargs kill -9 2>/dev/null || true
npm --prefix frontend run dev -- --host 0.0.0.0 --port 5173 \
  >"${LOG_DIR}/frontend.log" 2>&1 &
UI_PID=$!

for i in $(seq 1 30); do
  if curl -fsS http://localhost:5173 >/dev/null 2>&1; then
    echo "    OMEGA Mission Control is live at http://localhost:5173"
    break
  fi
  if ! kill -0 "$UI_PID" 2>/dev/null; then
    echo "ERROR: Frontend exited early. Check ${LOG_DIR}/frontend.log" >&2
    tail -n 30 "${LOG_DIR}/frontend.log" >&2 || true
    exit 1
  fi
  sleep 1
done

echo ""
echo "=================================================================="
echo "  PROJECT OMEGA IS LIVE!"
echo "=================================================================="
echo "  Mission Control UI : http://localhost:5173"
echo "  OMEGA Brain API    : http://localhost:8000/docs"
echo "  Workload Gateway   : http://localhost:8080/health"
echo "  Grafana            : http://localhost:3000"
echo "  Prometheus         : http://localhost:9090"
echo "  MinIO S3 Console   : http://localhost:9001 (omegaadmin / omegaadmin123)"
echo ""
echo "  Logs               : ${LOG_DIR}/"
echo "  Stop servers       : Press Ctrl+C"
echo "  Full teardown      : ./start-omega.sh --down"
echo "=================================================================="

if command -v open >/dev/null 2>&1; then
  open http://localhost:5173 >/dev/null 2>&1 || true
fi

wait "$BRAIN_PID" "$UI_PID"
