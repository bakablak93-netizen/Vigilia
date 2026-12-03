// Run with: npm test
// Demo motion lives in src/index.css. These checks keep it short and switched off for prefers-reduced-motion.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
const reducedBlock = (() => {
  const start = css.indexOf("@media (prefers-reduced-motion: reduce)");
  assert.ok(start >= 0, "reduced-motion block is missing");
  let depth = 0;
  for (let i = css.indexOf("{", start); i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(start, i + 1);
  }
  throw new Error("unbalanced reduced-motion block");
})();
const rule = (selector: string) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
  assert.ok(m, `${selector} rule is missing`);
  return m[2];
};

test("step switch 1 -> 2 -> 3 is a 200-300 ms fade/slide", () => {
  const ms = Number(rule(".v5-step-enter").match(/animation:\s*\w+\s+(\d+)ms/)?.[1]);
  assert.ok(ms >= 200 && ms <= 300, `duration ${ms} ms`);
});

test("step switch is off for prefers-reduced-motion", () => {
  assert.match(reducedBlock, /\.v5-step-enter/);
});

import { grownWidth } from "../src/utils/barGrow.ts";

test("bars grow to exactly the real value and start from 0", () => {
  assert.equal(grownWidth(38.888888, true), "38.888888%");
  assert.equal(grownWidth(38.888888, false), "0%");
  assert.equal(grownWidth(0, true), "0%");
  assert.equal(grownWidth(120, true), "100%");
  assert.equal(grownWidth(-5, true), "0%");
  assert.equal(grownWidth(Number.NaN, true), "0%");
});

test("bar fill is a width transition and is off for prefers-reduced-motion", () => {
  assert.match(rule(".v-grow"), /transition:\s*width\s+\d+ms/);
  assert.match(reducedBlock, /\.v-grow/);
});

test("radar polygon appears from the centre, ends at its real shape, and is off for reduced motion", () => {
  const r = rule(".v-radar-in");
  const ms = Number(r.match(/animation:\s*\w+\s+(\d+)ms/)?.[1]);
  assert.ok(ms > 0 && ms <= 600, `duration ${ms} ms`);
  assert.match(css, /@keyframes vRadarIn\s*\{[\s\S]*?to\s*\{\s*opacity:\s*1;\s*transform:\s*scale\(1\);/);
  assert.match(reducedBlock, /\.v-radar-in/);
});
