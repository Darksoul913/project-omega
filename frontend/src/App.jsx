import React, { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, Dna, Eye, Flame, History } from "lucide-react";
import OverviewHeader from "./components/OverviewHeader";
import ClusterTopology from "./components/ClusterTopology";
import PhoenixPanel from "./components/PhoenixPanel";
import OraclePanel from "./components/OraclePanel";
import MorpheusPanel from "./components/MorpheusPanel";
import ChronosPanel from "./components/ChronosPanel";
import ObservabilityPanel from "./components/ObservabilityPanel";
import EventTerminal from "./components/EventTerminal";
import { ScrollProgress } from "./components/motion/ScrollProgress";
import { SegmentedGlassNav } from "./components/motion/SegmentedGlassNav";
import { Reveal } from "./components/motion/Reveal";
import { PANEL_TRANSITION } from "./components/motion/motionTokens";
import { getTelemetryWsUrl, omegaApi } from "./lib/api";

const TABS = [
  { id: "phoenix", label: "Phoenix", icon: Flame },
  { id: "oracle", label: "Oracle", icon: Eye },
  { id: "morpheus", label: "Morpheus", icon: Dna },
  { id: "chronos", label: "Chronos", icon: History },
  { id: "observability", label: "Observability", icon: Activity },
];

export default function App() {
  const [activeTab, setActiveTab] = useState("phoenix");
  const [telemetry, setTelemetry] = useState(null);
  const [events, setEvents] = useState([]);
  const [recoveryHistory, setRecoveryHistory] = useState([]);
  const [latestMorpheus, setLatestMorpheus] = useState(null);
  const [ledgerState, setLedgerState] = useState(null);
  const [wsStatus, setWsStatus] = useState("connecting");

  const wsRef = useRef(null);
  const reconnectTimerRef = useRef(null);

  const hydrateState = useCallback(async () => {
    try {
      const state = await omegaApi.getState();
      const snap = state?.telemetry || state?.snapshot || state;
      if (snap && typeof snap === "object") {
        setTelemetry(snap);
      }
      if (Array.isArray(state?.events)) {
        setEvents(state.events.slice(-120));
      }
      if (Array.isArray(state?.recovery_history)) {
        setRecoveryHistory(state.recovery_history);
      } else if (Array.isArray(snap?.recovery_history)) {
        setRecoveryHistory(snap.recovery_history);
      }
      if (state?.latest_morpheus) {
        setLatestMorpheus(state.latest_morpheus);
      }
      if (state?.ledger) {
        setLedgerState(state.ledger);
      }
    } catch {
      // Backend might still be booting; WebSocket reconnect loop will retry
    }
  }, []);

  useEffect(() => {
    hydrateState();
  }, [hydrateState]);

  useEffect(() => {
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      setWsStatus("connecting");

      try {
        const ws = new WebSocket(getTelemetryWsUrl());
        wsRef.current = ws;

        ws.onopen = () => {
          if (!unmounted) setWsStatus("connected");
        };

        ws.onmessage = (msg) => {
          if (unmounted) return;
          try {
            const payload = JSON.parse(msg.data);
            if (payload?.type === "telemetry" && payload.data) {
              setTelemetry(payload.data);
              if (Array.isArray(payload.data.recovery_history)) {
                setRecoveryHistory(payload.data.recovery_history);
              }
            } else if (payload?.type === "event" && payload.data) {
              setEvents((prev) => [...prev.slice(-119), payload.data]);
            }
          } catch {
            // ignore malformed frame
          }
        };

        ws.onerror = () => {
          if (!unmounted) setWsStatus("reconnecting");
        };

        ws.onclose = () => {
          if (!unmounted) {
            setWsStatus("reconnecting");
            reconnectTimerRef.current = setTimeout(connect, 2500);
          }
        };
      } catch {
        setWsStatus("reconnecting");
        reconnectTimerRef.current = setTimeout(connect, 2500);
      }
    };

    connect();

    return () => {
      unmounted = true;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  const effectiveRecoveryHistory =
    recoveryHistory.length > 0
      ? recoveryHistory
      : events
          .filter(
            (e) =>
              String(e.source || "").toUpperCase() === "PHOENIX" &&
              (e.meta?.action || String(e.message || "").toLowerCase().includes("recover"))
          )
          .slice()
          .reverse()
          .map((e, i) => ({
            id: e.id || i,
            timestamp: e.timestamp,
            action: e.meta?.action || "autonomous_heal",
            reason: e.meta?.reason || "telemetry_trigger",
            risk_before: e.meta?.risk_before,
            detail: e.message,
          }));

  return (
    <div className="relative min-h-screen bg-[#F5F5F7] text-[#1D1D1F] overflow-x-clip">
      <ScrollProgress />

      {/* Diffused pastel ambient light orbs for genuine glass refraction */}
      <div
        aria-hidden="true"
        className="ambient-orb w-[560px] h-[560px] -top-44 -left-32 bg-[#BAE6FD]/55"
      />
      <div
        aria-hidden="true"
        className="ambient-orb w-[520px] h-[520px] top-[24%] -right-40 bg-[#E0E7FF]/60"
      />
      <div
        aria-hidden="true"
        className="ambient-orb w-[460px] h-[460px] bottom-[-140px] left-[28%] bg-[#D1FAE5]/45"
      />

      <main className="relative z-10 max-w-[1380px] mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-7">
        <OverviewHeader telemetry={telemetry} wsStatus={wsStatus} />

        <Reveal delay={60}>
          <ClusterTopology
            nodes={telemetry?.nodes}
            pods={telemetry?.pods}
            deployments={telemetry?.deployments}
            activePodCrash={telemetry?.active_pod_crash}
          />
        </Reveal>

        {/* Apple Segmented Glass Navigation */}
        <div className="flex justify-center sm:justify-start">
          <SegmentedGlassNav
            tabs={TABS}
            activeTab={activeTab}
            onChange={setActiveTab}
          />
        </div>

        {/* Active Pillar Panel */}
        <AnimatePresence mode="wait">
          <motion.div
            key={activeTab}
            initial={PANEL_TRANSITION.initial}
            animate={PANEL_TRANSITION.animate}
            exit={PANEL_TRANSITION.exit}
          >
            {activeTab === "phoenix" && (
              <PhoenixPanel
                telemetry={telemetry}
                recoveryHistory={effectiveRecoveryHistory}
                onActionComplete={hydrateState}
              />
            )}
            {activeTab === "oracle" && (
              <OraclePanel telemetry={telemetry} onApplied={hydrateState} />
            )}
            {activeTab === "morpheus" && (
              <MorpheusPanel
                latestResult={latestMorpheus}
                onDeployed={hydrateState}
              />
            )}
            {activeTab === "chronos" && (
              <ChronosPanel
                telemetry={telemetry}
                ledgerState={ledgerState}
                onRestored={hydrateState}
              />
            )}
            {activeTab === "observability" && <ObservabilityPanel />}
          </motion.div>
        </AnimatePresence>

        <Reveal delay={80}>
          <EventTerminal events={events} />
        </Reveal>
      </main>
    </div>
  );
}
