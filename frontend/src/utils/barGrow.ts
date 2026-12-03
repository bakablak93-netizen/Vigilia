/**
 * Bars that fill from 0 to their real value the first time a result is shown (demo motion).
 *
 * Only the bar's width moves; the numbers and labels next to it are rendered at their final values from the
 * start. The target width is always the real value (clamped to 0..100). With prefers-reduced-motion the bar
 * is drawn at its final width immediately and the CSS transition (.v-grow) is off.
 */
export function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/** CSS width of a growing bar: 0% until it has grown, then the real percentage. */
export function grownWidth(pct: number, grown: boolean): string {
  const real = Number.isFinite(pct) ? Math.min(100, Math.max(0, pct)) : 0;
  return `${grown ? real : 0}%`;
}
