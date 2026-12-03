// Run with: npm test
// Step 1 shows its figures (auto-block %, amounts in KZT) at their final values from the first frame.
// A count-up component would put made-up intermediate numbers into the DOM, so it must not be used there.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../src/components/v5/StepDiagnosisView.tsx", import.meta.url), "utf8");

test("step 1 renders no count-up numbers", () => {
  assert.ok(!/<AnimatedNumber\b/.test(src), "AnimatedNumber is rendered in step 1");
  assert.ok(!/requestAnimationFrame|setInterval/.test(src), "step 1 animates values itself");
});

test("step 1 bars stay animated", () => {
  assert.match(src, /useGrowIn\(/);
  assert.match(src, /v-grow/);
});
