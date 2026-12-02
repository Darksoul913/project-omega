import React, { useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Ban,
  Box,
  CheckCircle2,
  Clock,
  Cpu,
  HardDrive,
  Network,
  RefreshCw,
  Server,
  ShieldAlert,
  Skull,
} from "lucide-react";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { APPLE_EASE, APPLE_SPRING } from "./motion/motionTokens";

function ResourceBar({ label, value, detail, icon: Icon }) {
  const pct = Math.max(0, Math.min(100, Number(value ?? 0)));
  const fill =
    pct >= 85 ? "bg-[#FF3B30]" : pct >= 65 ? "bg-[#FF9500]" : "bg-[#0071E3]";

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-[12px]">
        <span className="inline-flex items-center gap-1.5 text-[#6E6E73]">
          {Icon && <Icon className="w-3.5 h-3.5 text-[#8E8E93]" />}
          {label}
        </span>
        <span className="font-medium text-[#1D1D1F] tabular-nums">
          {detail ? `${detail} (${pct.toFixed(0)}%)` : `${pct.toFixed(0)}%`}
        </span>
      </div>
      <div className="h-[6px] rounded-full bg-black/[0.06] overflow-hidden">
        <motion.div
          className={`h-full rounded-full ${fill}`}
          initial={false}
          animate={{ width: `${pct}%` }}
          transition={{ duration: 0.45, ease: APPLE_EASE }}
        />
      </div>
    </div>
  );
}

function getNodeStatusMeta(node) {
  const statusStr = String(node?.status || "Ready").toLowerCase();
  const unschedulable = node?.schedulable === false || statusStr.includes("cordoned");
  const degraded =
    statusStr.includes("degraded") ||
    statusStr.includes("notready") ||
    statusStr.includes("down") ||
    statusStr.includes("offline");

  if (unschedulable) {
    return {
      label: "Cordoned",
      badge: "bg-[#FF9500]/12 text-[#B26200] border-[#FF9500]/25",
      dot: "bg-[#FF9500]",
      icon: Ban,
    };
  }
  if (degraded) {
    return {
      label: "Degraded",
      badge: "bg-[#FF3B30]/10 text-[#D70015] border-[#FF3B30]/25",
      dot: "bg-[#FF3B30]",
      icon: ShieldAlert,
    };
  }
  return {
    label: "Ready",
    badge: "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/25",
    dot: "bg-[#34C759]",
    icon: CheckCircle2,
  };
}

function PodHoverPopover({ pod, rect }) {
  if (!pod || !rect || typeof document === "undefined") return null;

  const POPOVER_W = 316;
  const vw = window.innerWidth;
  const preferredLeft = rect.left + rect.width / 2 - POPOVER_W / 2;
  const left = Math.max(12, Math.min(vw - POPOVER_W - 12, preferredLeft));
  const showBelow = rect.top < 270;
  const top = showBelow ? rect.bottom + 10 : rect.top - 10;

  const statusLower = String(pod.status || "Running").toLowerCase();
  const isCrashed =
    Boolean(pod.crashed) ||
    statusLower.includes("crash") ||
    statusLower.includes("terminat") ||
    statusLower.includes("fail");
  const isStarting = statusLower.includes("start") || statusLower.includes("pend");

  const statusPill = isCrashed
    ? "bg-[#FF3B30]/12 text-[#D70015] border-[#FF3B30]/25"
    : isStarting
    ? "bg-[#FF9500]/12 text-[#B26200] border-[#FF9500]/25"
    : "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/25";

  return createPortal(
    <motion.div
      initial={{ opacity: 0, y: showBelow ? -6 : 6, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: showBelow ? -4 : 4, scale: 0.97 }}
      transition={APPLE_SPRING}
      style={{
        position: "fixed",
        left,
        top,
        width: POPOVER_W,
        transform: showBelow ? "translateY(0)" : "translateY(-100%)",
        zIndex: 9999,
        pointerEvents: "none",
      }}
      className="rounded-[20px] bg-white/92 backdrop-blur-2xl backdrop-saturate-150 border border-black/[0.08] shadow-[0_20px_48px_rgba(15,23,42,0.14),inset_0_1px_0_rgba(255,255,255,0.95)] p-4 space-y-3 text-[#1D1D1F]"
    >
      {/* Header: Full Pod Name + Status */}
      <div className="space-y-1.5">
        <div className="flex items-start justify-between gap-2">
          <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#8E8E93]">
            {pod.service || "workload"}
          </div>
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0 ${statusPill}`}
          >
            {pod.status || "Running"}
          </span>
        </div>
        <div className="text-[12.5px] font-mono font-semibold text-[#1D1D1F] break-all leading-snug">
          {pod.name}
        </div>
      </div>

      {/* Live CPU & Memory Usage */}
      <div className="space-y-2.5 pt-2.5 border-t border-black/[0.06]">
        <ResourceBar
          label="CPU Usage"
          value={pod.cpu_pct ?? 0}
          detail={`${pod.cpu_m ?? 0}m / ${pod.cpu_limit_m ?? 500}m`}
          icon={Cpu}
        />
        <ResourceBar
          label="Memory Usage"
          value={pod.mem_pct ?? 0}
          detail={`${pod.mem_mb ?? 0}Mi / ${pod.mem_limit_mb ?? 256}Mi`}
          icon={HardDrive}
        />
      </div>

      {/* Metadata Grid */}
      <div className="grid grid-cols-2 gap-2 pt-2.5 border-t border-black/[0.06] text-[11px]">
        <div className="rounded-[12px] bg-black/[0.03] px-2.5 py-1.5">
          <div className="text-[#8E8E93] flex items-center gap-1">
            <Network className="w-3 h-3" /> Pod IP
          </div>
          <div className="font-mono font-medium text-[#1D1D1F] mt-0.5 tabular-nums">
            {pod.ip || "—"}
          </div>
        </div>
        <div className="rounded-[12px] bg-black/[0.03] px-2.5 py-1.5">
          <div className="text-[#8E8E93] flex items-center gap-1">
            <Clock className="w-3 h-3" /> Age · Restarts
          </div>
          <div className="font-medium text-[#1D1D1F] mt-0.5 tabular-nums">
            {pod.age || "—"} ·{" "}
            <span className={Number(pod.restarts || 0) > 0 ? "text-[#D70015] font-semibold" : ""}>
              {pod.restarts ?? 0}
            </span>
          </div>
        </div>
        <div className="col-span-2 rounded-[12px] bg-black/[0.03] px-2.5 py-1.5">
          <div className="text-[#8E8E93] flex items-center gap-1">
            <Server className="w-3 h-3" /> Node · Image
          </div>
          <div className="font-mono text-[10.5px] text-[#1D1D1F] truncate mt-0.5">
            {pod.node || "unscheduled"} · {pod.image || "omega-workload:latest"}
          </div>
        </div>
      </div>
    </motion.div>,
    document.body
  );
}

export default function ClusterTopology({
  nodes = [],
  pods = [],
  deployments = {},
  activePodCrash = null,
}) {
  const [hoveredPod, setHoveredPod] = useState(null);

  const displayNodes =
    nodes.length > 0
      ? nodes
      : [
          { name: "omega-worker-1", status: "Ready", schedulable: true, cpu_pct: 22, mem_pct: 34, pods: [] },
          { name: "omega-worker-2", status: "Ready", schedulable: true, cpu_pct: 26, mem_pct: 38, pods: [] },
          { name: "omega-worker-3", status: "Ready", schedulable: true, cpu_pct: 19, mem_pct: 31, pods: [] },
        ];

  const podByName = useMemo(() => {
    const map = new Map();
    for (const p of pods || []) {
      if (p && p.name) map.set(p.name, p);
    }
    return map;
  }, [pods]);

  const podsForNode = (node) => {
    const richFromPods = (pods || []).filter(
      (p) => p.node === node.name || p.node_name === node.name
    );
    if (richFromPods.length > 0) {
      return richFromPods;
    }
    if (Array.isArray(node.pods) && node.pods.length > 0) {
      return node.pods.map((item) => {
        if (typeof item === "string") {
          return (
            podByName.get(item) || {
              name: item,
              service: item.rsplit ? item : item.split("-").slice(0, 2).join("-"),
              node: node.name,
              status: "Running",
              restarts: 0,
            }
          );
        }
        return item;
      });
    }
    return [];
  };

  return (
    <>
      <GlassSpotlightCard className="p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-[#0071E3]/10 text-[#0071E3] flex items-center justify-center">
              <Server className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Cluster Topology
              </h2>
              <p className="text-[12px] text-[#6E6E73]">
                Live 3-node Kubernetes scheduling &amp; utilization · hover any pod for live stats
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activePodCrash && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FF3B30]/12 border border-[#FF3B30]/25 text-[12px] font-semibold text-[#D70015] animate-pulse">
                <Skull className="w-3.5 h-3.5" />
                Pod Crash: {activePodCrash.pod_name} (Respawning)
              </span>
            )}
            {Object.entries(deployments || {}).map(([name, spec]) => (
              <span
                key={name}
                className="px-3 py-1 rounded-full bg-white/80 border border-black/[0.06] text-[12px] text-[#6E6E73] tabular-nums shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
              >
                <span className="font-medium text-[#1D1D1F]">{name}</span> ·{" "}
                <span className="text-[#0071E3] font-semibold">{spec.replicas ?? "?"}</span>{" "}
                replicas
                {spec.cpu_limit_m ? ` · ${spec.cpu_limit_m}m` : ""}
              </span>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {displayNodes.map((node) => {
            const statusMeta = getNodeStatusMeta(node);
            const StatusIcon = statusMeta.icon;
            const scheduledPods = podsForNode(node);
            const crashedCount = scheduledPods.filter(
              (p) =>
                p.crashed ||
                String(p.status || "").toLowerCase().includes("crash") ||
                String(p.status || "").toLowerCase().includes("terminat")
            ).length;
            const runningCount = scheduledPods.length - crashedCount;

            return (
              <motion.div
                key={node.name}
                layout
                className={`rounded-[20px] bg-white/75 border shadow-[0_2px_12px_rgba(15,23,42,0.035)] p-5 flex flex-col justify-between gap-4 transition-colors ${
                  crashedCount > 0 ? "border-[#FF3B30]/35" : "border-black/[0.05]"
                }`}
              >
                <div className="space-y-4">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`w-2 h-2 rounded-full shrink-0 ${statusMeta.dot}`} />
                      <span className="text-[13px] font-semibold text-[#1D1D1F] tracking-[-0.01em] truncate">
                        {node.name}
                      </span>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${statusMeta.badge}`}
                    >
                      <StatusIcon className="w-3 h-3" />
                      {statusMeta.label}
                    </span>
                  </div>

                  <div className="space-y-3">
                    <ResourceBar label="CPU" value={node.cpu_pct} icon={Cpu} />
                    <ResourceBar label="Memory" value={node.mem_pct} icon={HardDrive} />
                  </div>
                </div>

                <div className="pt-3.5 border-t border-black/[0.06] space-y-2.5">
                  <div className="flex items-center justify-between text-[12px] text-[#6E6E73]">
                    <span className="inline-flex items-center gap-1.5">
                      <Box className="w-3.5 h-3.5 text-[#8E8E93]" />
                      Scheduled Pods
                    </span>
                    <span className="font-semibold text-[#1D1D1F] tabular-nums flex items-center gap-1.5">
                      {crashedCount > 0 ? (
                        <>
                          <span>{runningCount} ready</span>
                          <span className="text-[#D70015]">· {crashedCount} crashed</span>
                        </>
                      ) : (
                        scheduledPods.length
                      )}
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-1.5 min-h-[28px]">
                    {scheduledPods.length === 0 ? (
                      <span className="text-[12px] text-[#8E8E93]">No workloads scheduled</span>
                    ) : (
                      scheduledPods.map((pod, idx) => {
                        const podName = pod.name || "unknown-pod";
                        const podStatus = pod.status || "Running";
                        const statusLower = podStatus.toLowerCase();
                        const isCrashed =
                          Boolean(pod.crashed) ||
                          statusLower.includes("crash") ||
                          statusLower.includes("terminat") ||
                          statusLower.includes("fail");
                        const isStarting =
                          statusLower.includes("start") || statusLower.includes("pend");
                        const isCompute = podName.includes("compute");
                        const isLedger = podName.includes("ledger");

                        return (
                          <span
                            key={`${podName}-${idx}`}
                            onMouseEnter={(e) => {
                              const rect = e.currentTarget.getBoundingClientRect();
                              setHoveredPod({ pod, rect });
                            }}
                            onMouseLeave={() => setHoveredPod(null)}
                            className={`cursor-pointer inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border transition-all hover:scale-[1.03] hover:shadow-sm ${
                              isCrashed
                                ? "bg-[#FF3B30]/12 text-[#D70015] border-[#FF3B30]/35 animate-pulse"
                                : isStarting
                                ? "bg-[#FF9500]/14 text-[#B26200] border-[#FF9500]/30"
                                : isCompute
                                ? "bg-[#0071E3]/10 text-[#0071E3] border-[#0071E3]/15"
                                : isLedger
                                ? "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/20"
                                : "bg-black/[0.04] text-[#6E6E73] border-black/[0.06]"
                            }`}
                          >
                            {isCrashed ? (
                              <Skull className="w-3 h-3 shrink-0 text-[#D70015]" />
                            ) : isStarting ? (
                              <RefreshCw className="w-3 h-3 shrink-0 animate-spin text-[#B26200]" />
                            ) : (
                              <span
                                className={`w-1.5 h-1.5 rounded-full ${
                                  isCompute
                                    ? "bg-[#0071E3]"
                                    : isLedger
                                    ? "bg-[#34C759]"
                                    : "bg-[#8E8E93]"
                                }`}
                              />
                            )}
                            {podName.length > 22 ? `${podName.slice(0, 20)}…` : podName}
                          </span>
                        );
                      })
                    )}
                  </div>
                </div>
              </motion.div>
            );
          })}
        </div>
      </GlassSpotlightCard>

      <AnimatePresence>
        {hoveredPod && <PodHoverPopover pod={hoveredPod.pod} rect={hoveredPod.rect} />}
      </AnimatePresence>
    </>
  );
}
