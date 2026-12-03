/**
 * Texts of the "Slice method" and "Full set" blocks in the summary ("More") of the comparison screen.
 *
 * The default wording is about tuning (rules or a threshold were selected on another slice). A vendor retest
 * tunes nothing: it re-checks the vendor's updated version on the same control slice, so it gets its own wording.
 */
export interface SummaryTextSource {
  slice: {
    heldOutNote: string;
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

export function summaryTexts(t: SummaryTextSource, isVendorRetest: boolean): SummaryTexts {
  return isVendorRetest
    ? {
        heldOutNote: t.slice.retestHeldOutNote,
        fullSetTitle: t.slice.retestFullSetTitle,
        fullSetHint: t.slice.retestFullSetHint,
      }
    : { heldOutNote: t.slice.heldOutNote, fullSetTitle: t.slice.fullSetTitle, fullSetHint: t.s3.fullSetHint };
}
