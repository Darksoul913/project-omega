import React from "react";
import { motion } from "framer-motion";
import { Ban, Box, CheckCircle2, Cpu, HardDrive, Server, ShieldAlert } from "lucide-react";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { APPLE_EASE } from "./motion/motionTokens";

function ResourceBar({ label, value, icon: Icon }) {
  const pct = Math.max(0, Math.min(100, Number(value ?? 0)));
  const fill =
    pct >= 85 ? "bg-[#FF3B30]" : pct >= 65 ? "bg-[#FF9500]" : "bg-[#0071E3]";

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-[12px]">
        <span className="inline-flex items-center gap-1.5 text-[#6E6E73]">
          <Icon className="w-3.5 h-3.5 text-[#8E8E93]" />
          {label}
        </span>
        <span className="font-medium text-[#1D1D1F] tabular-nums">{pct.toFixed(0)}%</span>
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

export default function ClusterTopology({ nodes = [], pods = [], deployments = {} }) {
  const displayNodes =
    nodes.length > 0
      ? nodes
      : [
          { name: "omega-worker-1", status: "Ready", schedulable: true, cpu_pct: 22, mem_pct: 34, pods: [] },
          { name: "omega-worker-2", status: "Ready", schedulable: true, cpu_pct: 26, mem_pct: 38, pods: [] },
          { name: "omega-worker-3", status: "Ready", schedulable: true, cpu_pct: 19, mem_pct: 31, pods: [] },
        ];

  const podsForNode = (node) => {
    if (Array.isArray(node.pods) && node.pods.length > 0) {
      return node.pods;
    }
    return pods.filter((p) => p.node === node.name || p.node_name === node.name);
  };

  return (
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
              Live 3-node Kubernetes scheduling &amp; utilization
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {Object.entries(deployments || {}).map(([name, spec]) => (
            <span
              key={name}
              className="px-3 py-1 rounded-full bg-white/80 border border-black/[0.06] text-[12px] text-[#6E6E73] tabular-nums shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
            >
              <span className="font-medium text-[#1D1D1F]">{name}</span> ·{" "}
              <span className="text-[#0071E3] font-semibold">{spec.replicas ?? "?"}</span> replicas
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

          return (
            <motion.div
              key={node.name}
              layout
              className="rounded-[20px] bg-white/75 border border-black/[0.05] shadow-[0_2px_12px_rgba(15,23,42,0.035)] p-4.5 p-5 flex flex-col justify-between gap-4"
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
                  <span className="font-semibold text-[#1D1D1F] tabular-nums">
                    {scheduledPods.length}
                  </span>
                </div>

                <div className="flex flex-wrap gap-1.5 min-h-[28px]">
                  {scheduledPods.length === 0 ? (
                    <span className="text-[12px] text-[#8E8E93]">No workloads scheduled</span>
                  ) : (
                    scheduledPods.map((pod, idx) => {
                      const podName = typeof pod === "string" ? pod : pod.name;
                      const podStatus =
                        typeof pod === "string" ? "Running" : pod.status || "Running";
                      const isHealthy = podStatus.toLowerCase() === "running";
                      const isCompute = podName.includes("compute");
                      const isLedger = podName.includes("ledger");

                      return (
                        <span
                          key={`${podName}-${idx}`}
                          title={`${podName} (${podStatus})`}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${
                            !isHealthy
                              ? "bg-[#FF3B30]/10 text-[#D70015] border-[#FF3B30]/20"
                              : isCompute
                              ? "bg-[#0071E3]/10 text-[#0071E3] border-[#0071E3]/15"
                              : isLedger
                              ? "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/20"
                              : "bg-black/[0.04] text-[#6E6E73] border-black/[0.06]"
                          }`}
                        >
                          <span
                            className={`w-1.5 h-1.5 rounded-full ${
                              !isHealthy
                                ? "bg-[#FF3B30]"
                                : isCompute
                                ? "bg-[#0071E3]"
                                : isLedger
                                ? "bg-[#34C759]"
                                : "bg-[#8E8E93]"
                            }`}
                          />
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
  );
}
