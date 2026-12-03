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
