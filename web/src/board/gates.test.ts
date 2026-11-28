import { describe, expect, test } from "vitest";
import { defaultWorkflow, documentReview, factory } from "../workflow/fixtures";
import { leavesGate } from "./gates";

describe("leavesGate", () => {
  test("is true out of the gate lanes of the workflow, except needs-input", () => {
    expect(
      ["approve", "verify", "needs-input", "inbox", "implement"].map((slug) =>
        leavesGate(defaultWorkflow, slug),
      ),
    ).toEqual([true, true, false, false, false]);
    expect(leavesGate(factory, "needs-input")).toBe(false);
    expect(leavesGate(factory, "approve")).toBe(true);
  });

  test("follows kinds, not names", () => {
    expect(leavesGate(documentReview, "awaiting-decision")).toBe(true);
    expect(leavesGate(documentReview, "open-for-comment")).toBe(false);
    expect(leavesGate(documentReview, "drafted")).toBe(false);
  });
});
