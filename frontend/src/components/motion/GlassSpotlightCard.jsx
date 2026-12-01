import React, { useRef } from "react";

/**
 * Adapted from Yuan-ManX/open-motion SpotlightCard.tsx
 * for Apple macOS Sequoia / visionOS light frosted glass surfaces.
 */
export function GlassSpotlightCard({
  children,
  className = "",
  spotlightColor = "rgba(0, 113, 227, 0.065)",
  as: Component = "div",
  ...rest
}) {
  const ref = useRef(null);

  const handleMouseMove = (e) => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * 100;
    const y = ((e.clientY - rect.top) / rect.height) * 100;
    el.style.setProperty("--spotlight-x", `${x}%`);
    el.style.setProperty("--spotlight-y", `${y}%`);
  };

  return (
    <Component
      ref={ref}
      onMouseMove={handleMouseMove}
      className={`glass-surface glass-spotlight-card rounded-[24px] ${className}`}
      style={{ "--spotlight-color": spotlightColor }}
      {...rest}
    >
      {children}
    </Component>
  );
}

export default GlassSpotlightCard;
