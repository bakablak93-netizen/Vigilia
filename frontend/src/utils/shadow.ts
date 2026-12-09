/**
 * Shadow mode screen: types, the running counters (same rule as backend shadow_mode.summarize_decisions)
 * and the colour of the verdict.
 *
 * Colour (CLAUDE.md rule 3): "enable" is green only when the new rules detect >= 50% on the stream;
 * "enable with review" is amber; "do not enable" is red. While the stream is still playing the verdict
 * is not shown at all: an unfinished stream is "н/д", not a result.
 */
import { GREEN_MIN_DETECTION } from "./afterCardTone.ts";

export type Route = "block" | "review" | "allow";
export type DiffKind = "same" | "new_block_old_pass" | "new_pass_old_block" | "review_diff";
export const DIFF_KINDS = ["new_block_old_pass", "new_pass_old_block", "review_diff"] as const;

export interface ShadowOp {
  n: number;
  code: string;
  timestamp: string;
  amount: number;
  channel: string;
  type: string;
  old: { route: Route; score: number };
  new: { route: Route; score: number };
  kind: DiffKind;
  fraud: boolean;
}

export interface KindBucket {
  count: number;
  amount: number;
  fraud_count: number;
  fraud_amount: number;
  legit_count: number;
  legit_amount: number;
}

export interface SideTotals {
  blocked_fraud: number;
  blocked_fraud_amount: number;
  review_fraud: number;
  review_fraud_amount: number;
  allowed_fraud: number;
  allowed_fraud_amount: number;
  false_blocks: number;
  false_block_amount: number;
  review_legit: number;
  recall: number | null;
  false_positive_rate: number | null;
}

export interface ShadowSummary {
  operations: number;
  same: number;
  disagreements: number;
  fraud_operations: number;
  fraud_amount: number;
  legit_operations: number;
  kinds: Record<(typeof DIFF_KINDS)[number], KindBucket>;
  old: SideTotals;
  new: SideTotals;
  intercepted_fraud_amount: number;
  added_false_block_amount: number;
  released_fraud_amount: number;
  removed_false_block_amount: number;
}

export interface ShadowCheck {
  key: string;
  passed: boolean;
  value: number | null;
  limit: number | null;
}

export type ShadowVerdict = "enable" | "enable_with_review" | "do_not_enable";

export interface ShadowRunView {
  id: number;
  evolution_run_id: number | null;
  current_label: string;
  new_label: string;
  step3_verdict: string;
  verdict: ShadowVerdict;
  stream: {
    kind: string;
    seed: number;
    source_dataset_id: number | null;
    source_seed: number;
    transaction_count: number;
    customer_count: number;
    fraud_operations: number;
    risk_ratio: number;
  };
  summary: ShadowSummary;
  verdict_detail: {
    verdict: ShadowVerdict;
    failed: string[];
    checks: ShadowCheck[];
    thresholds: { min_detection: number; max_fpr: number; min_fraud_operations: number };
    action_taken: null;
  };
  duration_ms: number;
  created_at: string | null;
  decisions?: ShadowOp[];
}

const r2 = (v: number) => Math.round(v * 100) / 100;

function emptyBucket(): KindBucket {
  return { count: 0, amount: 0, fraud_count: 0, fraud_amount: 0, legit_count: 0, legit_amount: 0 };
}

/** Running counters over the operations played so far. */
export function summarizeOps(ops: readonly ShadowOp[]): Pick<
  ShadowSummary,
  "operations" | "same" | "disagreements" | "kinds" | "fraud_operations"
> {
  const kinds = { new_block_old_pass: emptyBucket(), new_pass_old_block: emptyBucket(), review_diff: emptyBucket() };
  let same = 0;
  let fraud = 0;
  for (const op of ops) {
    if (op.fraud) fraud++;
    if (op.kind === "same") {
      same++;
      continue;
    }
    const b = kinds[op.kind];
    b.count++;
    b.amount += op.amount;
    if (op.fraud) {
      b.fraud_count++;
      b.fraud_amount += op.amount;
    } else {
      b.legit_count++;
      b.legit_amount += op.amount;
    }
  }
  for (const b of Object.values(kinds)) {
    b.amount = r2(b.amount);
    b.fraud_amount = r2(b.fraud_amount);
    b.legit_amount = r2(b.legit_amount);
  }
  return { operations: ops.length, same, disagreements: ops.length - same, kinds, fraud_operations: fraud };
}

export type VerdictTone = "green" | "amber" | "red";

export function shadowVerdictTone(verdict: ShadowVerdict, newRecall: number | null): VerdictTone {
  if (verdict === "do_not_enable") return "red";
  if (verdict === "enable" && newRecall !== null && newRecall >= GREEN_MIN_DETECTION) return "green";
  return "amber";
}

/** Operations to add per 100 ms tick for a speed in operations per second. */
export function opsPerTick(opsPerSecond: number): number {
  return Math.max(1, Math.round(opsPerSecond / 10));
}

/** Last `n` disagreements among the first `played` operations, newest first. */
export function recentDisagreements(ops: readonly ShadowOp[], played: number, n = 8): ShadowOp[] {
  const out: ShadowOp[] = [];
  for (let i = Math.min(played, ops.length) - 1; i >= 0 && out.length < n; i--) {
    if (ops[i].kind !== "same") out.push(ops[i]);
  }
  return out;
}
