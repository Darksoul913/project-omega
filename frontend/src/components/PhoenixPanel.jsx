import React, { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  Bomb,
  DatabaseZap,
  Flame,
  HeartPulse,
  Loader2,
  RotateCcw,
  Scale,
  ShieldAlert,
  Skull,
  Zap,
} from "lucide-react";
import { omegaApi } from "../lib/api";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { MagneticButton } from "./motion/MagneticButton";
import { SpringNumber } from "./motion/SpringNumber";

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(255, 255, 255, 0.92)",
  backdropFilter: "blur(16px)",
  border: "1px solid rgba(0, 0, 0, 0.08)",
  borderRadius: "14px",
  boxShadow: "0 10px 28px rgba(15, 23, 42, 0.08)",
  fontSize: "12px",
  color: "#1D1D1F",
};

export default function PhoenixPanel({ telemetry, recoveryHistory = [], onActionComplete }) {
  const [selectedNode, setSelectedNode] = useState("omega-worker-2");
  const [busyAction, setBusyAction] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const nodes = telemetry?.nodes || [
    { name: "omega-worker-1" },
    { name: "omega-worker-2" },
    { name: "omega-worker-3" },
  ];

  useEffect(() => {
    if (nodes.length > 0 && !nodes.some((n) => n.name === selectedNode)) {
      const preferred = nodes.find((n) => n.name.includes("worker2")) || nodes[0];
      setSelectedNode(preferred.name);
    }
  }, [nodes, selectedNode]);

  const autonomyEnabled = Boolean(telemetry?.autonomy_enabled);
  const riskPct = Number(telemetry?.collapse_risk_pct ?? 0);
  const riskTopFactor = telemetry?.risk_top_factor || "nominal";
  const pytorchDevice = (telemetry?.pytorch_device || "CPU").toUpperCase();
  const activeCpuSpike = telemetry?.active_cpu_spike || null;
  const activePodCrash = telemetry?.active_pod_crash || null;
  const ledgerCorrupted = Boolean(telemetry?.ledger_corrupted);
  const cordonedNodes = nodes.filter((n) => n.status === "Cordoned" || n.schedulable === false);

  const history = Array.isArray(telemetry?.history) ? telemetry.history : [];
  const chartData = history.map((pt, idx) => ({
    label: pt.timestamp
      ? new Date(pt.timestamp).toLocaleTimeString([], {
          hour12: false,
          minute: "2-digit",
          second: "2-digit",
        })
      : `T-${history.length - idx}`,
    risk: Number(pt.collapse_risk_pct ?? pt.risk_pct ?? 0),
    latency: Number(pt.p95_latency_ms ?? 0),
  }));

  const runAction = async (key, fn, successLabel) => {
    setBusyAction(key);
    setFeedback(null);
    try {
      const res = await fn();
      setFeedback({ type: "ok", text: res?.message || successLabel });
      if (onActionComplete) onActionComplete();
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Action failed" });
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Chaos & Self-Healing Controls */}
        <GlassSpotlightCard
          spotlightColor="rgba(255, 59, 48, 0.06)"
          className="lg:col-span-5 p-6 flex flex-col justify-between gap-5"
        >
          <div className="space-y-5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-full bg-[#FF3B30]/10 text-[#FF3B30] flex items-center justify-center">
                  <Flame className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                    PHOENIX Self-Healing
                  </h3>
                  <p className="text-[12px] text-[#6E6E73]">Chaos injection &amp; RL recovery</p>
                </div>
              </div>
              <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#5856D6]/10 text-[#5856D6]">
                PyTorch {pytorchDevice}
              </span>
            </div>

            {/* Apple iOS-style Autonomous Healing Switch */}
            <div className="rounded-[18px] bg-white/80 border border-black/[0.06] px-4 py-3.5 flex items-center justify-between gap-3">
              <div>
                <div className="text-[13px] font-semibold text-[#1D1D1F]">
                  Autonomous Healing Loop
                </div>
                <div className="text-[12px] text-[#6E6E73] mt-0.5">
                  Auto-heals when collapse risk exceeds threshold
                </div>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={autonomyEnabled}
                aria-label="Toggle Autonomous Healing"
                disabled={busyAction === "autonomy"}
                onClick={() =>
                  runAction(
                    "autonomy",
                    () => omegaApi.setAutonomy(!autonomyEnabled),
                    `Autonomous healing ${!autonomyEnabled ? "enabled" : "paused"}`
                  )
                }
                className={`relative inline-flex h-[28px] w-[48px] shrink-0 cursor-pointer rounded-full p-[2px] transition-colors duration-200 ${
                  autonomyEnabled ? "bg-[#34C759]" : "bg-[#D2D2D7]"
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-[24px] w-[24px] transform rounded-full bg-white shadow-[0_2px_5px_rgba(0,0,0,0.18)] transition-transform duration-200 ${
                    autonomyEnabled ? "translate-x-[20px]" : "translate-x-0"
                  }`}
                />
              </button>
            </div>

            {/* Execute Autonomous Recovery */}
            <MagneticButton
              variant="primary"
              disabled={busyAction !== null}
              onClick={() =>
                runAction(
                  "heal",
                  () => omegaApi.executeHeal(),
                  "Autonomous RL recovery executed"
                )
              }
              className="w-full py-3 px-5 text-[13px]"
            >
              {busyAction === "heal" ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <HeartPulse className="w-4 h-4" />
              )}
              Execute Autonomous Recovery
            </MagneticButton>

            {/* Active Fault Indicators */}
            {(activeCpuSpike || activePodCrash || ledgerCorrupted || cordonedNodes.length > 0) && (
              <div className="flex flex-wrap gap-2">
                {cordonedNodes.map((n) => (
                  <span
                    key={n.name}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#FF3B30]/12 border border-[#FF3B30]/25 text-[#D70015]"
                  >
                    <Skull className="w-3 h-3" />
                    Node Cordoned: {n.name}
                  </span>
                ))}
                {activePodCrash && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#FF9500]/15 border border-[#FF9500]/30 text-[#B26200]">
                    <Bomb className="w-3 h-3" />
                    Pod Crash Recovering: {activePodCrash.pod_name}
                  </span>
                )}
                {activeCpuSpike && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#FF9500]/15 border border-[#FF9500]/30 text-[#B26200]">
                    <Zap className="w-3 h-3" />
                    CPU Spike Active ({activeCpuSpike.service})
                  </span>
                )}
                {ledgerCorrupted && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#FF3B30]/12 border border-[#FF3B30]/25 text-[#D70015]">
                    <DatabaseZap className="w-3 h-3" />
                    Ledger DB Corrupted — Restore in Chronos
                  </span>
                )}
              </div>
            )}

            {/* Fault Injection */}
            <div className="pt-4 border-t border-black/[0.06] space-y-3">
              <div className="text-[12px] font-medium text-[#6E6E73]">
                Live Fault Injection
              </div>

              <div className="flex gap-2">
                <select
                  value={selectedNode}
                  onChange={(e) => setSelectedNode(e.target.value)}
                  className="flex-1 rounded-full bg-white/90 border border-black/[0.09] px-4 py-2 text-[12px] font-medium text-[#1D1D1F] focus:outline-none focus:ring-2 focus:ring-[#0071E3]/25 focus:border-[#0071E3]"
                >
                  {nodes.map((n) => (
                    <option key={n.name} value={n.name}>
                      {n.name}
                    </option>
                  ))}
                </select>
                <MagneticButton
                  variant="danger"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "kill-node",
                      () => omegaApi.killNode(selectedNode),
                      `Cordoned & drained ${selectedNode}`
                    )
                  }
                  className="px-4 py-2 text-[12px]"
                >
                  {busyAction === "kill-node" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Skull className="w-3.5 h-3.5" />
                  )}
                  Kill Worker Node
                </MagneticButton>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <MagneticButton
                  variant="warning"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "crash-pod",
                      () => omegaApi.crashPod("compute-worker"),
                      "Terminated compute-worker pod"
                    )
                  }
                  className="px-3.5 py-2.5 text-[12px]"
                >
                  {busyAction === "crash-pod" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Bomb className="w-3.5 h-3.5" />
                  )}
                  Crash Pod
                </MagneticButton>

                <MagneticButton
                  variant="warning"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "cpu-spike",
                      () => omegaApi.injectCpuSpike("compute-worker", 20),
                      "Injected 20s CPU spike"
                    )
                  }
                  className="px-3.5 py-2.5 text-[12px]"
                >
                  {busyAction === "cpu-spike" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Zap className="w-3.5 h-3.5" />
                  )}
                  Inject CPU Spike
                </MagneticButton>

                <MagneticButton
                  variant="danger"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "corrupt",
                      () => omegaApi.corruptSystem(),
                      "Corrupted Ledger DB & degraded replicas"
                    )
                  }
                  className="px-3.5 py-2.5 text-[12px]"
                >
                  {busyAction === "corrupt" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <DatabaseZap className="w-3.5 h-3.5" />
                  )}
                  Corrupt DB &amp; Config
                </MagneticButton>

                <MagneticButton
                  variant="secondary"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "reset",
                      () => omegaApi.resetCluster(),
                      "Cluster reset to healthy baseline"
                    )
                  }
                  className="px-3.5 py-2.5 text-[12px]"
                >
                  {busyAction === "reset" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <RotateCcw className="w-3.5 h-3.5" />
                  )}
                  Reset Cluster
                </MagneticButton>

                <MagneticButton
                  variant="secondary"
                  disabled={busyAction !== null}
                  onClick={() =>
                    runAction(
                      "deschedule",
                      () => omegaApi.descheduleRebalance(),
                      "Descheduler rebalanced workloads"
                    )
                  }
                  className="col-span-2 px-3.5 py-2.5 text-[12px]"
                >
                  {busyAction === "deschedule" ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Scale className="w-3.5 h-3.5 text-[#0071E3]" />
                  )}
                  Descheduler: Rebalance Underutilized Nodes
                </MagneticButton>
              </div>
            </div>
          </div>

          {feedback && (
            <div
              className={`rounded-[14px] px-3.5 py-2.5 text-[12px] font-medium border ${
                feedback.type === "ok"
                  ? "bg-[#34C759]/10 border-[#34C759]/25 text-[#248A3D]"
                  : "bg-[#FF3B30]/10 border-[#FF3B30]/25 text-[#D70015]"
              }`}
            >
              {feedback.text}
            </div>
          )}
        </GlassSpotlightCard>

        {/* Live PyTorch Collapse Risk Trend Chart */}
        <GlassSpotlightCard className="lg:col-span-7 p-6 flex flex-col justify-between gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-full bg-[#0071E3]/10 text-[#0071E3] flex items-center justify-center">
                <ShieldAlert className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  PyTorch Collapse Risk Forecast
                </h3>
                <p className="text-[12px] text-[#6E6E73]">
                  Dominant factor:{" "}
                  <span className="font-medium text-[#1D1D1F]">{riskTopFactor}</span>
                </p>
              </div>
            </div>

            <div className="text-right">
              <div
                className={`text-[28px] leading-none font-semibold tracking-[-0.03em] tabular-nums ${
                  riskPct >= 65
                    ? "text-[#FF3B30]"
                    : riskPct >= 35
                    ? "text-[#FF9500]"
                    : "text-[#34C759]"
                }`}
              >
                <SpringNumber value={riskPct} decimals={1} suffix="%" />
              </div>
              <div className="text-[11px] text-[#8E8E93] mt-1">Current Risk</div>
            </div>
          </div>

          <div className="h-64 w-full">
            {chartData.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
                  <defs>
                    <linearGradient id="appleRiskFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#FF3B30" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#FF3B30" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#E5E5EA" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="label"
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#8E8E93" }}
                    tickLine={false}
                  />
                  <YAxis
                    domain={[0, 100]}
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#8E8E93" }}
                    tickLine={false}
                    axisLine={false}
                    unit="%"
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="risk"
                    name="Collapse Risk (%)"
                    stroke="#FF3B30"
                    strokeWidth={2.25}
                    fill="url(#appleRiskFill)"
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[13px] text-[#8E8E93] rounded-[18px] bg-black/[0.02] border border-dashed border-black/[0.08]">
                Awaiting live telemetry samples from /ws/telemetry…
              </div>
            )}
          </div>
        </GlassSpotlightCard>
      </div>

      {/* RL Recovery Action History */}
      <GlassSpotlightCard className="p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-[#34C759]/12 text-[#248A3D] flex items-center justify-center">
              <Activity className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Autonomous Recovery History
              </h3>
              <p className="text-[12px] text-[#6E6E73]">
                Decisions selected by the PHOENIX contextual bandit
              </p>
            </div>
          </div>
          <span className="text-[12px] font-medium text-[#6E6E73] tabular-nums">
            {recoveryHistory.length} action(s)
          </span>
        </div>

        {recoveryHistory.length === 0 ? (
          <div className="rounded-[18px] bg-black/[0.02] border border-black/[0.05] px-4 py-7 text-center text-[13px] text-[#8E8E93]">
            No recoveries recorded yet. Inject a fault or run{" "}
            <span className="font-medium text-[#0071E3]">Execute Autonomous Recovery</span>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead>
                <tr className="border-b border-[#E5E5EA] text-[11px] font-semibold uppercase tracking-wider text-[#8E8E93]">
                  <th className="py-2.5 pr-4">Time</th>
                  <th className="py-2.5 pr-4">Action</th>
                  <th className="py-2.5 pr-4">Trigger</th>
                  <th className="py-2.5 pr-4">Risk Before</th>
                  <th className="py-2.5">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5E5EA]/70">
                {recoveryHistory.slice(0, 8).map((item, idx) => (
                  <tr key={item.id || idx} className="text-[#1D1D1F]">
                    <td className="py-3 pr-4 text-[12px] text-[#6E6E73] tabular-nums whitespace-nowrap">
                      {item.timestamp
                        ? new Date(item.timestamp).toLocaleTimeString([], { hour12: false })
                        : "—"}
                    </td>
                    <td className="py-3 pr-4">
                      <span className="px-2.5 py-0.5 rounded-full bg-[#0071E3]/10 text-[#0071E3] text-[11px] font-semibold">
                        {item.action || item.selected_action || "heal"}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-[#6E6E73]">
                      {item.reason || item.trigger || "autonomous"}
                    </td>
                    <td className="py-3 pr-4 tabular-nums font-medium">
                      {item.risk_before != null
                        ? `${Number(item.risk_before).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-3 text-[#248A3D] font-medium">
                      {item.detail || item.message || item.status || "Recovered"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </GlassSpotlightCard>
    </div>
  );
}
