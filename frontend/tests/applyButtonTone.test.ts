// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";

import { applyButtonTone, isRejectedVerdict } from "../src/utils/candidateMark.ts";

// Demo set (1000 operations, risk 20%, seed 42): the backend picks B, D is a regression.
const candidates = [
  { key: "A", validation_verdict: "improved" },
  { key: "B", validation_verdict: "mixed" },
  { key: "C", validation_verdict: "improved" },
  { key: "D", validation_verdict: "rejected_regression" },
];
const pending = { candidates, recommendedKey: "B", selectedKey: "B", verdict: "pending_validation" };

test("picking the rejected candidate D turns the apply button to caution, not green", () => {
  assert.equal(applyButtonTone("D", pending), "caution");
});

test("candidates that are not rejected keep the green button", () => {
  for (const key of ["A", "B", "C"]) assert.equal(applyButtonTone(key, pending), "go", key);
});

test("after D was validated with a regression verdict it stays caution; B goes back to green", () => {
  const run = { candidates, recommendedKey: "B", selectedKey: "D", verdict: "rejected_regression" };
  assert.equal(applyButtonTone("D", run), "caution");
  assert.equal(applyButtonTone("B", run), "go");
});

test("the validated candidate is caution when the final verdict rejects it, even if its own verdict did not", () => {
  const cands = [{ key: "T1", validation_verdict: "mixed" }];
  const run = { candidates: cands, recommendedKey: "T1", selectedKey: "T1", verdict: "rejected_regression" };
  assert.equal(applyButtonTone("T1", run), "caution");
});

test("any rejected_* verdict counts as rejected; mixed and no_improvement_found do not", () => {
  assert.equal(isRejectedVerdict("rejected_regression"), true);
  assert.equal(isRejectedVerdict("rejected_guardrail"), true);
  for (const v of ["improved", "mixed", "no_improvement_found", "pending_validation", null, undefined]) {
    assert.equal(isRejectedVerdict(v), false, String(v));
  }
  const cands = [{ key: "X", validation_verdict: "rejected_guardrail" }];
  assert.equal(applyButtonTone("X", { candidates: cands, verdict: "pending_validation" }), "caution");
});

test("no candidate picked: nothing to warn about", () => {
  assert.equal(applyButtonTone(null, pending), "go");
  assert.equal(applyButtonTone("", pending), "go");
});
