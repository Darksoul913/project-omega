import React, { useRef, useState } from "react";

/**
 * Adapted from Yuan-ManX/open-motion MagneticButton.tsx
 * with Apple light-mode tactile button variants.
 */
const VARIANT_CLASSES = {
  primary:
    "bg-[#0071E3] hover:bg-[#0077ED] text-white shadow-[0_6px_20px_rgba(0,113,227,0.26)] border border-[#0071E3]/20",
  secondary:
    "bg-white/80 hover:bg-white text-[#1D1D1F] border border-black/[0.08] shadow-[0_2px_10px_rgba(15,23,42,0.05),inset_0_1px_0_rgba(255,255,255,0.95)]",
  success:
    "bg-[#34C759] hover:bg-[#2EB850] text-white shadow-[0_6px_20px_rgba(52,199,89,0.26)] border border-[#34C759]/20",
  warning:
    "bg-[#FF9500]/12 hover:bg-[#FF9500]/18 text-[#B26200] border border-[#FF9500]/30",
  danger:
    "bg-[#FF3B30]/10 hover:bg-[#FF3B30]/16 text-[#D70015] border border-[#FF3B30]/25",
  "danger-solid":
    "bg-[#FF3B30] hover:bg-[#E6352B] text-white shadow-[0_6px_20px_rgba(255,59,48,0.24)] border border-[#FF3B30]/20",
  ghost:
    "bg-transparent hover:bg-black/[0.04] text-[#6E6E73] hover:text-[#1D1D1F] border border-transparent",
};

export function MagneticButton({
  children,
  href,
  onClick,
  variant = "primary",
  className = "",
  strength = 0.22,
  disabled = false,
  type = "button",
  ...rest
}) {
  const ref = useRef(null);
  const [transform, setTransform] = useState("");

  const handleMouseMove = (e) => {
    if (disabled) return;
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const x = e.clientX - rect.left - rect.width / 2;
    const y = e.clientY - rect.top - rect.height / 2;
    setTransform(`translate(${(x * strength).toFixed(2)}px, ${(y * strength).toFixed(2)}px)`);
  };

  const handleMouseLeave = () => {
    setTransform("");
  };

  const variantCls = VARIANT_CLASSES[variant] || VARIANT_CLASSES.primary;
  const combined = `inline-flex items-center justify-center gap-2 rounded-full font-medium transition-all duration-200 ease-out active:scale-[0.98] disabled:opacity-45 disabled:pointer-events-none ${variantCls} ${className}`;

  const sharedProps = {
    ref,
    className: combined,
    style: { transform },
    onMouseMove: handleMouseMove,
    onMouseLeave: handleMouseLeave,
    ...rest,
  };

  if (href) {
    const isInternal = href.startsWith("#");
    return (
      <a
        href={href}
        {...(isInternal ? {} : { target: "_blank", rel: "noreferrer" })}
        {...sharedProps}
      >
        {children}
      </a>
    );
  }

  return (
    <button type={type} onClick={onClick} disabled={disabled} {...sharedProps}>
      {children}
    </button>
  );
}

export default MagneticButton;
