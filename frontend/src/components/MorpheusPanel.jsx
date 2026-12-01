import React, { useEffect, useState } from "react";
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
import { Dna, Loader2, Rocket, Sparkles } from "lucide-react";
import { omegaApi } from "../lib/api";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { MagneticButton } from "./motion/MagneticButton";

const TOOLTIP_STYLE = {
  backgroundColor: "rgba(255, 255, 255, 0.92)",
  backdropFilter: "blur(16px)",
  border: "1px solid rgba(0, 0, 0, 0.08)",
  borderRadius: "14px",
  boxShadow: "0 10px 28px rgba(15, 23, 42, 0.08)",
  fontSize: "12px",
  color: "#1D1D1F",
};

export default function MorpheusPanel({ latestResult, onDeployed }) {
  const [targetRps, setTargetRps] = useState(25000);
  const [generations, setGenerations] = useState(8);
  const [popSize, setPopSize] = useState(16);
  const [evolving, setEvolving] = useState(false);
  const [deploying, setDeploying] = useState(false);
  const [result, setResult] = useState(latestResult || null);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    if (latestResult && !result) {
      setResult(latestResult);
    }
  }, [latestResult, result]);

  const handleEvolve = async () => {
    setEvolving(true);
    setFeedback(null);
    try {
      const data = await omegaApi.evolve(
        Number(targetRps),
        Number(generations),
        Number(popSize)
      );
      setResult(data);
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Evolution failed" });
    } finally {
      setEvolving(false);
    }
  };

  const handleDeploy = async () => {
    if (!result?.winner) return;
    setDeploying(true);
    setFeedback(null);
    try {
      const res = await omegaApi.deployChromosome(result.winner);
      setFeedback({
        type: "ok",
        text: res?.message || "Winning architecture deployed to live Kubernetes",
      });
      if (onDeployed) onDeployed();
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Deployment failed" });
    } finally {
      setDeploying(false);
    }
  };

  const genSeries = result?.generations || [];
  const baseline = result?.baseline || null;
  const winner = result?.winner || null;

  const specRows =
    baseline && winner
      ? [
          {
            label: "Compute Worker Replicas",
            base: baseline.worker_replicas,
            win: winner.worker_replicas,
          },
          {
            label: "Stateful Ledger Replicas",
            base: baseline.ledger_replicas,
            win: winner.ledger_replicas,
          },
          {
            label: "CPU Limit",
            base: `${baseline.cpu_limit_m}m`,
            win: `${winner.cpu_limit_m}m`,
          },
          {
            label: "Memory Limit",
            base: `${baseline.mem_limit_mb} Mi`,
            win: `${winner.mem_limit_mb} Mi`,
          },
          {
            label: "HPA CPU Target",
            base: `${baseline.hpa_cpu_target}%`,
            win: `${winner.hpa_cpu_target}%`,
          },
          {
            label: "Predicted p95 Latency",
            base: `${Number(baseline.predicted_p95_ms ?? 0).toFixed(1)} ms`,
            win: `${Number(winner.predicted_p95_ms ?? 0).toFixed(1)} ms`,
          },
          {
            label: "Cost Index",
            base: Number(baseline.cost_index ?? 0).toFixed(2),
            win: Number(winner.cost_index ?? 0).toFixed(2),
          },
        ]
      : [];

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Genetic Algorithm Controls */}
        <GlassSpotlightCard
          spotlightColor="rgba(88, 86, 214, 0.07)"
          className="lg:col-span-4 p-6 flex flex-col justify-between gap-5"
        >
          <div className="space-y-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-full bg-[#5856D6]/10 text-[#5856D6] flex items-center justify-center">
                  <Dna className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                    MORPHEUS Evolver
                  </h3>
                  <p className="text-[12px] text-[#6E6E73]">Genetic architecture search</p>
                </div>
              </div>
              <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-[#5856D6]/10 text-[#5856D6]">
                DEAP GA
              </span>
            </div>

            <div className="space-y-2.5">
              <div className="flex justify-between text-[13px]">
                <span className="font-medium text-[#1D1D1F]">Target Traffic</span>
                <span className="font-semibold text-[#0071E3] tabular-nums">
                  {Number(targetRps).toLocaleString()} RPS
                </span>
              </div>
              <input
                type="range"
                min={1000}
                max={100000}
                step={1000}
                value={targetRps}
                onChange={(e) => setTargetRps(Number(e.target.value))}
                className="w-full apple-slider"
              />
            </div>

            <div className="space-y-2.5">
              <div className="flex justify-between text-[13px]">
                <span className="font-medium text-[#1D1D1F]">Generations</span>
                <span className="font-semibold text-[#5856D6] tabular-nums">{generations}</span>
              </div>
              <input
                type="range"
                min={5}
                max={20}
                step={1}
                value={generations}
                onChange={(e) => setGenerations(Number(e.target.value))}
                className="w-full apple-slider"
              />
            </div>

            <div className="space-y-2.5">
              <div className="flex justify-between text-[13px]">
                <span className="font-medium text-[#1D1D1F]">Population Size</span>
                <span className="font-semibold text-[#5856D6] tabular-nums">{popSize}</span>
              </div>
              <input
                type="range"
                min={8}
                max={32}
                step={2}
                value={popSize}
                onChange={(e) => setPopSize(Number(e.target.value))}
                className="w-full apple-slider"
              />
            </div>

            <MagneticButton
              variant="primary"
              disabled={evolving}
              onClick={handleEvolve}
              className="w-full py-3 px-5 text-[13px]"
            >
              {evolving ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Sparkles className="w-4 h-4" />
              )}
              Evolve Architecture
            </MagneticButton>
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

        {/* Generation Fitness & Latency Evolution Chart */}
        <GlassSpotlightCard className="lg:col-span-8 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Generation Fitness &amp; Latency Evolution
              </h3>
              <p className="text-[12px] text-[#6E6E73] mt-0.5">
                Chromosomes scored inside the ORACLE SimPy Digital Twin
              </p>
            </div>
            {winner?.latency_improvement_pct != null && (
              <span className="px-3 py-1 rounded-full text-[12px] font-semibold bg-[#34C759]/12 border border-[#34C759]/25 text-[#248A3D] tabular-nums">
                {Number(winner.latency_improvement_pct) >= 0 ? "-" : "+"}
                {Math.abs(Number(winner.latency_improvement_pct)).toFixed(1)}% p95 latency
              </span>
            )}
          </div>

          <div className="h-64 w-full">
            {genSeries.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={genSeries} margin={{ top: 10, right: 16, left: -12, bottom: 0 }}>
                  <CartesianGrid stroke="#E5E5EA" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="generation"
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#8E8E93" }}
                    tickLine={false}
                    tickFormatter={(v) => `G${v}`}
                  />
                  <YAxis
                    yAxisId="left"
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#248A3D" }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    stroke="#E5E5EA"
                    tick={{ fontSize: 11, fill: "#0071E3" }}
                    tickLine={false}
                    axisLine={false}
                    unit="ms"
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="best_fitness"
                    name="Best Fitness"
                    stroke="#34C759"
                    strokeWidth={2.5}
                    dot={{ r: 3, fill: "#34C759" }}
                  />
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="avg_fitness"
                    name="Avg Fitness"
                    stroke="#8E8E93"
                    strokeWidth={1.75}
                    strokeDasharray="4 4"
                    dot={false}
                  />
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="best_p95_ms"
                    name="Best p95 (ms)"
                    stroke="#0071E3"
                    strokeWidth={2.25}
                    dot={{ r: 2.5, fill: "#0071E3" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-[13px] text-[#8E8E93] rounded-[18px] bg-black/[0.02] border border-dashed border-black/[0.08]">
                Configure parameters and click Evolve Architecture to begin evolution.
              </div>
            )}
          </div>
        </GlassSpotlightCard>
      </div>

      {/* Baseline vs Winning Chromosome Table */}
      {winner && (
        <GlassSpotlightCard className="p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Baseline vs. Winning Chromosome
              </h3>
              <p className="text-[12px] text-[#6E6E73] mt-0.5">
                Pareto-optimal Kubernetes topology discovered by DEAP
              </p>
            </div>
            <MagneticButton
              variant="success"
              disabled={deploying}
              onClick={handleDeploy}
              className="px-5 py-2.5 text-[12px]"
            >
              {deploying ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Rocket className="w-4 h-4" />
              )}
              Deploy Winning Architecture to Live K8s
            </MagneticButton>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead>
                <tr className="border-b border-[#E5E5EA] text-[11px] font-semibold uppercase tracking-wider text-[#8E8E93]">
                  <th className="py-2.5 pr-4">Parameter</th>
                  <th className="py-2.5 pr-4">Current Baseline</th>
                  <th className="py-2.5">Winning Chromosome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5E5EA]/70">
                {specRows.map((row) => (
                  <tr key={row.label}>
                    <td className="py-3 pr-4 text-[#1D1D1F] font-medium">{row.label}</td>
                    <td className="py-3 pr-4 text-[#6E6E73] tabular-nums">{row.base}</td>
                    <td className="py-3 font-semibold text-[#248A3D] tabular-nums">{row.win}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </GlassSpotlightCard>
      )}
    </div>
  );
}
