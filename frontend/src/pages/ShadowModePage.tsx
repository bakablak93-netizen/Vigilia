import React, { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { AlertCircle, ArrowLeft, Check, Eye, FastForward, FileText, Loader2, Pause, Play, RotateCcw, X } from "lucide-react";
import { api } from "../api/client";
import { useLab } from "../context/LabContext";
import { shadowTexts } from "../i18n/shadow";
import type { Language } from "../i18n/translations";
import { formatPct, share } from "../utils/formatPct";
import { fillTemplate } from "../utils/sliceScope";
import {
  DIFF_KINDS,
  type ShadowRunView,
  opsPerTick,
  recentDisagreements,
  shadowVerdictTone,
  summarizeOps,
} from "../utils/shadow";

const SPEEDS = [10, 50, 200] as const;
const TONE = {
  green: "bg-[#16A34A]/15 text-[#22C55E] border-[#16A34A]/40",
  amber: "bg-[#F5B041]/10 text-[#F5B041] border-[#F5B041]/40",
  red: "bg-[#EF4444]/12 text-[#F07178] border-[#EF4444]/45",
} as const;

function prefersReducedMotion(): boolean {
  try {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return false;
  }
}

export const ShadowModePage: React.FC = () => {
  const { lang, setLang, t, formatKzt } = useLab();
  const s = shadowTexts[lang];
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const evoId = Number(params.get("evo")) || null;
  const shadowId = Number(params.get("shadow")) || null;

  const [run, setRun] = useState<ShadowRunView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [played, setPlayed] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<number>(SPEEDS[1]);
  const timer = useRef<number | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        let r: ShadowRunView | null = null;
        if (shadowId) r = await api.getShadow(shadowId);
        else if (evoId) {
          const past = await api.listShadow(evoId);
          r = past.length ? await api.getShadow(past[0].id) : await api.startShadow({ evolution_run_id: evoId });
        }
        if (!alive) return;
        setRun(r);
        if (!r) setError(s.noRun);
        else if (prefersReducedMotion()) {
          // No moving stream for reduced motion: the result straight away.
          setPlayed(r.decisions?.length ?? 0);
          setPlaying(false);
        } else {
          setPlayed(0);
          setPlaying(true);
        }
      } catch (e) {
        if (alive) setError(`${s.loadError}: ${e instanceof Error ? e.message : String(e)}`);
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [evoId, shadowId]);

  const total = run?.decisions?.length ?? 0;
  const done = total > 0 && played >= total;

  useEffect(() => {
    if (!playing || done) return;
    timer.current = window.setInterval(() => {
      setPlayed((p) => Math.min(total, p + opsPerTick(speed)));
    }, 100);
    return () => {
      if (timer.current !== null) window.clearInterval(timer.current);
    };
  }, [playing, speed, total, done]);

  useEffect(() => {
    if (done) setPlaying(false);
  }, [done]);

  const ops = run?.decisions ?? [];
  const live = useMemo(() => summarizeOps(ops.slice(0, played)), [ops, played]);
  const recent = useMemo(() => recentDisagreements(ops, played, 9), [ops, played]);

  const numLocale = lang === "en" ? "en-US" : "ru-RU";
  const intFmt = (v: number) => new Intl.NumberFormat(numLocale).format(v);
  const money = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v)
      ? s.na
      : Math.abs(v) >= 1_000_000
        ? `${new Intl.NumberFormat(numLocale, { maximumFractionDigits: 1 }).format(v / 1_000_000)} ${t.s3.mln}`
        : formatKzt(v).replace(/ (?=₸)/, " ");
  const pct = (v: number | null | undefined, d = 1) => formatPct(share(v), lang, d);
  const goBack = () => (window.history.length > 1 ? navigate(-1) : navigate("/"));

  const header = (
    <header className="flex items-center gap-4 px-6 py-2 border-b border-white/5">
      <button type="button" onClick={goBack} className="btn-subtle px-3 py-1.5 text-sm whitespace-nowrap">
        <ArrowLeft className="h-4 w-4" />
        {s.back}
      </button>
      <div className="flex items-center gap-2.5 shrink-0">
        <Eye className="h-5 w-5 text-[#7DD3FC] shrink-0" />
        <h1 className="font-display text-[20px] font-bold text-[#E8EEEB] whitespace-nowrap">{s.title}</h1>
      </div>
      {run && (
        <span className="min-w-0 truncate text-[13px] text-[#B8C4BF]">
          {fillTemplate(s.rules, { cur: run.current_label, new: run.new_label })}
          {run.step3_verdict !== "improved" && <span className="text-[#F5B041]"> · {s.step3NotImproved}</span>}
        </span>
      )}
      {run && (
        <span className="ml-auto flex items-center gap-1.5 shrink-0">
          <a
            href={api.shadowExportUrl(run.id, "html", lang)}
            target="_blank"
            rel="noreferrer"
            className="btn-subtle px-3 py-1.5 text-[13px] whitespace-nowrap"
          >
            <FileText className="h-3.5 w-3.5" />
            {s.reportHtml}
          </a>
          <a href={api.shadowExportUrl(run.id, "json", lang)} download className="btn-subtle px-3 py-1.5 text-[13px]">
            {s.reportJson}
          </a>
        </span>
      )}
      <div className={`${run ? "" : "ml-auto "}flex items-center gap-1 p-1 rounded-full bg-[#121A17]/80 shrink-0`}>
        {(["ru", "kk", "en"] as Language[]).map((code) => (
          <button
            key={code}
            type="button"
            onClick={() => setLang(code)}
            className={`px-3 py-1 text-xs font-bold uppercase rounded-full ${
              lang === code ? "bg-[#16A34A] text-white" : "text-[#7E8E88] hover:text-[#E8EEEB]"
            }`}
          >
            {code === "kk" ? "KZ" : code.toUpperCase()}
          </button>
        ))}
      </div>
    </header>
  );

  if (loading || error || !run || !run.decisions) {
    return (
      <div className="relative min-h-screen bg-[#050807] text-[#E8EEEB]">
        {header}
        <div className="flex items-center justify-center py-32 px-6">
          {loading ? (
            <div className="flex items-center gap-3 text-[#B8C4BF]">
              <Loader2 className="h-5 w-5 animate-spin text-[#22C55E]" />
              {s.loading}
            </div>
          ) : (
            <div className="v4-surface px-5 py-4 text-[#F07178] flex items-center gap-2 max-w-xl">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {error || s.noRun}
            </div>
          )}
        </div>
      </div>
    );
  }

  const sum = run.summary;
  const vd = run.verdict_detail;
  const th = vd.thresholds;
  const thVars = {
    fpr: formatPct(th.max_fpr * 100, lang, 1),
    det: formatPct(th.min_detection * 100, lang, 0),
    minf: th.min_fraud_operations,
  };
  const tone = shadowVerdictTone(run.verdict, sum.new.recall);
  const checkValue = (key: string, v: number | null) =>
    v === null
      ? s.na
      : key === "enough_fraud"
        ? intFmt(v)
        : key === "fraud_not_released" || key === "false_blocks_not_above_intercepted"
          ? money(v)
          : pct(v, key === "fpr_within_limit" ? 2 : 1);

  return (
    <div className="relative min-h-screen bg-[#050807] text-[#E8EEEB]">
      {header}
      <main className="max-w-[1440px] mx-auto px-6 py-2 space-y-2 text-[13px]">
        <div className="flex items-baseline gap-x-4 text-[#7E8E88]">
          <span className="shrink-0 whitespace-nowrap text-[#B8C4BF]" data-testid="stream-label">
            {fillTemplate(s.stream, {
              seed: run.stream.seed,
              ops: intFmt(run.stream.transaction_count),
              fraud: intFmt(run.stream.fraud_operations),
              cust: intFmt(run.stream.customer_count),
            })}
          </span>
          <span className="min-w-0" title={fillTemplate(s.streamNote, { src: run.stream.source_seed })}>
            {fillTemplate(s.streamNote, { src: run.stream.source_seed })}
          </span>
        </div>

        {/* stream controls */}
        <section className="v4-surface px-4 py-2 flex items-center gap-3">
          <button
            type="button"
            onClick={() => (done ? undefined : setPlaying((p) => !p))}
            disabled={done}
            className="btn-subtle px-3 py-1.5 text-[13px]"
          >
            {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {playing ? s.pause : s.play}
          </button>
          <span className="text-[#7E8E88]">{s.speed}:</span>
          <div className="flex items-center gap-1">
            {SPEEDS.map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => setSpeed(v)}
                aria-pressed={speed === v}
                className={`px-2.5 py-1 rounded-full text-[12px] font-semibold tabular-nums ${
                  speed === v ? "bg-[#16A34A] text-white" : "bg-white/5 text-[#B8C4BF] hover:text-[#E8EEEB]"
                }`}
              >
                {fillTemplate(s.perSec, { n: v })}
              </button>
            ))}
          </div>
          <button type="button" onClick={() => setPlayed(total)} disabled={done} className="btn-subtle px-3 py-1.5 text-[13px]">
            <FastForward className="h-3.5 w-3.5" />
            {s.showResult}
          </button>
          <button
            type="button"
            onClick={() => {
              setPlayed(0);
              setPlaying(!prefersReducedMotion());
              if (prefersReducedMotion()) setPlayed(total);
            }}
            className="btn-subtle px-3 py-1.5 text-[13px]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {s.restart}
          </button>
          <div className="ml-auto flex items-center gap-3 min-w-[320px]">
            <span className="tabular-nums whitespace-nowrap text-[#B8C4BF]" data-testid="progress">
              {fillTemplate(s.progress, { k: intFmt(played), n: intFmt(total) })}
            </span>
            <div className="h-1.5 flex-1 rounded-full bg-white/10 overflow-hidden">
              <div className="h-full bg-[#7DD3FC]" style={{ width: `${total ? (played / total) * 100 : 0}%` }} />
            </div>
          </div>
        </section>

        {/* running counters */}
        <section className="grid grid-cols-4 gap-2">
          <div className="v4-surface px-3.5 py-2">
            <div className="text-[#7E8E88]">{s.same}</div>
            <div className="font-display text-[22px] font-bold tabular-nums">{intFmt(live.same)}</div>
            <div className="text-[12px] text-[#7E8E88]">{fillTemplate(s.ofOps, { k: intFmt(live.operations) })}</div>
          </div>
          {DIFF_KINDS.map((k) => {
            const b = live.kinds[k];
            return (
              <div key={k} className="v4-surface px-3.5 py-2" data-kind={k}>
                <div className="text-[#7E8E88] line-clamp-2 leading-snug" title={s.kinds[k]}>
                  {s.kinds[k]}
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="font-display text-[22px] font-bold tabular-nums">{intFmt(b.count)}</span>
                  <span className="text-[#B8C4BF] tabular-nums">{money(b.amount)}</span>
                </div>
                <div className="text-[12px] tabular-nums">
                  <span className="text-[#F5B041]">
                    {s.fraud} {intFmt(b.fraud_count)} · {money(b.fraud_amount)}
                  </span>
                  <span className="text-[#7E8E88]"> | </span>
                  <span className="text-[#B8C4BF]">
                    {s.legit} {intFmt(b.legit_count)} · {money(b.legit_amount)}
                  </span>
                </div>
              </div>
            );
          })}
        </section>

        <section className="grid grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-2">
          {/* latest disagreements */}
          <div className="v4-surface px-3.5 py-2.5 min-w-0">
            <h2 className="font-display text-[15px] font-bold mb-1">{s.recentTitle}</h2>
            {recent.length === 0 ? (
              <p className="text-[#7E8E88]">{s.recentEmpty}</p>
            ) : (
              <table className="w-full text-[12px] tabular-nums">
                <thead className="text-[#7E8E88] text-left">
                  <tr>
                    <th className="font-normal py-0.5">{s.colOp}</th>
                    <th className="font-normal text-right">{s.colAmount}</th>
                    <th className="font-normal pl-2">{s.colOld}</th>
                    <th className="font-normal">{s.colNew}</th>
                    <th className="font-normal">{s.colTruth}</th>
                  </tr>
                </thead>
                <tbody>
                  {recent.map((op) => (
                    <tr key={op.code} className="border-t border-white/[0.05]" data-kind={op.kind}>
                      <td className="py-[3px]">{op.code}</td>
                      <td className="text-right whitespace-nowrap">{money(op.amount)}</td>
                      <td className="pl-2">{s.route[op.old.route]}</td>
                      <td className={op.new.route === "block" ? "font-semibold" : ""}>{s.route[op.new.route]}</td>
                      <td className={op.fraud ? "text-[#F5B041]" : "text-[#B8C4BF]"}>{op.fraud ? s.isFraud : s.isLegit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* result and verdict */}
          <div className="v4-surface px-3.5 py-2.5 min-w-0 space-y-1.5">
            <div className="flex items-center gap-3">
              <h2 className="font-display text-[15px] font-bold">{s.resultTitle}</h2>
              {done && (
                <span className={`text-[13px] font-semibold px-2.5 py-0.5 rounded-full border ${TONE[tone]}`} data-testid="verdict">
                  {s.verdict[run.verdict]}
                </span>
              )}
            </div>
            {!done ? (
              <p className="text-[#7E8E88]" data-testid="result-pending">
                {fillTemplate(s.resultPending, { na: s.na })}
              </p>
            ) : (
              <>
                <p className="text-[12px] text-[#7E8E88]">
                  {s.noAction} {s.reviewMeaning}
                </p>
                <div className="text-[12px] text-[#7E8E88]">
                  {fillTemplate(s.tableTitle, {
                    ops: intFmt(sum.operations),
                    fraud: intFmt(sum.fraud_operations),
                  })}
                </div>
                <table className="w-full text-[12px] tabular-nums">
                  <thead className="text-[#7E8E88] text-left">
                    <tr>
                      <th className="font-normal">{s.colRules}</th>
                      <th className="font-normal text-right">{s.colDetect}</th>
                      <th className="font-normal text-right">{s.colBlocked}</th>
                      <th className="font-normal text-right">{s.colReview}</th>
                      <th className="font-normal text-right">{s.colPassed}</th>
                      <th className="font-normal text-right">{s.colFalse}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(["old", "new"] as const).map((side) => {
                      const r = sum[side];
                      return (
                        <tr key={side} className="border-t border-white/[0.05]">
                          <td className="py-[3px]">
                            {side === "old" ? s.current : s.next} · {side === "old" ? run.current_label : run.new_label}
                          </td>
                          <td className="text-right">{pct(r.recall)}</td>
                          <td className="text-right whitespace-nowrap">
                            {intFmt(r.blocked_fraud)} · {money(r.blocked_fraud_amount)}
                          </td>
                          <td className="text-right whitespace-nowrap">
                            {intFmt(r.review_fraud)} · {money(r.review_fraud_amount)}
                          </td>
                          <td className="text-right whitespace-nowrap">
                            {intFmt(r.allowed_fraud)} · {money(r.allowed_fraud_amount)}
                          </td>
                          <td className={`text-right whitespace-nowrap ${r.false_blocks > 0 ? "text-[#F5B041]" : ""}`}>
                            {intFmt(r.false_blocks)} · {money(r.false_block_amount)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <div className="v4-surface-inset px-2.5 py-1.5">
                  <div className="text-[12px] font-semibold">{s.ruleTitle}</div>
                  <p className="text-[11px] text-[#7E8E88] leading-snug">{fillTemplate(s.ruleText, thVars)}</p>
                  <ul className="mt-1 grid grid-cols-2 gap-x-4 gap-y-0.5 text-[12px] tabular-nums">
                    {vd.checks.map((c) => (
                      <li key={c.key} className="flex items-center gap-1.5 min-w-0" data-passed={c.passed}>
                        {c.passed ? (
                          <Check className="h-3.5 w-3.5 text-[#B8C4BF] shrink-0" />
                        ) : (
                          <X className="h-3.5 w-3.5 text-[#F07178] shrink-0" />
                        )}
                        <span className={`${c.passed ? "text-[#B8C4BF]" : "text-[#F07178]"}`}>
                          {fillTemplate(s.checks[c.key] ?? c.key, thVars)}: {checkValue(c.key, c.value)}
                          {c.limit !== null && c.key !== "enough_fraud" && c.key !== "detection_at_least_min" && c.key !== "fpr_within_limit"
                            ? ` / ${checkValue(c.key, c.limit)}`
                            : ""}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </>
            )}
          </div>
        </section>
      </main>
    </div>
  );
};

export default ShadowModePage;
