import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { AlertCircle, ArrowDown, ArrowLeft, FileText, Loader2, Swords } from "lucide-react";
import { api } from "../api/client";
import { useLab } from "../context/LabContext";
import { armsRaceTexts } from "../i18n/armsRace";
import type { Language } from "../i18n/translations";
import { formatPct, share } from "../utils/formatPct";
import { fillTemplate, formatScope } from "../utils/sliceScope";
import { getParamSemanticExplanation } from "../utils/paramSemantics";
import {
  type ArmsHeatCell,
  type ArmsRaceRun,
  type ArmsRound,
  type RoundTone,
  attackSummary,
  fmtNum,
  heatCellLook,
  lifetimeText,
  roundTone,
} from "../utils/armsRace";

const TONE_TEXT: Record<RoundTone, string> = {
  green: "text-[#22C55E]",
  amber: "text-[#F5B041]",
  red: "text-[#F07178]",
  neutral: "text-[#B8C4BF]",
};
const TONE_CHIP: Record<RoundTone, string> = {
  green: "bg-[#16A34A]/15 text-[#22C55E] border-[#16A34A]/40",
  amber: "bg-[#F5B041]/10 text-[#F5B041] border-[#F5B041]/40",
  red: "bg-[#EF4444]/12 text-[#F07178] border-[#EF4444]/45",
  neutral: "bg-white/5 text-[#B8C4BF] border-white/10",
};

export const ArmsRacePage: React.FC = () => {
  const { lang, setLang, t, ruleLabel, formatKzt } = useLab();
  const s = armsRaceTexts[lang];
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const evoId = Number(params.get("evo")) || null;
  const raceId = Number(params.get("race")) || null;

  const [race, setRace] = useState<ArmsRaceRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        let r: ArmsRaceRun | null = null;
        if (raceId) {
          r = await api.getArmsRace(raceId);
        } else if (evoId) {
          const past = await api.listArmsRaces(evoId);
          r = past.length ? await api.getArmsRace(past[0].id) : await api.startArmsRace({ evolution_run_id: evoId });
        }
        if (alive) {
          setRace(r);
          if (!r) setError(s.noRun);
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
  }, [evoId, raceId]);

  const numLocale = lang === "en" ? "en-US" : "ru-RU";
  const intFmt = (v: number) => new Intl.NumberFormat(numLocale).format(v);
  const money = (v: number | null | undefined) =>
    v === null || v === undefined || !Number.isFinite(v)
      ? s.na
      : Math.abs(v) >= 1_000_000
        ? `${new Intl.NumberFormat(numLocale, { maximumFractionDigits: 1 }).format(v / 1_000_000)} ${t.s3.mln}`
        : formatKzt(v).replace(/ (?=₸)/, " ");
  const pct = (v: number | null | undefined) => formatPct(share(v), lang, 1);
  const num = (v: number | null | undefined, d = 2) => fmtNum(v, lang, d, s.na);
  const channelLabel = (c: string) => s.bins[c] ?? c;
  const goBack = () => {
    if (window.history.length > 1) navigate(-1);
    else navigate("/");
  };

  const header = (
    <header className="flex items-center gap-4 px-6 py-2 border-b border-white/5">
      <button type="button" onClick={goBack} className="btn-subtle px-3 py-1.5 text-sm whitespace-nowrap">
        <ArrowLeft className="h-4 w-4" />
        {s.back}
      </button>
      <div className="flex items-center gap-2.5 shrink-0">
        <Swords className="h-5 w-5 text-[#F5B041] shrink-0" />
        <h1 className="font-display text-[20px] font-bold text-[#E8EEEB] whitespace-nowrap">{s.title}</h1>
        {race?.precomputed && (
          <span className="text-xs font-semibold uppercase tracking-wider px-2 py-0.5 rounded-full border border-[#F5B041]/40 text-[#F5B041]">
            {s.precomputed}
          </span>
        )}
      </div>
      {race && (
        <span className="ml-auto shrink-0 text-[13px] font-semibold whitespace-nowrap">
          {fillTemplate(s.summary, { d: race.summary.defended, l: race.summary.lost, n: race.summary.no_bypass_found })
            .split(" · ")
            .map((part, i) => (
              <span key={i} className={i === 1 && race.summary.lost > 0 ? "text-[#F07178]" : ""}>
                {i > 0 ? " · " : ""}
                {part}
              </span>
            ))}
        </span>
      )}
      {race && (
        <span className="flex items-center gap-1.5 shrink-0">
          <a
            href={api.armsRaceExportUrl(race.id, "html", lang)}
            target="_blank"
            rel="noreferrer"
            className="btn-subtle px-3 py-1.5 text-[13px] whitespace-nowrap"
          >
            <FileText className="h-3.5 w-3.5" />
            {s.reportHtml}
          </a>
          <a href={api.armsRaceExportUrl(race.id, "json", lang)} download className="btn-subtle px-3 py-1.5 text-[13px]">
            {s.reportJson}
          </a>
        </span>
      )}
      <div className={`${race ? "" : "ml-auto "}flex items-center gap-1 p-1 rounded-full bg-[#121A17]/80`}>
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

  if (loading || error || !race || !race.rounds) {
    return (
      <div className="relative min-h-screen bg-[#050807] text-[#E8EEEB]">
        {header}
        <div className="flex items-center justify-center py-32 px-6">
          {loading ? (
            <div className="flex items-center gap-3 text-[#B8C4BF]">
              <Loader2 className="h-5 w-5 animate-spin text-[#22C55E]" />
              {s.running}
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

  const sum = race.summary;
  const ctrlScope = formatScope(t, lang, sum.control_scope, true);

  const renderRound = (r: ArmsRound, idx: number) => {
    const tone = roundTone(r);
    const chip =
      r.outcome === "lost"
        ? s.outLost
        : r.outcome === "no_bypass_found"
          ? s.outNone
          : tone === "green"
            ? s.outDefended
            : s.outDefendedWeak;
    const ver = r.defense?.verification ?? null;
    return (
      <article
        key={r.round}
        className="ar-round-in v4-surface flex flex-col gap-1.5 px-3.5 py-2.5 min-w-0 text-[12px] leading-snug"
        style={{ animationDelay: `${idx * 140}ms` }}
        data-outcome={r.outcome}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="font-display text-[15px] font-bold">{fillTemplate(s.round, { n: r.round })}</span>
          <span className={`text-[12px] font-semibold px-2 py-0.5 rounded-full border ${TONE_CHIP[tone]}`}>{chip}</span>
        </div>

        <div className="space-y-0.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#7E8E88]">{s.attacker}</div>
          {r.first_bypass_attempt === null ? (
            <div className="text-[13px] text-[#B8C4BF]">{fillTemplate(s.notFound, { budget: r.budget })}</div>
          ) : (
            <>
              <div className="text-[#B8C4BF]">
                {fillTemplate(s.firstBypass, { n: r.first_bypass_attempt, budget: r.budget })} ·{" "}
                {fillTemplate(s.bypassCount, { k: r.bypass_count, budget: r.budget })}
              </div>
              <div className="flex items-baseline gap-2 flex-wrap">
                <span className="text-[#7E8E88]">{s.passes}</span>
                <span className="font-display text-[19px] font-bold text-[#F5B041] tabular-nums whitespace-nowrap">
                  {money(r.attack?.allowed_amount)}
                </span>
              </div>
              <div className="text-[#7E8E88]">
                {fillTemplate(s.attackScope, { episodes: r.attack?.episodes ?? 0, ops: r.attack?.operations ?? 0 })}
              </div>
              {r.bypass && (
                <div className="text-[#B8C4BF]">
                  {attackSummary(r.bypass, lang, s.p, channelLabel)}
                </div>
              )}
            </>
          )}
        </div>

        <div className="space-y-1 border-t border-white/[0.06] pt-1.5">
          <div className="flex items-center gap-2">
            <ArrowDown className="h-3.5 w-3.5 text-[#5E6E68] shrink-0" aria-hidden />
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7E8E88]">{s.defense}</span>
            {r.outcome === "no_bypass_found" ? (
              <span className="text-[#B8C4BF]">{s.notNeeded}</span>
            ) : (
              <span className={`text-[14px] font-bold ${r.defense?.accepted ? TONE_TEXT[tone] : "text-[#F07178]"}`}>
                {r.defense?.accepted ? s.closed : s.notClosed}
              </span>
            )}
          </div>
          {r.defense && (
            <>
              <div className="text-[#B8C4BF]">
                <span className="text-[#7E8E88]">{s.change}: </span>
                {r.defense.changes.length
                  ? r.defense.changes
                      .map((c) =>
                        c.rule === "decision_threshold"
                          ? `${getParamSemanticExplanation(c.param, c.rule, c.old, c.new, lang).humanName} ${num(c.old)} → ${num(c.new)}`
                          : `${ruleLabel(c.rule)}: ${getParamSemanticExplanation(c.param, c.rule, c.old, c.new, lang).humanName} ${num(c.old)} → ${num(c.new)}`
                      )
                      .join("; ")
                  : s.noChange}
              </div>
              {!r.defense.accepted && r.defense.reasons.length > 0 && (
                <div className="text-[#F07178]">
                  {r.defense.reasons.map((x) => s.reasons[x] ?? x).join("; ")}
                </div>
              )}
              {ver ? (
                <div className="v4-surface-inset px-2 py-1.5 space-y-0.5 tabular-nums">
                  <div className="text-[11px] text-[#7E8E88]">{formatScope(t, lang, ver.control.scope, true)}</div>
                  <div>
                    {s.recall} {pct(ver.control.before.recall)} → {pct(ver.control.after.recall)}
                  </div>
                  <div className={ver.control.false_blocks_delta > 0 ? "text-[#F5B041]" : ""}>
                    {s.falseBlocks} {intFmt(ver.control.before.false_positives)} → {intFmt(ver.control.after.false_positives)} ·{" "}
                    {money(ver.control.after.false_decline_amount)}
                  </div>
                  <div className={ver.shift.passed ? "" : "text-[#F07178]"}>
                    {s.shift}: {ver.shift.passed ? s.shiftPassed : s.shiftFailed} · {s.recall.toLowerCase()}{" "}
                    {pct(ver.shift.after.recall)}
                  </div>
                  <div className={ver.holdout_attack.after.allowed_amount > 0 ? "text-[#F07178]" : ""}>
                    {fillTemplate(s.holdout, { n: ver.holdout_attack.after.episodes })}:{" "}
                    {money(ver.holdout_attack.before.allowed_amount)} → {money(ver.holdout_attack.after.allowed_amount)}
                  </div>
                </div>
              ) : (
                <div className="text-[#7E8E88]">{s.na}</div>
              )}
            </>
          )}
        </div>
      </article>
    );
  };

  const renderCell = (c: ArmsHeatCell, dim: string) => {
    const look = heatCellLook(c);
    const label = s.bins[c.bin] ?? c.bin;
    const style: React.CSSProperties =
      look.kind === "heat" ? { backgroundColor: `rgba(239, 68, 68, ${look.strength * 0.55})` } : {};
    return (
      <div
        key={`${dim}-${c.bin}`}
        data-look={look.kind}
        className={`rounded-md px-2 py-[3px] min-w-0 border flex items-baseline gap-1.5 ${
          look.kind === "lowData"
            ? "ar-low-data border-white/10 text-[#7E8E88]"
            : look.kind === "zero"
              ? "border-white/10 bg-white/[0.03] text-[#B8C4BF]"
              : "border-[#EF4444]/30 text-[#E8EEEB]"
        }`}
        style={style}
        title={`${c.bypasses} / ${c.attempts}`}
      >
        <span className="text-[11px] truncate">{label}</span>
        <span className="ml-auto text-[12px] font-semibold tabular-nums whitespace-nowrap">
          {look.kind === "lowData" ? s.lowData : formatPct(share(c.share), lang, 0)}{" "}
          <span className="font-normal text-[11px] text-[#7E8E88]">
            {c.bypasses}/{c.attempts}
          </span>
        </span>
      </div>
    );
  };

  const hm = sum.heatmap;

  return (
    <div className="relative min-h-screen bg-[#050807] text-[#E8EEEB]">
      {header}
      <main className="max-w-[1440px] mx-auto px-6 py-2 space-y-2">
        <div className="flex items-baseline gap-x-5 text-[13px] whitespace-nowrap">
          <span className="min-w-0 truncate text-[#7E8E88]" title={s.lead}>
            {s.lead}
          </span>
          <span className="shrink-0 text-[#7E8E88]">
            {s.startRules}: <span className="text-[#B8C4BF] font-semibold">{race.start_config_label}</span> (
            {race.start_reason === "adopted_candidate" ? s.startAdopted : s.startNotAdopted})
          </span>
          <span className="shrink-0 text-[#7E8E88] tabular-nums">
            {fillTemplate(s.setup, {
              rounds: race.rounds_requested,
              budget: race.budget,
              seed: race.seed,
              sec: fmtNum(race.duration_ms / 1000, lang, 1),
            })}
          </span>
        </div>

        <section
          className="grid gap-3"
          style={{ gridTemplateColumns: `repeat(${Math.max(1, race.rounds.length)}, minmax(0, 1fr))` }}
        >
          {race.rounds.map(renderRound)}
        </section>

        <section className="grid grid-cols-[minmax(0,4fr)_minmax(0,8fr)] gap-3">
          <div className="v4-surface px-3.5 py-2.5 space-y-1.5 min-w-0">
            <h2 className="font-display text-[15px] font-bold">{s.lifetimeTitle}</h2>
            {sum.fix_lifetimes.length === 0 ? (
              <p className="text-[13px] text-[#B8C4BF]">{s.lifetimeNone}</p>
            ) : (
              <ul className="space-y-1 text-[13px]">
                {sum.fix_lifetimes.map((l) => (
                  <li key={l.fix_round} className="flex flex-wrap gap-x-2">
                    <span className="font-semibold">{fillTemplate(s.lifetimeFix, { n: l.fix_round })}:</span>
                    <span className={l.censored ? "text-[#B8C4BF]" : l.held_rounds === 0 ? "text-[#F07178]" : "text-[#B8C4BF]"}>
                      {lifetimeText(l, s)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <p className="text-[12px] text-[#7E8E88]">{s.lifetimeNote}</p>
            <div className="v4-surface-inset px-2.5 py-1.5 text-[12px] tabular-nums space-y-0.5">
              <div className="text-[#7E8E88]">
                {s.controlLine} · {ctrlScope}
              </div>
              <div>
                {s.recall} {pct(sum.control_start.recall)} → {pct(sum.control_final.recall)} · {s.falseBlocks}{" "}
                {intFmt(sum.control_start.false_positives)} → {intFmt(sum.control_final.false_positives)}
              </div>
            </div>
          </div>

          <div className="v4-surface px-3.5 py-2.5 min-w-0">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="font-display text-[15px] font-bold">{s.heatTitle}</h2>
              {hm && (
                <span className="text-[12px] text-[#B8C4BF] tabular-nums whitespace-nowrap">
                  {fillTemplate(s.heatTotal, { total: intFmt(hm.total_attempts), rounds: race.rounds_requested, budget: race.budget })}
                </span>
              )}
            </div>
            {hm ? (
              <>
                <div className="mt-1 space-y-1">
                  {hm.rows.map((row) => (
                    <div key={row.dimension} className="grid grid-cols-[170px_minmax(0,1fr)] items-center gap-2">
                      <span className="text-[12px] text-[#B8C4BF] leading-tight">{s.dims[row.dimension] ?? row.dimension}</span>
                      <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${row.cells.length}, minmax(0, 1fr))` }}>
                        {row.cells.map((c) => renderCell(c, row.dimension))}
                      </div>
                    </div>
                  ))}
                </div>
                <p className="mt-1 text-[11px] text-[#7E8E88]">{fillTemplate(s.heatNote, { min: hm.min_attempts })}</p>
              </>
            ) : (
              <p className="text-[13px] text-[#7E8E88]">{s.na}</p>
            )}
          </div>
        </section>
      </main>
    </div>
  );
};

export default ArmsRacePage;
