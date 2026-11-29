import { describe, expect, test } from "vitest";
import { defaultWorkflow, documentReview, factory } from "./fixtures";
import {
  actorKind,
  allowedTargets,
  explainDisallowedMove,
  lanesOfKind,
  laneNameIn,
  neighbourTarget,
} from "./rules";
import type { ActorKind } from "./types";

describe("allowedTargets", () => {
  test("every ordered pair of distinct default lanes is allowed to every kind of actor", () => {
    const slugs = defaultWorkflow.lanes.map((lane) => lane.slug);
    for (const kind of ["owner", "dispatcher", "agent"] as const satisfies ActorKind[]) {
      for (const from of slugs) {
        expect(allowedTargets(defaultWorkflow, from, null, kind)).toEqual(
          slugs.filter((slug) => slug !== from),
        );
      }
    }
  });

  test("document-review: Drafted, Revising and Awaiting decision for the owner", () => {
    expect(allowedTargets(documentReview, "drafted", null, "owner")).toEqual(["open-for-comment"]);
    expect(allowedTargets(documentReview, "revising", null, "owner")).toEqual([]);
    expect(allowedTargets(documentReview, "awaiting-decision", null, "owner")).toEqual([
      "open-for-comment",
      "revising",
      "decided",
    ]);
  });

  test("document-review: the dispatcher leaves Revising for Awaiting decision only", () => {
    expect(allowedTargets(documentReview, "revising", null, "dispatcher")).toEqual([
      "awaiting-decision",
    ]);
    expect(allowedTargets(documentReview, "drafted", null, "dispatcher")).toEqual([]);
  });

  test("document-review: Open for comment goes to Revising for owner and dispatcher", () => {
    expect(allowedTargets(documentReview, "open-for-comment", null, "owner")).toEqual(["revising"]);
    expect(allowedTargets(documentReview, "open-for-comment", null, "dispatcher")).toEqual([
      "revising",
    ]);
  });

  test("factory: Needs input allows backlog, inbox, propose, previous lane, and archive", () => {
    expect(allowedTargets(factory, "needs-input", "propose", "owner")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "archive",
    ]);
    expect(allowedTargets(factory, "needs-input", "implement", "owner")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "implement",
      "archive",
    ]);
    expect(allowedTargets(factory, "needs-input", null, "owner")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "archive",
    ]);
  });

  test("factory: Inbox, Backlog, and Archive", () => {
    expect(allowedTargets(factory, "inbox", null, "owner")).toEqual([
      "backlog",
      "propose",
      "archive",
    ]);
    expect(allowedTargets(factory, "backlog", null, "owner")).toEqual(["inbox", "archive"]);
    expect(allowedTargets(factory, "archive", null, "owner")).toEqual(["backlog", "inbox"]);
  });

  test("factory: Verify and Land transitions for owner and dispatcher", () => {
    expect(allowedTargets(factory, "verify", "implement", "owner")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "implement",
      "land",
      "archive",
    ]);
    expect(allowedTargets(factory, "land", "verify", "owner")).toEqual([
      "backlog",
      "inbox",
      "implement",
      "verify",
      "archive",
    ]);
    expect(allowedTargets(factory, "land", "verify", "dispatcher")).toEqual([
      "needs-input",
      "archive",
    ]);
    expect(allowedTargets(factory, "needs-input", "land", "owner")).toEqual([
      "backlog",
      "inbox",
      "propose",
      "land",
      "archive",
    ]);
  });

  test("factory: nothing for an agent, and wildcard targets match any unknown lane", () => {
    expect(allowedTargets(factory, "inbox", null, "agent")).toEqual([]);
    expect(allowedTargets(factory, "drafted", null, "owner")).toEqual([
      "backlog",
      "inbox",
      "archive",
    ]);
  });
});

describe("actorKind", () => {
  test("a listed name, a dispatcher, an unlisted name and another letter case", () => {
    expect(actorKind(documentReview, "owner")).toBe("owner");
    const asDispatcher = {
      ...documentReview,
      actors: { owner: ["desk"], dispatcher: ["owner"] },
    };
    expect(actorKind(asDispatcher, "owner")).toBe("dispatcher");
    expect(actorKind(asDispatcher, "desk")).toBe("owner");
    const unlisted = { ...documentReview, actors: { owner: ["desk"], dispatcher: [] } };
    expect(actorKind(unlisted, "owner")).toBe("agent");
    expect(actorKind(documentReview, "Owner")).toBe("agent");
  });
});

describe("neighbourTarget", () => {
  test("from Verify on factory: Land to the right, Implement to the left", () => {
    const allowed = allowedTargets(factory, "verify", "implement", "owner");
    expect(neighbourTarget(factory, allowed, "verify", 1)).toBe("land");
    expect(neighbourTarget(factory, allowed, "verify", -1)).toBe("implement");
  });

  test("from Land on factory: Archive to the right (skipping Needs input), Verify to the left", () => {
    const allowed = allowedTargets(factory, "land", "verify", "owner");
    expect(neighbourTarget(factory, allowed, "land", 1)).toBe("archive");
    expect(neighbourTarget(factory, allowed, "land", -1)).toBe("verify");
  });

  test("skips lanes that are not allowed, and finds nothing past the ends", () => {
    const allowed = allowedTargets(factory, "propose", "inbox", "owner");
    expect(neighbourTarget(factory, allowed, "propose", -1)).toBe("inbox");
    expect(neighbourTarget(factory, allowed, "propose", 1)).toBe("archive");
    expect(
      neighbourTarget(factory, allowedTargets(factory, "backlog", null, "owner"), "backlog", -1),
    ).toBeUndefined();
    expect(neighbourTarget(factory, [], "propose", 1)).toBeUndefined();
  });
});

describe("explainDisallowedMove", () => {
  test("returns null for same-lane or allowed moves", () => {
    expect(explainDisallowedMove(factory, "inbox", "inbox", null, "owner")).toBeNull();
    expect(explainDisallowedMove(factory, "inbox", "propose", null, "owner")).toBeNull();
    expect(
      explainDisallowedMove(factory, "needs-input", "implement", "implement", "owner"),
    ).toBeNull();
    expect(explainDisallowedMove(factory, "needs-input", "backlog", "propose", "owner")).toBeNull();
    expect(explainDisallowedMove(factory, "propose", "approve", null, "dispatcher")).toBeNull();
  });

  test("distinguishes wrong-actor from no-transition", () => {
    expect(explainDisallowedMove(factory, "propose", "approve", "inbox", "owner")).toEqual({
      from: "propose",
      to: "approve",
      actorKind: "owner",
      reason: { kind: "wrong-actor", allowedActors: ["dispatcher"] },
      allowed: ["backlog", "inbox", "archive"],
      otherActorsFromLane: ["dispatcher"],
    });
    expect(explainDisallowedMove(factory, "backlog", "propose", null, "owner")).toEqual({
      from: "backlog",
      to: "propose",
      actorKind: "owner",
      reason: { kind: "no-transition" },
      allowed: ["inbox", "archive"],
      otherActorsFromLane: [],
    });
  });

  test("includes @previous context when the lane has a @previous transition", () => {
    expect(explainDisallowedMove(factory, "needs-input", "implement", "propose", "owner")).toEqual({
      from: "needs-input",
      to: "implement",
      actorKind: "owner",
      reason: { kind: "no-transition", previousRule: { previousLane: "propose" } },
      allowed: ["backlog", "inbox", "propose", "archive"],
      otherActorsFromLane: [],
    });
    expect(explainDisallowedMove(factory, "needs-input", "implement", null, "owner")).toEqual({
      from: "needs-input",
      to: "implement",
      actorKind: "owner",
      reason: { kind: "no-transition", previousRule: { previousLane: null } },
      allowed: ["backlog", "inbox", "propose", "archive"],
      otherActorsFromLane: [],
    });
  });

  test("reports zero allowed targets and names other actors that can move out", () => {
    expect(
      explainDisallowedMove(documentReview, "revising", "decided", "open-for-comment", "owner"),
    ).toEqual({
      from: "revising",
      to: "decided",
      actorKind: "owner",
      reason: { kind: "no-transition" },
      allowed: [],
      otherActorsFromLane: ["dispatcher"],
    });
    expect(
      explainDisallowedMove(
        documentReview,
        "revising",
        "awaiting-decision",
        "open-for-comment",
        "owner",
      ),
    ).toEqual({
      from: "revising",
      to: "awaiting-decision",
      actorKind: "owner",
      reason: { kind: "wrong-actor", allowedActors: ["dispatcher"] },
      allowed: [],
      otherActorsFromLane: ["dispatcher"],
    });
    expect(explainDisallowedMove(documentReview, "decided", "drafted", null, "owner")).toEqual({
      from: "decided",
      to: "drafted",
      actorKind: "owner",
      reason: { kind: "no-transition" },
      allowed: [],
      otherActorsFromLane: [],
    });
  });
});

describe("lanesOfKind and laneNameIn", () => {
  test("lists the slugs of a kind", () => {
    expect([...lanesOfKind(factory, "gate")]).toEqual(["approve", "verify", "needs-input"]);
    expect([...lanesOfKind(documentReview, "done")]).toEqual(["decided"]);
    expect([...lanesOfKind(defaultWorkflow, "agent")]).toEqual(["propose", "implement"]);
  });

  test("names a lane, or nothing for a slug the workflow lacks", () => {
    expect(laneNameIn(documentReview, "open-for-comment")).toBe("Open for comment");
    expect(laneNameIn(documentReview, "inbox")).toBeUndefined();
  });
});
