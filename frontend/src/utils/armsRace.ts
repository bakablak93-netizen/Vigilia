/**
 * Arms race (co-evolution) screen: data types and the pure rules for colour and wording.
 *
 * Colour follows CLAUDE.md rule 3:
 * - a lost round is red;
 * - a closed round is green only when detection on the control slice after the race step is >= 50%,
 *   otherwise amber ("closed, detection below 50%");
 * - "no bypass found" is neutral grey, never green: it is a budget result, not proof of safety;
 * - a heatmap cell with fewer attempts than the backend minimum is "too little data": hatched grey,
 *   no share, never painted as zero or as danger.
 */
import type { Language } from "../i18n/translations";
import { GREEN_MIN_DETECTION } from "./afterCardTone.ts";
import { fillTemplate } from "./sliceScope.ts";

export interface ArmsAttackParams {
  n_ops: number;
  amount_mult: number;
  total_mult: number;
  spacing_min: number;
  night: boolean;
  channel: string;
  tx_type: string;
  same_recipient: boolean;
  device_changed: boolean;
  geo_changed: boolean;
  minutes_since_device_change: number | null;
  amount_jitter_pct: number;
}

export interface ArmsAttackResult {
  episodes: number;
  episodes_unchecked: number;
  operations: number;
  attack_amount: number;
  allowed_count: number;
  allowed_amount: number;
  review_count: number;
  review_amount: number;
  blocked_count: number;
  blocked_amount: number;
}

export interface ArmsScope {
  split_name: string;
  transaction_count: number;
  actual_risk_events: number;
}

export interface ArmsBrief {
  total_transactions: number;
  actual_risk_events: number;
  true_positives: number;
  false_negatives: number;
  false_positives: number;
  recall: number;
  false_positive_rate: number;
  prevented_fraud_amount: number;
  review_fraud_count: number;
  review_fraud_amount: number;
  allowed_fraud_count: number;
  allowed_fraud_amount: number;
  false_decline_amount: number;
  review_queue_count: number;
}

export interface ArmsChange {
  rule: string;
  param: string;
  old: number;
  new: number;
}

export interface ArmsVerification {
  accepted: boolean;
  reasons: string[];
  control: { scope: ArmsScope; before: ArmsBrief; after: ArmsBrief; false_blocks_delta: number };
  shift: {
    scope: ArmsScope & { range: string; seed: number };
    passed: boolean;
    before: ArmsBrief;
    after: ArmsBrief;
    recall_delta_vs_clean: number | null;
    fpr_delta_vs_clean: number | null;
  };
  holdout_attack: { before: ArmsAttackResult; after: ArmsAttackResult };
}

export interface ArmsDefense {
  changes: ArmsChange[];
  candidates_tried: number;
  selection_allowed_amount_after: number;
  accepted: boolean;
  reasons: string[];
  verification: ArmsVerification | null;
}

export type ArmsOutcome = "defended" | "lost" | "no_bypass_found";

export interface ArmsRound {
  round: number;
  seed: number;
  budget: number;
  first_bypass_attempt: number | null;
  bypass_count: number;
  attack_scope: { customers: number; episodes: number; goal_total_mult: number };
  outcome: ArmsOutcome;
  chosen_attempt: number | null;
  bypass: ArmsAttackParams | null;
  attack: ArmsAttackResult | null;
  defense: ArmsDefense | null;
}

export interface ArmsLifetime {
  fix_round: number;
  held_rounds: number;
  censored: boolean;
  broken_in_round: number | null;
  broken_at_attempt: number | null;
}

export interface ArmsHeatCell {
  bin: string;
  attempts: number;
  bypasses: number;
  share: number | null;
  low_data: boolean;
}

export interface ArmsHeatmap {
  total_attempts: number;
  min_attempts: number;
  rows: { dimension: string; cells: ArmsHeatCell[] }[];
}

export interface ArmsRaceRun {
  id: number;
  evolution_run_id: number | null;
  dataset_id: number | null;
  start_config_label: string;
  start_reason: "adopted_candidate" | "candidate_not_adopted" | string;
  seed: number;
  rounds_requested: number;
  budget: number;
  status: string;
  precomputed: boolean;
  duration_ms: number;
  created_at: string | null;
  summary: {
    rounds: number;
    defended: number;
    lost: number;
    no_bypass_found: number;
    control_scope: ArmsScope;
    control_start: ArmsBrief;
    control_final: ArmsBrief;
    fix_lifetimes: ArmsLifetime[];
    heatmap?: ArmsHeatmap;
    heatmap_top: (ArmsHeatCell & { dimension: string })[];
  };
  rounds?: ArmsRound[];
}

export type RoundTone = "green" | "amber" | "red" | "neutral";

export function roundTone(r: Pick<ArmsRound, "outcome" | "defense">): RoundTone {
  if (r.outcome === "lost") return "red";
  if (r.outcome !== "defended") return "neutral";
  const recall = r.defense?.verification?.control.after.recall;
  if (typeof recall !== "number" || !Number.isFinite(recall)) return "amber";
  return recall >= GREEN_MIN_DETECTION ? "green" : "amber";
}

export interface HeatCellLook {
  kind: "lowData" | "zero" | "heat";
  /** 0..1, background strength of the red; 0 for lowData / zero */
  strength: number;
}

export function heatCellLook(c: Pick<ArmsHeatCell, "share" | "low_data">): HeatCellLook {
  if (c.low_data || c.share === null || c.share === undefined || !Number.isFinite(c.share)) {
    return { kind: "lowData", strength: 0 };
  }
  if (c.share <= 0) return { kind: "zero", strength: 0 };
  return { kind: "heat", strength: Math.round(Math.min(1, 0.18 + c.share * 0.82) * 100) / 100 };
}

export function lifetimeText(
  l: ArmsLifetime,
  s: { lifetimeHeld: string; lifetimeBroken: string; lifetimeCensored: string }
): string {
  if (l.censored) return fillTemplate(s.lifetimeCensored, { m: String(l.held_rounds) });
  return `${fillTemplate(s.lifetimeHeld, { m: String(l.held_rounds) })} · ${fillTemplate(s.lifetimeBroken, {
    r: String(l.broken_in_round ?? "?"),
    a: String(l.broken_at_attempt ?? "?"),
  })}`;
}

/** Decimal comma in RU/KZ, point in EN; unavailable stays unavailable. */
export function fmtNum(v: number | null | undefined, lang: Language, digits = 1, na = "н/д"): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return na;
  return new Intl.NumberFormat(lang === "en" ? "en-US" : "ru-RU", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  }).format(v);
}

export function attackSummary(
  p: ArmsAttackParams,
  lang: Language,
  s: { ops: string; every: string; night: string; day: string; device: string; geo: string },
  channelLabel: (c: string) => string
): string {
  const parts = [
    fillTemplate(s.ops, { n: String(p.n_ops), m: fmtNum(p.amount_mult, lang, 2) }),
    ...(p.n_ops > 1 ? [fillTemplate(s.every, { s: String(p.spacing_min) })] : []),
    p.night ? s.night : s.day,
    channelLabel(p.channel),
  ];
  if (p.device_changed && p.minutes_since_device_change !== null) {
    parts.push(fillTemplate(s.device, { m: String(p.minutes_since_device_change) }));
  }
  if (p.geo_changed) parts.push(s.geo);
  return parts.join(" · ");
}
