const API_BASE = import.meta.env.VITE_API_BASE || "";

export async function apiRequest(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = body.detail || body.message || detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }

  return res.json();
}

export const omegaApi = {
  getHealth: () => apiRequest("/api/health"),
  getState: () => apiRequest("/api/state"),

  // PHOENIX
  killNode: (node_name) =>
    apiRequest("/api/phoenix/chaos/kill-node", {
      method: "POST",
      body: JSON.stringify({ node_name }),
    }),
  crashPod: (service = "compute-worker") =>
    apiRequest("/api/phoenix/chaos/crash-pod", {
      method: "POST",
      body: JSON.stringify({ service }),
    }),
  injectCpuSpike: (service = "compute-worker", duration_s = 20) =>
    apiRequest("/api/phoenix/chaos/cpu-spike", {
      method: "POST",
      body: JSON.stringify({ service, duration_s }),
    }),
  corruptSystem: () =>
    apiRequest("/api/phoenix/chaos/corrupt", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  resetCluster: () =>
    apiRequest("/api/phoenix/chaos/reset", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  executeHeal: () =>
    apiRequest("/api/phoenix/heal", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  descheduleRebalance: () =>
    apiRequest("/api/phoenix/deschedule", {
      method: "POST",
      body: JSON.stringify({}),
    }),
  setAutonomy: (enabled) =>
    apiRequest("/api/phoenix/autonomy", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),

  // ORACLE
  simulate: (target_rps, failed_nodes = []) =>
    apiRequest("/api/oracle/simulate", {
      method: "POST",
      body: JSON.stringify({ target_rps, failed_nodes }),
    }),
  autoPredict: (target_rps) =>
    apiRequest("/api/oracle/auto-predict", {
      method: "POST",
      body: JSON.stringify(target_rps ? { target_rps } : {}),
    }),
  applyRecommendation: (spec) =>
    apiRequest("/api/oracle/apply-recommendation", {
      method: "POST",
      body: JSON.stringify({ spec }),
    }),

  // MORPHEUS
  evolve: (target_rps, generations, pop_size) =>
    apiRequest("/api/morpheus/evolve", {
      method: "POST",
      body: JSON.stringify({ target_rps, generations, pop_size }),
    }),
  deployChromosome: (chromosome) =>
    apiRequest("/api/morpheus/deploy", {
      method: "POST",
      body: JSON.stringify({ chromosome }),
    }),

  // CHRONOS
  listSnapshots: () => apiRequest("/api/chronos/snapshots"),
  takeSnapshot: (label = "manual") =>
    apiRequest("/api/chronos/snapshots", {
      method: "POST",
      body: JSON.stringify({ label }),
    }),
  diffSnapshots: (id_a, id_b) =>
    apiRequest(
      `/api/chronos/diff?id_a=${encodeURIComponent(id_a)}&id_b=${encodeURIComponent(id_b)}`
    ),
  restoreSnapshot: (snapshotId) =>
    apiRequest(`/api/chronos/restore/${encodeURIComponent(snapshotId)}`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
};

export function getTelemetryWsUrl() {
  if (import.meta.env.VITE_WS_URL) {
    return import.meta.env.VITE_WS_URL;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/telemetry`;
}
