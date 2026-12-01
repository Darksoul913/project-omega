#!/usr/bin/env bash
set -euo pipefail

CLUSTER_NAME="omega-cluster"

echo "==> Tearing down Project OMEGA Kind cluster '${CLUSTER_NAME}'..."
if command -v kind >/dev/null 2>&1 && kind get clusters 2>/dev/null | grep -qx "${CLUSTER_NAME}"; then
  kind delete cluster --name "${CLUSTER_NAME}"
  echo "==> Cluster '${CLUSTER_NAME}' deleted cleanly."
else
  echo "==> Cluster '${CLUSTER_NAME}' is not running (nothing to delete)."
fi
