import React from "react";
import { Info } from "lucide-react";

interface HintTipProps {
  /** Explanation shown on hover / keyboard focus. */
  text: React.ReactNode;
  /** What the hint is attached to; an (i) icon when omitted. */
  children?: React.ReactNode;
  side?: "top" | "bottom";
  align?: "center" | "left" | "right";
  className?: string;
}

/**
 * Short explanation on hover or focus. The screen keeps only short labels; the "why" lives here
 * and in the "Подробнее" windows.
 */
export const HintTip: React.FC<HintTipProps> = ({
  text,
  children,
  side = "top",
  align = "center",
  className = "",
}) => {
  const pos =
    (side === "top" ? "bottom-full mb-2 " : "top-full mt-2 ") +
    (align === "center" ? "left-1/2 -translate-x-1/2" : align === "left" ? "left-0" : "right-0");
  return (
    <span
      tabIndex={0}
      className={`relative inline-flex items-center group/tip focus:outline-none ${className}`}
      onClick={(e) => e.stopPropagation()}
    >
      {children ?? <Info aria-hidden="true" className="h-4 w-4 text-[#5E6E68] hover:text-[#B8C4BF]" />}
      <span
        role="tooltip"
        className={`pointer-events-none absolute ${pos} z-50 w-max max-w-[300px] rounded-2xl bg-[#17221E] px-3.5 py-2.5 text-left text-[13px] font-normal normal-case leading-snug tracking-normal text-[#E8EEEB] opacity-0 shadow-[0_16px_40px_rgba(0,0,0,0.7)] transition-opacity duration-150 group-hover/tip:opacity-100 group-focus-within/tip:opacity-100`}
        style={{ fontFamily: "var(--v-text-font)", whiteSpace: "normal" }}
      >
        {text}
      </span>
    </span>
  );
};
