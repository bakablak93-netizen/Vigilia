import React from "react";
import { formatPct, share } from "../../utils/formatPct";
import { Eye, FileJson, FileSpreadsheet, History, Printer, Swords, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { armsRaceTexts } from "../../i18n/armsRace";
import { shadowTexts } from "../../i18n/shadow";
import { api } from "../../api/client";
import { useLab } from "../../context/LabContext";
import type { BenchmarkRun, ExperimentSummary } from "../../types/api";
import { buildHistoryItemSummary } from "../../utils/humanExplain";
import { fillTemplate, formatScope, routingMoney, scopeOfExperiment } from "../../utils/sliceScope";
import { useEscapeToClose } from "../../hooks/useEscapeToClose";
import { getRecallColorClass } from "../v4/AnimatedNumber";
import { useEngines } from "../../hooks/useEngines";
import { engineLabel, historyTitle } from "../../utils/engineNames";

interface HistoryDrawerProps {
  open: boolean;
  onClose: () => void;
  experiments: ExperimentSummary[];
  benchmarks: BenchmarkRun[];
  activeExperimentId: number | null;
  onSelectExperiment: (expId: number) => void;
}

export const HistoryDrawer: React.FC<HistoryDrawerProps> = ({
  open,
  onClose,
  experiments,
  benchmarks,
  activeExperimentId,
  onSelectExperiment,
}) => {
  const { t, lang, verdictLabel, formatKzt } = useLab();
  const engines = useEngines();
  const navigate = useNavigate();
  const armsRaces = useQuery({ queryKey: ["armsRaces"], queryFn: () => api.listArmsRaces(), enabled: open });
  const ar = armsRaceTexts[lang];
  const shadowRuns = useQuery({ queryKey: ["shadowRuns"], queryFn: () => api.listShadow(), enabled: open });
  const sh = shadowTexts[lang];

  useEscapeToClose(open, onClose);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="fixed inset-0 bg-black/75 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative z-10 w-full max-w-xl v4-sidebar h-full flex flex-col">
        <div className="px-6 py-4 bg-[#0B0E0C]/80 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <History className="h-4 w-4 text-[#43D17A]" />
            <div>
              <h2 className="text-sm font-bold text-[#E8EEEB]">{t.history.title}</h2>
              <p className="text-xs text-[#7E8E88]">{t.history.subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.settings.close}
            className="p-1.5 rounded-2xl bg-[#17221E] text-[#B8C4BF] hover:text-[#E8EEEB] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#00B846]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Experiments List */}
          <div className="space-y-3">
            {experiments.length === 0 ? (
              <div className="text-sm text-[#7E8E88] py-10 text-center">
                {t.history.empty}
              </div>
            ) : (
              experiments.map((exp) => {
                const isActive = exp.id === activeExperimentId;
                const recallPct =
                  exp.metrics_json.actual_risk_events > 0
                    ? `${formatPct(share(exp.metrics_json.recall), lang, 1)}`
                    : "—";
                const fprPct = `${formatPct(share(exp.metrics_json.false_positive_rate), lang, 2)}`;

                return (
                  <div
                    key={exp.id}
                    className={`rounded-[22px] p-5 space-y-3 transition-colors ${
                      isActive
                        ? "bg-[#17221E] ring-1 ring-[#008F36]/70"
                        : "bg-[#17221E]/75 hover:bg-[#17221E]"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-[#E8EEEB]">
                            <span className="font-mono text-xs text-[#7E8E88] mr-1.5">
                              #{exp.id}
                            </span>
                            {historyTitle(t, lang, exp, engines)}
                          </span>
                          <span className="text-[13px] font-medium px-2 py-0.5 rounded-full bg-[#121A17] text-[#B8C4BF]">
                            {exp.adapter_type === "external_api"
                              ? t.ext.adapterExternal
                              : exp.adapter_type === "imported"
                                ? t.ext.adapterImported
                                : t.ext.adapterInternal}
                          </span>
                        </div>
                        <div className="text-xs text-[#7E8E88] mt-1">
                          {`${engineLabel(t, exp, engines)} · `}
                          {exp.defense_version || `#${exp.defense_config_id}`} ·{" "}
                          {new Date(exp.created_at).toLocaleString()}
                        </div>
                        <div className="text-xs font-semibold text-[#E8EEEB] mt-1.5">
                          {fillTemplate(t.slice.historySlice, {
                            scope: formatScope(t, lang, scopeOfExperiment(exp), true),
                          })}
                        </div>
                        <div className="text-xs text-[#D4DDD7] mt-1">
                          {buildHistoryItemSummary(exp, lang)}
                        </div>
                        {(() => {
                          const mny = routingMoney(exp.metrics_json);
                          return (
                            <div className="text-xs text-[#B8C4BF] mt-1 tabular-nums">
                              {t.slice.blocked}: <strong className="text-[#43D17A]">{formatKzt(mny.blockedAmount)}</strong>
                              {mny.available && (
                                <>
                                  {" · "}
                                  {t.slice.review}:{" "}
                                  <strong className="text-[#F59E0B]">{formatKzt(mny.reviewAmount)}</strong>
                                </>
                              )}
                              {" · "}
                              {mny.available ? t.slice.allowed : t.v4h.bizMissedAmount}:{" "}
                              <strong className="text-rose-400">{formatKzt(mny.allowedAmount)}</strong>
                            </div>
                          );
                        })()}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 pt-2.5 border-t border-white/[0.05] text-xs tabular-nums">
                        <span className="text-[#B8C4BF]">
                          {t.slice.blocked}{" "}
                          <strong
                            className={
                              exp.metrics_json.actual_risk_events > 0
                                ? getRecallColorClass(exp.metrics_json.recall * 100)
                                : "text-[#7E8E88]"
                            }
                          >
                            {exp.metrics_json.true_positives}/
                            {exp.metrics_json.actual_risk_events}
                          </strong>{" "}
                          ({recallPct})
                        </span>
                        <span className="text-[#7E8E88]">
                          {t.focus.falseBlocksLine}:{" "}
                          <strong className="text-[#E8EEEB]">
                            {exp.metrics_json.false_positives}
                          </strong>{" "}
                          ({fprPct})
                        </span>
                        <span className="px-2 py-0.5 rounded-full text-[13px] font-medium bg-[#43D17A]/15 text-[#43D17A]">
                          {exp.status === "completed" ? t.result.statusCompleted : exp.status}
                        </span>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <a
                          href={api.exportUrl(exp.id, "json")}
                          download
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-2xl bg-[#121A17] hover:bg-[#0D1412] text-[13px] font-medium text-[#B8C4BF] hover:text-[#E8EEEB]"
                        >
                          <FileJson className="h-3 w-3 text-[#43D17A]" />
                          <span>{t.history.exportJson}</span>
                        </a>
                        <a
                          href={api.exportUrl(exp.id, "csv")}
                          download
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-2xl bg-[#121A17] hover:bg-[#0D1412] text-[13px] font-medium text-[#B8C4BF] hover:text-[#E8EEEB]"
                        >
                          <FileSpreadsheet className="h-3 w-3 text-[#43D17A]" />
                          <span>{t.history.exportCsv}</span>
                        </a>
                        <a
                          href={api.exportUrl(exp.id, "html", lang)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-2xl bg-[#121A17] hover:bg-[#0D1412] text-[13px] font-medium text-[#B8C4BF] hover:text-[#E8EEEB]"
                        >
                          <Printer className="h-3 w-3 text-[#43D17A]" />
                          <span>{t.history.exportHtml}</span>
                        </a>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectExperiment(exp.id);
                          onClose();
                        }}
                        className="lab-btn-accent !px-4 !py-1.5 !text-[13px] whitespace-nowrap shrink-0"
                      >
                        {t.history.loadBtn}
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Shadow runs (separate screen) */}
          {(shadowRuns.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5 pt-4 border-t border-white/[0.06]">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#7E8E88]">{sh.historyTitle}</h3>
              {shadowRuns.data!.map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => navigate(`/shadow?shadow=${run.id}`)}
                  className="w-full text-left rounded-[22px] bg-[#121A17] p-3.5 text-xs flex items-center gap-2.5 hover:bg-[#16201C]"
                >
                  <Eye className="h-4 w-4 text-[#7DD3FC] shrink-0" />
                  <span>
                    <span className="block font-semibold text-[#E8EEEB]">
                      #{run.id} · {sh.title} · {run.current_label} → {run.new_label}
                    </span>
                    <span className="block text-[13px] text-[#7E8E88] mt-0.5">
                      {sh.verdict[run.verdict]} · seed {run.stream.seed} · {run.stream.transaction_count}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          )}

          {/* Arms races (separate screen) */}
          {(armsRaces.data?.length ?? 0) > 0 && (
            <div className="space-y-2.5 pt-4 border-t border-white/[0.06]">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#7E8E88]">{ar.historyTitle}</h3>
              {armsRaces.data!.map((race) => (
                <button
                  key={race.id}
                  type="button"
                  onClick={() => navigate(`/arms-race?race=${race.id}`)}
                  className="w-full text-left rounded-[22px] bg-[#121A17] p-3.5 text-xs flex items-center gap-2.5 hover:bg-[#16201C]"
                >
                  <Swords className="h-4 w-4 text-[#F5B041] shrink-0" />
                  <span>
                    <span className="block font-semibold text-[#E8EEEB]">
                      #{race.id} · {ar.title} · {race.start_config_label}
                    </span>
                    <span className="block text-[13px] text-[#7E8E88] mt-0.5">
                      {fillTemplate(ar.summary, {
                        d: race.summary.defended,
                        l: race.summary.lost,
                        n: race.summary.no_bypass_found,
                      })}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          )}

          {/* Saved Benchmarks List */}
          {benchmarks.length > 0 && (
            <div className="space-y-2.5 pt-4 border-t border-white/[0.06]">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[#7E8E88]">
                {t.history.benchmarksTitle}
              </h3>
              {benchmarks.map((bm) => (
                <div
                  key={bm.id}
                  className="rounded-[22px] bg-[#121A17] p-3.5 text-xs flex items-center justify-between gap-2"
                >
                  <div>
                    <div className="font-semibold text-[#E8EEEB]">
                      #{bm.id} · {bm.name}
                    </div>
                    <div className="text-[13px] text-[#7E8E88] mt-0.5">
                      {bm.completed_runs}/{bm.total_runs} seeds ·{" "}
                      {bm.comparison_summary_json?.verdict
                        ? verdictLabel(bm.comparison_summary_json.verdict)
                        : bm.status}
                    </div>
                  </div>
                  <div className="flex gap-1.5">
                    <a
                      href={api.benchmarkExportUrl(bm.id, "json")}
                      download
                      className="px-2.5 py-1 rounded-2xl bg-[#121A17] text-[13px] text-[#B8C4BF] hover:text-[#E8EEEB]"
                    >
                      JSON
                    </a>
                    <a
                      href={api.benchmarkExportUrl(bm.id, "csv")}
                      download
                      className="px-2.5 py-1 rounded-2xl bg-[#121A17] text-[13px] text-[#B8C4BF] hover:text-[#E8EEEB]"
                    >
                      CSV
                    </a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};
