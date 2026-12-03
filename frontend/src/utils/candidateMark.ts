/**
 * Mark next to a candidate on step 2 ("Show all parameters").
 *
 * - "rejected":    the candidate is a regression — its own validation verdict says so, or it is the
 *                  candidate this run validated and the final verdict is a regression;
 * - "recommended": the candidate the backend picked, and only if it is not rejected;
 * - null:          everything else.
 *
 * The backend's pick lives in comparison_json.recommended_candidate_key. selected_candidate_key is
 * overwritten by whatever the user validates, so for runs recorded before that field existed it
 * counts as the recommendation only while the run still awaits validation.
 */
export type CandidateMark = "recommended" | "rejected" | null;

export const REGRESSION_VERDICT = "rejected_regression";

export interface CandidateMarkRun {
  candidates: ReadonlyArray<{ key: string; validation_verdict?: string | null }>;
  recommendedKey?: string | null;
  selectedKey?: string | null;
  verdict?: string | null;
}

export function recommendedCandidateKey(run: CandidateMarkRun): string | null {
  if (run.recommendedKey) return run.recommendedKey;
  const awaitingValidation = !run.verdict || run.verdict === "pending_validation";
  return awaitingValidation ? run.selectedKey || null : null;
}

export function candidateMark(key: string, run: CandidateMarkRun): CandidateMark {
  const cand = run.candidates.find((c) => c.key === key);
  const rejected =
    cand?.validation_verdict === REGRESSION_VERDICT ||
    (key === run.selectedKey && run.verdict === REGRESSION_VERDICT);
  if (rejected) return "rejected";
  return key === recommendedCandidateKey(run) ? "recommended" : null;
}
