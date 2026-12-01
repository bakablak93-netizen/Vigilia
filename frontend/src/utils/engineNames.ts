import type { Language, translations } from "../i18n/translations";
import type { AntifraudEngineView, ExperimentSummary } from "../types/api";
import { fillTemplate } from "./sliceScope";

type T = (typeof translations)["ru"];

/** Engine code of an experiment: by engine_id from the engine list; internal runs have no engine id. */
export function engineCodeOf(
  exp: Pick<ExperimentSummary, "engine_id" | "adapter_type">,
  engines: AntifraudEngineView[]
): string | null {
  const byId = exp.engine_id != null ? engines.find((e) => e.id === exp.engine_id) : undefined;
  if (byId) return byId.code;
  return !exp.adapter_type || exp.adapter_type === "internal" ? "internal_vigilia" : null;
}

/** Localized engine name, as in the engine picker; falls back to the stored name. */
export function engineLabel(
  t: T,
  exp: Pick<ExperimentSummary, "engine_id" | "adapter_type" | "engine_name">,
  engines: AntifraudEngineView[]
): string {
  const code = engineCodeOf(exp, engines);
  const names = t.engines.names as Record<string, string>;
  return (code && names[code]) || exp.engine_name || t.ext.internalLabel;
}

export type CandidateKind = "internal" | "external" | "blackbox";

/** Localized candidate name by key; unknown keys keep the backend name. */
export function candidateName(t: T, kind: CandidateKind, key: string, fallback: string): string {
  const map = (t.candidates as unknown as Record<CandidateKind, Record<string, string>>)[kind];
  return (map && map[key]) || fallback;
}

/** History title rebuilt from what the run is, so it follows the UI language; unknown names stay as stored. */
export function historyTitle(t: T, _lang: Language, exp: ExperimentSummary, engines: AntifraudEngineView[]): string {
  const name = exp.name || "";
  const engine = engineLabel(t, exp, engines);
  const fullSet = name.match(/^(.+) \(кандидат (\w+)\) — /);
  if (fullSet) return fillTemplate(t.engines.historyFullSet, { version: fullSet[1], key: fullSet[2] });
  if (name.startsWith("[Retest]")) return fillTemplate(t.engines.historyRetest, { engine });
  if (exp.adapter_type === "internal" && name.startsWith("Проверка защиты")) {
    return fillTemplate(t.engines.historyInternalCheck, { version: exp.defense_version || "" });
  }
  if (exp.adapter_type !== "internal" && name.startsWith("Проверка ")) {
    return fillTemplate(t.engines.historyExternalCheck, { engine });
  }
  return name;
}
