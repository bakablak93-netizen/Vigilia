// Run with: npm test
// Shadow mode screen: running counters (same rule as the backend), verdict colour, unfinished = n/a.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { shadowTexts } from "../src/i18n/shadow.ts";
import { opsPerTick, recentDisagreements, shadowVerdictTone, summarizeOps, type ShadowOp } from "../src/utils/shadow.ts";

const kindOf = (o: string, n: string) =>
  o === n ? "same" : n === "block" ? "new_block_old_pass" : o === "block" ? "new_pass_old_block" : "review_diff";
const op = (n: number, o: string, nw: string, amount: number, fraud: boolean) =>
  ({ n, code: `T${n}`, timestamp: "", amount, channel: "", type: "", old: { route: o, score: 0 }, new: { route: nw, score: 0 },
     kind: kindOf(o, nw), fraud }) as ShadowOp;

// The same hand-made example as backend tests/test_shadow_mode.py.
const OPS = [
  op(1, "allow", "allow", 100, false),
  op(2, "block", "block", 900, true),
  op(3, "allow", "block", 500, true),
  op(4, "review", "block", 300, false),
  op(5, "block", "allow", 700, true),
  op(6, "block", "review", 200, false),
  op(7, "allow", "review", 50, false),
  op(8, "review", "allow", 80, true),
];

test("running counters match the backend on the hand-made example", () => {
  const s = summarizeOps(OPS);
  assert.deepEqual([s.operations, s.same, s.disagreements, s.fraud_operations], [8, 2, 6, 4]);
  assert.deepEqual(s.kinds.new_block_old_pass, { count: 2, amount: 800, fraud_count: 1, fraud_amount: 500, legit_count: 1, legit_amount: 300 });
  assert.deepEqual(s.kinds.new_pass_old_block, { count: 2, amount: 900, fraud_count: 1, fraud_amount: 700, legit_count: 1, legit_amount: 200 });
  assert.deepEqual(s.kinds.review_diff, { count: 2, amount: 130, fraud_count: 1, fraud_amount: 80, legit_count: 1, legit_amount: 50 });
  // Partial stream: only what was played so far.
  assert.equal(summarizeOps(OPS.slice(0, 3)).kinds.new_block_old_pass.count, 1);
  assert.deepEqual(recentDisagreements(OPS, 5, 2).map((o) => o.n), [5, 4]);
});

test("verdict colour: green only for 'enable' with detection >= 50%, never for the others", () => {
  assert.equal(shadowVerdictTone("enable", 0.92), "green");
  assert.equal(shadowVerdictTone("enable", 0.4), "amber");
  assert.equal(shadowVerdictTone("enable", null), "amber");
  assert.equal(shadowVerdictTone("enable_with_review", 0.95), "amber");
  assert.equal(shadowVerdictTone("do_not_enable", 0.95), "red");
});

test("speed control and the page rules: unfinished stream shows n/a, reduced motion jumps to the result", () => {
  assert.equal(opsPerTick(10), 1);
  assert.equal(opsPerTick(50), 5);
  assert.equal(opsPerTick(200), 20);
  const page = readFileSync(new URL("../src/pages/ShadowModePage.tsx", import.meta.url), "utf8");
  assert.match(page, /\{done && \(\s*<span[^>]*data-testid="verdict"/);
  assert.match(page, /if \(prefersReducedMotion\(\)\) setPlayed\(total\)|setPlayed\(r\.decisions\?\.length \?\? 0\)/);
  assert.match(page, /onClick=\{\(\) => setPlayed\(total\)\}/);
  for (const lang of ["ru", "kk", "en"] as const) {
    assert.match(shadowTexts[lang].resultPending, /\{na\}/);
  }
  assert.equal(shadowTexts.ru.na, "н/д");
  assert.equal(shadowTexts.kk.na, "дерек жоқ");
  assert.equal(shadowTexts.en.na, "n/a");
});

test("texts: same keys in RU/KZ/EN; the stream label names the dataset and says it is not the tuning data", () => {
  const keys = (o: object) => JSON.stringify(Object.keys(o).sort());
  assert.equal(keys(shadowTexts.kk), keys(shadowTexts.ru));
  assert.equal(keys(shadowTexts.en), keys(shadowTexts.ru));
  assert.match(shadowTexts.ru.stream, /seed \{seed\} · \{ops\} операций · \{fraud\} мошеннических/);
  assert.match(shadowTexts.ru.streamNote, /Не контрольный срез и не данные подбора/);
  assert.match(shadowTexts.ru.ruleText, /«Не включать»/);
});

test("the backend report uses the same strings as the screen (backend/app/services/shadow_texts.json)", () => {
  const copy = JSON.parse(
    readFileSync(new URL("../../backend/app/services/shadow_texts.json", import.meta.url), "utf8"),
  ) as Record<string, Record<string, unknown>>;
  for (const lang of ["ru", "kk", "en"] as const) {
    for (const [k, v] of Object.entries(copy[lang])) {
      assert.deepEqual(v, (shadowTexts[lang] as Record<string, unknown>)[k], `${lang}.${k}`);
    }
  }
});
