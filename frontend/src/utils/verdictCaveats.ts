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
