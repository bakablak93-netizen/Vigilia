// Run with: npm test
import { test } from "node:test";
import assert from "node:assert/strict";

import { candidateMark, recommendedCandidateKey } from "../src/utils/candidateMark.ts";

// Demo set (1000 operations, risk 20%, seed 42): the backend picks B, D is a regression.
const candidates = [
  { key: "A", validation_verdict: "improved" },
  { key: "B", validation_verdict: "mixed" },
  { key: "C", validation_verdict: "improved" },
  { key: "D", validation_verdict: "rejected_regression" },
];

test("backend recommends B, D regresses: B is recommended, D is rejected", () => {
  const run = { candidates, recommendedKey: "B", selectedKey: "B", verdict: "pending_validation" };
  assert.deepEqual(
    candidates.map((c) => candidateMark(c.key, run)),
    [null, "recommended", null, "rejected"]
  );
});

test("after the user validates D the mark stays on B, D stays rejected", () => {
  const run = { candidates, recommendedKey: "B", selectedKey: "D", verdict: "rejected_regression" };
  assert.equal(candidateMark("B", run), "recommended");
  assert.equal(candidateMark("D", run), "rejected");
});

test("a rejected candidate is never recommended, even if the backend picked it", () => {
  const run = { candidates, recommendedKey: "D", selectedKey: "D", verdict: "pending_validation" };
  assert.equal(candidateMark("D", run), "rejected");
  assert.ok(candidates.every((c) => candidateMark(c.key, run) !== "recommended"));
});

test("the validated candidate with a final regression verdict is rejected", () => {
  const cands = [{ key: "B", validation_verdict: "mixed" }];
  const run = { candidates: cands, recommendedKey: "B", selectedKey: "B", verdict: "rejected_regression" };
  assert.equal(candidateMark("B", run), "rejected");
});

test("old run without recommended key: selected key counts only before validation", () => {
  assert.equal(recommendedCandidateKey({ candidates, selectedKey: "B", verdict: "pending_validation" }), "B");
  assert.equal(recommendedCandidateKey({ candidates, selectedKey: "C", verdict: "improved" }), null);
});
