/**
 * The one percentage format of the interface (the backend reports use the same rule, reports.fmt_pct):
 * a fixed number of decimals, a decimal comma in RU/KZ ("38,9%") and a decimal point in EN ("38.9%").
 *
 * `value` is already in percent (38.888 -> "38,9%"). Not a number -> "—", never a fake 0%.
 * `signed` puts "+" before a positive value (a change, e.g. "+33,3"); `unit` replaces "%" (e.g. " п.п.").
 */
import type { Language } from "../i18n/translations";

export function formatPct(
  value: number,
  lang: Language,
  digits = 1,
  opts: { signed?: boolean; unit?: string } = {}
): string {
  if (!Number.isFinite(value)) return "—";
  let s = value.toFixed(digits);
  if (/^-0[.,]?0*$/.test(s)) s = s.slice(1); // no "-0,0%"
  if (opts.signed && Number(s) > 0) s = `+${s}`;
  if (lang !== "en") s = s.replace(".", ",");
  return `${s}${opts.unit ?? "%"}`;
}
