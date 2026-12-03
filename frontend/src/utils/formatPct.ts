/**
 * The one percentage format of the interface (the backend reports use the same rule, reports.fmt_pct):
 * a fixed number of decimals, a decimal comma in RU/KZ ("38,9%") and a decimal point in EN ("38.9%").
 *
 * `value` is already in percent (38.888 -> "38,9%"). A missing value (null, undefined, NaN, Infinity) is
 * shown as unavailable ("н/д" / "дерек жоқ" / "n/a"), never as "0,0%".
 * `signed` puts "+" before a positive value (a change, e.g. "+33,3"); `unit` replaces "%" (e.g. " п.п.").
 */
import type { Language } from "../i18n/translations";

export const PCT_UNAVAILABLE: Record<Language, string> = { ru: "н/д", kk: "дерек жоқ", en: "n/a" };

export function formatPct(
  value: number | null | undefined,
  lang: Language,
  digits = 1,
  opts: { signed?: boolean; unit?: string } = {}
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return PCT_UNAVAILABLE[lang] ?? "n/a";
  let s = value.toFixed(digits);
  if (/^-0[.,]?0*$/.test(s)) s = s.slice(1); // no "-0,0%"
  if (opts.signed && Number(s) > 0) s = `+${s}`;
  if (lang !== "en") s = s.replace(".", ",");
  return `${s}${opts.unit ?? "%"}`;
}

/**
 * A share (0..1) as percent for formatPct; a missing share stays missing. Use it instead of `x * 100`,
 * which turns null into 0 and so a missing value into "0,0%".
 */
export function share(fraction: unknown): number | null {
  if (fraction === null || fraction === undefined || fraction === "") return null;
  const n = Number(fraction);
  return Number.isFinite(n) ? n * 100 : null;
}
