/**
 * Facts that must sit next to an "improved" verdict when it is weaker than the word suggests.
 *
 * The backend can return "improved" while the new version still auto-blocks less than half of the risky
 * operations, or while it falsely blocks more money than it blocks of the risky one (black-box retest on
 * the demo set: 38.9% detection, false blocks 4 568 516.54 KZT vs 3 137 162.14 KZT blocked).
 * Other verdicts already read as a warning, so they get no caveat.
 */
import { GREEN_MIN_DETECTION } from "./afterCardTone.ts";

export interface VerdictCaveats {
  lowDetection: boolean;
  falseExceedsBlocked: boolean;
}

export function verdictCaveats(
  verdict: string | null | undefined,
  candidateRecall: number,
  falseBlockAmount: number,
  blockedAmount: number
): VerdictCaveats | null {
  if (verdict !== "improved") return null;
  const lowDetection = candidateRecall < GREEN_MIN_DETECTION;
  const falseExceedsBlocked = falseBlockAmount > blockedAmount + 0.5;
  return lowDetection || falseExceedsBlocked ? { lowDetection, falseExceedsBlocked } : null;
}

/**
 * Headline of the verdict (e.g. the subtitle of the step-3 summary). A weak "improved" (any caveat above)
 * gets a neutral headline instead of "Improvement confirmed"; every other case keeps the backend's verdict label.
 */
export function verdictHeadline(
  t: { verdicts: Record<string, string>; s3: { verdictWeakTitle: string } },
  verdict: string,
  caveats: VerdictCaveats | null
): string {
  if (caveats) return t.s3.verdictWeakTitle;
  return t.verdicts[verdict] || verdict;
}

/**
 * Text of the large verdict chip on step 3. A weak "improved" carries the caveat in the chip itself
 * ("Formally improved"); otherwise the short verdict label, falling back to the full one.
 */
export function verdictChipText(
  t: { verdicts: Record<string, string>; s3: { verdictWeakShort: string; verdictShort: Record<string, string> } },
  verdict: string,
  caveats: VerdictCaveats | null
): string {
  if (caveats) return t.s3.verdictWeakShort;
  return t.s3.verdictShort[verdict] || t.verdicts[verdict] || verdict;
}
