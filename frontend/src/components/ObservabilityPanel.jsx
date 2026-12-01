import React, { useState } from "react";
import { BarChart3, Database, ExternalLink, LineChart, RefreshCw } from "lucide-react";
import { GlassSpotlightCard } from "./motion/GlassSpotlightCard";
import { MagneticButton } from "./motion/MagneticButton";

const GRAFANA_URL = "http://localhost:3000";
const PROMETHEUS_URL = "http://localhost:9090";
const MINIO_URL = "http://localhost:9001";

const LINKS = [
  {
    name: "Grafana Dashboards",
    port: ":3000",
    href: GRAFANA_URL,
    icon: BarChart3,
    accent: "bg-[#FF9500]/12 text-[#B26200]",
  },
  {
    name: "Prometheus Metrics",
    port: ":9090",
    href: PROMETHEUS_URL,
    icon: LineChart,
    accent: "bg-[#FF3B30]/10 text-[#D70015]",
  },
  {
    name: "MinIO Snapshot Console",
    port: ":9001",
    href: MINIO_URL,
    icon: Database,
    accent: "bg-[#0071E3]/10 text-[#0071E3]",
  },
];

export default function ObservabilityPanel() {
  const [iframeKey, setIframeKey] = useState(0);

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {LINKS.map((item) => {
          const Icon = item.icon;
          return (
            <a
              key={item.name}
              href={item.href}
              target="_blank"
              rel="noreferrer"
              className="block group"
            >
              <GlassSpotlightCard className="p-4.5 p-5 flex items-center justify-between transition-transform duration-300 group-hover:-translate-y-0.5">
                <div className="flex items-center gap-3.5">
                  <div
                    className={`w-10 h-10 rounded-full flex items-center justify-center ${item.accent}`}
                  >
                    <Icon className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="text-[14px] font-semibold text-[#1D1D1F]">{item.name}</div>
                    <div className="text-[12px] text-[#6E6E73] tabular-nums">{item.port}</div>
                  </div>
                </div>
                <ExternalLink className="w-4 h-4 text-[#8E8E93] group-hover:text-[#0071E3] transition-colors" />
              </GlassSpotlightCard>
            </a>
          );
        })}
      </div>

      <GlassSpotlightCard className="overflow-hidden">
        <div className="px-6 py-4 border-b border-black/[0.06] flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-[15px] font-semibold tracking-[-0.015em] text-[#1D1D1F]">
              Embedded Grafana Telemetry
            </h3>
            <p className="text-[12px] text-[#6E6E73]">
              Live metrics from {GRAFANA_URL} (anonymous viewer enabled in Kind)
            </p>
          </div>
          <MagneticButton
            variant="secondary"
            onClick={() => setIframeKey((k) => k + 1)}
            className="px-3.5 py-1.5 text-[12px]"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Reload
          </MagneticButton>
        </div>

        <div className="relative bg-[#F5F5F7] h-[520px]">
          <iframe
            key={iframeKey}
            src={`${GRAFANA_URL}/d/omega-overview/omega-autonomous-cloud?orgId=1&kiosk&theme=light`}
            title="OMEGA Grafana Dashboard"
            className="w-full h-full border-0"
          />
        </div>
      </GlassSpotlightCard>
    </div>
  );
}
