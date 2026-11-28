import { expect, test } from "vitest";
import { LANES, WAITING_LANES, isLaneSlug } from "./lanes";

test("the seven lanes in board order, with the two gates flagged", () => {
  expect(LANES.map((lane) => [lane.slug, lane.name, lane.gate])).toEqual([
    ["inbox", "Inbox", false],
    ["propose", "Propose", false],
    ["approve", "Approve", true],
    ["implement", "Implement", false],
    ["verify", "Verify", true],
    ["needs-input", "Needs input", false],
    ["archive", "Archive", false],
  ]);
});

test("every lane has a short navigator name", () => {
  expect(LANES.every((lane) => lane.short.length > 0)).toBe(true);
});

test("slugs are recognised exactly", () => {
  expect(isLaneSlug("needs-input")).toBe(true);
  expect(isLaneSlug("Propose")).toBe(false);
  expect(isLaneSlug(3)).toBe(false);
});

test("waiting lanes are the gates and Needs input", () => {
  expect(WAITING_LANES).toEqual(["approve", "verify", "needs-input"]);
});
