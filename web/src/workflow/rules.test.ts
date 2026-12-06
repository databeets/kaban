import { describe, expect, test } from "vitest";
import { defaultWorkflow, documentReview, factory, variant } from "./fixtures";
import {
  actorKind,
  allowedTargets,
  explainDisallowedMove,
  lanesOfKind,
  laneNameIn,
  neighbourTarget,
} from "./rules";
import type { ActorKind } from "./types";

const slugsOf = (workflow: typeof factory) => workflow.lanes.map((lane) => lane.slug);

describe("allowedTargets", () => {
  test("every ordered pair of distinct default lanes is allowed to every kind of actor", () => {
    const slugs = slugsOf(defaultWorkflow);
    for (const kind of ["owner", "dispatcher", "agent"] as const satisfies ActorKind[]) {
      for (const from of slugs) {
        expect(allowedTargets(defaultWorkflow, from, null, kind)).toEqual(
          slugs.filter((slug) => slug !== from),
        );
      }
    }
  });

  test("the owner can move between any two distinct lanes on document-review and factory", () => {
    const docSlugs = slugsOf(documentReview);
    for (const from of docSlugs) {
      expect(allowedTargets(documentReview, from, null, "owner")).toEqual(
        docSlugs.filter((slug) => slug !== from),
      );
    }
    const factorySlugs = slugsOf(factory);
    for (const from of factorySlugs) {
      expect(allowedTargets(factory, from, null, "owner")).toEqual(
        factorySlugs.filter((slug) => slug !== from),
      );
    }
  });

  test("document-review: the dispatcher leaves Revising for Awaiting decision and Open for comment for Revising", () => {
    expect(allowedTargets(documentReview, "revising", null, "dispatcher")).toEqual([
      "awaiting-decision",
    ]);
    expect(allowedTargets(documentReview, "open-for-comment", null, "dispatcher")).toEqual([
      "revising",
    ]);
    expect(allowedTargets(documentReview, "drafted", null, "dispatcher")).toEqual([]);
  });

  test("factory: Verify, Land, and Needs input transitions for owner, dispatcher, and agent", () => {
    expect(allowedTargets(factory, "verify", "implement", "dispatcher")).toEqual([]);
    expect(allowedTargets(factory, "land", "verify", "dispatcher")).toEqual([
      "needs-input",
      "archive",
    ]);
    expect(allowedTargets(factory, "propose", null, "dispatcher")).toEqual([
      "approve",
      "needs-input",
    ]);
    expect(allowedTargets(factory, "inbox", null, "agent")).toEqual([]);
    expect(allowedTargets(factory, "drafted", null, "owner")).toEqual([]);
  });

  test("outcomes imply dispatcher moves even with no transitions", () => {
    const minimal = variant(factory, (copy) => {
      copy.transitions = [];
    });
    expect(allowedTargets(minimal, "propose", null, "owner")).toEqual(
      slugsOf(minimal).filter((slug) => slug !== "propose"),
    );
    expect(allowedTargets(minimal, "propose", null, "dispatcher")).toEqual([
      "approve",
      "needs-input",
    ]);
    expect(allowedTargets(minimal, "implement", null, "dispatcher")).toEqual([
      "verify",
      "needs-input",
    ]);
    expect(allowedTargets(minimal, "inbox", null, "dispatcher")).toEqual([]);
    expect(allowedTargets(minimal, "propose", null, "agent")).toEqual([]);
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
  test("from Verify and Land on factory: owner moves to adjacent lanes in order", () => {
    const verifyAllowed = allowedTargets(factory, "verify", "implement", "owner");
    expect(neighbourTarget(factory, verifyAllowed, "verify", 1)).toBe("land");
    expect(neighbourTarget(factory, verifyAllowed, "verify", -1)).toBe("implement");
    const landAllowed = allowedTargets(factory, "land", "verify", "owner");
    expect(neighbourTarget(factory, landAllowed, "land", 1)).toBe("needs-input");
    expect(neighbourTarget(factory, landAllowed, "land", -1)).toBe("verify");
  });

  test("skips lanes that are not allowed, and finds nothing past the ends", () => {
    const dispatcherFromLand = allowedTargets(factory, "land", "verify", "dispatcher");
    expect(neighbourTarget(factory, dispatcherFromLand, "land", 1)).toBe("needs-input");
    expect(neighbourTarget(factory, dispatcherFromLand, "land", -1)).toBeUndefined();
    const dispatcherFromApprove = allowedTargets(factory, "approve", null, "dispatcher");
    expect(neighbourTarget(factory, dispatcherFromApprove, "approve", 1)).toBeUndefined();
    expect(
      neighbourTarget(factory, allowedTargets(factory, "backlog", null, "owner"), "backlog", -1),
    ).toBeUndefined();
    expect(neighbourTarget(factory, [], "propose", 1)).toBeUndefined();
  });
});

describe("explainDisallowedMove", () => {
  test("returns null for same-lane or allowed moves, including any owner move and implied outcomes", () => {
    expect(explainDisallowedMove(factory, "inbox", "inbox", null, "owner")).toBeNull();
    expect(explainDisallowedMove(factory, "inbox", "propose", null, "owner")).toBeNull();
    expect(explainDisallowedMove(factory, "propose", "approve", "inbox", "owner")).toBeNull();
    expect(explainDisallowedMove(documentReview, "revising", "decided", null, "owner")).toBeNull();
    expect(explainDisallowedMove(factory, "propose", "approve", null, "dispatcher")).toBeNull();
    const outcomesOnly = variant(factory, (copy) => {
      copy.transitions = [];
    });
    expect(
      explainDisallowedMove(outcomesOnly, "propose", "approve", null, "dispatcher"),
    ).toBeNull();
    expect(
      explainDisallowedMove(outcomesOnly, "propose", "needs-input", null, "dispatcher"),
    ).toBeNull();
  });

  test("distinguishes wrong-actor from no-transition for non-owner actors", () => {
    expect(explainDisallowedMove(factory, "propose", "approve", "inbox", "agent")).toEqual({
      from: "propose",
      to: "approve",
      actorKind: "agent",
      reason: { kind: "wrong-actor", allowedActors: ["owner", "dispatcher"] },
      allowed: [],
      otherActorsFromLane: ["owner", "dispatcher"],
    });
    expect(explainDisallowedMove(factory, "backlog", "propose", null, "dispatcher")).toEqual({
      from: "backlog",
      to: "propose",
      actorKind: "dispatcher",
      reason: { kind: "no-transition" },
      allowed: [],
      otherActorsFromLane: ["owner"],
    });
  });

  test("outcomes imply wrong-actor for agents when transitions are omitted", () => {
    const outcomesOnly = variant(factory, (copy) => {
      copy.transitions = [];
    });
    expect(explainDisallowedMove(outcomesOnly, "propose", "approve", null, "agent")).toEqual({
      from: "propose",
      to: "approve",
      actorKind: "agent",
      reason: { kind: "wrong-actor", allowedActors: ["owner", "dispatcher"] },
      allowed: [],
      otherActorsFromLane: ["owner", "dispatcher"],
    });
  });

  test("includes @previous context when the lane has a @previous transition for that actor kind", () => {
    const withDispatcherReturn = variant(factory, (copy) => {
      copy.transitions = [
        { from: "needs-input", to: "propose", by: ["dispatcher"] },
        { from: "needs-input", to: "@previous", by: ["dispatcher"] },
      ];
    });
    expect(
      explainDisallowedMove(
        withDispatcherReturn,
        "needs-input",
        "implement",
        "propose",
        "dispatcher",
      ),
    ).toEqual({
      from: "needs-input",
      to: "implement",
      actorKind: "dispatcher",
      reason: { kind: "no-transition", previousRule: { previousLane: "propose" } },
      allowed: ["propose"],
      otherActorsFromLane: ["owner"],
    });
    expect(
      explainDisallowedMove(withDispatcherReturn, "needs-input", "implement", null, "dispatcher"),
    ).toEqual({
      from: "needs-input",
      to: "implement",
      actorKind: "dispatcher",
      reason: { kind: "no-transition", previousRule: { previousLane: null } },
      allowed: ["propose"],
      otherActorsFromLane: ["owner"],
    });
  });

  test("reports zero allowed targets and names other actors that can move out", () => {
    expect(
      explainDisallowedMove(documentReview, "revising", "decided", "open-for-comment", "agent"),
    ).toEqual({
      from: "revising",
      to: "decided",
      actorKind: "agent",
      reason: { kind: "no-transition" },
      allowed: [],
      otherActorsFromLane: ["owner", "dispatcher"],
    });
    expect(
      explainDisallowedMove(
        documentReview,
        "revising",
        "awaiting-decision",
        "open-for-comment",
        "agent",
      ),
    ).toEqual({
      from: "revising",
      to: "awaiting-decision",
      actorKind: "agent",
      reason: { kind: "wrong-actor", allowedActors: ["owner", "dispatcher"] },
      allowed: [],
      otherActorsFromLane: ["owner", "dispatcher"],
    });
    expect(explainDisallowedMove(documentReview, "decided", "drafted", null, "agent")).toEqual({
      from: "decided",
      to: "drafted",
      actorKind: "agent",
      reason: { kind: "no-transition" },
      allowed: [],
      otherActorsFromLane: ["owner"],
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
