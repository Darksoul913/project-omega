import React, { useEffect, useRef, useState } from "react";
import { ArrowDownCircle, Bell } from "lucide-react";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";

const SOURCE_PILLS = {
  OK: "bg-[#34C759]/12 text-[#248A3D] border-[#34C759]/25",
  PHOENIX: "bg-[#FF3B30]/10 text-[#D70015] border-[#FF3B30]/20",
  ORACLE: "bg-[#0071E3]/10 text-[#0071E3] border-[#0071E3]/20",
  MORPHEUS: "bg-[#5856D6]/10 text-[#5856D6] border-[#5856D6]/20",
  CHRONOS: "bg-[#FF9500]/12 text-[#B26200] border-[#FF9500]/25",
  SYSTEM: "bg-black/[0.05] text-[#6E6E73] border-black/[0.08]",
};

const FILTERS = ["ALL", "PHOENIX", "ORACLE", "MORPHEUS", "CHRONOS", "OK"];

/**
 * Apple Notification-Center-style Frosted Live Activity Feed.
 */
export default function EventTerminal({ events = [] }) {
  const [filter, setFilter] = useState("ALL");
  const [autoScroll, setAutoScroll] = useState(true);
  const containerRef = useRef(null);

  const normalized = events.map((evt, idx) => {
    const rawSource = String(evt.source || evt.tag || "OK").toUpperCase();
    const tag = SOURCE_PILLS[rawSource] ? rawSource : "OK";
    return {
      id: evt.id || `${evt.timestamp || idx}-${idx}`,
      tag,
      level: String(evt.level || "info").toLowerCase(),
      message: evt.message || JSON.stringify(evt),
      timestamp: evt.timestamp,
    };
  });

  const filtered =
    filter === "ALL" ? normalized : normalized.filter((e) => e.tag === filter);

  useEffect(() => {
    if (autoScroll && containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  }, [filtered.length, autoScroll]);

  return (
    <GlassSpotlightCard className="overflow-hidden">
      <div className="px-6 py-4 border-b border-black/[0.06] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-full bg-[#0071E3]/10 text-[#0071E3] flex items-center justify-center">
            <Bell className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
                Live Activity Feed
              </h3>
              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-black/[0.05] text-[#6E6E73] tabular-nums">
                {filtered.length}
              </span>
            </div>
            <p className="text-[12px] text-[#6E6E73]">
              Real-time autonomous events streamed over /ws/telemetry
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 p-1 rounded-full bg-black/[0.04]">
            {FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setFilter(f)}
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium transition ${
                  filter === f
                    ? "bg-white text-[#1D1D1F] shadow-[0_1px_4px_rgba(15,23,42,0.08)]"
                    : "text-[#6E6E73] hover:text-[#1D1D1F]"
                }`}
              >
                {f}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setAutoScroll((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[11px] font-medium border transition ${
              autoScroll
                ? "bg-[#34C759]/12 border-[#34C759]/25 text-[#248A3D]"
                : "bg-white/75 border-black/[0.07] text-[#6E6E73]"
            }`}
          >
            <ArrowDownCircle className="w-3.5 h-3.5" />
            Auto-scroll
          </button>
        </div>
      </div>

      <div
        ref={containerRef}
        className="h-56 overflow-y-auto px-6 py-4 space-y-2 bg-white/40"
      >
        {filtered.length === 0 ? (
          <div className="text-[#8E8E93] text-[13px] py-10 text-center">
            Waiting for OMEGA control plane activity…
          </div>
        ) : (
          filtered.map((evt) => (
            <div
              key={evt.id}
              className="flex items-start gap-3 rounded-[14px] bg-white/80 border border-black/[0.04] px-3.5 py-2.5 shadow-[0_1px_3px_rgba(15,23,42,0.025)]"
            >
              <span className="text-[11px] font-medium text-[#8E8E93] shrink-0 tabular-nums pt-0.5">
                {evt.timestamp
                  ? new Date(evt.timestamp).toLocaleTimeString([], { hour12: false })
                  : "--:--:--"}
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0 ${
                  SOURCE_PILLS[evt.tag] || SOURCE_PILLS.OK
                }`}
              >
                {evt.tag}
              </span>
              <span
                className={`text-[13px] leading-snug ${
                  evt.level === "error" || evt.level === "critical"
                    ? "text-[#D70015] font-medium"
                    : evt.level === "warn" || evt.level === "warning"
                    ? "text-[#B26200]"
                    : "text-[#1D1D1F]"
                }`}
              >
                {evt.message}
              </span>
            </div>
          ))
        )}
      </div>
    </GlassSpotlightCard>
  );
}
