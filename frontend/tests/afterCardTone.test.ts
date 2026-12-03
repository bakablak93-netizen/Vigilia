// Run with: npm test  (Node's built-in test runner; TypeScript types are stripped by Node itself)
import { test } from "node:test";
import assert from "node:assert/strict";

import { afterCardTone } from "../src/utils/afterCardTone.ts";

test("improved with detection >= 50% is green", () => {
  assert.equal(afterCardTone("improved", 0.944, 0.167), "green");
  assert.equal(afterCardTone("improved", 0.5, 0.2), "green");
});

test("improved with detection < 50% is amber (black-box demo: 38.9%)", () => {
  assert.equal(afterCardTone("improved", 0.3889, 0.0), "amber");
  assert.equal(afterCardTone("improved", 0.4999, 0.1), "amber");
});

test("mixed is amber whatever the detection", () => {
  assert.equal(afterCardTone("mixed", 0.9, 0.5), "amber");
  assert.equal(afterCardTone("mixed", 0.2, 0.1), "amber");
});

test("rejected_regression is red", () => {
  assert.equal(afterCardTone("rejected_regression", 0.8, 0.5), "red");
  assert.equal(afterCardTone("rejected_regression", 0.056, 0.167), "red");
});

test("a drop in detection is red even without the regression verdict", () => {
  assert.equal(afterCardTone("improved", 0.6, 0.7), "red");
});

test("no improvement found is neutral", () => {
  assert.equal(afterCardTone("no_improvement_found", 0.083, 0.083), "neutral");
});

test("other or missing verdicts are never green", () => {
  for (const v of ["no_significant_improvement", "insufficient_evidence", "pending_validation", null, undefined]) {
    assert.equal(afterCardTone(v, 0.95, 0.5), "amber");
  }
});
