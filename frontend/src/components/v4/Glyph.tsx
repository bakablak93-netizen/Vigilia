import React from "react";

/**
 * Arrow (→) and check (✓) as inline SVG.
 *
 * Neither Unbounded nor Onest has these glyphs, so as text they fall back to whatever system font
 * the viewer has. As SVG they look the same everywhere, take the text colour (currentColor) and
 * scale with the font size (1em).
 */
const base: React.CSSProperties = {
  display: "inline-block",
  width: "0.95em",
  height: "0.95em",
  verticalAlign: "-0.12em",
  flexShrink: 0,
};

export const ArrowGlyph: React.FC<{ className?: string }> = ({ className }) => (
  <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false" className={className} style={base}>
    <path
      d="M2.5 8h10M8.5 3.5 13 8l-4.5 4.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

export const CheckGlyph: React.FC<{ className?: string }> = ({ className }) => (
  <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false" className={className} style={base}>
    <path
      d="M3 8.5 6.5 12 13 4.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

/** Text with every → and ✓ drawn as the SVG glyphs above; the rest stays plain text. */
export const GlyphText: React.FC<{ text: string | number | null | undefined }> = ({ text }) => {
  const s = text == null ? "" : String(text);
  if (!/[→✓]/.test(s)) return <>{s}</>;
  return (
    <>
      {s.split(/([→✓])/).map((part, i) =>
        part === "→" ? <ArrowGlyph key={i} /> : part === "✓" ? <CheckGlyph key={i} /> : part ? <React.Fragment key={i}>{part}</React.Fragment> : null
      )}
    </>
  );
};
