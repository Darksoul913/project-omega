import React, { useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Eye,
  Loader2,
  Play,
  Rocket,
  ServerCrash,
  Sparkles,
} from "lucide-react";
import { omegaApi } from "../lib/api";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { MagneticButton } from "./motion/MagneticButton";

const RPS_PRESETS = [1000, 10000, 25000, 50000, 100000];
const DEFAULT_NODES = ["omega-worker-1", "omega-worker-2", "omega-worker-3"];

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(255, 255, 255, 0.92)",
  backdropFilter: "blur(16px)",
  border: "1px solid rgba(0, 0, 0, 0.08)",
  borderRadius: "14px",
  boxShadow: "0 10px 28px rgba(15, 23, 42, 0.08)",
  fontSize: "12px",
  color: "#1D1D1F",
};

export default function OraclePanel({ telemetry, onApplied }) {
  const [targetRps, setTargetRps] = useState(25000);
  const [failedNodes, setFailedNodes] = useState([]);
  const [running, setRunning] = useState(false);
  const [autoPredicting, setAutoPredicting] = useState(false);
  const [applying, setApplying] = useState(false);
  const [result, setResult] = useState(null);
  const [feedback, setFeedback] = useState(null);

  const nodeNames =
    telemetry?.nodes?.length > 0
      ? telemetry.nodes.map((n) => n.name)
      : DEFAULT_NODES;

  const toggleNode = (name) => {
    setFailedNodes((prev) =>
      prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name]
    );
  };

  const handleSimulate = async () => {
    setRunning(true);
    setFeedback(null);
    try {
      const data = await omegaApi.simulate(Number(targetRps), failedNodes);
      setResult(data);
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Simulation failed" });
    } finally {
      setRunning(false);
    }
  };

  const handleAutoPredict = async () => {
    setAutoPredicting(true);
    setFeedback(null);
    try {
      const data = await omegaApi.autoPredict();
      setResult(data);
      if (data?.target_rps) setTargetRps(Number(data.target_rps));
      if (Array.isArray(data?.failed_nodes)) setFailedNodes(data.failed_nodes);
      const predicted = data?.auto_prediction?.predicted_failing_node;
      if (predicted) {
        setFeedback({
          type: "ok",
          text: `Auto-detected highest-risk node: ${predicted} (${data.auto_prediction.node_risk_pct}% risk)`,
        });
      }
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Auto-prediction failed" });
    } finally {
      setAutoPredicting(false);
    }
  };

  const handleApply = async () => {
    if (!result?.recommended_spec) return;
    setApplying(true);
    setFeedback(null);
    try {
      const res = await omegaApi.applyRecommendation(result.recommended_spec);
      setFeedback({
        type: "ok",
        text: res?.message || "Recommended scaling spec applied to cluster",
      });
      if (onApplied) onApplied();
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Failed to apply recommendation" });
    } finally {
      setApplying(false);
    }
  };

  const series = result?.latency_series || [];
  const liveCompute = telemetry?.deployments?.["compute-worker"] || {};
  const liveLedger = telemetry?.deployments?.["stateful-ledger"] || {};
  const currentSpec = result?.current_spec || {
    worker_replicas: liveCompute.replicas ?? 3,
    ledger_replicas: liveLedger.replicas ?? 2,
    cpu_limit_m: liveCompute.cpu_limit_m ?? 500,
    mem_limit_mb: liveCompute.mem_limit_mb ?? 256,
    hpa_cpu_target: liveCompute.hpa_cpu_target ?? 70,
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Controls */}
      <GlassSpotlightCard className="lg:col-span-4 p-6 flex flex-col justify-between gap-5">
        <div className="space-y-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-full bg-[#0071E3]/10 text-[#0071E3] flex items-center justify-center">
                <Eye className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  ORACLE Digital Twin
                </h3>
                <p className="text-[12px] text-[#6E6E73]">SimPy traffic forecasting</p>
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#0071E3]/10 text-[#0071E3]">
              SimPy
            </span>
          </div>

          {/* Target RPS Slider */}
          <div className="space-y-3">
            <div className="flex items-baseline justify-between">
              <label className="text-[13px] font-medium text-[#1D1D1F]">
                Target Ingress Load
              </label>
              <span className="text-[15px] font-semibold text-[#0071E3] tabular-nums">
                {Number(targetRps).toLocaleString()} RPS
              </span>
            </div>
            <input
              type="range"
              min={100}
              max={100000}
              step={100}
              value={targetRps}
              onChange={(e) => setTargetRps(Number(e.target.value))}
              className="w-full apple-slider"
            />
            <div className="flex items-center justify-between text-[11px] text-[#8E8E93] tabular-nums">
              <span>100</span>
              <span>50k</span>
              <span>100k RPS</span>
            </div>

            <div className="flex flex-wrap gap-1.5 pt-1">
              {RPS_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setTargetRps(preset)}
                  className={`px-3 py-1 rounded-full text-[11px] font-medium transition ${
                    targetRps === preset
                      ? "bg-[#0071E3] text-white shadow-[0_2px_8px_rgba(0,113,227,0.25)]"
                      : "bg-white/80 text-[#6E6E73] border border-black/[0.07] hover:text-[#1D1D1F]"
                  }`}
                >
                  {preset >= 1000 ? `${preset / 1000}k` : preset}
                </button>
              ))}
            </div>
          </div>

          {/* Worker Node Failure Checkboxes */}
          <div className="space-y-2.5 pt-4 border-t border-black/[0.06]">
            <div className="flex items-center gap-1.5 text-[12px] font-medium text-[#6E6E73]">
              <ServerCrash className="w-3.5 h-3.5 text-[#FF9500]" />
              Simulate Worker Node Failures
            </div>
            <div className="space-y-2">
              {nodeNames.map((name) => {
                const checked = failedNodes.includes(name);
                return (
                  <label
                    key={name}
                    className={`flex items-center justify-between px-3.5 py-2.5 rounded-[14px] border cursor-pointer transition ${
                      checked
                        ? "bg-[#FF3B30]/8 border-[#FF3B30]/25 text-[#D70015]"
                        : "bg-white/75 border-black/[0.06] text-[#1D1D1F] hover:bg-white"
                    }`}
                  >
                    <span className="text-[12px] font-medium">{name}</span>
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleNode(name)}
                      className="accent-[#FF3B30] h-4 w-4 rounded"
                    />
                  </label>
                );
              })}
            </div>
          </div>

          <div className="space-y-2.5">
            <MagneticButton
              variant="secondary"
              disabled={autoPredicting || running}
              onClick={handleAutoPredict}
              className="w-full py-2.5 px-4 text-[12.5px] border-[#5856D6]/25 text-[#5856D6] bg-[#5856D6]/[0.06] hover:bg-[#5856D6]/[0.11]"
            >
              {autoPredicting ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Sparkles className="w-4 h-4" />
              )}
              Auto-Predict Highest-Risk Failure
            </MagneticButton>

            <MagneticButton
              variant="primary"
              disabled={running || autoPredicting}
              onClick={handleSimulate}
              className="w-full py-3 px-5 text-[13px]"
            >
              {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
              Run Digital Twin Simulation
            </MagneticButton>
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

      {/* Results & Chart */}
      <GlassSpotlightCard className="lg:col-span-8 p-6 flex flex-col justify-between gap-5">
        <div className="space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Predicted vs. Baseline Latency Curve
              </h3>
              <p className="text-[12px] text-[#6E6E73] mt-0.5">
                Discrete-event queue forecast prior to live traffic impact
              </p>
            </div>
            {result && (
              <span
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[12px] font-semibold border ${
                  result.sla_breach
                    ? "bg-[#FF3B30]/10 border-[#FF3B30]/25 text-[#D70015]"
                    : "bg-[#34C759]/12 border-[#34C759]/25 text-[#248A3D]"
                }`}
              >
                {result.sla_breach ? (
                  <>
                    <AlertTriangle className="w-3.5 h-3.5" />
                    SLA Breach Predicted
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    Within SLA Budget
                  </>
                )}
              </span>
            )}
          </div>

          {result && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="rounded-[16px] bg-white/80 border border-black/[0.06] p-3.5">
                <div className="text-[11px] font-medium text-[#6E6E73]">Predicted p95</div>
                <div
                  className={`text-[20px] font-semibold tracking-[-0.02em] tabular-nums mt-1 ${
                    result.sla_breach ? "text-[#FF3B30]" : "text-[#0071E3]"
                  }`}
                >
                  {Number(result.predicted_p95_ms ?? 0).toFixed(1)} ms
                </div>
              </div>
              <div className="rounded-[16px] bg-white/80 border border-black/[0.06] p-3.5">
                <div className="text-[11px] font-medium text-[#6E6E73]">Availability</div>
                <div className="text-[20px] font-semibold tracking-[-0.02em] text-[#248A3D] tabular-nums mt-1">
                  {Number(result.predicted_availability_pct ?? 100).toFixed(2)}%
                </div>
              </div>
              <div className="rounded-[16px] bg-white/80 border border-black/[0.06] p-3.5">
                <div className="text-[11px] font-medium text-[#6E6E73]">Queue Depth</div>
                <div className="text-[20px] font-semibold tracking-[-0.02em] text-[#B26200] tabular-nums mt-1">
                  {Math.round(result.queue_depth ?? 0).toLocaleString()}
                </div>
              </div>
              <div className="rounded-[16px] bg-white/80 border border-black/[0.06] p-3.5">
                <div className="text-[11px] font-medium text-[#6E6E73]">Bottleneck Node</div>
                <div className="text-[14px] font-semibold text-[#1D1D1F] mt-2 truncate">
                  {result.bottleneck_node || "none"}
                </div>
              </div>
            </div>
          )}

          <div className="h-64 w-full">
            {series.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={series} margin={{ top: 10, right: 16, left: -10, bottom: 0 }}>
                  <CartesianGrid stroke="#E5E5EA" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="rps"
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#8E8E93" }}
                    tickLine={false}
                    tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : v)}
                  />
                  <YAxis
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#8E8E93" }}
                    tickLine={false}
                    axisLine={false}
                    unit="ms"
                  />
                  <Tooltip
                    contentStyle={TOOLTIP_STYLE}
                    labelFormatter={(v) => `${Number(v).toLocaleString()} RPS`}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Line
                    type="monotone"
                    dataKey="p95_ms"
                    name="Predicted p95 (ms)"
                    stroke="#FF3B30"
                    strokeWidth={2.5}
                    dot={{ r: 3, fill: "#FF3B30" }}
                  />
                  <Line
                    type="monotone"
                    dataKey="baseline_p95_ms"
                    name="Baseline p95 (ms)"
                    stroke="#0071E3"
                    strokeWidth={2}
                    strokeDasharray="5 5"
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[13px] text-[#8E8E93] rounded-[18px] bg-black/[0.02] border border-dashed border-black/[0.08]">
                Adjust Target RPS &amp; node failures, then run the Digital Twin simulation.
              </div>
            )}
          </div>
        </div>

        {/* Auto-Prediction Diagnosis Banner */}
        {result?.auto_prediction && (
          <div className="rounded-[18px] bg-[#5856D6]/[0.06] border border-[#5856D6]/20 px-4 py-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-[12.5px] font-semibold text-[#5856D6]">
                <Sparkles className="w-3.5 h-3.5" />
                Auto-Predicted Failure Target: {result.auto_prediction.predicted_failing_node}
              </div>
              <span className="text-[11px] font-medium text-[#6E6E73]">
                {result.auto_prediction.reason}
              </span>
            </div>
            {Array.isArray(result.auto_prediction.node_scores) && (
              <div className="flex flex-wrap gap-2">
                {result.auto_prediction.node_scores.map((ns) => (
                  <span
                    key={ns.node}
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-medium tabular-nums border ${
                      ns.node === result.auto_prediction.predicted_failing_node
                        ? "bg-[#FF3B30]/10 border-[#FF3B30]/25 text-[#D70015]"
                        : "bg-white/80 border-black/[0.06] text-[#6E6E73]"
                    }`}
                  >
                    {ns.node}: {ns.risk_pct}% risk ({ns.pod_count} pods)
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Current Live Spec vs Recommended Spec + Apply Button */}
        <div className="space-y-3">
          <div className="rounded-[18px] bg-white/80 border border-black/[0.06] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="text-[12px] font-semibold text-[#6E6E73]">
              Current Live Cluster Specification
            </div>
            <div className="flex flex-wrap gap-3 text-[12px] text-[#1D1D1F] tabular-nums">
              <span>Compute Pods: <strong>{currentSpec.worker_replicas}</strong></span>
              <span>Ledger Pods: <strong>{currentSpec.ledger_replicas}</strong></span>
              <span>CPU: <strong>{currentSpec.cpu_limit_m}m</strong></span>
              <span>Mem: <strong>{currentSpec.mem_limit_mb}Mi</strong></span>
              <span>HPA: <strong>{currentSpec.hpa_cpu_target}%</strong></span>
            </div>
          </div>

          {result?.recommended_spec && (
            <div className="rounded-[20px] bg-[#0071E3]/[0.05] border border-[#0071E3]/15 p-4 flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-1.5 text-[13px] font-semibold text-[#0071E3]">
                  <Cpu className="w-4 h-4" />
                  Recommended Cluster Specification (Current → Recommended)
                </div>
                <div className="flex flex-wrap gap-3 text-[12px] text-[#1D1D1F] tabular-nums">
                  <span>
                    Compute Pods:{" "}
                    <strong>
                      {currentSpec.worker_replicas} → {result.recommended_spec.worker_replicas}
                    </strong>
                  </span>
                  <span>
                    Ledger Pods:{" "}
                    <strong>
                      {currentSpec.ledger_replicas} → {result.recommended_spec.ledger_replicas}
                    </strong>
                  </span>
                  <span>
                    CPU:{" "}
                    <strong>
                      {currentSpec.cpu_limit_m}m → {result.recommended_spec.cpu_limit_m}m
                    </strong>
                  </span>
                  <span>
                    Mem:{" "}
                    <strong>
                      {currentSpec.mem_limit_mb}Mi → {result.recommended_spec.mem_limit_mb}Mi
                    </strong>
                  </span>
                  <span>
                    HPA:{" "}
                    <strong>
                      {currentSpec.hpa_cpu_target}% → {result.recommended_spec.hpa_cpu_target}%
                    </strong>
                  </span>
                </div>
              </div>

              <MagneticButton
                variant="success"
                disabled={applying}
                onClick={handleApply}
                className="px-4 py-2.5 text-[12px]"
              >
                {applying ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Rocket className="w-3.5 h-3.5" />
                )}
                Apply Recommended Scaling
              </MagneticButton>
            </div>
          )}
        </div>
      </GlassSpotlightCard>
    </div>
  );
}
