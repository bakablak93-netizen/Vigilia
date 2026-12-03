// Run with: npm test
// One percentage format for the whole interface: comma in RU/KZ, point in EN, fixed decimals.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

import { formatPct, share } from "../src/utils/formatPct.ts";

test("decimal comma in RU and KZ, point in EN", () => {
  assert.equal(formatPct(38.888, "ru"), "38,9%");
  assert.equal(formatPct(38.888, "kk"), "38,9%");
  assert.equal(formatPct(38.888, "en"), "38.9%");
  assert.equal(formatPct(0.7937, "ru", 2), "0,79%");
  assert.equal(formatPct(0.7937, "en", 2), "0.79%");
});

test("fixed decimals: step 1 and step 3 read the same way", () => {
  assert.equal(formatPct(2, "ru"), "2,0%");
  assert.equal(formatPct(0, "kk"), "0,0%");
  assert.equal(formatPct(100, "en"), "100.0%");
});

test("signs, units and missing values", () => {
  assert.equal(formatPct(33.333, "ru", 1, { signed: true, unit: " п.п." }), "+33,3 п.п.");
  assert.equal(formatPct(-5.25, "en", 1, { signed: true }), "-5.3%");
  assert.equal(formatPct(-5.25, "ru", 1, { signed: true }), "-5,3%");
  assert.equal(formatPct(-0.01, "ru"), "0,0%");
  assert.equal(formatPct(0, "ru", 1, { signed: true }), "0,0%");

});

// Guard: the live screens never build a percentage with toFixed by hand again.
const LIVE = ["src/components/v5", "src/components/unified", "src/components/charts", "src/hooks", "src/utils"];
const DEAD = new Set(["WeaknessSection.tsx", "WorkspaceChangesBlock.tsx", "WorkspaceComparisonBlock.tsx"]);
const files = (dir: string): string[] =>
  readdirSync(new URL(`../${dir}`, import.meta.url)).flatMap((f) => {
    const rel = join(dir, f);
    return statSync(new URL(`../${rel}`, import.meta.url)).isDirectory() ? files(rel) : [rel];
  });

test("no hand-made percentages on live screens", () => {
  for (const f of LIVE.flatMap(files)) {
    if (!/\.tsx?$/.test(f) || DEAD.has(f.split("/").pop()!) || f.endsWith("formatPct.ts")) continue;
    const src = readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
    assert.doesNotMatch(src, /toFixed\([^)]*\)(\.replace\([^)]*\))?\}\s?%/, f);
  }
});

test("step 3 scenario bars use formatPct, not whole-number rounding", () => {
  const src = readFileSync(new URL("../src/components/v5/StepComparisonView.tsx", import.meta.url), "utf8");
  const label = src.slice(src.indexOf('data-testid="scenario-pct"'), src.indexOf('data-testid="scenario-pct"') + 600);
  assert.match(label, /\{formatPct\(b, lang, 1\)\}<ArrowGlyph \/>\{formatPct\(c, lang, 1\)\}/);
  assert.doesNotMatch(src, /Math\.round\([^)]*\)\}%/);
});

test("unavailable values read 'н/д', never '0,0%', in three languages", () => {
  const na = { ru: "н/д", kk: "дерек жоқ", en: "n/a" } as const;
  for (const lang of ["ru", "kk", "en"] as const) {
    for (const v of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY]) {
      assert.equal(formatPct(v, lang), na[lang], `${lang}: ${v}`);
    }
    // A missing share must not turn into 0 on the way: null * 100 === 0 in JavaScript.
    for (const missing of [null, undefined, "", "abc", Number.NaN]) {
      assert.equal(formatPct(share(missing), lang, 2), na[lang], `${lang}: share(${String(missing)})`);
    }
    // A real zero is still a zero.
    assert.equal(formatPct(share(0), lang), lang === "en" ? "0.0%" : "0,0%");
  }
  assert.equal(share(0.3889), 38.89);
  assert.equal(share("0.5"), 50);
});

test("no percentage is computed as 'x * 100' or '(x ?? 0) * 100' inside formatPct on live screens", () => {
  for (const f of LIVE.flatMap(files)) {
    if (!/\.tsx?$/.test(f) || DEAD.has(f.split("/").pop()!) || f.endsWith("formatPct.ts")) continue;
    const src = readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
    assert.doesNotMatch(src, /formatPct\(\s*\(+[^,]*\*\s*100\s*\)/, f);
    assert.doesNotMatch(src, /formatPct\(\w+ \* 100/, f);
  }
});

test("step 3 'vs baseline under the shift': a missing gain reads unavailable via formatPct", () => {
  const src = readFileSync(new URL("../src/components/v5/StepComparisonView.tsx", import.meta.url), "utf8");
  assert.match(src, /formatPct\(share\(shiftGain\), lang, 1, \{ signed: true, unit: ` \$\{t\.focus\.ppUnit\}` \}\)/);
  assert.doesNotMatch(src, /shiftGain === null\s*\?\s*"—"/);
  const na = { ru: "н/д", kk: "дерек жоқ", en: "n/a" } as const;
  for (const lang of ["ru", "kk", "en"] as const) {
    assert.equal(formatPct(share(null), lang, 1, { signed: true, unit: " п. п." }), na[lang]);
  }
  assert.equal(formatPct(share(0.333), "ru", 1, { signed: true, unit: " п. п." }), "+33,3 п. п.");
  assert.equal(formatPct(share(-0.056), "en", 1, { signed: true, unit: " pp" }), "-5.6 pp");
});
