// Run with: npm test
// Arms race screen: CLAUDE.md rule 3 (no result better than real), thin heatmap cells, lifetime wording.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { armsRaceTexts } from "../src/i18n/armsRace.ts";
import { attackSummary, heatCellLook, lifetimeText, roundTone } from "../src/utils/armsRace.ts";

const ver = (recall: number) =>
  ({ control: { after: { recall } } }) as never;

test("a lost round is red, a closed round is green only with detection >= 50%, no bypass is never green", () => {
  assert.equal(roundTone({ outcome: "lost", defense: null }), "red");
  assert.equal(roundTone({ outcome: "lost", defense: { accepted: false, verification: ver(0.9) } as never }), "red");
  assert.equal(roundTone({ outcome: "defended", defense: { verification: ver(0.944) } as never }), "green");
  assert.equal(roundTone({ outcome: "defended", defense: { verification: ver(0.389) } as never }), "amber");
  assert.equal(roundTone({ outcome: "defended", defense: { verification: null } as never }), "amber");
  assert.equal(roundTone({ outcome: "no_bypass_found", defense: null }), "neutral");
});

test("a heatmap cell with too few attempts is not coloured, whatever its raw share", () => {
  assert.deepEqual(heatCellLook({ share: null, low_data: true }), { kind: "lowData", strength: 0 });
  assert.deepEqual(heatCellLook({ share: 1, low_data: true }), { kind: "lowData", strength: 0 });
  assert.deepEqual(heatCellLook({ share: 0, low_data: false }), { kind: "zero", strength: 0 });
  const hot = heatCellLook({ share: 0.5, low_data: false });
  assert.equal(hot.kind, "heat");
  assert.ok(hot.strength > heatCellLook({ share: 0.1, low_data: false }).strength);
  // The page paints only "heat" cells; "too little data" gets the hatched class and its own label.
  const page = readFileSync(new URL("../src/pages/ArmsRacePage.tsx", import.meta.url), "utf8");
  assert.match(page, /look\.kind === "heat" \? \{ backgroundColor/);
  assert.match(page, /look\.kind === "lowData" \? s\.lowData/);
});

test("fix lifetime: a lower bound when the race stopped first, never infinity", () => {
  for (const lang of ["ru", "kk", "en"] as const) {
    const s = armsRaceTexts[lang];
    const censored = lifetimeText(
      { fix_round: 2, held_rounds: 2, censored: true, broken_in_round: null, broken_at_attempt: null },
      s
    );
    assert.match(censored, /≥ 2/);
    assert.doesNotMatch(censored, /∞/);
    const broken = lifetimeText(
      { fix_round: 1, held_rounds: 0, censored: false, broken_in_round: 2, broken_at_attempt: 1 },
      s
    );
    assert.match(broken, /0/);
    assert.doesNotMatch(broken, /≥/);
  }
  assert.equal(
    lifetimeText(
      { fix_round: 1, held_rounds: 1, censored: false, broken_in_round: 3, broken_at_attempt: 23 },
      armsRaceTexts.ru
    ),
    "продержалась раундов: 1 · сломана в раунде 3 на попытке 23"
  );
});

test("texts: same keys in RU/KZ/EN, unavailable is н/д / дерек жоқ / n/a, no claims of invulnerability", () => {
  const keys = (o: object) => JSON.stringify(Object.keys(o).sort());
  assert.equal(keys(armsRaceTexts.kk), keys(armsRaceTexts.ru));
  assert.equal(keys(armsRaceTexts.en), keys(armsRaceTexts.ru));
  assert.equal(armsRaceTexts.ru.na, "н/д");
  assert.equal(armsRaceTexts.kk.na, "дерек жоқ");
  assert.equal(armsRaceTexts.en.na, "n/a");
  const all = JSON.stringify(armsRaceTexts).toLowerCase();
  for (const bad of ["неуязв", "защищено полностью", "invulnerable", "fully protected", "осал емес"]) {
    assert.ok(!all.includes(bad), bad);
  }
  assert.match(armsRaceTexts.ru.notFound, /обход не найден за \{budget\} попыток/);
});

test("attack summary is built from the generator parameters, decimal comma in RU", () => {
  const p = {
    n_ops: 5, amount_mult: 2.8, total_mult: 14, spacing_min: 90, night: false, channel: "web_banking",
    tx_type: "bill_payment", same_recipient: false, device_changed: true, geo_changed: false,
    minutes_since_device_change: 45, amount_jitter_pct: 10,
  };
  const s = armsRaceTexts.ru;
  assert.equal(
    attackSummary(p, "ru", s.p, (c) => s.bins[c] ?? c),
    "5 оп. × 2,8× макс. · каждые 90 мин · день · веб-банк · новое устройство 45 мин"
  );
});

test("only motion on the screen is rounds appearing, and it is off for prefers-reduced-motion", () => {
  const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
  const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
  assert.match(css, /\.ar-round-in\s*\{\s*animation:\s*arRoundIn\s+\d+ms/);
  assert.match(reduced.slice(0, reduced.indexOf("}\n}")), /\.ar-round-in/);
});

test("step 3 offers the arms race only for VIGILIA rules and does not change the main flow", () => {
  const src = readFileSync(new URL("../src/components/v5/StepComparisonView.tsx", import.meta.url), "utf8");
  assert.match(src, /evolutionRun\?\.final_candidate_experiment_id && \(\s*\/\/[^\n]*\n\s*<NextChecksMenu evolutionRunId=\{evolutionRun\.id\} \/>/);
  const menu = readFileSync(new URL("../src/components/v5/NextChecksMenu.tsx", import.meta.url), "utf8");
  assert.match(menu, /navigate\(`\/arms-race\?evo=\$\{evolutionRunId\}`\)/);
  const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
  assert.match(app, /<Route path="\/arms-race" element=\{<ArmsRacePage \/>\} \/>/);
});
