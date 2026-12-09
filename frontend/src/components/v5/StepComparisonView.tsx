import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { armsRaceTexts } from "../../i18n/armsRace";
import { formatPct, share } from "../../utils/formatPct";
import {
  FileText,
  Loader2,
  Maximize2,
  Play,
  Swords,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../../api/client";
import { useLab } from "../../context/LabContext";
import { afterCardTone } from "../../utils/afterCardTone";
import { fillTemplate, formatScope, routingMoney, sliceName } from "../../utils/sliceScope";
import { summaryTexts } from "../../utils/summaryTexts";
import { verdictCaveats, verdictChipText, verdictHeadline } from "../../utils/verdictCaveats";
import { grownWidth } from "../../utils/barGrow";
import { useGrowIn } from "../../hooks/useGrowIn";
import type {
  EvolutionRun,
  ExperimentSummary,
  ExperimentTxDiffResponse,
  ExternalEvolutionRun,
  ComparisonScope,
  MetricsSummary,
  ScenarioComparisonItem,
  SecurityIntelligenceReport,
  TransactionInspectorItem,
  BatchDependenceSide,
} from "../../types/api";
import type { AnalyticsTab } from "../unified/AnalyticsDrawer";
import { DetailOverlayModal } from "../v4/DetailOverlayModal";
import { HintTip } from "../v4/HintTip";
import { ArrowGlyph, CheckGlyph } from "../v4/Glyph";

interface StepComparisonViewProps {
  experiment: ExperimentSummary;
  evolutionRun: EvolutionRun | null;
  externalEvolution: ExternalEvolutionRun | null;
  diffData: ExperimentTxDiffResponse | null;
  intelligence: SecurityIntelligenceReport | null;
  onOpenAnalytics: (tab: AnalyticsTab) => void;
  onBackToStart: () => void;
}

interface LiveAttackSample {
  transaction_code: string;
  scenario_type: string;
  amount_kzt: number;
  old_risk_score: number | null;
  new_risk_score: number | null;
  triggered_rules: string[];
}

type ModalKind = "efficiency" | "attack" | "shift" | "scenarios" | null;

export const StepComparisonView: React.FC<StepComparisonViewProps> = ({
  experiment,
  evolutionRun,
  externalEvolution,
  diffData,
  onBackToStart,
}) => {
  const { t, lang, scenarioLabel, ruleLabel, formatKzt } = useLab();
  const navigate = useNavigate();
  const noImprovement = evolutionRun?.verdict === "no_improvement_found";
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [attackPhase, setAttackPhase] = useState<"idle" | "flowing" | "done">("idle");
  const [activeModal, setActiveModal] = useState<ModalKind>(null);
  const [inspectedAttackTx, setInspectedAttackTx] = useState<TransactionInspectorItem | null>(null);
  const [inspectLoading, setInspectLoading] = useState(false);

  const {
    base,
    cand,
    baselineVersion,
    candidateVersion,
    adversarialShift,
    evalCandExpId,
    scenarioComparison,
    guardrailChecks,
    scope,
    fullCmp,
    fullScope,
  } = useMemo(() => {
    // Old stored runs have no comparison_scope: infer it from the compared metrics.
    const inferScope = (m: MetricsSummary | undefined): ComparisonScope => ({
      split_name:
        m && m.total_transactions === experiment.metrics_json.total_transactions
          ? experiment.split_name
          : "evaluation",
      transaction_count: m?.total_transactions ?? 0,
      actual_risk_events: m?.actual_risk_events ?? 0,
    });
    if (evolutionRun?.comparison_json?.evaluation_split) {
      const comp = evolutionRun.comparison_json;
      const ev = comp.evaluation_split!;
      return {
        base: ev.baseline as MetricsSummary,
        cand: ev.candidate as MetricsSummary,
        baselineVersion: comp.baseline_version || "Baseline",
        candidateVersion: comp.candidate_version || "VIGILIA",
        adversarialShift: comp.adversarial_shift || null,
        evalCandExpId:
          evolutionRun.final_candidate_experiment_id ?? experiment.id,
        scenarioComparison: (comp.scenario_comparison || []) as ScenarioComparisonItem[],
        guardrailChecks: comp.guardrail_report?.checks || evolutionRun.guardrails_json?.checks || null,
        scope: comp.comparison_scope || inferScope(ev.baseline as MetricsSummary),
        fullCmp: comp.full_dataset || null,
        fullScope: comp.full_dataset_scope || null,
      };
    }

    const comp = externalEvolution?.comparison_json;
    const ev = comp?.evaluation_split;
    const fallback: MetricsSummary = {
      recall: 0,
      precision: 0,
      f1_score: 0,
      false_positive_rate: 0,
      false_negative_rate: 0,
      accuracy: 0,
      avg_risk_score: 0,
      true_positives: 0,
      false_positives: 0,
      false_negatives: 0,
      true_negatives: 0,
      total_transactions: 0,
      actual_risk_events: 0,
      predicted_risk_events: 0,
    };

    return {
      base: (ev?.baseline || fallback) as MetricsSummary,
      cand: (ev?.candidate || fallback) as MetricsSummary,
      baselineVersion: comp?.baseline_version || "Baseline",
      candidateVersion: comp?.candidate_version || "VIGILIA",
      adversarialShift: comp?.adversarial_shift || null,
      evalCandExpId:
        comp?.final_candidate_experiment_id ??
        externalEvolution?.candidate_experiment_id ??
        experiment.id,
      scenarioComparison: (comp?.scenario_comparison || []) as ScenarioComparisonItem[],
      guardrailChecks: comp?.guardrail_report?.checks || null,
      scope: comp?.comparison_scope || inferScope(ev?.baseline as MetricsSummary | undefined),
      fullCmp: comp?.full_dataset || null,
      fullScope: comp?.full_dataset_scope || null,
    };
  }, [evolutionRun, externalEvolution, experiment]);

  // Live Attack traces must come from the candidate's own held-out run; never fall back to the baseline experiment.
  const attackTraceExpId: number | null =
    evolutionRun?.final_candidate_experiment_id ??
    externalEvolution?.comparison_json?.final_candidate_experiment_id ??
    externalEvolution?.candidate_experiment_id ??
    null;

  // Demo motion: detection and scenario bars fill from 0 the first time this result is shown.
  const barsGrown = useGrowIn(evalCandExpId);

  // Pick real missed->caught attack samples for the Live Attack simulator dropdown
  const liveSamples: LiveAttackSample[] = useMemo(() => {
    const fixed = diffData?.fixed_misses || [];
    const picked: LiveAttackSample[] = [];
    const seenScenarios = new Set<string>();

    const priorityOrder = [
      "structuring_smurfing",
      "account_takeover_ato",
      "new_recipient_risk",
      "duplicate_payment",
      "suspicious_sequence",
      "unusual_amount",
    ];

    for (const sc of priorityOrder) {
      const match = fixed.find((item) => item.scenario_type === sc);
      if (match && !seenScenarios.has(sc)) {
        seenScenarios.add(sc);
        picked.push({
          transaction_code: match.transaction_code,
          scenario_type: match.scenario_type,
          amount_kzt: match.amount_kzt,
          old_risk_score: match.old_risk_score,
          new_risk_score: match.new_risk_score,
          triggered_rules: match.new_triggered_rules || [],
        });
      }
    }

    for (const item of fixed) {
      if (picked.length >= 6) break;
      if (!picked.some((p) => p.transaction_code === item.transaction_code)) {
        picked.push({
          transaction_code: item.transaction_code,
          scenario_type: item.scenario_type,
          amount_kzt: item.amount_kzt,
          old_risk_score: item.old_risk_score,
          new_risk_score: item.new_risk_score,
          triggered_rules: item.new_triggered_rules || [],
        });
      }
    }

    return picked;
  }, [diffData]);

  useEffect(() => {
    setSelectedIdx(0);
    setAttackPhase("idle");
  }, [liveSamples.length]);

  const activeSample = liveSamples[selectedIdx] || null;

  // Fetch full Decision Trace when opening Live Attack modal
  useEffect(() => {
    if (activeModal !== "attack" || !activeSample || attackTraceExpId === null) {
      setInspectedAttackTx(null);
      return;
    }
    let cancelled = false;
    setInspectLoading(true);
    api
      .inspectTransaction(attackTraceExpId, activeSample.transaction_code)
      .then((res) => {
        if (!cancelled) setInspectedAttackTx(res);
      })
      .catch(() => {
        if (!cancelled) setInspectedAttackTx(null);
      })
      .finally(() => {
        if (!cancelled) setInspectLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeModal, activeSample, attackTraceExpId]);

  const handleLaunchAttack = () => {
    setAttackPhase("flowing");
    window.setTimeout(() => {
      setAttackPhase("done");
    }, 1050);
  };

  const baseMoney = routingMoney(base);
  const candMoney = routingMoney(cand);
  const isBlackBoxCmp = experiment.diagnostic_mode === "black_box" && !evolutionRun && Boolean(externalEvolution);
  // Both a retest and a threshold check now compare on the control slice; the backend says which one it is.
  // Runs recorded before comparison_kind existed: a retest compared directly against the step-1 run.
  const cmpKind = externalEvolution?.comparison_json?.comparison_kind;
  // Black-box finding: how many operations get a different answer when the slice is sent alone.
  const batchDep = isBlackBoxCmp ? externalEvolution?.comparison_json?.batch_dependence ?? null : null;
  const isVendorRetest =
    isBlackBoxCmp &&
    (cmpKind
      ? cmpKind === "vendor_retest"
      : externalEvolution?.comparison_json?.final_baseline_experiment_id === externalEvolution?.baseline_experiment_id);
  const sumTexts = summaryTexts(t, isVendorRetest ? "retest" : isBlackBoxCmp ? "threshold" : "rules");
  const beforeTitle = isBlackBoxCmp ? t.slice.bbBeforeTitle : t.v5.beforeTradTitle;
  const afterTitle = isBlackBoxCmp
    ? isVendorRetest
      ? t.slice.bbUpdatedTitle
      : t.slice.bbPolicyTitle
    : t.v5.afterVigiliaTitle;
  const scopeText = formatScope(t, lang, scope, true);
  const basePreventedAmt = base.prevented_fraud_amount ?? 0;
  const candPreventedAmt = cand.prevented_fraud_amount ?? 0;
  // Signed: a candidate that prevents less money must show a loss, not "+0".
  const preventedDeltaAmt = candPreventedAmt - basePreventedAmt;
  const preventedDeltaSign = preventedDeltaAmt > 0.5 ? 1 : preventedDeltaAmt < -0.5 ? -1 : 0;
  const preventedDeltaClass =
    preventedDeltaSign > 0 ? "text-[#22C55E]" : preventedDeltaSign < 0 ? "text-rose-400" : "text-[#7E8E88]";
  const preventedDeltaPrefix = preventedDeltaSign > 0 ? "+" : preventedDeltaSign < 0 ? "−" : "";
  const preventedDeltaSuffix =
    preventedDeltaSign > 0 ? t.v5.savedHeroSuffix : preventedDeltaSign < 0 ? t.v5.lostSuffix : t.v5.unchangedSuffix;
  // "After" card colour: green only for "improved" with detection >= 50%; amber for "improved" below 50%
  // or "mixed"; red for a regression; neutral when nothing changed. Rule and tests: utils/afterCardTone.
  const activeVerdict = evolutionRun?.verdict ?? externalEvolution?.verdict ?? null;
  const afterTone = afterCardTone(activeVerdict, cand.recall, base.recall);
  const baseRecallPct = base.recall * 100;
  const candRecallPct = cand.recall * 100;
  const candFprPct = cand.false_positive_rate * 100;

  // Adversarial shift: only a stress test that actually ran counts. The backend marks a skipped
  // check as status "unavailable" (with passed=true), so "passed" alone must never be trusted.
  const shiftClean = adversarialShift?.candidate_clean_metrics;
  const shiftShifted = adversarialShift?.candidate_shifted_metrics;
  const shiftState: "passed" | "failed" | "not_run" =
    adversarialShift?.status === "evaluated" && shiftClean && shiftShifted
      ? adversarialShift.passed
        ? "passed"
        : "failed"
      : "not_run";
  const shiftGain = shiftState === "not_run" ? null : adversarialShift?.recall_gain_vs_baseline_shifted ?? null;

  // Radar for the stress test: every axis is a real percentage (0–100, higher is better).
  // The FPR axis is shown as 1 − FPR after the shift, i.e. the share of legitimate operations not blocked.
  const radarData = useMemo(() => {
    if (shiftState === "not_run" || !shiftClean || !shiftShifted) return null;
    return [
      { metric: "Recall", value: Number((shiftClean.recall * 100).toFixed(1)) },
      { metric: "Recall·shift", value: Number((shiftShifted.recall * 100).toFixed(1)) },
      { metric: "Precision", value: Number((shiftClean.precision * 100).toFixed(1)) },
      { metric: "Precision·shift", value: Number((shiftShifted.precision * 100).toFixed(1)) },
      {
        metric: "1−FPR·shift",
        value: Number(((1 - shiftShifted.false_positive_rate) * 100).toFixed(2)),
      },
    ];
  }, [shiftState, shiftClean, shiftShifted]);

  // "Stable" only says the result holds under the shift, not that it is good: a version that
  // auto-blocks under half of the risky operations never gets a green badge.
  const shiftLowDetection = (shiftClean?.recall ?? cand.recall) < 0.5;
  const shiftBadgeClass =
    shiftState === "passed"
      ? shiftLowDetection
        ? "bg-white/10 text-[#B8C4BF]"
        : "bg-[#16A34A]/20 text-[#22C55E]"
      : shiftState === "failed"
        ? "bg-[#F59E0B]/20 text-[#F59E0B]"
        : "bg-white/5 text-[#7E8E88]";
  const shiftBadgeLabel =
    shiftState === "passed"
      ? shiftLowDetection
        ? t.slice.stabilityStableLow
        : t.slice.stabilityStable
      : shiftState === "failed"
        ? t.slice.stabilitySensitive
        : t.v5.shiftNotRun;

  const attackScenarios = useMemo(() => {
    const order = [
      "unusual_amount",
      "new_recipient_risk",
      "duplicate_payment",
      "suspicious_sequence",
      "structuring_smurfing",
      "account_takeover_ato",
      "normal_activity",
    ];
    const map = new Map<string, ScenarioComparisonItem>();
    for (const s of scenarioComparison) {
      map.set(s.scenario_type, s);
    }
    const list: ScenarioComparisonItem[] = [];
    for (const key of order) {
      const found = map.get(key);
      if (found) list.push(found);
    }
    for (const s of scenarioComparison) {
      if (!order.includes(s.scenario_type)) list.push(s);
    }
    return list;
  }, [scenarioComparison]);

  const efficiencyChartData = useMemo(
    () => [
      {
        name: "Recall %",
        before: Number((base.recall * 100).toFixed(1)),
        after: Number((cand.recall * 100).toFixed(1)),
      },
      {
        name: "Precision %",
        before: Number((base.precision * 100).toFixed(1)),
        after: Number((cand.precision * 100).toFixed(1)),
      },
      {
        name: "F1 %",
        before: Number((base.f1_score * 100).toFixed(1)),
        after: Number((cand.f1_score * 100).toFixed(1)),
      },
      {
        name: "FPR %",
        before: Number((base.false_positive_rate * 100).toFixed(2)),
        after: Number((cand.false_positive_rate * 100).toFixed(2)),
      },
    ],
    [base, cand]
  );

  const scenarioBarChartData = useMemo(
    () =>
      // Recall only exists for scenarios with real threats; others are left out instead of drawn as 0%.
      attackScenarios.filter((sc) => (sc.actual_risk_events ?? 0) > 0).map((sc) => ({
        name: scenarioLabel(sc.scenario_type),
        before: Number(((sc.baseline_recall ?? 0) * 100).toFixed(1)),
        after: Number(((sc.candidate_recall ?? 0) * 100).toFixed(1)),
      })),
    [attackScenarios, scenarioLabel]
  );


  // ---------------------------------------------------------------- shared display rules
  // Green only for a confirmed improvement that auto-blocks at least half of the risky operations.
  // Same rule as the "After" card (utils/afterCardTone): improved and detection >= 50%.
  const goodVerdict = afterTone === "green";
  const verdictKey = activeVerdict ?? "pending_validation";
  const verdictTone =
    goodVerdict
      ? { pill: "bg-[#22C55E]/[0.14] text-[#4ADE80]", mark: "✓" }
      : activeVerdict === "rejected_regression"
        ? { pill: "bg-[#F07178]/[0.14] text-[#F07178]", mark: "✕" }
        : activeVerdict === "mixed" ||
            activeVerdict === "no_improvement_found" ||
            activeVerdict === "no_significant_improvement"
          ? { pill: "bg-[#F5B041]/[0.14] text-[#F5B041]", mark: "!" }
          : { pill: "bg-[#17221E] text-[#B8C4BF]", mark: "·" };
  const verdictNote =
    activeVerdict === "rejected_regression"
      ? t.v5.regressionNote
      : noImprovement
        ? t.v5.noImprovementNote
        : activeVerdict === "mixed"
          ? t.slice.verdictMixed
          : null;
  const numLocale = lang === "en" ? "en-US" : "ru-RU";
  const pctFmt = (v: number, digits = 1) =>
    formatPct(v, lang, digits);
  const intFmt = (v: number) => new Intl.NumberFormat(numLocale).format(v);
  const moneyShort = (v: number) =>
    Math.abs(v) >= 1_000_000
      ? `${new Intl.NumberFormat(numLocale, { maximumFractionDigits: 1 }).format(v / 1_000_000)} ${t.s3.mln}`
      : formatKzt(v);
  const sliceLine1 = sliceName(t, scope.split_name);
  const caveats = verdictCaveats(activeVerdict, candRecallPct / 100, candMoney.falseDeclineAmount, candMoney.blockedAmount);
  const caveatText = caveats
    ? [
        caveats.lowDetection && fillTemplate(t.s3.caveatLowDetection, { pct: pctFmt(candRecallPct) }),
        caveats.falseExceedsBlocked &&
          fillTemplate(t.s3.caveatFalseExceeds, {
            // An amount never wraps away from its unit ("3.1 M ₸" stays on one line).
            fb: moneyShort(candMoney.falseDeclineAmount).replace(/ /g, "\u00a0"),
            blk: moneyShort(candMoney.blockedAmount).replace(/ /g, "\u00a0"),
          }),
      ]
        .filter(Boolean)
        .join(" · ")
    : null;
  const headline = verdictHeadline(t, verdictKey, caveats);
  const candAutoTone = goodVerdict
    ? "text-[#22C55E] [text-shadow:0_0_16px_rgba(34,197,94,0.5)]"
    : candRecallPct < baseRecallPct - 1e-9
      ? "text-[#F07178]"
      : "text-[#E8EEEB]";
  const extraTone =
    preventedDeltaSign < 0 ? "text-[#F07178]" : goodVerdict && preventedDeltaSign > 0 ? "text-[#22C55E]" : "text-[#E8EEEB]";
  const extraLabel =
    preventedDeltaSign < 0 ? t.s3.lessBlocked : preventedDeltaSign > 0 ? t.s3.extraBlocked : t.s3.sameBlocked;

  // ---------------------------------------------------------------- attack replay: real decision traces
  const traceBaseExpId: number | null =
    diffData?.baseline_experiment_id ??
    evolutionRun?.final_baseline_experiment_id ??
    externalEvolution?.comparison_json?.final_baseline_experiment_id ??
    null;
  const traceCandExpId: number | null = diffData?.candidate_experiment_id ?? attackTraceExpId;
  const [traces, setTraces] = useState<{
    code: string | null;
    base: TransactionInspectorItem | null;
    cand: TransactionInspectorItem | null;
  }>({ code: null, base: null, cand: null });
  useEffect(() => {
    const code = activeSample?.transaction_code ?? null;
    if (!code) {
      setTraces({ code: null, base: null, cand: null });
      return;
    }
    let cancelled = false;
    const load = (id: number | null) =>
      id === null ? Promise.resolve(null) : api.inspectTransaction(id, code).catch(() => null);
    Promise.all([load(traceBaseExpId), load(traceCandExpId)]).then(([b, c]) => {
      if (!cancelled) setTraces({ code, base: b, cand: c });
    });
    return () => {
      cancelled = true;
    };
  }, [activeSample?.transaction_code, traceBaseExpId, traceCandExpId]);
  const tracesReady = traces.code !== null && traces.code === activeSample?.transaction_code;
  const baseTrace = tracesReady ? traces.base?.decision_trace ?? null : null;
  const candTrace = tracesReady ? traces.cand?.decision_trace ?? null : null;
  const firedRules: Array<{ name: string; contribution: number | null }> = useMemo(() => {
    const fromTrace = (candTrace?.rules || [])
      .filter((r) => r.triggered)
      .map((r) => ({
        name: r.rule_name,
        contribution:
          r.score_contribution === null || r.score_contribution === undefined ? null : Number(r.score_contribution),
      }))
      .sort((a, b) => (b.contribution ?? -1) - (a.contribution ?? -1));
    if (fromTrace.length) return fromTrace;
    return (activeSample?.triggered_rules || []).map((name) => ({ name, contribution: null }));
  }, [candTrace, activeSample]);
  const shownRules = firedRules.slice(0, 3);
  const hiddenRules = firedRules.length - shownRules.length;
  const noContribution = firedRules.length > 0 && firedRules.every((r) => r.contribution === null);
  const decisionText = (d: string | null | undefined) =>
    d === "block" ? t.s3.decisionBlock : d === "review" ? t.s3.decisionReview : d === "allow" ? t.s3.decisionAllow : t.s3.unavailable;
  const decisionColor = (d: string | null | undefined) =>
    d === "block" ? "text-[#4ADE80]" : d === "review" ? "text-[#F5B041]" : d === "allow" ? "text-[#F07178]" : "text-[#7E8E88]";
  const scoreText = (v: number | null | undefined) =>
    v === null || v === undefined ? t.s3.unavailable : new Intl.NumberFormat(numLocale, { maximumFractionDigits: 1 }).format(v);
  const candScore = candTrace?.risk_score ?? activeSample?.new_risk_score ?? null;
  const baseScore = baseTrace?.risk_score ?? activeSample?.old_risk_score ?? null;

  // ---------------------------------------------------------------- shift radar (own SVG, 5 axes, 0–100)
  const radarAxes = radarData
    ? [
        { label: t.s3.axisRecall, value: radarData[0].value },
        { label: `${t.s3.axisRecall}*`, value: radarData[1].value },
        { label: t.s3.axisPrecision, value: radarData[2].value },
        { label: `${t.s3.axisPrecision}*`, value: radarData[3].value },
        { label: `${t.s3.axisNoFalse}*`, value: radarData[4].value },
      ]
    : null;
  const shiftGood = shiftState === "passed" && !shiftLowDetection && goodVerdict;
  const radarColor = shiftGood ? "#22C55E" : shiftState === "failed" ? "#F5B041" : "#8A9A94";
  const radarPoint = (i: number, r: number, cx: number, cy: number) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / 5;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)] as const;
  };
  const checkItems: Array<{ label: string; hint: string; ok: boolean | null }> = (() => {
    const c = guardrailChecks || {};
    const v = (k: string): boolean | null => (k in c ? (c[k] as boolean | null) : null);
    const both = (a: boolean | null, b: boolean | null) => (a === null && b === null ? null : a !== false && b !== false);
    return [
      { label: t.s3.checkData, hint: t.s3.checkDataHint, ok: v("sufficient_data") },
      { label: t.s3.checkPrecision, hint: t.s3.checkPrecisionHint, ok: v("precision_ok") },
      { label: t.s3.checkFalse, hint: t.s3.checkFalseHint, ok: both(v("fpr_ok"), v("fp_increase_ok")) },
      { label: t.s3.checkNotAll, hint: t.s3.checkNotAllHint, ok: v("non_degenerate") },
    ];
  })();

  const scenarioRows = attackScenarios.filter((sc) => (sc.actual_risk_events ?? 0) > 0).slice(0, 6);
  const scenarioShort = (key: string) =>
    (t.s3.scenarioShort as Record<string, string>)[key] || scenarioLabel(key);
  const fullBase = fullCmp ? (fullCmp.baseline as MetricsSummary) : null;
  const fullCand = fullCmp ? (fullCmp.candidate as MetricsSummary) : null;
  const fullBaseMoney = routingMoney(fullBase);
  const fullCandMoney = routingMoney(fullCand);
  const [summaryOpen, setSummaryOpen] = useState(false);
  const [replayKey, setReplayKey] = useState(0);

  const renderSide = (side: "before" | "after") => {
    const isAfter = side === "after";
    const mny = isAfter ? candMoney : baseMoney;
    const pct = isAfter ? candRecallPct : baseRecallPct;
    // "After": utils/afterCardTone (green / amber / red / neutral). "Before" reads red only next to
    // a confirmed improvement, otherwise neutral.
    const tone = isAfter
      ? afterTone === "green"
        ? { box: "bg-[#22C55E]/[0.08] shadow-[0_0_24px_rgba(34,197,94,0.10)]", title: "text-[#4ADE80]", num: "text-[#22C55E] [text-shadow:0_0_12px_rgba(34,197,94,0.5)]", bar: "bg-[#22C55E] shadow-[0_0_10px_rgba(34,197,94,0.6)]" }
        : afterTone === "red"
          ? { box: "bg-[#C2414B]/[0.07]", title: "text-[#F07178]", num: "text-[#F07178]", bar: "bg-[#E5484D]" }
          : afterTone === "amber"
            ? { box: "bg-[#F59E0B]/[0.07]", title: "text-[#F5B041]", num: "text-[#F5B041]", bar: "bg-[#F59E0B]" }
            : { box: "bg-[#121A17]", title: "text-[#B8C4BF]", num: "text-[#E8EEEB]", bar: "bg-[#8A9A94]" }
      : goodVerdict
        ? { box: "bg-[#C2414B]/[0.07]", title: "text-[#F07178]", num: "text-[#F07178]", bar: "bg-[#E5484D]" }
        : { box: "bg-[#121A17]", title: "text-[#B8C4BF]", num: "text-[#E8EEEB]", bar: "bg-[#8A9A94]" };
    const cells: Array<{ label: string; amount: number | null; count: number | null; cls: string }> = [
      { label: t.s3.blocked, amount: mny.blockedAmount, count: mny.blockedCount, cls: isAfter && goodVerdict ? "text-[#4ADE80]" : "text-[#E8EEEB]" },
      { label: t.s3.review, amount: mny.available ? mny.reviewAmount : null, count: mny.available ? mny.reviewCount : null, cls: "text-[#E8EEEB]" },
      { label: t.s3.allowed, amount: mny.allowedAmount, count: mny.allowedCount, cls: mny.allowedAmount > 0.5 ? "text-[#F07178]" : "text-[#E8EEEB]" },
      { label: t.s3.falseShort, amount: mny.falseDeclineAmount, count: mny.falseDeclineCount, cls: mny.falseDeclineAmount > 0.5 ? "text-[#F5B041]" : "text-[#E8EEEB]" },
    ];
    const fullTitle = isAfter ? afterTitle : beforeTitle;
    return (
      <div className={`rounded-[22px] ${tone.box} p-6 short:p-4 flex flex-col gap-4 short:gap-2.5`}>
        <div className="flex items-baseline justify-between gap-3">
          <HintTip text={fullTitle} align="left">
            <span className={`v-k ${tone.title}`}>
              {isAfter ? t.s3.nowLabel : t.s3.wasLabel}
              <span className="normal-case tracking-normal"> · {isAfter ? candidateVersion : baselineVersion}</span>
            </span>
          </HintTip>
          <span className={`font-display font-bold leading-none tabular-nums text-[44px] short:text-[40px] ${tone.num}`}>
            {pctFmt(pct)}
          </span>
        </div>
        <div className="v-track">
          <div
            className={`h-full rounded-[6px] ${tone.bar} v-grow`}
            style={{ width: grownWidth(pct, barsGrown) }}
          />
        </div>
        <div className="grid grid-cols-2 gap-x-3.5 gap-y-4 short:gap-y-2">
          {cells.map((c) => (
            <div key={c.label} className="min-w-0">
              <div className="v-lbl truncate">
                {c.label}
                {c.count !== null && <span className="text-[#5E6E68]"> · {intFmt(c.count)}</span>}
              </div>
              {c.amount === null ? (
                <HintTip text={t.s3.unavailableHint} align="left">
                  <span className="font-display text-[19px] font-semibold text-[#7E8E88]">{t.s3.unavailable}</span>
                </HintTip>
              ) : (
                <div className={`font-display text-[19px] font-semibold tabular-nums whitespace-nowrap ${c.cls}`}>
                  {formatKzt(c.amount)}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="max-w-[1440px] mx-auto flex flex-col gap-[22px] short:gap-3 v5-step-enter">
      {/* ---------------------------------------------------------------- summary row */}
      <section
        aria-label={t.s3.summaryTitle}
        className={`v4-surface flex flex-wrap items-center justify-between gap-x-6 short:gap-x-7 gap-y-4 px-7 py-8 short:px-6 ${caveatText ? "short:py-3" : "short:py-4"} [&>*]:shrink-0`}
      >
        <div className="flex flex-col items-start gap-1.5 max-w-[300px] short:max-w-[280px]">
        <HintTip
          text={
            <span>
              <strong className="block mb-1">{headline}</strong>
              {verdictNote}
            </span>
          }
          side="bottom"
          align="left"
        >
          <span
            role="status"
            className={`font-label inline-flex items-center gap-2 rounded-full px-[18px] py-2.5 font-bold uppercase whitespace-nowrap ${
              caveats ? "text-[14px] short:text-[13px] tracking-[0.05em]" : "text-[16px] short:text-[14px] tracking-[0.1em]"
            } ${verdictTone.pill}`}
          >
            <span aria-hidden="true">{verdictTone.mark === "✓" ? <CheckGlyph /> : verdictTone.mark}</span>
            {verdictChipText(t, verdictKey, caveats)}
          </span>
        </HintTip>
        {caveatText && (
          // An "improved" that is weaker than the word: both facts next to the verdict, never in green.
          <p className="font-display text-[13px] short:text-[12px] leading-tight text-[#F5B041] tabular-nums">
            {caveatText}
          </p>
        )}
        </div>

        <div className="min-w-0">
          <div className="v-lbl whitespace-nowrap">{t.s3.autoBlock}</div>
          <div className="font-display font-bold leading-[1.1] whitespace-nowrap tabular-nums text-[52px] short:text-[44px]">
            <span className="text-[34px] short:text-[28px] text-[#5E6E68]">{pctFmt(baseRecallPct)}</span>
            <span className="text-[34px] short:text-[28px] text-[#5E6E68] mx-3"><ArrowGlyph /></span>
            <span className={candAutoTone}>{pctFmt(candRecallPct)}</span>
          </div>
        </div>

        <div className="min-w-0">
          <div className="v-lbl whitespace-nowrap">{extraLabel}</div>
          <div className={`font-display font-bold leading-[1.1] whitespace-nowrap tabular-nums text-[40px] short:text-[32px] ${extraTone}`}>
            {preventedDeltaPrefix}
            {formatKzt(Math.abs(preventedDeltaAmt))}
          </div>
        </div>

        <div className="min-w-0">
          <div className="v-lbl whitespace-nowrap">{t.s3.falseBlocks}</div>
          <div
            className={`font-display font-bold leading-[1.1] whitespace-nowrap tabular-nums text-[40px] short:text-[32px] ${
              cand.false_positives > 0 ? "text-[#F5B041]" : "text-[#E8EEEB]"
            }`}
          >
            {intFmt(cand.false_positives)}
            <span className={`text-[20px] short:text-[17px] ${cand.false_positives > 0 ? "text-[#B7791F]" : "text-[#5E6E68]"}`}>
              {" "}· {pctFmt(candFprPct, 2)}
            </span>
          </div>
          <div className="v-lbl mt-0.5">{fillTemplate(t.s3.wasN, { n: intFmt(base.false_positives) })}</div>
        </div>

        <button
          type="button"
          onClick={() => setSummaryOpen(true)}
          className="v-mix text-right font-display text-[14px] leading-snug text-[#5E6E68] hover:text-[#B8C4BF] transition-colors"
          title={t.s3.more}
        >
          <span className="block whitespace-nowrap">{sliceLine1}</span>
          <span className="block whitespace-nowrap text-[13px]">
            {intFmt(scope.transaction_count)} {t.slice.opsUnit}
          </span>
          <span className="block whitespace-nowrap text-[13px]">
            {intFmt(scope.actual_risk_events)} {t.slice.riskyUnit}
          </span>
          <span className="block text-[13px] text-[#7E8E88] underline decoration-dotted underline-offset-4 mt-1">{t.s3.more}</span>
        </button>
      </section>

      {/* ---------------------------------------------------------------- three columns */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 short:gap-3 items-stretch">
        {/* Column 1: before / after */}
        <section className="v4-surface relative p-7 short:p-4 flex flex-col gap-5 short:gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setActiveModal("efficiency")}
            aria-label={`${t.v5.efficiencyColTitle} — ${t.s3.more}`}
            title={t.s3.more}
            className="absolute right-3 top-3 p-1.5 rounded-xl text-[#5E6E68] hover:text-[#4ADE80] transition-colors"
          >
            <Maximize2 className="h-4 w-4" />
          </button>
          {renderSide("before")}
          {renderSide("after")}
        </section>

        {/* Column 2: attack replay from the decision trace */}
        <section className="v4-surface p-7 short:p-4 flex flex-col gap-[18px] short:gap-2.5 min-w-0">
          <div className="flex items-center justify-between gap-3">
            <span className="inline-flex items-center gap-2 whitespace-nowrap">
              <span className="v-k">{t.s3.attackTitle}</span>
              <HintTip text={t.s3.attackHint} align="left" />
            </span>
            <div className="flex items-center gap-1.5 min-w-0">
              {liveSamples.length > 0 && (
                <select
                  aria-label={t.s3.attackTitle}
                  value={selectedIdx}
                  onChange={(e) => {
                    setSelectedIdx(Number(e.target.value));
                    setAttackPhase("idle");
                  }}
                  className="min-w-0 max-w-[190px] short:max-w-[150px] truncate bg-transparent v-mix font-display text-[14px] text-[#B8C4BF] hover:text-[#E8EEEB] focus:outline-none cursor-pointer text-right"
                >
                  {liveSamples.map((s, idx) => (
                    <option key={s.transaction_code} value={idx} className="bg-[#0D1412]">
                      {scenarioShort(s.scenario_type)} · {formatKzt(s.amount_kzt)}
                    </option>
                  ))}
                </select>
              )}
              {activeSample && (
                <button
                  type="button"
                  onClick={() => setActiveModal("attack")}
                  aria-label={`${t.s3.attackTitle} — ${t.s3.more}`}
                  title={t.s3.more}
                  className="p-1.5 rounded-xl text-[#5E6E68] hover:text-[#4ADE80] transition-colors shrink-0"
                >
                  <Maximize2 className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>

          {!activeSample ? (
            <div className="flex-1 flex items-center justify-center rounded-[22px] bg-[#121A17] p-6 text-center text-[15px] text-[#7E8E88]">
              {t.v5.liveAttackNoSample}
            </div>
          ) : (
            <>
              <svg
                key={replayKey}
                viewBox="0 0 460 184"
                className={`w-full h-auto ${attackPhase === "flowing" ? "v-replay" : ""}`}
                role="img"
                aria-label={`${scoreText(candScore)} / ${
                  candTrace?.decision_threshold ?? t.s3.unavailable
                } — ${decisionText(candTrace?.decision)}`}
              >
                {(() => {
                  // Font sizes are in viewBox units: the graph is drawn at ~0.8 scale, so 16 ≈ 13 px on screen.
                  const n = Math.max(1, shownRules.length);
                  const ys = n === 1 ? [92] : n === 2 ? [56, 128] : [30, 92, 154];
                  const lineColor =
                    candTrace?.decision === "block" ? "#22C55E" : candTrace?.decision === "review" ? "#F5B041" : "#8A9A94";
                  const fmt1 = (v: number) => new Intl.NumberFormat(numLocale, { maximumFractionDigits: 1 }).format(v);
                  return (
                    <>
                      <g fill="none" stroke={lineColor} strokeWidth="3.5" strokeLinecap="round" opacity="0.8">
                        {ys.map((y) => (
                          <path key={`l${y}`} className="v-replay-path" d={y === 92 ? "M58 92H140" : `M58 92C108 92 108 ${y} 140 ${y}`} />
                        ))}
                        {ys.map((y) => (
                          <path key={`r${y}`} className="v-replay-path v-replay-late" d={y === 92 ? "M336 92H384" : `M336 ${y}C366 ${y} 366 92 384 92`} />
                        ))}
                      </g>
                      <circle cx="40" cy="92" r="16" fill="#141D1A" stroke="#5E6E68" strokeWidth="3" />
                      <text x="40" y="134" textAnchor="middle" fontSize="16" fill="#7E8E88" style={{ fontFamily: "var(--v-text-font)" }}>
                        {t.s3.operation}
                      </text>
                      <g fontSize="16" fill="#C8D2CE" style={{ fontFamily: "var(--v-text-font)" }}>
                        {shownRules.length === 0 ? (
                          <text x="148" y="97">{t.s3.onlyThreshold.length > 22 ? `${t.s3.onlyThreshold.slice(0, 21)}…` : t.s3.onlyThreshold}</text>
                        ) : (
                          shownRules.map((r, i) => {
                            const label = ruleLabel(r.name);
                            const max = r.contribution === null ? 22 : 13;
                            return (
                              <text key={r.name} x="148" y={ys[i] + 5}>
                                <title>{label}</title>
                                {label.length > max ? `${label.slice(0, max - 1)}…` : label}
                              </text>
                            );
                          })
                        )}
                      </g>
                      <g fontSize="16" fontWeight="700" fill={goodVerdict ? "#4ADE80" : "#C8D2CE"} style={{ fontFamily: "var(--v-display)" }}>
                        {shownRules.map((r, i) =>
                          r.contribution === null ? null : (
                            <text key={r.name} x="330" y={ys[i] + 5} textAnchor="end">
                              +{fmt1(r.contribution)}
                            </text>
                          )
                        )}
                      </g>
                      {hiddenRules > 0 && (
                        <text x="148" y="182" fontSize="16" fill="#7E8E88" style={{ fontFamily: "var(--v-text-font)" }}>
                          {fillTemplate(t.s3.moreRules, { n: hiddenRules })}
                        </text>
                      )}
                      <circle
                        cx="414"
                        cy="92"
                        r="30"
                        fill="#0F1F17"
                        stroke={lineColor}
                        strokeWidth="4"
                        className="v-replay-score"
                        style={{ filter: candTrace?.decision === "block" ? "drop-shadow(0 0 10px rgba(34,197,94,.7))" : undefined }}
                      />
                      <text x="414" y="99" textAnchor="middle" fontSize="20" fontWeight="700" fill="#E8EEEB" style={{ fontFamily: "var(--v-display)" }}>
                        {scoreText(candScore)}
                      </text>
                      {/* Two short lines centred under the circle: there are only ~46 viewBox units to its right,
                          so "threshold n/a" or "шек: дерек жоқ" on one line was cut off by the edge. */}
                      <text
                        data-testid="replay-threshold"
                        x="410"
                        textAnchor="middle"
                        fontSize="14"
                        fill="#7E8E88"
                        style={{ fontFamily: "var(--v-display)" }}
                      >
                        <tspan x="410" y="144">{t.s3.threshold}</tspan>
                        <tspan x="410" y="162">
                          {candTrace?.decision_threshold === null || candTrace?.decision_threshold === undefined
                            ? t.s3.thresholdValueNA
                            : scoreText(candTrace.decision_threshold)}
                        </tspan>
                      </text>
                    </>
                  );
                })()}
              </svg>
              {noContribution && <div className="v-lbl -mt-2">{t.s3.bbNoContribution}</div>}

              <div className="grid grid-cols-2 gap-2.5">
                {([
                  { label: t.s3.wasLabel, tr: baseTrace, score: baseScore },
                  { label: t.s3.nowLabel, tr: candTrace, score: candScore },
                ] as const).map((p) => (
                  <div key={p.label} className="rounded-[22px] bg-[#121A17] p-4 short:p-3 min-w-0">
                    <div className={`font-label text-[13px] font-bold uppercase leading-tight ${decisionColor(p.tr?.decision)}`}>
                      {p.label}: {decisionText(p.tr?.decision)}
                    </div>
                    <div className="font-display text-[28px] short:text-[24px] font-bold text-[#E8EEEB] mt-1.5 tabular-nums whitespace-nowrap">
                      {scoreText(p.score)}
                      <span className="text-[15px] text-[#5E6E68]">
                        {" "}/ {p.tr?.decision_threshold === null || p.tr?.decision_threshold === undefined ? t.s3.unavailable : scoreText(p.tr.decision_threshold)}
                      </span>
                    </div>
                    <div className="v-lbl mt-0.5">{t.s3.score} / {t.s3.threshold}</div>
                  </div>
                ))}
              </div>

              <button
                type="button"
                disabled={attackPhase === "flowing"}
                onClick={() => {
                  setReplayKey((k) => k + 1);
                  handleLaunchAttack();
                }}
                className="btn-primary mt-auto w-full rounded-[18px] py-5 short:py-3 text-[16px] short:text-[15px] tracking-[0.08em] uppercase"
              >
                {attackPhase === "flowing" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4 fill-current" />}
                <span>{attackPhase === "flowing" ? t.s3.replaying : t.s3.replay}</span>
              </button>
            </>
          )}
        </section>

        {/* Column 3: shift ±15%, checklist, scenarios */}
        <section className="v4-surface p-7 short:p-4 flex flex-col gap-[18px] short:gap-2.5 min-w-0">
          <div className="flex items-center justify-between gap-3">
            <span className="inline-flex items-center gap-2 whitespace-nowrap">
              <span className="v-k">{t.s3.shiftTitle}</span>
              <HintTip text={shiftState === "not_run" ? t.v5.shiftNotRunNote : t.slice.stabilityDesc} align="left" />
            </span>
            <div className="flex items-center gap-1.5">
              <HintTip text={shiftBadgeLabel} align="right">
              <span
                className={`font-label inline-flex items-center rounded-full px-3 py-1.5 text-[13px] font-bold uppercase tracking-[0.04em] whitespace-nowrap ${
                  shiftGood
                    ? "bg-[#22C55E]/[0.14] text-[#4ADE80]"
                    : shiftState === "failed"
                      ? "bg-[#F5B041]/[0.14] text-[#F5B041]"
                      : "bg-[#17221E] text-[#B8C4BF]"
                }`}
              >
                {shiftState === "passed"
                  ? shiftLowDetection
                    ? t.s3.shiftStableLow
                    : t.s3.shiftStable
                  : shiftState === "failed"
                    ? t.s3.shiftSensitive
                    : t.s3.shiftNotRun}
              </span>
              </HintTip>
              <button
                type="button"
                onClick={() => setActiveModal("shift")}
                aria-label={`${t.s3.shiftTitle} — ${t.s3.more}`}
                title={t.s3.more}
                className="p-1.5 rounded-xl text-[#5E6E68] hover:text-[#4ADE80] transition-colors"
              >
                <Maximize2 className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="flex items-center gap-3.5">
            {radarAxes ? (
              <div className="flex-1 min-w-0">
                <svg viewBox="0 0 320 196" className="w-full h-auto" role="img" aria-label={t.s3.shiftTitle}>
                  {[1, 0.5].map((k) => (
                    <polygon
                      key={k}
                      points={[0, 1, 2, 3, 4].map((i) => radarPoint(i, 56 * k, 160, 100).join(",")).join(" ")}
                      fill="none"
                      stroke={k === 1 ? "#1F2B27" : "#18231F"}
                      strokeWidth="2"
                    />
                  ))}
                  <polygon
                    points={radarAxes.map((ax, i) => radarPoint(i, (56 * Math.max(0, Math.min(100, ax.value))) / 100, 160, 100).join(",")).join(" ")}
                    className="v-radar-in"
                    fill={radarColor}
                    fillOpacity="0.22"
                    stroke={radarColor}
                    strokeWidth="3.5"
                    strokeLinejoin="round"
                  />
                  <g fontSize="16" fill="#8A9A94" style={{ fontFamily: "var(--v-text-font)" }}>
                    {radarAxes.map((ax, i) => {
                      const [x, y] = radarPoint(i, 62, 160, 100);
                      const anchor = i === 0 ? "middle" : i === 1 || i === 2 ? "start" : "end";
                      const dy = i === 0 ? -4 : i === 2 || i === 3 ? 16 : 5;
                      return (
                        <text key={ax.label} x={i === 0 ? x : i === 1 ? x + 2 : i === 4 ? x - 2 : x} y={y + dy} textAnchor={anchor}>
                          <title>{`${ax.label}: ${pctFmt(ax.value)}`}</title>
                          {ax.label}
                        </text>
                      );
                    })}
                  </g>
                </svg>
                <div className="v-lbl text-center -mt-1">{t.s3.shiftMark}</div>
              </div>
            ) : (
              <div className="flex-1 rounded-[22px] bg-[#121A17] p-4 text-[14px] text-[#7E8E88]">{t.v5.shiftNotRun}</div>
            )}
            <ul className="font-label flex flex-col gap-2.5 short:gap-1.5 text-[15px] short:text-[14px] text-[#B8C4BF] min-w-0">
              {checkItems.map((c) => (
                <li key={c.label}>
                  <HintTip text={`${c.hint}${c.ok === null ? ` — ${t.s3.checkNA}` : ""}`} align="right">
                    <span className="whitespace-nowrap">
                      <span
                        aria-hidden="true"
                        className={c.ok === null ? "text-[#5E6E68]" : c.ok ? (goodVerdict ? "text-[#4ADE80]" : "text-[#B8C4BF]") : "text-[#F07178]"}
                      >
                        {c.ok === null ? "–" : c.ok ? <CheckGlyph /> : "✕"}
                      </span>{" "}
                      {c.label}
                    </span>
                  </HintTip>
                </li>
              ))}
            </ul>
          </div>

          <button
            type="button"
            onClick={() => setActiveModal("scenarios")}
            className="v-k text-left hover:text-[#B8C4BF] transition-colors"
            title={t.s3.more}
          >
            {t.s3.scenariosTitle}
          </button>
          <div className="flex flex-col gap-3 short:gap-2">
            {scenarioRows.length === 0 && <div className="v-lbl">{t.v5.noScenarioData}</div>}
            {scenarioRows.map((sc) => {
              const b = (sc.baseline_recall ?? 0) * 100;
              const c = (sc.candidate_recall ?? 0) * 100;
              const up = c >= b;
              const grey = up ? b : c;
              const diff = Math.abs(c - b);
              return (
                <div key={sc.scenario_type} className="flex items-center gap-2.5 text-[15px] short:text-[14px]">
                  <span className="w-[110px] short:w-[96px] shrink-0 truncate text-[#B8C4BF]" title={scenarioLabel(sc.scenario_type)}>
                    {scenarioShort(sc.scenario_type)}
                  </span>
                  <div className="v-track flex-1 flex">
                    <div className="h-full bg-[#3A4844] v-grow" style={{ width: grownWidth(grey, barsGrown) }} />
                    <div
                      className={`h-full v-grow ${up ? (goodVerdict ? "bg-[#22C55E]" : "bg-[#8A9A94]") : "bg-[#E5484D]"}`}
                      style={{ width: grownWidth(diff, barsGrown) }}
                    />
                  </div>
                  <span
                    data-testid="scenario-pct"
                    className="font-display w-[130px] shrink-0 text-right text-[14px] short:text-[13px] text-[#E8EEEB] tabular-nums whitespace-nowrap"
                  >
                    {formatPct(b, lang, 1)}<ArrowGlyph />{formatPct(c, lang, 1)}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {/* ---------------------------------------------------------------- full set + actions */}
      <section className="v4-surface flex flex-wrap items-center gap-x-8 short:gap-x-6 gap-y-3 px-7 py-5 short:px-5 short:py-3 text-[17px] short:text-[15px]">
        {fullBase && fullCand && fullScope ? (
          <button
            type="button"
            onClick={() => setSummaryOpen(true)}
            className="contents text-left"
            title={sumTexts.fullSetHint}
          >
            <span className="v-k whitespace-nowrap">
              {t.s3.fullSet} · {intFmt(fullScope.transaction_count)}
            </span>
            <span className="font-display text-[24px] short:text-[21px] font-bold whitespace-nowrap tabular-nums">
              {pctFmt(fullBase.recall * 100)} <span className="text-[#5E6E68]"><ArrowGlyph /></span>{" "}
              <span className={goodVerdict ? "text-[#22C55E]" : fullCand.recall < fullBase.recall ? "text-[#F07178]" : "text-[#E8EEEB]"}>
                {pctFmt(fullCand.recall * 100)}
              </span>
            </span>
            <span className="v-mix font-display text-[#B8C4BF] whitespace-nowrap tabular-nums">
              {t.s3.noReviewShort} {moneyShort(fullBaseMoney.allowedAmount)} <ArrowGlyph /> {moneyShort(fullCandMoney.allowedAmount)}
            </span>
            <span className={`v-mix font-display whitespace-nowrap tabular-nums ${fullCand.false_positives > 0 ? "text-[#F5B041]" : "text-[#B8C4BF]"}`}>
              {t.s3.falseLower} {intFmt(fullBase.false_positives)} <ArrowGlyph /> {intFmt(fullCand.false_positives)}
            </span>
          </button>
        ) : scope.split_name === "all" ? (
          <span className="inline-flex items-baseline gap-3">
            <span className="v-k whitespace-nowrap">
              {t.s3.fullSet} · {intFmt(scope.transaction_count)}
            </span>
            <span className="text-[15px] text-[#7E8E88]">{t.s3.fullSetSameAsAbove}</span>
          </span>
        ) : null}
        <span className="ml-auto flex gap-2">
          {evolutionRun?.final_candidate_experiment_id && (
            // Separate arms-race screen (white-box rules only): the main three steps stay as they are.
            <button
              type="button"
              onClick={() => navigate(`/arms-race?evo=${evolutionRun.id}`)}
              className="btn-subtle px-3.5 2xl:px-[18px] py-3.5 short:py-2.5 text-[15px]"
              title={`${armsRaceTexts[lang].entryBtn}: ${armsRaceTexts[lang].entryHint}`}
              aria-label={armsRaceTexts[lang].entryBtn}
            >
              {/* Icon only below 1536 px: at 1366x768 the label would wrap the row and scroll step 3. */}
              <Swords className="h-4 w-4 text-[#F5B041]" />
              <span className="hidden 2xl:inline">{armsRaceTexts[lang].entryBtn}</span>
            </button>
          )}
          <button type="button" onClick={onBackToStart} className="btn-subtle px-[22px] py-3.5 short:py-2.5 text-[15px]">
            {t.s3.toStart}
          </button>
          <a
            href={api.exportUrl(evalCandExpId, "html", lang)}
            target="_blank"
            rel="noreferrer"
            className="btn-primary px-[26px] py-3.5 short:py-2.5 text-[15px] tracking-[0.04em]"
            title={t.v5.downloadDetailHtml}
          >
            <FileText className="h-4 w-4" />
            {t.s3.report}
          </a>
        </span>
      </section>

      {/* ---------------------------------------------------------------- summary: verdict, slice method, full set */}
      <DetailOverlayModal
        open={summaryOpen}
        onClose={() => setSummaryOpen(false)}
        title={t.s3.summaryTitle}
        subtitle={headline}
      >
        {verdictNote && <p className="text-[15px] text-[#B8C4BF] leading-relaxed">{verdictNote}</p>}
        {caveatText && <p className="text-[15px] text-[#F5B041] leading-relaxed">{caveatText}</p>}
        <div className="v4-surface-inset p-4 space-y-1.5">
          <div className="v-k">{t.s3.methodTitle}</div>
          <p className="text-[15px] text-[#E8EEEB]">{fillTemplate(t.slice.sameSliceNote, { scope: scopeText })}</p>
          {scope.split_name === "evaluation" && <p className="text-[15px] text-[#B8C4BF]">{sumTexts.heldOutNote}</p>}
        </div>
        {batchDep && (batchDep.baseline || batchDep.candidate) && (
          <div className="v4-surface-inset p-4 space-y-2">
            <div className="v-k">{t.slice.batchDepTitle}</div>
            <p className="text-[15px] text-[#B8C4BF]">{t.slice.batchDepIntro}</p>
            {(
              [
                [t.slice.batchDepBefore, batchDep.baseline],
                [t.slice.batchDepAfter, batchDep.candidate],
              ] as Array<[string, BatchDependenceSide | null]>
            )
              .filter(([, side]) => side)
              .map(([label, side]) => (
                <p key={label} className="text-[15px] text-[#E8EEEB]">
                  <span className="text-[#7E8E88]">{label}: </span>
                  {fillTemplate(t.slice.batchDepLine, {
                    n: side!.decision_changed,
                    total: side!.compared,
                    s: side!.score_changed,
                  })}
                </p>
              ))}
          </div>
        )}
        {fullBase && fullCand && fullScope && (
          <div className="v4-surface-inset p-4 space-y-2">
            <div className="v-k">{t.s3.fullSet}</div>
            <p className="text-[15px] text-[#B8C4BF]">
              {fillTemplate(sumTexts.fullSetTitle, { scope: formatScope(t, lang, fullScope, true) })}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1.5 text-[15px] tabular-nums">
              {(
                [
                  [t.slice.autoBlockShare, pctFmt(fullBase.recall * 100), pctFmt(fullCand.recall * 100)],
                  [t.slice.blocked, formatKzt(fullBaseMoney.blockedAmount), formatKzt(fullCandMoney.blockedAmount)],
                  [
                    t.slice.review,
                    fullBaseMoney.available ? formatKzt(fullBaseMoney.reviewAmount) : t.s3.unavailable,
                    fullCandMoney.available ? formatKzt(fullCandMoney.reviewAmount) : t.s3.unavailable,
                  ],
                  [t.slice.allowed, formatKzt(fullBaseMoney.allowedAmount), formatKzt(fullCandMoney.allowedAmount)],
                  [
                    t.slice.falseDeclines,
                    `${formatKzt(fullBaseMoney.falseDeclineAmount)} (${fullBaseMoney.falseDeclineCount})`,
                    `${formatKzt(fullCandMoney.falseDeclineAmount)} (${fullCandMoney.falseDeclineCount})`,
                  ],
                ] as Array<[string, string, string]>
              ).map(([label, from, to]) => (
                <div key={label}>
                  <span className="text-[#7E8E88]">{label}: </span>
                  <span className="font-display text-[14px] text-[#E8EEEB] whitespace-nowrap">
                    {from} <ArrowGlyph /> {to}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
        {guardrailChecks && (
          <div className="v4-surface-inset p-4 space-y-2">
            <div className="v-k">Guardrails</div>
            <div className="flex flex-wrap gap-2">
              {Object.entries(guardrailChecks).map(([k, ok]) => (
                <span
                  key={k}
                  className={`px-2.5 py-1 rounded-full text-[13px] font-display font-semibold ${
                    ok === null || ok === undefined
                      ? "bg-white/5 text-[#7E8E88]"
                      : ok
                        ? "bg-[#22C55E]/15 text-[#4ADE80]"
                        : "bg-[#F07178]/15 text-[#F07178]"
                  }`}
                >
                  {k}: {ok === null || ok === undefined ? "N/A" : ok ? "PASS" : "FAIL"}
                </span>
              ))}
            </div>
          </div>
        )}
      </DetailOverlayModal>

      {/* MODAL 1: Сравнение эффективности */}
      <DetailOverlayModal
        open={activeModal === "efficiency"}
        onClose={() => setActiveModal(null)}
        title={t.v5.efficiencyColTitle}
        subtitle={`${baselineVersion} → ${candidateVersion} · ${scopeText}`}
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <div className="v4-surface-inset p-4 space-y-1">
            <div className="text-xs text-[#7E8E88]">{t.v4h.bizPreventedAmount}</div>
            <div className="text-base font-bold text-[#22C55E] tabular-nums whitespace-nowrap">
              {formatKzt(basePreventedAmt)} <ArrowGlyph /> {formatKzt(candPreventedAmt)}
            </div>
            <div className={`text-xs font-mono ${preventedDeltaClass}`}>
              {preventedDeltaPrefix}
              {formatKzt(Math.abs(preventedDeltaAmt))} {preventedDeltaSuffix}
            </div>
          </div>
          <div className="v4-surface-inset p-4 space-y-1">
            <div className="text-xs text-[#7E8E88]">{t.slice.review}</div>
            <div className="text-base font-bold text-[#F59E0B] tabular-nums whitespace-nowrap">
              {formatKzt(baseMoney.reviewAmount)} <ArrowGlyph /> {formatKzt(candMoney.reviewAmount)}
            </div>
          </div>
          <div className="v4-surface-inset p-4 space-y-1">
            <div className="text-xs text-[#7E8E88]">{t.slice.allowed}</div>
            <div className="text-base font-bold text-rose-400 tabular-nums whitespace-nowrap">
              {formatKzt(baseMoney.allowedAmount)} <ArrowGlyph /> {formatKzt(candMoney.allowedAmount)}
            </div>
          </div>
          <div className="v4-surface-inset p-4 space-y-1">
            <div className="text-xs text-[#7E8E88]">{t.v4h.bizFalseDeclineAmount}</div>
            <div className="text-base font-bold text-[#E8EEEB] tabular-nums whitespace-nowrap">
              {formatKzt(base.false_decline_amount ?? 0)} <ArrowGlyph />{" "}
              {formatKzt(cand.false_decline_amount ?? 0)}
            </div>
          </div>
          <div className="v4-surface-inset p-4 space-y-1">
            <div className="text-xs text-[#7E8E88]">{t.v4h.bizReviewQueue}</div>
            <div className="text-base font-bold text-[#E8EEEB] tabular-nums whitespace-nowrap">
              {base.review_queue_count ?? 0} <ArrowGlyph /> {cand.review_queue_count ?? 0} (
              {formatPct(share(cand.review_queue_rate), lang, 1)})
            </div>
          </div>
        </div>

        {/* BarChart Before vs After */}
        <div className="v4-surface-inset p-4 space-y-2">
          <div className="text-sm font-semibold text-[#E8EEEB]">
            {t.v33.chartDefenseCmpTitle}
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={efficiencyChartData} barGap={8}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                <XAxis dataKey="name" tick={{ fill: "#7E8E88", fontSize: 12 }} />
                <YAxis tick={{ fill: "#7E8E88", fontSize: 12 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#121A17",
                    border: "none",
                    borderRadius: "12px",
                    color: "#E8EEEB",
                  }}
                />
                <Legend />
                <Bar dataKey="before" name={baselineVersion} fill="#EF4444" radius={[6, 6, 0, 0]} />
                <Bar dataKey="after" name={candidateVersion} fill="#22C55E" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Full ML Metrics Table */}
        <div className="v4-surface-inset overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="text-[#7E8E88] border-b border-white/[0.06]">
                <th className="py-3 px-4 font-medium">Metric</th>
                <th className="py-3 px-4 font-medium">{baselineVersion}</th>
                <th className="py-3 px-4 font-medium">{candidateVersion}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04] font-mono tabular-nums">
              <tr>
                <td className="py-2.5 px-4 font-sans text-[#B8C4BF]">Recall</td>
                <td className="py-2.5 px-4 text-rose-400">{formatPct(share(base.recall), lang, 1)}</td>
                <td className="py-2.5 px-4 text-[#22C55E] font-bold">{formatPct(share(cand.recall), lang, 1)}</td>
              </tr>
              <tr>
                <td className="py-2.5 px-4 font-sans text-[#B8C4BF]">Precision</td>
                <td className="py-2.5 px-4 text-[#B8C4BF]">{formatPct(share(base.precision), lang, 1)}</td>
                <td className="py-2.5 px-4 text-[#E8EEEB] font-bold">{formatPct(share(cand.precision), lang, 1)}</td>
              </tr>
              <tr>
                <td className="py-2.5 px-4 font-sans text-[#B8C4BF]">F1 Score</td>
                <td className="py-2.5 px-4 text-[#B8C4BF]">{formatPct(share(base.f1_score), lang, 1)}</td>
                <td className="py-2.5 px-4 text-[#E8EEEB] font-bold">{formatPct(share(cand.f1_score), lang, 1)}</td>
              </tr>
              <tr>
                <td className="py-2.5 px-4 font-sans text-[#B8C4BF]">FPR</td>
                <td className="py-2.5 px-4 text-[#B8C4BF]">{formatPct(share(base.false_positive_rate), lang, 2)}</td>
                <td className="py-2.5 px-4 text-[#E8EEEB] font-bold">{formatPct(share(cand.false_positive_rate), lang, 2)}</td>
              </tr>
              <tr>
                <td className="py-2.5 px-4 font-sans text-[#B8C4BF]">TP / FP / FN / TN</td>
                <td className="py-2.5 px-4 text-[#7E8E88]">
                  {base.true_positives} / {base.false_positives} / {base.false_negatives} / {base.true_negatives}
                </td>
                <td className="py-2.5 px-4 text-[#E8EEEB]">
                  {cand.true_positives} / {cand.false_positives} / {cand.false_negatives} / {cand.true_negatives}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </DetailOverlayModal>

      {/* MODAL 2: Adversarial Shift Check */}
      <DetailOverlayModal
        open={activeModal === "shift"}
        onClose={() => setActiveModal(null)}
        title={t.slice.stabilityTitle}
        subtitle={t.slice.stabilityDesc}
        badge={
          <span className={`px-3 py-0.5 rounded-full text-xs font-bold ${shiftBadgeClass}`}>
            {shiftBadgeLabel}
          </span>
        }
      >
        {shiftState === "not_run" || !radarData || !shiftClean || !shiftShifted ? (
          <div className="v4-surface-inset p-5 space-y-1.5">
            <div className="text-sm font-bold text-[#B8C4BF]">{t.v5.shiftNotRun}</div>
            <p className="text-sm text-[#7E8E88] leading-relaxed">{t.v5.shiftNotRunNote}</p>
          </div>
        ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5 items-center">
          <div className="space-y-2">
          <div className="v4-surface-inset p-4 h-72">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart cx="50%" cy="50%" outerRadius="70%" data={radarData}>
                <PolarGrid stroke="rgba(148, 163, 184, 0.2)" />
                <PolarAngleAxis dataKey="metric" tick={{ fill: "#B8C4BF", fontSize: 12 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#121A17",
                    border: "none",
                    borderRadius: "12px",
                    color: "#E8EEEB",
                  }}
                />
                <Radar
                  strokeWidth={3.5}
                  name={candidateVersion}
                  dataKey="value"
                  stroke="#22C55E"
                  fill="#16A34A"
                  fillOpacity={0.38}
                />
              </RadarChart>
            </ResponsiveContainer>
          </div>
          <p className="text-xs text-[#7E8E88] leading-relaxed">{t.v5.radarScaleNote}</p>
          </div>

          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="v4-surface-inset p-3.5">
                <div className="text-xs text-[#7E8E88]">{t.v4h.advShiftCleanRecall}</div>
                <div className="text-xl font-bold text-[#E8EEEB] font-mono tabular-nums mt-0.5">
                  {formatPct(share(shiftClean.recall), lang, 1)}
                </div>
              </div>
              <div className="v4-surface-inset p-3.5">
                <div className="text-xs text-[#7E8E88]">{t.v4h.advShiftShiftedRecall}</div>
                <div className="text-xl font-bold text-[#E8EEEB] font-mono tabular-nums mt-0.5">
                  {formatPct(share(shiftShifted.recall), lang, 1)}
                </div>
              </div>
              <div className="v4-surface-inset p-3.5">
                <div className="text-xs text-[#7E8E88]">{t.v4h.advShiftShiftedFpr}</div>
                <div className="text-xl font-bold text-[#E8EEEB] font-mono tabular-nums mt-0.5">
                  {formatPct(share(shiftShifted.false_positive_rate), lang, 2)}
                </div>
              </div>
              <div className="v4-surface-inset p-3.5">
                <div className="text-xs text-[#7E8E88]">{t.v4h.advShiftVsBaseline}</div>
                <div
                  className={`text-xl font-bold font-mono tabular-nums mt-0.5 ${
                    shiftGain === null
                      ? "text-[#7E8E88]"
                      : shiftGain > 0
                        ? "text-[#22C55E]"
                        : shiftGain < 0
                          ? "text-rose-400"
                          : "text-[#E8EEEB]"
                  }`}
                >
                  {formatPct(share(shiftGain), lang, 1, { signed: true, unit: ` ${t.focus.ppUnit}` })}
                </div>
              </div>
            </div>

            {guardrailChecks && (
              <div className="v4-surface-inset p-4 space-y-2">
                <div className="text-xs font-semibold text-[#7E8E88] uppercase">Guardrails</div>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(guardrailChecks).map(([k, ok]) => (
                    <span
                      key={k}
                      className={`px-2.5 py-1 rounded-full text-xs font-mono font-semibold ${
                        ok === null || ok === undefined
                          ? "bg-white/5 text-[#7E8E88]"
                          : ok
                            ? "bg-[#16A34A]/20 text-[#22C55E]"
                            : "bg-[#EF4444]/20 text-rose-400"
                      }`}
                    >
                      {k}: {ok === null || ok === undefined ? "N/A" : ok ? "PASS" : "FAIL"}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {adversarialShift?.reason && (
              <p className="text-sm text-[#B8C4BF] leading-relaxed">
                {adversarialShift.reason}
              </p>
            )}
          </div>
        </div>
        )}
      </DetailOverlayModal>

      {/* MODAL 3: Статистика по сценариям */}
      <DetailOverlayModal
        open={activeModal === "scenarios"}
        onClose={() => setActiveModal(null)}
        title={t.v5.scenarioStatsTitle}
        subtitle={t.v34.scenarioDeltaTitle}
      >
        <div className="v4-surface-inset p-4 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={scenarioBarChartData} layout="vertical" margin={{ left: 20, right: 20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
              <XAxis type="number" domain={[0, 100]} tick={{ fill: "#7E8E88", fontSize: 12 }} />
              <YAxis type="category" dataKey="name" width={160} tick={{ fill: "#B8C4BF", fontSize: 12 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#121A17",
                  border: "none",
                  borderRadius: "12px",
                  color: "#E8EEEB",
                }}
              />
              <Legend />
              <Bar dataKey="before" name={baselineVersion} fill="#EF4444" radius={[0, 6, 6, 0]} />
              <Bar dataKey="after" name={candidateVersion} fill="#22C55E" radius={[0, 6, 6, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="v4-surface-inset overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="text-[#7E8E88] border-b border-white/[0.06]">
                <th className="py-3 px-4 font-medium">{t.v34.colScenario}</th>
                <th className="py-3 px-3 font-medium">{t.v34.colRiskEvents}</th>
                <th className="py-3 px-3 font-medium">{t.v34.colBefore}</th>
                <th className="py-3 px-3 font-medium">{t.v34.colAfter}</th>
                <th className="py-3 px-3 font-medium">FN ({t.v34.colBefore} <ArrowGlyph /> {t.v34.colAfter})</th>
                <th className="py-3 px-3 font-medium">FP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.04]">
              {attackScenarios.map((sc) => (
                <tr key={sc.scenario_type}>
                  <td className="py-2.5 px-4 font-medium text-[#E8EEEB]">
                    {scenarioLabel(sc.scenario_type)}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[#7E8E88]">
                    {sc.actual_risk_events ?? "—"}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-rose-400">
                    {sc.baseline_recall !== null && (sc.actual_risk_events ?? 0) > 0 ? `${formatPct(share(sc.baseline_recall), lang, 1)}` : "—"}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[#22C55E] font-bold">
                    {sc.candidate_recall !== null && (sc.actual_risk_events ?? 0) > 0 ? `${formatPct(share(sc.candidate_recall), lang, 1)}` : "—"}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[#B8C4BF]">
                    {sc.baseline_fn ?? "—"} <ArrowGlyph /> {sc.candidate_fn ?? "—"}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[#7E8E88]">
                    {sc.baseline_fp ?? "—"} <ArrowGlyph /> {sc.candidate_fp ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DetailOverlayModal>

      {/* MODAL 4: Live Attack Decision Trace Breakdown */}
      <DetailOverlayModal
        open={activeModal === "attack" && Boolean(activeSample)}
        onClose={() => setActiveModal(null)}
        title={activeSample ? `${t.v4h.traceTitle}: ${activeSample.transaction_code}` : t.v4h.traceTitle}
        subtitle={
          activeSample
            ? `${scenarioLabel(activeSample.scenario_type)} · ${formatKzt(activeSample.amount_kzt)}`
            : undefined
        }
      >
        {activeSample && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="rounded-2xl bg-[#EF4444]/12 p-4 space-y-1">
                <div className="text-xs font-bold text-rose-400 uppercase">
                  {t.v5.liveAttackOldStatus}
                </div>
                <div className="text-2xl font-bold text-rose-400 tabular-nums">
                  {formatKzt(activeSample.amount_kzt)}
                </div>
                <div className="text-xs font-mono text-[#7E8E88]">
                  Score: {activeSample.old_risk_score !== null ? activeSample.old_risk_score.toFixed(1) : "—"}
                </div>
              </div>

              <div className="rounded-2xl bg-[#16A34A]/12 p-4 space-y-1">
                <div className="text-xs font-bold text-[#22C55E] uppercase">
                  {t.v5.liveAttackNewStatus}
                </div>
                <div className="text-2xl font-bold text-[#22C55E] tabular-nums">
                  Score{" "}
                  {inspectedAttackTx?.decision_trace?.risk_score?.toFixed(1) ??
                    activeSample.new_risk_score?.toFixed(1) ??
                    "—"}
                  {inspectedAttackTx?.decision_trace?.decision_threshold !== null &&
                  inspectedAttackTx?.decision_trace?.decision_threshold !== undefined
                    ? ` / ${inspectedAttackTx.decision_trace.decision_threshold}`
                    : ""}
                </div>
                <div className="text-xs font-mono text-[#7E8E88]">
                  {inspectedAttackTx?.decision_trace?.decision ?? "—"}
                </div>
              </div>
            </div>

            {inspectLoading ? (
              <div className="v4-surface-inset p-6 flex items-center gap-3 text-sm text-[#7E8E88]">
                <Loader2 className="h-4 w-4 animate-spin text-[#22C55E]" />
                <span>{t.result.loadingState}</span>
              </div>
            ) : inspectedAttackTx?.decision_trace?.rules?.length ? (
              <div className="v4-surface-inset overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="text-[#7E8E88] border-b border-white/[0.06]">
                      <th className="py-3 px-4 font-medium">{t.v34.colRule}</th>
                      <th className="py-3 px-3 font-medium">{t.v4h.traceActual} / {t.v4h.traceThreshold}</th>
                      <th className="py-3 px-3 font-medium">{t.v4h.traceContribution}</th>
                      <th className="py-3 px-4 font-medium">{t.v34.colStatus}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.04]">
                    {inspectedAttackTx.decision_trace.rules.map((r) => (
                      <tr key={r.rule_name}>
                        <td className="py-2.5 px-4 font-medium text-[#E8EEEB]">
                          {ruleLabel(r.rule_name)}
                        </td>
                        <td className="py-2.5 px-3 font-mono text-[#B8C4BF]">
                          {r.actual_value ?? "—"} / {r.threshold_value ?? "—"}
                          {r.metric_unit ? ` ${r.metric_unit}` : ""}
                        </td>
                        <td className="py-2.5 px-3 font-mono font-semibold text-[#22C55E]">
                          +{r.score_contribution?.toFixed(1) ?? 0}
                        </td>
                        <td className="py-2.5 px-4">
                          <span
                            className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                              r.triggered
                                ? "bg-[#16A34A]/20 text-[#22C55E]"
                                : "bg-white/5 text-[#7E8E88]"
                            }`}
                          >
                            {r.triggered ? t.v4h.traceTriggered : t.v4h.traceBelowThreshold}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="v4-surface-inset p-4 text-sm text-[#B8C4BF]">
                <strong className="text-[#E8EEEB]">{t.v5.liveAttackRulesFired} </strong>
                {activeSample.triggered_rules.length > 0
                  ? activeSample.triggered_rules.map(ruleLabel).join(", ")
                  : t.v34.mechThreshold}
              </div>
            )}
          </div>
        )}
      </DetailOverlayModal>
    </div>
  );
};
