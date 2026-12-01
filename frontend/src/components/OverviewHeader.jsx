import React from "react";
import {
  Activity,
  Cpu,
  Gauge,
  Radio,
  Server,
  ShieldAlert,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { SpringNumber } from "./motion/SpringNumber";
import { StaggerReveal } from "./motion/Reveal";

const ACCENT_MAP = {
  blue: {
    iconBg: "bg-[#0071E3]/10 text-[#0071E3]",
    spotlight: "rgba(0, 113, 227, 0.07)",
  },
  green: {
    iconBg: "bg-[#34C759]/12 text-[#248A3D]",
    spotlight: "rgba(52, 199, 89, 0.08)",
  },
  orange: {
    iconBg: "bg-[#FF9500]/12 text-[#B26200]",
    spotlight: "rgba(255, 149, 0, 0.08)",
  },
  red: {
    iconBg: "bg-[#FF3B30]/12 text-[#D70015]",
    spotlight: "rgba(255, 59, 48, 0.08)",
  },
  indigo: {
    iconBg: "bg-[#5856D6]/10 text-[#5856D6]",
    spotlight: "rgba(88, 86, 214, 0.08)",
  },
};

function KpiCard({ label, children, subtext, icon: Icon, accent = "blue", badge }) {
  const theme = ACCENT_MAP[accent] || ACCENT_MAP.blue;

  return (
    <GlassSpotlightCard
      spotlightColor={theme.spotlight}
      className="px-5 py-4 flex flex-col justify-between gap-3 transition-transform duration-300 hover:-translate-y-0.5"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12px] font-medium text-[#6E6E73] tracking-[-0.01em]">
          {label}
        </span>
        <div className={`w-8 h-8 rounded-full flex items-center justify-center ${theme.iconBg}`}>
          <Icon className="w-4 h-4" />
        </div>
      </div>

      <div className="flex items-baseline justify-between gap-2">
        <div className="text-[28px] leading-none font-semibold tracking-[-0.03em] text-[#1D1D1F] tabular-nums">
          {children}
        </div>
        {badge && (
          <span className="px-2.5 py-0.5 text-[11px] font-semibold tracking-wide rounded-full bg-[#5856D6]/10 text-[#5856D6]">
            {badge}
          </span>
        )}
      </div>

      <div className="text-[12px] text-[#6E6E73] truncate">{subtext}</div>
    </GlassSpotlightCard>
  );
}

export default function OverviewHeader({ telemetry, wsStatus }) {
  const isLive = telemetry?.mode === "live_k8s";
  const modeLabel = isLive ? "LIVE K8S" : "SIMULATED";

  const availability = Number(telemetry?.availability_pct ?? 100);
  const activeNodes = Number(telemetry?.active_nodes ?? 3);
  const totalNodes = Number(telemetry?.total_nodes ?? 3);
  const p95Latency = Number(telemetry?.p95_latency_ms ?? 0);
  const recoveryActions = Number(telemetry?.recovery_actions ?? 0);
  const collapseRisk = Number(telemetry?.collapse_risk_pct ?? 0);
  const pytorchDevice = (telemetry?.pytorch_device || "CPU").toUpperCase();
  const riskTopFactor = telemetry?.risk_top_factor || "nominal";

  const isCritical = collapseRisk >= 65 || availability < 95 || activeNodes < totalNodes;
  const isDegraded = !isCritical && (collapseRisk >= 35 || p95Latency > 120);

  const statusMeta = isCritical
    ? {
        label: "Degraded",
        dot: "bg-[#FF3B30]",
        pill: "bg-[#FF3B30]/10 text-[#D70015] border-[#FF3B30]/20",
      }
    : isDegraded
    ? {
        label: "Elevated Load",
        dot: "bg-[#FF9500]",
        pill: "bg-[#FF9500]/12 text-[#B26200] border-[#FF9500]/25",
      }
    : {
        label: "Operational",
        dot: "bg-[#34C759]",
        pill: "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/25",
      };

  return (
    <header className="space-y-6">
      {/* Floating Frosted Glass Header */}
      <div className="glass-surface rounded-[28px] px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="w-11 h-11 rounded-[16px] bg-gradient-to-br from-[#0071E3] to-[#5856D6] flex items-center justify-center text-white shadow-[0_6px_18px_rgba(0,113,227,0.28)]">
            <span className="text-[19px] font-semibold tracking-tight">Ω</span>
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[20px] font-semibold tracking-[-0.025em] text-[#1D1D1F]">
                OMEGA{" "}
                <span className="font-normal text-[#8E8E93]">Autonomous Cloud</span>
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold tracking-wide border ${
                  isLive
                    ? "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/25"
                    : "bg-[#FF9500]/12 text-[#B26200] border-[#FF9500]/25"
                }`}
              >
                <Radio className="w-3 h-3" />
                {modeLabel}
              </span>
            </div>
            <p className="text-[13px] text-[#6E6E73] mt-0.5">
              Self-Healing Kubernetes · Digital Twin · Evolutionary Architecture · Time-Travel
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <div
            className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-[12px] font-medium border ${statusMeta.pill}`}
          >
            <span className={`w-2 h-2 rounded-full ${statusMeta.dot}`} />
            {statusMeta.label}
          </div>

          <div
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[12px] font-medium border ${
              wsStatus === "connected"
                ? "bg-[#0071E3]/10 text-[#0071E3] border-[#0071E3]/20"
                : "bg-black/[0.04] text-[#6E6E73] border-black/[0.06]"
            }`}
            title="Live Telemetry Stream"
          >
            {wsStatus === "connected" ? (
              <Wifi className="w-3.5 h-3.5" />
            ) : (
              <WifiOff className="w-3.5 h-3.5" />
            )}
            <span className="capitalize">{wsStatus}</span>
          </div>
        </div>
      </div>

      {/* 5 Animated Glass KPI Cards */}
      <StaggerReveal
        stagger={50}
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4"
      >
        <KpiCard
          label="Service Availability"
          subtext={availability >= 99.5 ? "Meeting 99.9% SLA target" : "SLA degradation detected"}
          icon={ShieldCheck}
          accent={availability >= 99 ? "green" : availability >= 95 ? "orange" : "red"}
        >
          <SpringNumber value={availability} decimals={2} suffix="%" />
        </KpiCard>

        <KpiCard
          label="Active Nodes"
          subtext={
            activeNodes === totalNodes
              ? "All worker nodes schedulable"
              : `${totalNodes - activeNodes} node(s) offline or cordoned`
          }
          icon={Server}
          accent={activeNodes === totalNodes ? "blue" : "red"}
        >
          <SpringNumber value={activeNodes} decimals={0} />
          <span className="text-[18px] font-medium text-[#8E8E93] ml-1">/ {totalNodes}</span>
        </KpiCard>

        <KpiCard
          label="Live p95 Latency"
          subtext={`Ingress: ${Math.round(telemetry?.incoming_rps ?? 0).toLocaleString()} RPS`}
          icon={Gauge}
          accent={p95Latency < 80 ? "green" : p95Latency < 180 ? "orange" : "red"}
        >
          <SpringNumber value={p95Latency} decimals={1} />
          <span className="text-[15px] font-medium text-[#8E8E93] ml-1">ms</span>
        </KpiCard>

        <KpiCard
          label="Autonomous Recoveries"
          subtext={
            telemetry?.autonomy_enabled
              ? "PHOENIX RL healer active"
              : "Autonomy paused (manual)"
          }
          icon={Activity}
          accent={telemetry?.autonomy_enabled ? "indigo" : "blue"}
        >
          <SpringNumber value={recoveryActions} decimals={0} />
        </KpiCard>

        <KpiCard
          label="PyTorch Collapse Risk"
          subtext={`Top factor: ${riskTopFactor}`}
          icon={collapseRisk >= 50 ? ShieldAlert : Cpu}
          accent={collapseRisk < 30 ? "green" : collapseRisk < 65 ? "orange" : "red"}
          badge={pytorchDevice}
        >
          <SpringNumber value={collapseRisk} decimals={1} suffix="%" />
        </KpiCard>
      </StaggerReveal>
    </header>
  );
}
