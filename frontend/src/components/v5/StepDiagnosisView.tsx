import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  ChevronDown,
  ChevronUp,
  Eye,
  ShieldCheck,
  ShieldPlus,
} from "lucide-react";
import { useLab } from "../../context/LabContext";
import type {
  ExperimentSummary,
  SecurityIntelligenceReport,
  TransactionInspectorItem,
} from "../../types/api";
import { buildVigiliaConclusion, buildWeaknessPlainStory } from "../../utils/humanExplain";
import type { AnalyticsTab } from "../unified/AnalyticsDrawer";
import type { RankedWeaknessItem } from "../unified/WorkspaceResultsBlock";
import { AnimatedNumber, getRecallColorClass } from "../v4/AnimatedNumber";
import { StepProgressChecklist } from "./StepProgressChecklist";
import { fillTemplate, formatScope, routingMoney, scopeOfExperiment } from "../../utils/sliceScope";
import { useEngines } from "../../hooks/useEngines";
import { HintTip } from "../v4/HintTip";
import { engineLabel } from "../../utils/engineNames";
import { ArrowGlyph, GlyphText } from "../v4/Glyph";

interface StepDiagnosisViewProps {
  experiment: ExperimentSummary;
  intelligence: SecurityIntelligenceReport | null;
  weaknesses: RankedWeaknessItem[];
  analyzing: boolean;
  hasCandidateReady: boolean;
  onStartImprovement: () => void;
  onCancelImprovement: () => void;
  onGoToStep2: () => void;
  onInspectTransaction: (txCode: string) => void;
  onOpenAnalytics: (tab: AnalyticsTab) => void;
}

export const StepDiagnosisView: React.FC<StepDiagnosisViewProps> = ({
  experiment,
  intelligence,
  weaknesses,
  analyzing,
  hasCandidateReady,
  onStartImprovement,
  onCancelImprovement,
  onGoToStep2,
  onInspectTransaction,
  onOpenAnalytics,
}) => {
  const { t, lang, scenarioLabel, ruleLabel, formatKzt } = useLab();
  const engines = useEngines();
  const [barWidth, setBarWidth] = useState(0);
  const [showAnalystDetails, setShowAnalystDetails] = useState(false);
  const [expandedWeaknessId, setExpandedWeaknessId] = useState<string | null>(null);

  const m = experiment.metrics_json;
  const recallPct =
    m.actual_risk_events > 0 ? (m.true_positives / m.actual_risk_events) * 100 : 0;
  const fprPct = m.false_positive_rate * 100;
  const money = routingMoney(m);
  const reviewPct = m.actual_risk_events > 0 ? (money.reviewCount / m.actual_risk_events) * 100 : 0;
  const allowedPct = m.actual_risk_events > 0 ? (money.allowedCount / m.actual_risk_events) * 100 : 0;
  const falseDeclineAmount = m.false_decline_amount ?? 0;
  const reviewQueueCount = m.review_queue_count ?? 0;
  const reviewQueuePct = (m.review_queue_rate ?? 0) * 100;
  const isBlackBox = experiment.diagnostic_mode === "black_box";

  const conclusion = buildVigiliaConclusion(experiment, scenarioLabel, lang);

  useEffect(() => {
    setBarWidth(0);
    const id = window.requestAnimationFrame(() => {
      window.setTimeout(() => setBarWidth(Math.min(100, Math.max(0, recallPct))), 60);
    });
    return () => window.cancelAnimationFrame(id);
  }, [experiment.id, recallPct]);

  if (analyzing) {
    return (
      <StepProgressChecklist
        title={t.v4h.stageAnalyzeLabel}
        steps={[t.v5.checklistAnalyze1, t.v5.checklistAnalyze2, t.v5.checklistAnalyze3]}
        note={t.v5.checklistServerNote}
        cancelLabel={t.v4h.btnCancelImprovement}
        onCancel={onCancelImprovement}
      />
    );
  }

  const top3Weaknesses = weaknesses.slice(0, 3);

  const badgeTone =
    conclusion.tone === "good"
      ? "bg-[#22C55E]/15 text-[#22C55E]"
      : conclusion.tone === "danger"
        ? "bg-[#EF4444]/15 text-[#EF4444]"
        : "bg-[#F59E0B]/15 text-[#F59E0B]";

  return (
    <div className="space-y-6 short:space-y-3 v5-step-enter">
      {/* Hero Block — Borderless Dark Money First + Animated Recall Bar */}
      <section className="v4-surface p-6 sm:p-8 short:p-5 space-y-6 short:space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <HintTip text={conclusion.whatFound} side="bottom" align="left">
              <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-sm font-semibold ${badgeTone}`}>
                {conclusion.headlineBadge}
              </span>
            </HintTip>
            <span className="px-3 py-1 rounded-full text-sm font-medium bg-[#17221E] text-[#7E8E88]">
              {isBlackBox ? t.v4h.blackBoxScopeBadge : t.v4h.whiteBoxScopeBadge}
            </span>
          </div>
          <span className="text-sm text-[#7E8E88] tabular-nums">
            {engineLabel(t, experiment, engines)} · {t.slice.scopeLabel}{" "}
            <strong className="text-[#B8C4BF] font-semibold">
              {formatScope(t, lang, scopeOfExperiment(experiment), true)}
            </strong>
          </span>
        </div>

        {/* Money by routing outcome: auto-blocked / manual review / let through */}
        <div className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {[
              {
                label: t.slice.blocked,
                amount: money.blockedAmount,
                count: money.blockedCount,
                tone: "bg-[#16A34A]/12 text-[#22C55E]",
              },
              {
                label: t.slice.review,
                amount: money.reviewAmount,
                count: money.reviewCount,
                tone: "bg-[#F59E0B]/10 text-[#F59E0B]",
              },
              {
                label: t.slice.allowed,
                amount: money.allowedAmount,
                count: money.allowedCount,
                tone:
                  money.allowedCount > 0
                    ? "bg-[#EF4444]/10 text-rose-400"
                    : "bg-[#17221E] text-[#B8C4BF]",
              },
            ].map((tile) => (
              <div key={tile.label} className={`rounded-[22px] px-6 py-5 short:px-5 short:py-3 ${tile.tone}`}>
                <div className="v-lbl">{tile.label}</div>
                <div className="font-display text-[28px] short:text-[24px] font-bold tabular-nums leading-tight mt-1 short:mt-0.5 whitespace-nowrap">
                  <AnimatedNumber value={tile.amount} formatter={formatKzt} />
                </div>
                <div className="v-lbl tabular-nums mt-0.5">
                  {tile.count} / {m.actual_risk_events} {t.slice.riskyUnit}
                </div>
              </div>
            ))}
          </div>
          {!money.available && (
            <p className="text-xs text-[#7E8E88]">{t.slice.splitUnavailable}</p>
          )}
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-[#7E8E88] tabular-nums">
            <span>
              {t.slice.falseDeclines}:{" "}
              <strong className="text-[#E8EEEB]">
                <AnimatedNumber value={falseDeclineAmount} formatter={formatKzt} />
              </strong>{" "}
              ({m.false_positives})
            </span>
            <span>
              {fillTemplate(t.slice.reviewQueueLine, {
                n: reviewQueueCount,
                r: money.available ? money.reviewCount : "—",
              })}{" "}
              ({reviewQueuePct.toFixed(1)}%)
            </span>
          </div>
        </div>

        {/* Auto-block share bar: blocked / review / let through */}
        <div className="space-y-2 pt-1">
          <div className="flex items-end justify-between gap-4">
            <span className="v-k">{t.slice.autoBlockedBar}</span>
            <span className="font-display font-bold tabular-nums text-[44px] short:text-[40px] leading-none whitespace-nowrap">
              <span className={getRecallColorClass(recallPct)}>
                <AnimatedNumber value={recallPct} decimals={1} suffix="%" />
              </span>
              <span className="text-[#5E6E68] mx-2 text-[20px]">·</span>
              <span className="text-[#7E8E88] text-[20px]">
                {m.true_positives} / {m.actual_risk_events}
              </span>
            </span>
          </div>
          <div className="v-track flex">
            <div
              className="h-full bg-[#22C55E] transition-all duration-[800ms] ease-[cubic-bezier(0.22,1,0.36,1)]"
              style={{ width: `${barWidth}%` }}
            />
            <div
              className="h-full bg-[#F59E0B]/70"
              style={{ width: `${barWidth > 0 ? reviewPct : 0}%` }}
            />
            <div
              className="h-full bg-[#EF4444]/60"
              style={{ width: `${barWidth > 0 ? allowedPct : 0}%` }}
            />
          </div>
        </div>

        {/* Primary CTA Row */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 short:pt-0">
          {hasCandidateReady ? (
            <button
              type="button"
              onClick={onGoToStep2}
              className="btn-primary inline-flex items-center gap-2.5"
            >
              <ShieldCheck className="h-5 w-5" />
              <span>{t.v4h.btnGoToImprovement}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onStartImprovement}
              className="btn-primary inline-flex items-center gap-2.5"
            >
              <ShieldPlus className="h-5 w-5" />
              <span>
                {isBlackBox ? t.v4h.btnPrepareBlackBoxRecs : t.v4h.btnImproveDefense}
              </span>
              <ArrowRight className="h-4 w-4" />
            </button>
          )}

          <button
            type="button"
            onClick={() => setShowAnalystDetails((v) => !v)}
            className="btn-subtle inline-flex items-center gap-2"
          >
            <span>
              {showAnalystDetails
                ? t.v5.hideAnalystDetailsBtn
                : t.v5.analystDetailsBtn}
            </span>
            {showAnalystDetails ? (
              <ChevronUp className="h-4 w-4" />
            ) : (
              <ChevronDown className="h-4 w-4" />
            )}
          </button>
        </div>
      </section>

      {/* Top 3 Weaknesses (Borderless Cards with Decision Trace) */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2 px-1">
          <h2 className="v-k">
            {t.v5.topWeaknessesTitle}
          </h2>
          {weaknesses.length > 3 && (
            <button
              type="button"
              onClick={() => onOpenAnalytics("errors")}
              className="text-sm font-semibold text-[#22C55E] hover:text-[#4ADE80]"
            >
              {t.v34.showAllWeaknesses} ({weaknesses.length}) <ArrowGlyph />
            </button>
          )}
        </div>

        {top3Weaknesses.length === 0 ? (
          <div className="v4-surface p-6 flex items-center gap-3 text-[#22C55E] font-medium">
            <ShieldCheck className="h-5 w-5 shrink-0" />
            <span>{t.focus.noProblemsNote}</span>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 v4-stagger">
            {top3Weaknesses.map((w) => {
              const isOpen = expandedWeaknessId === w.id;
              const scenRow = intelligence?.weakness_explorer.find(
                (r) => r.scenario_type === w.scenarioType
              );
              // Only a real example of this weakness (a miss or a false block); never a correctly handled transaction.
              const sampleTx: TransactionInspectorItem | undefined =
                (intelligence?.transaction_inspector_samples || []).find((s) =>
                  w.id.startsWith("fp-")
                    ? s.scenario_type === w.scenarioType && s.outcome === "FP"
                    : s.scenario_type === w.scenarioType && s.outcome === "FN"
                );
              const story = buildWeaknessPlainStory(
                scenarioLabel(w.scenarioType),
                scenRow?.missed_risks ?? w.missedCount,
                scenRow?.actual_risk_events ?? w.missedCount,
                scenRow?.false_positives ?? 0,
                w.id.startsWith("fp-"),
                isBlackBox,
                lang
              );

              const sevBadge =
                w.severity === "critical"
                  ? "bg-[#EF4444]/15 text-[#EF4444]"
                  : w.severity === "high"
                    ? "bg-[#F59E0B]/15 text-[#F59E0B]"
                    : "bg-[#17221E] text-[#B8C4BF]";

              return (
                <div
                  key={w.id}
                  className="v4-surface p-6 short:p-4 flex flex-col justify-between gap-3 short:gap-2"
                >
                  <button
                    type="button"
                    onClick={() => setExpandedWeaknessId(isOpen ? null : w.id)}
                    className="text-left space-y-2.5 w-full"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold ${sevBadge}`}
                      >
                        <AlertTriangle className="h-3.5 w-3.5" />
                        {scenarioLabel(w.scenarioType)}
                      </span>
                      <span className="text-[#7E8E88]">
                        {isOpen ? (
                          <ChevronUp className="h-4 w-4" />
                        ) : (
                          <ChevronDown className="h-4 w-4" />
                        )}
                      </span>
                    </div>

                    <div className="flex items-start gap-1.5">
                      <span className="text-base font-bold text-[#E8EEEB] leading-snug">{w.title}</span>
                      <HintTip text={w.explanation} align="left" className="mt-0.5 shrink-0" />
                    </div>
                    {(() => {
                      const missed = scenRow?.missed_risks ?? w.missedCount;
                      const total = scenRow?.actual_risk_events ?? 0;
                      if (w.id.startsWith("fp-")) {
                        const fp = scenRow?.false_positives;
                        return (
                          <div>
                            <div className="font-display text-[28px] font-bold leading-tight tabular-nums text-[#F5B041]">
                              {fp ?? t.s3.unavailable}
                              {scenRow && (
                                <span className="text-[17px] text-[#5E6E68]">
                                  {" "}· {(scenRow.false_positive_rate * 100).toFixed(2)}%
                                </span>
                              )}
                            </div>
                            <div className="v-lbl">{t.focus.falseBlocksLine}</div>
                          </div>
                        );
                      }
                      return total <= 0 ? null : (
                        <div>
                          <div className="font-display text-[28px] font-bold leading-tight tabular-nums text-[#F07178]">
                            {missed}
                            <span className="text-[17px] text-[#5E6E68]"> / {total}</span>
                          </div>
                          <div className="v-lbl">{t.s3.notAutoBlocked}</div>
                          {(() => {
                            const sm = (experiment.scenario_metrics_json || []).find(
                              (x) => x.scenario_type === w.scenarioType
                            );
                            const has = sm?.review_fraud_count !== undefined && sm?.allowed_fraud_count !== undefined;
                            return (
                              <div className="v-lbl text-[#B8C4BF]">
                                {t.s3.review}: {has ? sm?.review_fraud_count : t.s3.unavailable} · {t.s3.allowed}:{" "}
                                {has ? sm?.allowed_fraud_count : t.s3.unavailable}
                              </div>
                            );
                          })()}
                        </div>
                      );
                    })()}
                  </button>

                  <div className={`v4-accordion-grid ${isOpen ? "is-open" : ""}`}>
                    <div className="v4-accordion-inner">
                      <div className="pt-3 mt-1 space-y-2.5 text-sm">
                        <p className="text-[#B8C4BF] leading-relaxed">
                          <strong className="text-[#E8EEEB]">
                            {t.v4h.weakWhatToCheck}:{" "}
                          </strong>
                          <GlyphText text={story.whatToCheck} />
                        </p>

                        {!sampleTx && (
                          <div className="v4-surface-inset p-3 text-xs text-[#7E8E88]">
                            {t.v5.sampleNotFound}
                          </div>
                        )}

                        {sampleTx && (
                          <div className="v4-surface-inset p-3 space-y-2">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono font-semibold text-[#E8EEEB] text-xs">
                                {sampleTx.transaction_code} ·{" "}
                                {formatKzt(sampleTx.amount_kzt)}
                              </span>
                              <button
                                type="button"
                                onClick={() =>
                                  onInspectTransaction(sampleTx.transaction_code)
                                }
                                className="inline-flex items-center gap-1 text-xs font-semibold text-[#22C55E] hover:text-[#4ADE80]"
                              >
                                <Eye className="h-3.5 w-3.5" />
                                <span>{t.v34.openInInspector}</span>
                              </button>
                            </div>
                            {sampleTx.decision_trace && (
                              <div className="text-xs text-[#7E8E88] space-y-1">
                                <div>
                                  {t.v4h.traceScoreVsThreshold}:{" "}
                                  <strong className="text-[#E8EEEB]">
                                    {sampleTx.decision_trace.risk_score?.toFixed(1) ?? "—"}
                                  </strong>{" "}
                                  / {sampleTx.decision_trace.decision_threshold ?? "—"}
                                </div>
                                {sampleTx.decision_trace.rules
                                  .filter((r) => r.triggered)
                                  .slice(0, 2)
                                  .map((r) => (
                                    <div
                                      key={r.rule_name}
                                      className="flex justify-between text-[#B8C4BF]"
                                    >
                                      <span>{ruleLabel(r.rule_name)}</span>
                                      <span className="font-mono text-[#22C55E]">
                                        +{r.score_contribution?.toFixed(1) ?? 0}
                                      </span>
                                    </div>
                                  ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Collapsible Technical ML Metrics for Analysts */}
      <div className={`v4-accordion-grid ${showAnalystDetails ? "is-open" : ""}`}>
        <div className="v4-accordion-inner">
          <section className="v4-surface p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="text-base font-bold text-[#E8EEEB]">
                {t.v5.analystDetailsBtn}
              </h3>
              <button
                type="button"
                onClick={() => onOpenAnalytics("overview")}
                className="btn-subtle px-3.5 py-2 text-sm inline-flex items-center gap-2"
              >
                <BarChart3 className="h-4 w-4 text-[#22C55E]" />
                <span>{t.v34.sec2OpenDrawer}</span>
              </button>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="v4-surface-inset p-4">
                <div className="text-sm text-[#7E8E88]">Recall (TP)</div>
                <div className={`text-2xl font-bold tabular-nums ${getRecallColorClass(recallPct)}`}>
                  {recallPct.toFixed(1)}%
                </div>
              </div>
              <div className="v4-surface-inset p-4">
                <div className="text-sm text-[#7E8E88]">FPR (False Declines)</div>
                <div className="text-2xl font-bold tabular-nums text-[#E8EEEB]">
                  {fprPct.toFixed(2)}%
                </div>
              </div>
              <div className="v4-surface-inset p-4">
                <div className="text-sm text-[#7E8E88]">Precision / F1</div>
                <div className="text-2xl font-bold tabular-nums text-[#E8EEEB]">
                  {(m.precision * 100).toFixed(1)}% / {(m.f1_score * 100).toFixed(1)}%
                </div>
              </div>
              <div className="v4-surface-inset p-4">
                <div className="text-sm text-[#7E8E88]">Confusion Matrix</div>
                <div className="text-sm font-mono font-semibold text-[#B8C4BF] mt-1 tabular-nums">
                  TP:{m.true_positives} · FN:{m.false_negatives} · FP:{m.false_positives} · TN:{m.true_negatives}
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
