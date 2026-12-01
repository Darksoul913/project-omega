/**
 * Motion tokens & reactive spring MotionValue engine ported from Yuan-ManX/open-motion
 * (motionValues.ts, stateTransitions.ts, layoutAnimations.ts).
 */

export const APPLE_EASE = [0.22, 1, 0.36, 1];

export const APPLE_SPRING = {
  type: "spring",
  stiffness: 380,
  damping: 34,
  mass: 0.9,
};

export const GENTLE_SPRING = {
  type: "spring",
  stiffness: 220,
  damping: 28,
  mass: 1,
};

export const PANEL_TRANSITION = {
  initial: { opacity: 0, y: 12, scale: 0.992 },
  animate: {
    opacity: 1,
    y: 0,
    scale: 1,
    transition: { duration: 0.34, ease: APPLE_EASE },
  },
  exit: {
    opacity: 0,
    y: -8,
    scale: 0.995,
    transition: { duration: 0.2, ease: APPLE_EASE },
  },
};

export const APPLE_COLORS = {
  ink: "#1D1D1F",
  secondary: "#6E6E73",
  tertiary: "#8E8E93",
  hairline: "#E5E5EA",
  canvas: "#F5F5F7",
  blue: "#0071E3",
  green: "#34C759",
  orange: "#FF9500",
  red: "#FF3B30",
  indigo: "#5856D6",
};

const DEFAULT_SPRING = {
  stiffness: 170,
  damping: 26,
  mass: 1,
  velocity: 0,
  restThreshold: 0.01,
};

export function easePreset(name) {
  switch (name) {
    case "linear":
      return (t) => t;
    case "ease-out":
      return (t) => 1 - (1 - t) * (1 - t);
    case "ease-out-cubic":
      return (t) => 1 - Math.pow(1 - t, 3);
    case "ease-in-out-cubic":
      return (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
    default:
      return (t) => 1 - Math.pow(1 - t, 3);
  }
}

/**
 * Core MotionValue reactive container ported from open-motion/web/src/motion/motionValues.ts.
 */
export class MotionValue {
  constructor(initial) {
    this._value = initial;
    this._listeners = new Set();
    this._driver = null;
  }

  get() {
    return this._value;
  }

  set(next) {
    if (Object.is(next, this._value)) return;
    this._value = next;
    for (const fn of this._listeners) {
      try {
        fn(this._value);
      } catch {
        // isolate subscriber errors
      }
    }
  }

  subscribe(fn) {
    this._listeners.add(fn);
    fn(this._value);
    return () => this._listeners.delete(fn);
  }

  stop() {
    this._driver = null;
  }

  spring(target, config = {}) {
    if (typeof target !== "number" || typeof this._value !== "number") {
      this.set(target);
      return () => {};
    }
    const cfg = { ...DEFAULT_SPRING, ...config };
    let position = this._value;
    let velocity = cfg.velocity;
    let lastTime = performance.now();
    let settled = false;

    this.stop();
    this._driver = (_dt, now) => {
      if (settled) return null;
      const dt = Math.min(64, Math.max(1, now - lastTime)) / 1000;
      lastTime = now;
      const force = -cfg.stiffness * (position - target);
      const damp = -cfg.damping * velocity;
      const accel = (force + damp) / cfg.mass;
      velocity += accel * dt;
      position += velocity * dt;
      if (
        Math.abs(position - target) < cfg.restThreshold &&
        Math.abs(velocity) < cfg.restThreshold
      ) {
        settled = true;
        return target;
      }
      return position;
    };
    return () => this.stop();
  }

  _tick(dt, now) {
    if (!this._driver) return;
    const next = this._driver(dt, now);
    if (next === null) {
      this._driver = null;
      return;
    }
    this.set(next);
  }
}

const registry = new Set();
let rafHandle = null;
let lastFrame = 0;

function tickLoop(now) {
  const dt = lastFrame === 0 ? 16 : now - lastFrame;
  lastFrame = now;
  for (const mv of registry) {
    mv._tick(dt, now);
  }
  if (registry.size > 0) {
    rafHandle = requestAnimationFrame(tickLoop);
  } else {
    rafHandle = null;
    lastFrame = 0;
  }
}

export function startTicking(mv) {
  registry.add(mv);
  if (rafHandle === null) {
    lastFrame = 0;
    rafHandle = requestAnimationFrame(tickLoop);
  }
}

export function stopTicking(mv) {
  registry.delete(mv);
  if (registry.size === 0 && rafHandle !== null) {
    cancelAnimationFrame(rafHandle);
    rafHandle = null;
    lastFrame = 0;
  }
}
