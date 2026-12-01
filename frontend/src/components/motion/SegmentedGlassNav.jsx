import React from "react";
import { motion } from "framer-motion";
import { APPLE_SPRING } from "./motionTokens";

/**
 * Apple macOS / visionOS Segmented Glass Navigation with spring layoutId pill.
 */
export function SegmentedGlassNav({ tabs, activeTab, onChange }) {
  return (
    <nav
      aria-label="OMEGA Pillars"
      className="glass-surface rounded-full p-1.5 inline-flex flex-wrap sm:flex-nowrap items-center gap-1 w-full sm:w-auto"
    >
      {tabs.map((tab) => {
        const Icon = tab.icon;
        const isActive = activeTab === tab.id;

        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onChange(tab.id)}
            className={`relative flex-1 sm:flex-initial px-4 py-2 rounded-full text-[13px] font-medium transition-colors duration-200 flex items-center justify-center gap-2 whitespace-nowrap ${
              isActive ? "text-[#1D1D1F]" : "text-[#6E6E73] hover:text-[#1D1D1F]"
            }`}
          >
            {isActive && (
              <motion.span
                layoutId="omega-segmented-pill"
                transition={APPLE_SPRING}
                className="absolute inset-0 rounded-full bg-white shadow-[0_2px_10px_rgba(15,23,42,0.08),0_0.5px_1px_rgba(15,23,42,0.06)] border border-black/[0.04]"
              />
            )}
            <Icon
              className={`relative z-10 w-3.5 h-3.5 transition-colors ${
                isActive ? "text-[#0071E3]" : "text-[#8E8E93]"
              }`}
            />
            <span className="relative z-10 tracking-[-0.01em]">{tab.label}</span>
          </button>
        );
      })}
    </nav>
  );
}

export default SegmentedGlassNav;
