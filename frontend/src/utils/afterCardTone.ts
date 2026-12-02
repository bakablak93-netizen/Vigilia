/**
 * Colour of the "After" card on the comparison screen.
 *
 * Green is reserved for a confirmed win that also detects most threats:
 * - red:     the backend rejected the candidate as a regression, or detection went down;
 * - neutral: nothing changed (no new version was created);
 * - green:   verdict "improved" AND detection (recall) of the new version >= 50%;
 * - amber:   everything else, e.g. "improved" with detection below 50%, or "mixed".
 */
export type AfterCardTone = "green" | "amber" | "red" | "neutral";

export const GREEN_MIN_DETECTION = 0.5;

export function afterCardTone(
  verdict: string | null | undefined,
  candidateRecall: number,
  baselineRecall: number
): AfterCardTone {
  if (verdict === "rejected_regression" || candidateRecall < baselineRecall - 1e-9) return "red";
  if (verdict === "no_improvement_found") return "neutral";
  if (verdict === "improved" && candidateRecall >= GREEN_MIN_DETECTION) return "green";
  return "amber";
}
