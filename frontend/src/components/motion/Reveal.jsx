import React, { useEffect, useRef, useState } from "react";

/**
 * Adapted from Yuan-ManX/open-motion Reveal.tsx
 * with Apple cubic-bezier(0.22, 1, 0.36, 1) choreography.
 */
function getHiddenStyle(variant, y) {
  switch (variant) {
    case "fade":
      return { opacity: 0 };
    case "slide-left":
      return { opacity: 0, transform: `translateX(${y}px)` };
    case "scale":
      return { opacity: 0, transform: "scale(0.96)" };
    case "ink-spread":
      return { opacity: 0, transform: "scale(0.94)", filter: "blur(6px)" };
    case "slide-up":
    default:
      return { opacity: 0, transform: `translateY(${y}px)` };
  }
}

function getVisibleStyle(variant) {
  switch (variant) {
    case "fade":
      return { opacity: 1 };
    case "slide-left":
      return { opacity: 1, transform: "translateX(0)" };
    case "scale":
      return { opacity: 1, transform: "scale(1)" };
    case "ink-spread":
      return { opacity: 1, transform: "scale(1)", filter: "blur(0px)" };
    case "slide-up":
    default:
      return { opacity: 1, transform: "translateY(0)" };
  }
}

export function Reveal({
  children,
  delay = 0,
  className = "",
  y = 18,
  variant = "slide-up",
  duration = 0.55,
}) {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.08 }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      className={className}
      style={{
        ...(visible ? getVisibleStyle(variant) : getHiddenStyle(variant, y)),
        transition: `opacity ${duration}s ease-out ${delay}ms, transform ${duration}s cubic-bezier(0.22, 1, 0.36, 1) ${delay}ms, filter ${duration}s ease-out ${delay}ms`,
      }}
    >
      {children}
    </div>
  );
}

export function StaggerReveal({
  children,
  className = "",
  stagger = 60,
  variant = "slide-up",
  duration = 0.55,
  y = 16,
}) {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.05 }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const childArray = React.Children.toArray(children);

  return (
    <div ref={ref} className={className}>
      {childArray.map((child, i) => (
        <div
          key={i}
          style={{
            ...(visible ? getVisibleStyle(variant) : getHiddenStyle(variant, y)),
            transition: `opacity ${duration}s ease-out ${i * stagger}ms, transform ${duration}s cubic-bezier(0.22, 1, 0.36, 1) ${i * stagger}ms, filter ${duration}s ease-out ${i * stagger}ms`,
          }}
        >
          {child}
        </div>
      ))}
    </div>
  );
}

export default Reveal;
