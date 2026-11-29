import { describe, expect, test } from "vitest";
import { defaultWorkflow, documentReview } from "./fixtures";
import { decisionName, decisionText, wordingFor } from "./wording";

describe("wordingFor", () => {
  test("the eight default lanes keep their texts", () => {
    const by = Object.fromEntries(
      defaultWorkflow.lanes.map((lane) => [lane.slug, wordingFor(lane)]),
    );
    expect(by["backlog"]).toMatchObject({
      sub: "Parked for later, not yet queued",
      emptyTitle: "Backlog is empty",
      emptyHint: "Move cards here to park them for later.",
      short: "Backlog",
      tone: "plain",
    });
    expect(by["inbox"]).toMatchObject({
      sub: "New signals, not yet triaged",
      emptyTitle: "Inbox is clear",
      emptyHint: "Signals from chat, pull requests and incidents land here.",
      short: "Inbox",
      tone: "plain",
    });
    expect(by["propose"]?.emptyTitle).toBe("No proposals in progress");
    expect(by["approve"]).toMatchObject({
      tag: "Your gate",
      tone: "gate",
      sub: "You approve or send back",
    });
    expect(by["implement"]).toMatchObject({
      sub: "Agents build",
      emptyTitle: "Nothing being built",
    });
    expect(by["verify"]).toMatchObject({ tag: "Your gate", emptyTitle: "Nothing to verify" });
    expect(by["needs-input"]).toMatchObject({
      tag: "Your answer",
      tone: "ask",
      short: "Input",
      emptyTitle: "No agent is waiting on you",
    });
    expect(by["archive"]).toMatchObject({ tone: "done", emptyTitle: "Archive is empty" });
  });

  test("every document-review lane gets generic wording", () => {
    for (const lane of documentReview.lanes) {
      const wording = wordingFor(lane);
      expect(wording.emptyTitle).toBe(`${lane.name} is empty`);
      expect(wording.sub).toBe("");
      expect(wording.short).toBe(lane.name);
    }
    const gate = documentReview.lanes.find((lane) => lane.kind === "gate");
    expect(gate === undefined ? undefined : wordingFor(gate)).toMatchObject({
      tag: "Your gate",
      tone: "gate",
    });
    const done = documentReview.lanes.find((lane) => lane.kind === "done");
    expect(done === undefined ? undefined : wordingFor(done).tone).toBe("done");
    const waiting = documentReview.lanes.find((lane) => lane.kind === "waiting");
    expect(waiting === undefined ? undefined : wordingFor(waiting).tag).toBeUndefined();
  });

  test("a known slug with another kind gets generic wording", () => {
    const wording = wordingFor({ slug: "verify", name: "Verify", kind: "queue" });
    expect(wording).toMatchObject({
      emptyTitle: "Verify is empty",
      sub: "",
      short: "Verify",
      tone: "plain",
    });
    expect(wording.tag).toBeUndefined();
  });
});

describe("decisions out of a gate", () => {
  const plain = (slug: string) => slug.charAt(0).toUpperCase() + slug.slice(1);

  test("the names stay tied to approve and verify", () => {
    expect(
      ["implement", "propose", "inbox", "backlog", "archive", "verify"].map((to) =>
        decisionName("approve", to),
      ),
    ).toEqual(["Approve", "Send back", "Send back", "Park", "Drop", "Move"]);
    expect(
      ["land", "archive", "implement", "propose", "inbox", "backlog", "needs-input"].map((to) =>
        decisionName("verify", to),
      ),
    ).toEqual(["Land", "Accept", "Reject", "Send back", "Send back", "Park", "Move"]);
    expect(decisionName("awaiting-decision", "decided")).toBe("Move");
  });

  test("any other gate says where the card goes, and what a blocked card waits for", () => {
    const from = { slug: "awaiting-decision", name: "Awaiting decision" };
    const to = { slug: "revising", name: "Revising", kind: "agent" as const };
    expect(decisionText(from, to, [], plain)).toBe("Leaves Awaiting decision for Revising.");
    expect(decisionText(from, to, ["0001", "0002"], plain)).toBe(
      "Leaves Awaiting decision for Revising. It waits in Blocked in Revising until 0001 and 0002 reach a done lane.",
    );
  });

  test("today's sentences stay for approve and verify", () => {
    const approve = { slug: "approve", name: "Approve" };
    const implement = { slug: "implement", name: "Implement", kind: "agent" as const };
    expect(decisionText(approve, implement, ["0001"], plain)).toBe(
      "Approving starts the build: an agent picks the card up in Implement. It waits in Blocked until 0001 reach Archive.",
    );
    const verify = { slug: "verify", name: "Verify" };
    expect(decisionText(verify, { slug: "land", name: "Land", kind: "agent" }, [], plain)).toBe(
      "Approving starts landing: an agent picks the card up in Land.",
    );
    expect(
      decisionText(verify, { slug: "land", name: "Land", kind: "agent" }, ["0001"], plain),
    ).toBe(
      "Approving starts landing: an agent picks the card up in Land. It waits in Blocked until 0001 reach Archive.",
    );
    expect(
      decisionText(verify, { slug: "archive", name: "Archive", kind: "done" }, [], plain),
    ).toBe("Accepting marks the work as done and moves it to Archive.");
  });
});

describe("the sentences use the workflow's names for the lanes they speak of", () => {
  const names: Record<string, string> = {
    backlog: "Later",
    implement: "Build",
    propose: "Plan",
    inbox: "Intake",
    land: "Ship",
    archive: "Shelf",
  };
  const nameOf = (slug: string) => names[slug] ?? slug;
  const approve = { slug: "approve", name: "Approve" };
  const verify = { slug: "verify", name: "Verify" };
  const lane = (slug: string, kind: "queue" | "agent" | "done") => ({
    slug,
    name: nameOf(slug),
    kind,
  });

  test("out of Approve", () => {
    expect(decisionText(approve, lane("implement", "agent"), ["0001"], nameOf)).toBe(
      "Approving starts the build: an agent picks the card up in Build. It waits in Blocked until 0001 reach Shelf.",
    );
    expect(decisionText(approve, lane("propose", "agent"), [], nameOf)).toBe(
      "Back to Plan: an agent revises the proposal.",
    );
    expect(decisionText(approve, lane("inbox", "queue"), [], nameOf)).toBe(
      "Back to Intake, to be triaged again.",
    );
    expect(decisionText(approve, lane("backlog", "queue"), [], nameOf)).toBe(
      "Parked in Later for later; no build starts.",
    );
  });

  test("out of Verify", () => {
    expect(decisionText(verify, lane("land", "agent"), ["0001"], nameOf)).toBe(
      "Approving starts landing: an agent picks the card up in Ship. It waits in Blocked until 0001 reach Shelf.",
    );
    expect(decisionText(verify, lane("archive", "done"), [], nameOf)).toBe(
      "Accepting marks the work as done and moves it to Shelf.",
    );
    expect(decisionText(verify, lane("implement", "agent"), [], nameOf)).toBe(
      "Back to Build: an agent builds it again.",
    );
    expect(decisionText(verify, lane("propose", "agent"), [], nameOf)).toBe(
      "Back to Plan: an agent revises the proposal.",
    );
    expect(decisionText(verify, lane("inbox", "queue"), [], nameOf)).toBe(
      "Back to Intake, to be triaged again.",
    );
    expect(decisionText(verify, lane("backlog", "queue"), [], nameOf)).toBe(
      "Parked in Later for later without accepting the work.",
    );
  });
});
