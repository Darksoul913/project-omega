import React, { useCallback, useEffect, useState } from "react";
import {
  Camera,
  Clock,
  Database,
  GitCompare,
  History,
  Loader2,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { omegaApi } from "../lib/api";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { MagneticButton } from "./motion/MagneticButton";

export default function ChronosPanel({ telemetry, ledgerState, onRestored }) {
  const [snapshots, setSnapshots] = useState([]);
  const [liveLedger, setLiveLedger] = useState(ledgerState || null);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [label, setLabel] = useState("");
  const [loading, setLoading] = useState(false);
  const [taking, setTaking] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [diff, setDiff] = useState(null);
  const [diffLoading, setDiffLoading] = useState(false);
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    if (ledgerState) setLiveLedger(ledgerState);
  }, [ledgerState]);

  const fetchSnapshots = useCallback(async () => {
    setLoading(true);
    try {
      const data = await omegaApi.listSnapshots();
      const list = Array.isArray(data) ? data : data?.snapshots || [];
      setSnapshots(list);
      if (data?.ledger) {
        setLiveLedger(data.ledger);
      }
      setSelectedIndex((prev) =>
        list.length === 0 ? 0 : Math.min(prev, list.length - 1)
      );
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Failed to load snapshots" });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSnapshots();
  }, [fetchSnapshots]);

  const selectedSnapshot = snapshots[selectedIndex] || null;
  const latestSnapshot = snapshots.length > 0 ? snapshots[snapshots.length - 1] : null;

  useEffect(() => {
    let cancelled = false;
    const loadDiff = async () => {
      if (!selectedSnapshot || !latestSnapshot || selectedSnapshot.id === latestSnapshot.id) {
        setDiff(null);
        return;
      }
      setDiffLoading(true);
      try {
        const res = await omegaApi.diffSnapshots(selectedSnapshot.id, latestSnapshot.id);
        if (!cancelled) setDiff(res);
      } catch {
        if (!cancelled) setDiff(null);
      } finally {
        if (!cancelled) setDiffLoading(false);
      }
    };
    loadDiff();
    return () => {
      cancelled = true;
    };
  }, [selectedSnapshot, latestSnapshot]);

  const handleTakeSnapshot = async () => {
    setTaking(true);
    setFeedback(null);
    try {
      const res = await omegaApi.takeSnapshot(label.trim() || "manual-checkpoint");
      const snap = res?.snapshot || res;
      setLabel("");
      await fetchSnapshots();
      setFeedback({
        type: "ok",
        text: `Captured snapshot ${snap?.id || ""} (${snap?.label || "manual"})`,
      });
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Snapshot failed" });
    } finally {
      setTaking(false);
    }
  };

  const handleRestore = async () => {
    if (!selectedSnapshot?.id) return;
    setRestoring(true);
    setFeedback(null);
    try {
      const res = await omegaApi.restoreSnapshot(selectedSnapshot.id);
      setFeedback({
        type: "ok",
        text:
          res?.message ||
          `Time-travel restored cluster & ledger to ${selectedSnapshot.label || selectedSnapshot.id}`,
      });
      await fetchSnapshots();
      if (onRestored) onRestored();
    } catch (err) {
      setFeedback({ type: "err", text: err.message || "Restore failed" });
    } finally {
      setRestoring(false);
    }
  };

  const rawTelemetryLedger = telemetry?.ledger_checksum;
  const telemetryLedgerObj =
    rawTelemetryLedger && typeof rawTelemetryLedger === "object"
      ? rawTelemetryLedger
      : {};
  const liveRowCount =
    telemetry?.ledger_row_count ??
    liveLedger?.row_count ??
    telemetryLedgerObj.row_count ??
    telemetryLedgerObj.rows ??
    "—";
  const liveSha =
    (typeof rawTelemetryLedger === "string" && rawTelemetryLedger) ||
    liveLedger?.checksum ||
    liveLedger?.sha256 ||
    telemetryLedgerObj.sha256 ||
    telemetryLedgerObj.checksum ||
    "unavailable";
  const ledgerCorrupted =
    typeof telemetry?.ledger_corrupted === "boolean"
      ? telemetry.ledger_corrupted
      : Boolean(liveLedger?.corrupted || telemetryLedgerObj.corrupted) || liveRowCount === 0;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
      {/* Live Ledger Integrity & Snapshot Capture */}
      <GlassSpotlightCard
        spotlightColor="rgba(255, 149, 0, 0.06)"
        className="lg:col-span-5 p-6 flex flex-col justify-between gap-5"
      >
        <div className="space-y-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-full bg-[#FF9500]/12 text-[#B26200] flex items-center justify-center">
                <History className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                  CHRONOS Time-Travel
                </h3>
                <p className="text-[12px] text-[#6E6E73]">Atomic K8s &amp; DB checkpoints</p>
              </div>
            </div>
            <button
              type="button"
              onClick={fetchSnapshots}
              disabled={loading}
              className="w-8 h-8 rounded-full bg-white/80 hover:bg-white border border-black/[0.07] text-[#6E6E73] hover:text-[#1D1D1F] flex items-center justify-center transition"
              title="Refresh snapshots"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>

          {/* Live Ledger Integrity Card */}
          <div
            className={`rounded-[20px] p-4 border space-y-3 ${
              ledgerCorrupted
                ? "bg-[#FF3B30]/[0.06] border-[#FF3B30]/25"
                : "bg-white/80 border-black/[0.06]"
            }`}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1D1D1F]">
                <Database className="w-4 h-4 text-[#0071E3]" />
                Live Ledger Integrity
              </div>
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                  ledgerCorrupted
                    ? "bg-[#FF3B30]/12 border-[#FF3B30]/25 text-[#D70015]"
                    : "bg-[#34C759]/12 border-[#34C759]/25 text-[#248A3D]"
                }`}
              >
                {ledgerCorrupted ? (
                  <>
                    <ShieldAlert className="w-3 h-3" />
                    Corrupted
                  </>
                ) : (
                  <>
                    <ShieldCheck className="w-3 h-3" />
                    Verified
                  </>
                )}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 pt-1">
              <div>
                <div className="text-[11px] font-medium text-[#6E6E73]">Row Count</div>
                <div className="text-[22px] font-semibold text-[#1D1D1F] tabular-nums mt-0.5">
                  {liveRowCount}
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[11px] font-medium text-[#6E6E73]">SHA-256 Checksum</div>
                <div
                  className="text-[12px] font-mono text-[#0071E3] truncate mt-2"
                  title={String(liveSha)}
                >
                  {String(liveSha).slice(0, 18)}
                  {String(liveSha).length > 18 ? "…" : ""}
                </div>
              </div>
            </div>
          </div>

          {/* Take Snapshot */}
          <div className="space-y-2.5 pt-4 border-t border-black/[0.06]">
            <label className="text-[12px] font-medium text-[#6E6E73] block">
              Capture Atomic Snapshot
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="e.g. pre-chaos-golden"
                className="flex-1 rounded-full bg-white/90 border border-black/[0.09] px-4 py-2 text-[12px] text-[#1D1D1F] placeholder:text-[#8E8E93] focus:outline-none focus:ring-2 focus:ring-[#0071E3]/25 focus:border-[#0071E3]"
              />
              <MagneticButton
                variant="primary"
                disabled={taking}
                onClick={handleTakeSnapshot}
                className="px-4 py-2 text-[12px] shrink-0"
              >
                {taking ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Camera className="w-3.5 h-3.5" />
                )}
                Take Snapshot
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

      {/* Interactive Snapshot Timeline & Diff */}
      <GlassSpotlightCard className="lg:col-span-7 p-6 flex flex-col justify-between gap-5">
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#FF9500]" />
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Snapshot Timeline
              </h3>
            </div>
            <span className="text-[12px] font-medium text-[#6E6E73] tabular-nums">
              {snapshots.length} snapshot(s) stored
            </span>
          </div>

          {snapshots.length > 0 ? (
            <div className="space-y-4">
              <div className="space-y-2">
                <input
                  type="range"
                  min={0}
                  max={Math.max(0, snapshots.length - 1)}
                  step={1}
                  value={selectedIndex}
                  onChange={(e) => setSelectedIndex(Number(e.target.value))}
                  className="w-full apple-slider"
                />
                <div className="flex justify-between text-[11px] text-[#8E8E93] tabular-nums">
                  <span>Oldest (#1)</span>
                  <span className="font-medium text-[#1D1D1F]">
                    Selected #{selectedIndex + 1} of {snapshots.length}
                  </span>
                  <span>Latest (#{snapshots.length})</span>
                </div>
              </div>

              {selectedSnapshot && (
                <div className="rounded-[20px] bg-white/80 border border-black/[0.06] p-4.5 p-5 space-y-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-[15px] font-semibold text-[#1D1D1F]">
                        {selectedSnapshot.label || "Snapshot"}
                      </div>
                      <div className="text-[12px] text-[#6E6E73] tabular-nums mt-0.5">
                        ID: {selectedSnapshot.id} ·{" "}
                        {selectedSnapshot.timestamp
                          ? new Date(selectedSnapshot.timestamp).toLocaleString()
                          : "—"}
                      </div>
                    </div>

                    <MagneticButton
                      variant="primary"
                      disabled={restoring}
                      onClick={handleRestore}
                      className="px-4 py-2.5 text-[12px]"
                    >
                      {restoring ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <RotateCcw className="w-3.5 h-3.5" />
                      )}
                      Time-Travel Restore
                    </MagneticButton>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-[12px] pt-3 border-t border-black/[0.06]">
                    <div>
                      <span className="text-[11px] text-[#6E6E73] block">Ledger Rows</span>
                      <span className="font-semibold text-[#1D1D1F] tabular-nums">
                        {selectedSnapshot.ledger_row_count ??
                          selectedSnapshot.row_count ??
                          selectedSnapshot.ledger?.row_count ??
                          "—"}
                      </span>
                    </div>
                    <div className="col-span-2 min-w-0">
                      <span className="text-[11px] text-[#6E6E73] block">Ledger SHA-256</span>
                      <span className="font-mono text-[#0071E3] truncate block">
                        {selectedSnapshot.ledger_sha256 ||
                          selectedSnapshot.sha256 ||
                          selectedSnapshot.ledger?.sha256 ||
                          "—"}
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="rounded-[18px] bg-black/[0.02] border border-dashed border-black/[0.08] py-10 text-center text-[13px] text-[#8E8E93]">
              No snapshots available yet. Capture a snapshot to create a restore point.
            </div>
          )}
        </div>

        {/* Snapshot Diff Viewer */}
        <div className="rounded-[20px] bg-white/75 border border-black/[0.06] p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-[13px] font-semibold text-[#1D1D1F]">
              <GitCompare className="w-4 h-4 text-[#0071E3]" />
              Snapshot Diff (Selected vs. Latest)
            </div>
            {diffLoading && <Loader2 className="w-3.5 h-3.5 animate-spin text-[#0071E3]" />}
          </div>

          {!diff ? (
            <div className="text-[12px] text-[#8E8E93]">
              {snapshots.length < 2
                ? "Capture at least two snapshots to inspect configuration & database drift."
                : "Scrub the timeline slider to an earlier snapshot to compare against latest."}
            </div>
          ) : (
            <pre className="text-[11px] font-mono text-[#1D1D1F] bg-[#F5F5F7] border border-black/[0.06] rounded-[14px] p-3.5 overflow-x-auto max-h-44">
              {JSON.stringify(diff, null, 2)}
            </pre>
          )}
        </div>
      </GlassSpotlightCard>
    </div>
  );
}
