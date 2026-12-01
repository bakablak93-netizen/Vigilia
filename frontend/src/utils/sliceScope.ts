import type { ComparisonScope, ExperimentSummary, MetricsSummary } from "../types/api";
import type { Language, translations } from "../i18n/translations";

type T = (typeof translations)["ru"];

/** Human name of a data slice ("весь набор", "контрольный срез", ...). */
export function sliceName(t: T, splitName: string | null | undefined): string {
  const map = t.slice as unknown as Record<string, string>;
  return (splitName && map[splitName]) || splitName || map.all;
}

/** "контрольный срез · 396 операций · 18 рискованных" */
export function formatScope(
  t: T,
  lang: Language,
  scope: ComparisonScope | null | undefined,
  withRisky = false
): string {
  if (!scope) return "";
  const nf = new Intl.NumberFormat(lang === "en" ? "en-US" : "ru-RU");
  const base = `${sliceName(t, scope.split_name)} · ${nf.format(scope.transaction_count)} ${t.slice.opsUnit}`;
  return withRisky ? `${base} · ${nf.format(scope.actual_risk_events)} ${t.slice.riskyUnit}` : base;
}

export function scopeOfExperiment(exp: Pick<ExperimentSummary, "split_name" | "metrics_json">): ComparisonScope {
  return {
    split_name: exp.split_name,
    transaction_count: exp.metrics_json?.total_transactions ?? 0,
    actual_risk_events: exp.metrics_json?.actual_risk_events ?? 0,
  };
}

export interface RoutingMoney {
  /** false when the run was stored before the review/allow split existed */
  available: boolean;
  blockedCount: number;
  blockedAmount: number;
  reviewCount: number;
  reviewAmount: number;
  allowedCount: number;
  allowedAmount: number;
  falseDeclineCount: number;
  falseDeclineAmount: number;
}

/** Risk events and money by routing outcome: auto-blocked / manual review / let through. */
export function routingMoney(m: Partial<MetricsSummary> | null | undefined): RoutingMoney {
  const mm = m || {};
  const available = mm.review_fraud_amount !== undefined && mm.allowed_fraud_amount !== undefined;
  return {
    available,
    blockedCount: mm.true_positives ?? 0,
    blockedAmount: mm.prevented_fraud_amount ?? 0,
    reviewCount: available ? (mm.review_fraud_count ?? 0) : 0,
    reviewAmount: available ? (mm.review_fraud_amount ?? 0) : 0,
    allowedCount: available ? (mm.allowed_fraud_count ?? 0) : (mm.false_negatives ?? 0),
    allowedAmount: available ? (mm.allowed_fraud_amount ?? 0) : (mm.missed_fraud_amount ?? 0),
    falseDeclineCount: mm.false_positives ?? 0,
    falseDeclineAmount: mm.false_decline_amount ?? 0,
  };
}

export function fillTemplate(tpl: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce((acc, [k, v]) => acc.split(`{${k}}`).join(String(v)), tpl);
}
