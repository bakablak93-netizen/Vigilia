/**
 * Texts of the "Slice method" and "Full set" blocks in the summary ("More") of the comparison screen.
 *
 * - "rules"     white-box: rules were tuned on another slice;
 * - "threshold" black-box threshold check (T1): only the vendor's cut-off was tuned, not rules;
 * - "retest"    black-box retest: nothing is tuned, the vendor's updated version is re-checked on the same slice.
 */
export type ComparisonKind = "rules" | "threshold" | "retest";

export interface SummaryTextSource {
  slice: {
    heldOutNote: string;
    thresholdHeldOutNote: string;
    fullSetTitle: string;
    retestHeldOutNote: string;
    retestFullSetTitle: string;
    retestFullSetHint: string;
  };
  s3: { fullSetHint: string };
}

export interface SummaryTexts {
  heldOutNote: string;
  /** Template with {scope}. */
  fullSetTitle: string;
  fullSetHint: string;
}

export function summaryTexts(t: SummaryTextSource, kind: ComparisonKind): SummaryTexts {
  if (kind === "retest") {
    return {
      heldOutNote: t.slice.retestHeldOutNote,
      fullSetTitle: t.slice.retestFullSetTitle,
      fullSetHint: t.slice.retestFullSetHint,
    };
  }
  return {
    heldOutNote: kind === "threshold" ? t.slice.thresholdHeldOutNote : t.slice.heldOutNote,
    fullSetTitle: t.slice.fullSetTitle,
    fullSetHint: t.s3.fullSetHint,
  };
}
