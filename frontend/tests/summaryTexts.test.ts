// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";

import { translations } from "../src/i18n/translations.ts";
import { summaryTexts } from "../src/utils/summaryTexts.ts";

const langs = ["ru", "kk", "en"] as const;

test("vendor retest never shows the tuning wording, in any language", () => {
  for (const lang of langs) {
    const t = translations[lang];
    const tuning = [t.slice.heldOutNote, t.slice.fullSetTitle, t.s3.fullSetHint];
    const shown = Object.values(summaryTexts(t, true));
    for (const text of shown) {
      assert.ok(text.length > 0, lang);
      assert.ok(!tuning.includes(text), `${lang}: ${text}`);
    }
    assert.ok(shown[1].includes("{scope}"), `${lang}: full-set title must name the slice`);
  }
  // The specific phrases that are wrong for a vendor: nothing was tuned on it.
  const ru = Object.values(summaryTexts(translations.ru, true)).join(" ");
  assert.ok(!ru.includes("не участвовал в подборе") && !ru.includes("данные подбора"));
  const en = Object.values(summaryTexts(translations.en, true)).join(" ");
  assert.ok(!en.includes("not used to tune") && !en.includes("tuning data"));
});

test("white-box and threshold checks keep the tuning wording", () => {
  for (const lang of langs) {
    const t = translations[lang];
    assert.deepEqual(summaryTexts(t, false), {
      heldOutNote: t.slice.heldOutNote,
      fullSetTitle: t.slice.fullSetTitle,
      fullSetHint: t.s3.fullSetHint,
    });
  }
});
