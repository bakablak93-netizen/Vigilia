import type { Language } from "../i18n/translations";
import type { RecommendationItem, RecommendationText } from "../types/api";

/** A recommendation's texts in the current UI language; older stored runs fall back to their single text. */
export function recText(rec: RecommendationItem, lang: Language): RecommendationText {
  return (
    rec.i18n?.[lang] ?? {
      title: rec.title,
      explanation: rec.explanation,
      expected_impact: rec.expected_impact,
    }
  );
}
