// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";

import { translations } from "../src/i18n/translations.ts";
import { summaryTexts } from "../src/utils/summaryTexts.ts";

const langs = ["ru", "kk", "en"] as const;

test("vendor retest never shows the tuning wording, in any language", () => {
  for (const lang of langs) {
    const t = translations[lang];
    const tuning = [t.slice.heldOutNote, t.slice.thresholdHeldOutNote, t.slice.fullSetTitle, t.s3.fullSetHint];
    const shown = Object.values(summaryTexts(t, "retest"));
    for (const text of shown) {
      assert.ok(text.length > 0, lang);
      assert.ok(!tuning.includes(text), `${lang}: ${text}`);
    }
    assert.ok(shown[1].includes("{scope}"), `${lang}: full-set title must name the slice`);
  }
  // The specific phrases that are wrong for a vendor: nothing was tuned on it.
  const ru = Object.values(summaryTexts(translations.ru, "retest")).join(" ");
  assert.ok(!ru.includes("не участвовал в подборе") && !ru.includes("данные подбора"));
  const en = Object.values(summaryTexts(translations.en, "retest")).join(" ");
  assert.ok(!en.includes("not used to tune") && !en.includes("tuning data"));
});

test("threshold check (T1) says the threshold was tuned, not the rules", () => {
  for (const lang of langs) {
    const t = translations[lang];
    const s = summaryTexts(t, "threshold");
    assert.equal(s.heldOutNote, t.slice.thresholdHeldOutNote, lang);
    assert.notEqual(s.heldOutNote, t.slice.heldOutNote, lang);
  }
  assert.match(summaryTexts(translations.ru, "threshold").heldOutNote, /в подборе порога/);
  assert.doesNotMatch(summaryTexts(translations.ru, "threshold").heldOutNote, /правил/);
  assert.match(summaryTexts(translations.en, "threshold").heldOutNote, /tune the threshold/);
});

test("white-box keeps the rule-tuning wording", () => {
  for (const lang of langs) {
    const t = translations[lang];
    assert.deepEqual(summaryTexts(t, "rules"), {
      heldOutNote: t.slice.heldOutNote,
      fullSetTitle: t.slice.fullSetTitle,
      fullSetHint: t.s3.fullSetHint,
    });
  }
  assert.match(summaryTexts(translations.ru, "rules").heldOutNote, /в подборе правил/);
});
