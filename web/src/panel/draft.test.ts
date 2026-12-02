import { describe, expect, test } from "vitest";
import type { CardDetail } from "../api/types";
import { makeCard } from "../test/factory";
import {
  BUDGET_MESSAGE,
  DATE_MESSAGE,
  DATE_ORDER_MESSAGE,
  SIZE_MESSAGE,
  changedKeys,
  check,
  initialPanelState,
  isDirty,
  openConflicts,
  panelDirty,
  panelReducer,
  patchBody,
  rebase,
  sizeProblem,
  withCurrentValue,
  valuesFromCard,
} from "./draft";
import type { PanelAction, PanelState, Values } from "./draft";

const detail = (overrides: Partial<CardDetail> = {}): CardDetail => ({
  ...makeCard({ id: "task-0001", title: "Pick a store", revision: 1 }),
  body: "",
  ...overrides,
});

const edited = (card: CardDetail, change: Partial<Values>): Values => ({
  ...valuesFromCard(card),
  ...change,
});

describe("values from a card", () => {
  test("a card with every field set", () => {
    const card = detail({
      type: "duty:triage",
      goal: "g1",
      impact: 2,
      urgency: 3,
      source: "chat",
      repo: "someone/kaban",
      change: "add-web-board",
      depends_on: ["task-0009"],
      ai_budget_usd: 2.5,
      external_ref: "ABC-123",
      start_date: "2026-12-01",
      due_date: "2026-12-10",
      parent_id: "task-0008",
      body: "Steps",
    });
    expect(valuesFromCard(card)).toEqual({
      title: "Pick a store",
      type: "duty",
      dutyName: "triage",
      goal: "g1",
      impact: "2",
      urgency: "3",
      source: "chat",
      repo: "someone/kaban",
      change: "add-web-board",
      externalRef: "ABC-123",
      budget: "2.5",
      startDate: "2026-12-01",
      dueDate: "2026-12-10",
      parentId: "task-0008",
      dependsOn: ["task-0009"],
      body: "Steps",
    });
  });

  test("a card with only a title has empty fields", () => {
    expect(valuesFromCard(detail())).toEqual({
      title: "Pick a store",
      type: "",
      dutyName: "",
      goal: "",
      impact: "",
      urgency: "",
      source: "",
      repo: "",
      change: "",
      externalRef: "",
      budget: "",
      startDate: "",
      dueDate: "",
      parentId: "",
      dependsOn: [],
      body: "",
    });
  });
});

describe("what a save sends", () => {
  test("nothing changed is no change and no dirt", () => {
    const card = detail({ goal: "g1", body: "Steps" });
    expect(changedKeys(card, valuesFromCard(card))).toEqual([]);
    expect(isDirty(card, valuesFromCard(card))).toBe(false);
  });

  test("only the changed field is sent, with the revision it is based on", () => {
    const card = detail({ goal: "g1", body: "Steps", revision: 1 });
    expect(patchBody(card, edited(card, { title: "Pick the store" }))).toEqual({
      revision: 1,
      title: "Pick the store",
    });
  });

  test("single-line text is trimmed, and a change in spaces alone is no change", () => {
    const card = detail();
    expect(patchBody(card, edited(card, { title: "  New  ", goal: "  g2 " }))).toEqual({
      revision: 1,
      title: "New",
      goal: "g2",
    });
    expect(changedKeys(card, edited(card, { title: " Pick a store  " }))).toEqual([]);
  });

  test("text with Windows line breaks left alone is not sent, and not dirty", () => {
    const card = detail({ body: "one\r\ntwo" });
    // The browser's text area reports the same text with plain line breaks.
    expect(changedKeys(card, edited(card, { body: "one\ntwo" }))).toEqual([]);
    expect(patchBody(card, edited(card, { goal: "g2" }))).toEqual({ revision: 1, goal: "g2" });
    expect(changedKeys(card, edited(card, { body: "one\r\ntwo" }))).toEqual([]);
  });

  test("an edited text is sent exactly as typed, trailing spaces included", () => {
    const card = detail({ body: "" });
    expect(patchBody(card, edited(card, { body: "Yes\nGo ahead  \n" }))).toEqual({
      revision: 1,
      body: "Yes\nGo ahead  \n",
    });
  });

  test("emptied optional fields are sent as null and an emptied list as []", () => {
    const card = detail({
      revision: 2,
      goal: "g1",
      impact: 2,
      type: "note",
      depends_on: ["task-0009"],
      ai_budget_usd: 3,
    });
    expect(
      patchBody(
        card,
        edited(card, { goal: "", impact: "", type: "", dependsOn: [], budget: "  " }),
      ),
    ).toEqual({
      revision: 2,
      goal: null,
      impact: null,
      type: null,
      depends_on: [],
      ai_budget_usd: null,
    });
  });

  test("every field changed, in API form", () => {
    const card = detail({ title: "Old" });
    const body = patchBody(
      card,
      edited(card, {
        title: "  New  ",
        type: "duty",
        dutyName: "triage",
        goal: "g2",
        impact: "2",
        urgency: "3",
        source: "chat",
        repo: "ledger-sync",
        change: "add-x",
        dependsOn: ["task-0002"],
        budget: "2.5",
        externalRef: "ABC-1",
        body: "Why\nnow",
      }),
    );
    expect(body).toEqual({
      revision: 1,
      title: "New",
      type: "duty:triage",
      goal: "g2",
      impact: 2,
      urgency: 3,
      source: "chat",
      repo: "ledger-sync",
      change: "add-x",
      depends_on: ["task-0002"],
      ai_budget_usd: 2.5,
      external_ref: "ABC-1",
      body: "Why\nnow",
    });
    expect(typeof (body as { impact: unknown }).impact).toBe("number");
  });

  test("type and duty name are one value; the budget is compared as a number", () => {
    const card = detail({ type: "duty:triage", ai_budget_usd: 2.5 });
    expect(changedKeys(card, edited(card, { dutyName: "triage ", budget: "2.50" }))).toEqual([]);
    expect(changedKeys(card, edited(card, { dutyName: "review" }))).toEqual(["type"]);
    expect(patchBody(card, edited(card, { type: "note" }))).toEqual({ revision: 1, type: "note" });
  });

  test("dependencies are an ordered list", () => {
    const card = detail({ depends_on: ["task-0002", "task-0003"] });
    expect(changedKeys(card, edited(card, { dependsOn: ["task-0003", "task-0002"] }))).toEqual([
      "depends_on",
    ]);
    expect(patchBody(card, edited(card, { dependsOn: ["task-0003", "task-0002"] }))).toEqual({
      revision: 1,
      depends_on: ["task-0003", "task-0002"],
    });
  });
});

describe("the checks", () => {
  const card = detail();

  test("a blank title", () => {
    expect(check(card, edited(card, { title: "   " }))).toEqual({ title: "A title is required." });
  });

  test("a duty needs a name without spaces", () => {
    expect(check(card, edited(card, { type: "duty" })).dutyName).toBe("A duty needs a name.");
    expect(check(card, edited(card, { type: "duty", dutyName: "night check" })).dutyName).toBe(
      "A duty name cannot contain spaces.",
    );
    expect(check(card, edited(card, { type: "duty", dutyName: "triage" }))).toEqual({});
  });

  test("a tab or line break in a single-line field, and a broken character", () => {
    const control = "Contains a control character or a line break, which cannot be sent.";
    const broken = "Contains a broken character, which cannot be sent.";
    expect(check(card, edited(card, { externalRef: "ABC\t123" })).external_ref).toBe(control);
    expect(check(card, edited(card, { goal: "a\nb" })).goal).toBe(control);
    expect(check(card, edited(card, { repo: "a\u2028b" })).repo).toBe(control);
    expect(check(card, edited(card, { source: "a\uD83D" })).source).toBe(broken);
    expect(check(card, edited(card, { change: "x\u0000" })).change).toBe(control);
  });

  test("the text allows tabs and line breaks, and refuses other control and broken characters", () => {
    expect(check(card, edited(card, { body: "a\tb\nc\r\nd" }))).toEqual({});
    expect(check(card, edited(card, { body: "Ring\u0007" })).body).toBe(
      "Contains a control character, which cannot be sent.",
    );
    expect(check(card, edited(card, { body: "a\uDC69" })).body).toBe(
      "Contains a broken character, which cannot be sent.",
    );
  });

  test.each(["-1", "abc", "1e3", "1.2.3", "$5", ".5", "5,5"])(
    "the budget %s is refused",
    (text) => {
      expect(check(card, edited(card, { budget: text })).ai_budget_usd).toBe(BUDGET_MESSAGE);
    },
  );

  test.each(["", "  ", "0", "2.5", "10", "007.50"])("the budget %j is accepted", (text) => {
    expect(check(card, edited(card, { budget: text }))).toEqual({});
  });

  test("a field that is not being changed is not checked", () => {
    const odd = detail({ goal: "from a hand-edited file\u0007" });
    expect(check(odd, edited(odd, { title: "Fine" }))).toEqual({});
  });

  test("every problem is reported at once", () => {
    expect(
      Object.keys(check(card, edited(card, { title: " ", goal: "a\tb", budget: "-1" }))).sort(),
    ).toEqual(["ai_budget_usd", "goal", "title"]);
  });

  test("validates calendar dates, date order, and self-parent", () => {
    const withRange = detail({ start_date: "2026-12-05", due_date: "2026-12-10" });
    expect(check(withRange, edited(withRange, { startDate: "2026-02-30" })).start_date).toBe(
      DATE_MESSAGE,
    );
    expect(check(withRange, edited(withRange, { startDate: "2026-12-11" })).start_date).toBe(
      DATE_ORDER_MESSAGE,
    );
    expect(check(withRange, edited(withRange, { dueDate: "2026-12-04" })).due_date).toBe(
      DATE_ORDER_MESSAGE,
    );
    expect(check(withRange, edited(withRange, { startDate: "", dueDate: "2026-12-01" }))).toEqual(
      {},
    );
    expect(check(card, edited(card, { parentId: card.id })).parent_id).toContain("own parent");
  });
});

describe("the size of an edit", () => {
  test("a body just under the limit is sent, and one just over is not", () => {
    // The whole body is `{"revision":1,"body":"...","actor":"owner"}`; the rest takes this many bytes.
    const frame = new TextEncoder().encode(
      JSON.stringify({ revision: 1, body: "", actor: "owner" }),
    ).length;
    const room = 1_048_576 - frame;
    expect(sizeProblem({ revision: 1, body: "a".repeat(room) })).toBeUndefined();
    expect(sizeProblem({ revision: 1, body: "a".repeat(room + 1) })).toBe(SIZE_MESSAGE);
  });

  test("accents and emoji count as their UTF-8 bytes", () => {
    const frame = new TextEncoder().encode(
      JSON.stringify({ revision: 1, body: "", actor: "owner" }),
    ).length;
    const room = 1_048_576 - frame;
    // 2 bytes each: half as many characters fill the room, and one more overflows it.
    const accents = Math.floor(room / 2);
    expect(sizeProblem({ revision: 1, body: "é".repeat(accents) })).toBeUndefined();
    expect(sizeProblem({ revision: 1, body: "é".repeat(accents + 1) })).toBe(SIZE_MESSAGE);
    // An emoji is 2 UTF-16 units but 4 bytes.
    const emoji = Math.floor(room / 4);
    expect(sizeProblem({ revision: 1, body: "😀".repeat(emoji) })).toBeUndefined();
    expect(sizeProblem({ revision: 1, body: "😀".repeat(emoji + 1) })).toBe(SIZE_MESSAGE);
    expect("é".repeat(accents + 1).length).toBeLessThan(room);
  });

  test("escaped characters in the JSON count as sent", () => {
    // A quote becomes two bytes in the JSON, so half as many fill the limit.
    expect(sizeProblem({ revision: 1, body: '"'.repeat(600_000) })).toBe(SIZE_MESSAGE);
  });
});

describe("merging after a stale save", () => {
  const old = detail({ title: "Old", goal: "g0", source: "s0", revision: 1 });

  test("a field only the person changed keeps his value", () => {
    const current = detail({ title: "Old", goal: "g0", source: "s0", revision: 2, repo: "r" });
    const result = rebase(old, edited(old, { title: "Mine" }), current);
    expect(result.draft.title).toBe("Mine");
    expect(result.conflicts).toEqual([]);
  });

  test("a field only someone else changed takes the current value", () => {
    const current = detail({ title: "Old", goal: "g9", source: "s0", revision: 2 });
    const result = rebase(old, edited(old, { title: "Mine" }), current);
    expect(result.draft.goal).toBe("g9");
    expect(result.draft.title).toBe("Mine");
    expect(result.conflicts).toEqual([]);
  });

  test("a field both changed to the same value is no conflict", () => {
    const current = detail({ title: "Same", goal: "g0", source: "s0", revision: 2 });
    const result = rebase(old, edited(old, { title: "Same" }), current);
    expect(result.draft.title).toBe("Same");
    expect(result.conflicts).toEqual([]);
  });

  test("a field both changed to different values keeps his and is a conflict", () => {
    const current = detail({ title: "Theirs", goal: "g9", source: "s0", revision: 2 });
    const result = rebase(old, edited(old, { title: "Mine" }), current);
    expect(result.draft.title).toBe("Mine");
    expect(result.draft.goal).toBe("g9");
    expect(result.conflicts).toEqual(["title"]);
  });

  test("the text conflicts as a whole, with no merge inside it", () => {
    const base = detail({ body: "a\nb\nc" });
    const current = detail({ body: "a\nb\nC", revision: 2 });
    const result = rebase(base, edited(base, { body: "A\nb\nc" }), current);
    expect(result.draft.body).toBe("A\nb\nc");
    expect(result.conflicts).toEqual(["body"]);
  });

  test("dependencies and type with its duty name merge as one field each", () => {
    const base = detail({ type: "duty:a", depends_on: ["task-0002"] });
    const current = detail({ type: "duty:b", depends_on: ["task-0002", "task-0003"], revision: 2 });
    const result = rebase(base, edited(base, { dutyName: "c", dependsOn: ["task-0002"] }), current);
    expect(result.draft.dutyName).toBe("c");
    expect(result.draft.dependsOn).toEqual(["task-0002", "task-0003"]);
    expect(result.conflicts).toEqual(["type"]);
  });

  test("a conflict stays listed through a later stale save that does not touch it", () => {
    const current = detail({ title: "Theirs", revision: 2 });
    const first = rebase(old, edited(old, { title: "Mine" }), current);
    const later = detail({ title: "Theirs", goal: "g5", revision: 3 });
    const second = rebase(current, first.draft, later, first.conflicts);
    expect(second.conflicts).toEqual(["title"]);
    expect(second.draft.title).toBe("Mine");
    expect(second.draft.goal).toBe("g5");
  });

  test("a conflict the person settled by typing the current value is not listed again", () => {
    const current = detail({ title: "Theirs", revision: 2 });
    const first = rebase(old, edited(old, { title: "Mine" }), current);
    const settled = { ...first.draft, title: "Theirs" };
    expect(openConflicts(current, settled, first.conflicts)).toEqual([]);
    expect(openConflicts(current, first.draft, first.conflicts)).toEqual(["title"]);
  });

  test("using the current value puts it in the field", () => {
    const current = detail({ title: "Theirs", type: "duty:x", revision: 2 });
    const draft = edited(old, { title: "Mine", type: "note" });
    expect(withCurrentValue(draft, current, "title").title).toBe("Theirs");
    const typed = withCurrentValue(draft, current, "type");
    expect(typed.type).toBe("duty");
    expect(typed.dutyName).toBe("x");
    expect(typed.title).toBe("Mine");
  });
});

describe("the panel reducer", () => {
  const run = (state: PanelState, ...actions: PanelAction[]) =>
    actions.reduce((current, action) => panelReducer(current, action), state);
  const ready = (card = detail({ goal: "g1" })) =>
    run(initialPanelState(card.id), { type: "readOk", card });

  test("a first read makes the panel ready with a clean draft", () => {
    const state = ready();
    expect(state.phase).toBe("ready");
    expect(panelDirty(state)).toBe(false);
  });

  test("a failed read can be retried, and a missing card is not found", () => {
    const failed = run(initialPanelState("task-0001"), {
      type: "readFailed",
      failure: { ok: false, kind: "unreachable" },
    });
    expect(failed.phase).toBe("failed");
    const again = run(failed, { type: "retry" });
    expect(again.phase).toBe("loading");
    expect(again.attempt).toBe(1);
    expect(run(initialPanelState("nonsense"), { type: "notFound" }).phase).toBe("notFound");
  });

  test("typing makes it dirty, and typing it back makes it clean", () => {
    const typed = run(ready(), { type: "edit", change: { goal: "g2" } });
    expect(panelDirty(typed)).toBe(true);
    expect(panelDirty(run(typed, { type: "edit", change: { goal: "g1" } }))).toBe(false);
  });

  test("a save in flight takes no edits", () => {
    const state = run(ready(), { type: "edit", change: { goal: "g2" } }, { type: "saveStarted" });
    const after = run(state, { type: "edit", change: { goal: "g2x" } });
    expect(after.draft?.goal).toBe("g2");
    expect(panelDirty(after)).toBe(true);
  });

  test("a 200 makes the returned card both the card read and the draft", () => {
    const saved = detail({ goal: "g2", revision: 2 });
    const state = run(
      ready(),
      { type: "edit", change: { goal: "g2" } },
      { type: "saveStarted" },
      { type: "saveOk", card: saved },
    );
    expect(state.base).toEqual(saved);
    expect(state.saving).toBe(false);
    expect(panelDirty(state)).toBe(false);
    expect(state.notice).toEqual({ kind: "saved" });
  });

  test("a stale save keeps his edit, takes the rest, and sends the next edit on the new revision", () => {
    const current = detail({ title: "Theirs", goal: "g9", revision: 2 });
    const state = run(
      ready(detail({ goal: "g1", title: "Old" })),
      { type: "edit", change: { title: "Mine" } },
      { type: "saveStarted" },
      { type: "saveStale", card: current },
    );
    expect(state.draft?.title).toBe("Mine");
    expect(state.draft?.goal).toBe("g9");
    expect(state.notice).toEqual({ kind: "merged" });
    expect(state.conflicts).toEqual(["title"]);
    const base = state.base as CardDetail;
    const draft = state.draft as Values;
    expect(patchBody(base, draft)).toEqual({ revision: 2, title: "Mine" });
  });

  test("Use current clears the conflict and leaves nothing to save", () => {
    const current = detail({ title: "Theirs", goal: "g9", revision: 2 });
    const state = run(
      ready(detail({ goal: "g1", title: "Old" })),
      { type: "edit", change: { title: "Mine" } },
      { type: "saveStarted" },
      { type: "saveStale", card: current },
      { type: "useCurrent", key: "title" },
    );
    expect(state.draft?.title).toBe("Theirs");
    expect(openConflicts(state.base as CardDetail, state.draft as Values, state.conflicts)).toEqual(
      [],
    );
    expect(panelDirty(state)).toBe(false);
  });

  test("a re-read of a clean panel shows the new card, and never an older one", () => {
    const newer = detail({ goal: "g9", revision: 3 });
    const state = run(ready(), { type: "readOk", card: newer });
    expect(state.draft?.goal).toBe("g9");
    expect(state.base?.revision).toBe(3);
    const older = run(state, { type: "readOk", card: detail({ goal: "g1", revision: 2 }) });
    expect(older.base?.revision).toBe(3);
    expect(older.draft?.goal).toBe("g9");
  });

  test("a re-read answer that arrives after typing started leaves the draft alone and says so", () => {
    const state = run(
      ready(),
      { type: "edit", change: { goal: "mine" } },
      { type: "readOk", card: detail({ goal: "theirs", revision: 2 }) },
    );
    expect(state.draft?.goal).toBe("mine");
    expect(state.base?.revision).toBe(1);
    expect(state.notice).toEqual({ kind: "elsewhere" });
  });

  test("only the person's edits, Use current and Discard change a dirty draft", () => {
    const dirty = run(ready(), { type: "edit", change: { goal: "mine" } });
    const others: PanelAction[] = [
      { type: "readOk", card: detail({ goal: "theirs", revision: 4 }) },
      { type: "readFailed", failure: { ok: false, kind: "unreachable" } },
      { type: "elsewhere" },
      { type: "gone" },
      { type: "moved", card: makeCard({ id: "task-0001", lane: "propose", revision: 2 }) },
      { type: "saveStarted" },
      { type: "saveFailed", notice: { kind: "unreachable" } },
      { type: "saveFailed", notice: { kind: "refused", text: "no" } },
      { type: "saveFailed", notice: { kind: "hand", text: "file" } },
      { type: "saveFailed", notice: { kind: "gone" } },
      { type: "problems", problems: { goal: "bad" } },
    ];
    for (const action of others) {
      expect(run(dirty, action).draft, action.type).toEqual(dirty.draft);
    }
  });

  test("a failed save keeps the draft, and a 404 ends the card's life in the panel", () => {
    const dirty = run(ready(), { type: "edit", change: { goal: "g2" } }, { type: "saveStarted" });
    const failed = run(dirty, { type: "saveFailed", notice: { kind: "unreachable" } });
    expect(failed.saving).toBe(false);
    expect(failed.draft?.goal).toBe("g2");
    expect(failed.phase).toBe("ready");
    const gone = run(dirty, { type: "saveFailed", notice: { kind: "gone" } });
    expect(gone.phase).toBe("gone");
    expect(gone.draft?.goal).toBe("g2");
  });

  test("a card missing from the board's list is gone, keeping every field", () => {
    const state = run(ready(), { type: "edit", change: { goal: "g2" } }, { type: "gone" });
    expect(state.phase).toBe("gone");
    expect(state.draft?.goal).toBe("g2");
  });

  test("a move moves the card read forward and keeps the draft", () => {
    const state = run(
      ready(detail({ revision: 1 })),
      { type: "edit", change: { goal: "g2" } },
      { type: "moved", card: makeCard({ id: "task-0001", lane: "propose", revision: 2 }) },
    );
    expect(state.base?.lane).toBe("propose");
    expect(state.base?.revision).toBe(2);
    expect(state.base?.title).toBe("Pick a store");
    expect(state.draft?.goal).toBe("g2");
    expect(patchBody(state.base as CardDetail, state.draft as Values)).toEqual({
      revision: 2,
      goal: "g2",
    });
  });

  test("a problem at a field goes away when that field is edited", () => {
    const state = run(
      ready(),
      { type: "edit", change: { title: " " } },
      { type: "problems", problems: { title: "A title is required.", goal: "x" } },
      { type: "edit", change: { title: "Fine" } },
    );
    expect(state.problems).toEqual({ goal: "x" });
    expect(state.problemSeq).toBe(1);
  });
});
