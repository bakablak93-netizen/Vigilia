// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";

import { verdictCaveats } from "../src/utils/verdictCaveats.ts";

test("black-box retest on the control slice: improved, 38.9% detection, false blocks above blocked money", () => {
  // Seed 42, 396 operations / 18 risky: 7 auto-blocked, 3 false blocks (scripts/repro_slice_table.py).
  assert.deepEqual(verdictCaveats("improved", 7 / 18, 4568516.54, 3137162.14), {
    lowDetection: true,
    falseExceedsBlocked: true,
  });
});

test("each fact is reported on its own", () => {
  assert.deepEqual(verdictCaveats("improved", 0.3, 0, 100), { lowDetection: true, falseExceedsBlocked: false });
  assert.deepEqual(verdictCaveats("improved", 0.9, 200, 100), { lowDetection: false, falseExceedsBlocked: true });
});

test("a clean improvement and the other verdicts get no caveat", () => {
  assert.equal(verdictCaveats("improved", 0.944, 240895.07, 6147715.43), null); // white-box candidate D
  assert.equal(verdictCaveats("improved", 0.5, 0, 0), null);
  assert.equal(verdictCaveats("mixed", 0.2, 900, 100), null);
  assert.equal(verdictCaveats("rejected_regression", 0.05, 900, 100), null);
});

import { translations } from "../src/i18n/translations.ts";
import { verdictHeadline } from "../src/utils/verdictCaveats.ts";

const langs = ["ru", "kk", "en"] as const;

test("weak improved: the summary headline is neutral in every language, never 'confirmed'", () => {
  const weak = verdictCaveats("improved", 7 / 18, 4568516.54, 3137162.14);
  for (const lang of langs) {
    const t = translations[lang];
    const h = verdictHeadline(t, "improved", weak);
    assert.equal(h, t.s3.verdictWeakTitle, lang);
    assert.notEqual(h, t.verdicts.improved, lang);
  }
  assert.equal(verdictHeadline(translations.ru, "improved", weak), "Формально улучшено, но результат слабый: см. ниже");
});

test("strong improved and other verdicts keep the backend label", () => {
  const strong = verdictCaveats("improved", 17 / 18, 240895.07, 6147715.43);
  for (const lang of langs) {
    const t = translations[lang];
    assert.equal(verdictHeadline(t, "improved", strong), t.verdicts.improved, lang);
    assert.equal(verdictHeadline(t, "mixed", verdictCaveats("mixed", 0.2, 900, 100)), t.verdicts.mixed, lang);
  }
});

import { verdictChipText } from "../src/utils/verdictCaveats.ts";

test("weak improved: the step-3 chip itself says 'formally improved', in every language", () => {
  const weak = verdictCaveats("improved", 7 / 18, 4568516.54, 3137162.14);
  const expected = { ru: "Формально улучшено", kk: "Ресми түрде жақсарды", en: "Formally improved" };
  for (const lang of langs) {
    const t = translations[lang];
    assert.equal(verdictChipText(t, "improved", weak), expected[lang], lang);
    assert.notEqual(verdictChipText(t, "improved", weak), t.s3.verdictShort.improved, lang);
  }
});

test("strong improved and other verdicts keep the chip text", () => {
  const strong = verdictCaveats("improved", 17 / 18, 240895.07, 6147715.43);
  for (const lang of langs) {
    const t = translations[lang];
    assert.equal(verdictChipText(t, "improved", strong), t.s3.verdictShort.improved, lang);
    assert.equal(verdictChipText(t, "mixed", null), t.s3.verdictShort.mixed, lang);
    assert.equal(verdictChipText(t, "rejected_regression", null), t.s3.verdictShort.rejected_regression, lang);
  }
});
