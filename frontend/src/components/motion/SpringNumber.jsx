import React, { useEffect, useRef, useState } from "react";
import { MotionValue, startTicking, stopTicking } from "./motionTokens";

/**
 * Spring-interpolated numeric readout powered by open-motion's MotionValue spring physics.
 */
export function SpringNumber({
  value,
  decimals = 0,
  prefix = "",
  suffix = "",
  locale = false,
  className = "",
}) {
  const numericTarget = Number.isFinite(Number(value)) ? Number(value) : 0;
  const mvRef = useRef(null);
  if (!mvRef.current) {
    mvRef.current = new MotionValue(numericTarget);
  }
  const [display, setDisplay] = useState(numericTarget);

  useEffect(() => {
    const mv = mvRef.current;
    startTicking(mv);
    const unsub = mv.subscribe((v) => setDisplay(v));
    return () => {
      unsub();
      mv.stop();
      stopTicking(mv);
    };
  }, []);

  useEffect(() => {
    mvRef.current.spring(numericTarget, {
      stiffness: 185,
      damping: 26,
      mass: 0.9,
      restThreshold: decimals > 0 ? 0.005 : 0.05,
    });
  }, [numericTarget, decimals]);

  const formatted = locale
    ? Math.round(display).toLocaleString()
    : decimals > 0
    ? display.toFixed(decimals)
    : Math.round(display).toString();

  return (
    <span className={`tabular-nums ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}

export default SpringNumber;
