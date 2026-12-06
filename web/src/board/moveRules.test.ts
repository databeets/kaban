import { describe, expect, test } from "vitest";
import { createClient } from "../api/client";
import type { Card } from "../api/types";
import { makeCard } from "../test/factory";
import { defaultWorkflow, documentReview, factory } from "../workflow/fixtures";
import { asksFirst, movedText, moveOutcome, moveTargets } from "./moves";

const advice = () => "Open Kaban at http://127.0.0.1:4000.";
const card: Card = makeCard({ id: "task-0001", lane: "approve", revision: 3 });

describe("moveTargets", () => {
  test("for the owner on the factory and document-review boards, every other lane in workflow order", () => {
    expect(moveTargets(factory, "approve", "propose")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "implement",
      "verify",
      "land",
      "needs-input",
      "archive",
    ]);
    expect(moveTargets(documentReview, "awaiting-decision", "open-for-comment")).toEqual([
      "drafted",
      "open-for-comment",
      "revising",
      "decided",
    ]);
  });

  test("for a dispatcher, respects transitions, outcomes, and previous_lane", () => {
    const asDispatcher = {
      ...factory,
      actors: { owner: ["desk"], dispatcher: ["owner"] },
      transitions: [
        ...factory.transitions,
        { from: "needs-input", to: "@previous", by: ["dispatcher"] },
      ],
    };
    expect(moveTargets(asDispatcher, "propose", null)).toEqual(["approve", "needs-input"]);
    expect(moveTargets(asDispatcher, "needs-input", "implement")).toEqual(["implement"]);
    expect(moveTargets(asDispatcher, "needs-input", "propose")).toEqual(["propose"]);
  });

  test("a lane the workflow does not have offers nothing", () => {
    expect(moveTargets(defaultWorkflow, "nowhere", null)).toEqual([]);
  });
});

test("leaving a gate asks first, except leaving Needs input", () => {
  expect(asksFirst(factory, "approve")).toBe(true);
  expect(asksFirst(factory, "verify")).toBe(true);
  expect(asksFirst(factory, "needs-input")).toBe(false);
  expect(asksFirst(factory, "propose")).toBe(false);
});

test("the announcement names the card and isolates the lane's name", () => {
  expect(movedText("task-0001", "Implement")).toBe("task-0001 moved to \u2068Implement\u2069");
});

describe("moveOutcome", () => {
  test("a move with a revision sends it, and its success carries the moved card", async () => {
    const calls: { path: string; body: unknown }[] = [];
    const client = createClient((path, init) => {
      calls.push({ path, body: JSON.parse(init.body as string) });
      return Promise.resolve(
        new Response(JSON.stringify({ ...card, lane: "implement", revision: 4 }), { status: 200 }),
      );
    });
    const result = await client.moveCard("build", "task-0001", "implement", 3);
    expect(calls).toEqual([
      {
        path: "/api/v1/boards/build/cards/task-0001/move",
        body: { lane: "implement", actor: "owner", revision: 3 },
      },
    ]);
    const outcome = moveOutcome("task-0001", result, advice);
    expect(outcome.ok && outcome.card.lane).toBe("implement");
  });

  test("a refused 409 names the card and the server's text, and asks for both re-reads", () => {
    expect(
      moveOutcome(
        "task-0001",
        { ok: false, kind: "refused", status: 409, error: "not the revision sent" },
        advice,
      ),
    ).toEqual({
      ok: false,
      notice: "task-0001 was not moved: not the revision sent",
      rereadCards: true,
      rereadWorkflow: true,
    });
  });

  test("a 403 adds the address advice and asks for the workflow; a 421 only the advice", () => {
    const forbidden = moveOutcome(
      "task-0001",
      { ok: false, kind: "address", status: 403, error: "forbidden" },
      advice,
    );
    expect(forbidden).toMatchObject({ rereadWorkflow: true, rereadCards: true });
    expect(!forbidden.ok && forbidden.notice).toContain("Open Kaban at");
    const misdirected = moveOutcome(
      "task-0001",
      { ok: false, kind: "address", status: 421, error: "" },
      advice,
    );
    expect(misdirected).toMatchObject({ rereadWorkflow: false });
  });

  test("an unreachable server (a 502) re-reads nothing", async () => {
    const client = createClient(() => Promise.resolve(new Response("", { status: 502 })));
    const result = await client.moveCard("build", "task-0001", "implement", 3);
    expect(moveOutcome("task-0001", result, advice)).toEqual({
      ok: false,
      notice: "task-0001 was not moved: Could not reach the Kaban server",
      rereadCards: false,
      rereadWorkflow: false,
    });
  });

  test("a 400 re-reads the cards but not the workflow", () => {
    expect(
      moveOutcome(
        "task-0001",
        { ok: false, kind: "refused", status: 400, error: "lane: invalid" },
        advice,
      ),
    ).toMatchObject({ rereadCards: true, rereadWorkflow: false });
  });
});
