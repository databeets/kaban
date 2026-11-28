import { describe, expect, test } from "vitest";
import { defaultWorkflow, documentReview, factory } from "./fixtures";
import { actorKind, allowedTargets, lanesOfKind, laneNameIn, neighbourTarget } from "./rules";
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

  test("factory: Needs input goes back to the previous lane, and to Archive", () => {
    expect(allowedTargets(factory, "needs-input", "propose", "owner")).toEqual([
      "propose",
      "archive",
    ]);
    expect(allowedTargets(factory, "needs-input", null, "owner")).toEqual(["archive"]);
  });

  test("factory: Inbox and Backlog", () => {
    expect(allowedTargets(factory, "inbox", null, "owner")).toEqual([
      "backlog",
      "propose",
      "archive",
    ]);
    expect(allowedTargets(factory, "backlog", null, "owner")).toEqual(["inbox", "archive"]);
  });

  test("factory: nothing for an agent, and a lane the workflow lacks has no target", () => {
    expect(allowedTargets(factory, "inbox", null, "agent")).toEqual([]);
    expect(allowedTargets(factory, "drafted", null, "owner")).toEqual(["archive"]);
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
  test("from Verify on factory: Archive to the right, Implement to the left", () => {
    const allowed = allowedTargets(factory, "verify", "implement", "owner");
    expect(neighbourTarget(factory, allowed, "verify", 1)).toBe("archive");
    expect(neighbourTarget(factory, allowed, "verify", -1)).toBe("implement");
  });

  test("skips lanes that are not allowed, and finds nothing past the ends", () => {
    const allowed = allowedTargets(factory, "propose", "inbox", "owner");
    expect(neighbourTarget(factory, allowed, "propose", -1)).toBeUndefined();
    expect(neighbourTarget(factory, allowed, "propose", 1)).toBe("archive");
    expect(neighbourTarget(factory, [], "propose", 1)).toBeUndefined();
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
