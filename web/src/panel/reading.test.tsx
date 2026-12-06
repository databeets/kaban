import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const C = "task-0003";
const dialog = () => screen.getByRole("dialog");
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;

async function open(
  cards: ReturnType<typeof makeCard>[],
  options: { bodies?: Record<string, string>; id?: string; hold?: boolean } = {},
) {
  const server = new FakeServer([board("alpha")], cards);
  server.bodies = options.bodies ?? {};
  const held = options.hold === true ? server.holdNext("getCard") : undefined;
  const page = await renderApp(server, { path: `/boards/alpha/cards/${options.id ?? A}` });
  await settle(8);
  return { server, page, held, user: userEvent.setup() };
}

describe("reading the card", () => {
  test("until the read answers the panel shows the id and Loading, and no field", async () => {
    const { held } = await open([makeCard({ id: A, title: "Pick a store" })], { hold: true });
    expect(dialog().textContent).toContain(A);
    expect(dialog().textContent).toContain("Loading");
    expect(within(dialog()).queryByLabelText("Title")).toBeNull();
    act(() => {
      held?.release();
    });
    await settle(8);
    expect(value("Title")).toBe("Pick a store");
    expect(dialog().textContent).not.toContain("Loading");
  });

  test("a card the server does not have is not found, with Close and no field", async () => {
    await open([makeCard({ id: A })], { id: "task-9999" });
    expect(dialog().textContent).toContain("Card task-9999 not found");
    expect(within(dialog()).queryByLabelText("Title")).toBeNull();
    expect(within(dialog()).getByRole("button", { name: "Close" })).toBeTruthy();
  });

  test("an id that is not a card id is not found and sends no read", async () => {
    const { server } = await open([makeCard({ id: A })], { id: "nonsense" });
    expect(dialog().textContent).toContain("Card nonsense not found");
    expect(server.callsOf("getCard")).toEqual([]);
  });

  test("a read that gets no answer says so and offers Retry, which reads again", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, title: "Pick a store" })]);
    server.failNext("getCard", { ok: false, kind: "unreachable" });
    const user = userEvent.setup();
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    expect(dialog().textContent).toContain("Could not reach the Kaban server");
    expect(within(dialog()).queryByLabelText("Title")).toBeNull();
    await user.click(within(dialog()).getByRole("button", { name: "Retry" }));
    await settle(8);
    expect(server.count("getCard")).toBe(2);
    expect(value("Title")).toBe("Pick a store");
  });

  test("a refused read shows the API's text and Retry", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    server.failNext("getCard", {
      ok: false,
      kind: "refused",
      status: 500,
      error: "store failed",
    });
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    expect(dialog().textContent).toContain("store failed");
    expect(within(dialog()).getByRole("button", { name: "Retry" })).toBeTruthy();
  });

  test("a read that is refused for the wrong address tells which address to open", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    server.failNext("getCard", { ok: false, kind: "address", status: 421, error: "host" });
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    expect(dialog().textContent).toMatch(/http:\/\/127\.0\.0\.1/);
  });
});

describe("what the panel shows", () => {
  const full = makeCard({
    id: C,
    title: "Export times out",
    lane: "needs-input",
    revision: 3,
    type: "duty:triage",
    goal: "g1",
    impact: 2,
    urgency: 3,
    source: "chat",
    repo: "someone/kaban",
    change: "add-web-board",
    depends_on: [A],
    ai_budget_usd: 2.5,
    external_ref: "ABC-123",
    created: "2026-11-27T08:30:00Z",
    updated: "2026-11-28T09:45:10Z",
  });

  test("the read-only values are text, not fields, and the times carry the API's stamps", async () => {
    await open([makeCard({ id: A, lane: "approve" }), full], {
      id: C,
      bodies: { [C]: "Steps" },
    });
    const list = within(dialog()).getByText("Id").closest("dl") as HTMLElement;
    const text = (label: string) => within(list).getByText(label).nextElementSibling;
    expect(text("Id")?.textContent).toBe(C);
    expect(text("Lane")?.textContent).toBe("Needs input");
    expect(text("Revision")?.textContent).toBe("3");
    expect(list.querySelectorAll("input, select, textarea")).toHaveLength(0);
    const created = text("Created")?.querySelector("time");
    const updated = text("Updated")?.querySelector("time");
    expect(created?.getAttribute("datetime")).toBe("2026-11-27T08:30:00Z");
    expect(updated?.getAttribute("datetime")).toBe("2026-11-28T09:45:10Z");
    expect(created?.textContent).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
  });

  test("every editable field holds the card's value", async () => {
    await open([makeCard({ id: A, lane: "approve" }), full], {
      id: C,
      bodies: { [C]: "Steps" },
    });
    expect(value("Title")).toBe("Export times out");
    expect(value("Type")).toBe("duty");
    expect(value("Duty name")).toBe("triage");
    expect(value("Goal")).toBe("g1");
    expect(value("Impact")).toBe("2");
    expect(value("Urgency")).toBe("3");
    expect(value("Source")).toBe("chat");
    expect(value("Repo")).toBe("someone/kaban");
    expect(value("Change")).toBe("add-web-board");
    expect(value("AI budget")).toBe("2.5");
    expect(value("External reference")).toBe("ABC-123");
    expect(value("Text")).toBe("Steps");
    const picked = within(dialog()).getByRole("list", { name: "Picked dependencies" });
    expect(picked.textContent).toContain(A);
    expect(picked.textContent).toContain("Approve");
    expect(within(picked).getByRole("button", { name: `Remove ${A}` })).toBeTruthy();
  });

  test("a card with only a title has empty fields and no duty name", async () => {
    await open([makeCard({ id: A, title: "Plain" })]);
    expect(value("Type")).toBe("");
    expect(value("Impact")).toBe("");
    expect(value("Urgency")).toBe("");
    for (const name of [
      "Goal",
      "Source",
      "Repo",
      "Change",
      "AI budget",
      "External reference",
      "Text",
    ]) {
      expect(value(name), name).toBe("");
    }
    expect(within(dialog()).queryByLabelText("Duty name")).toBeNull();
    expect(within(dialog()).queryByRole("list", { name: "Picked dependencies" })).toBeNull();
  });

  test("the budget is a text field for decimals, with a dollar sign", async () => {
    await open([makeCard({ id: A })]);
    const budget = field("AI budget") as HTMLInputElement;
    expect(budget.type).toBe("text");
    expect(budget.getAttribute("inputmode")).toBe("decimal");
    expect(budget.parentElement?.textContent).toContain("$");
  });

  test("line breaks of the text are kept exactly", async () => {
    await open([makeCard({ id: A })], { bodies: { [A]: "Steps:\n1. Look\n\n2. Decide" } });
    expect((field("Text") as HTMLTextAreaElement).value).toBe("Steps:\n1. Look\n\n2. Decide");
  });

  test("markup in the text stays text: no image, no link, no request", async () => {
    const body = '**Decision** <img src="/x.png"> [link](http://example.com)';
    await open([makeCard({ id: A })], { bodies: { [A]: body } });
    expect((field("Text") as HTMLTextAreaElement).value).toBe(body);
    expect(dialog().querySelector("img")).toBeNull();
    expect(dialog().querySelector("a")).toBeNull();
    expect(document.querySelector("img[src='/x.png']")).toBeNull();
    expect(dialog().querySelector("strong, em")).toBeNull();
  });

  test("a text of 200,000 characters is held in full", async () => {
    const lines = Array.from({ length: 2000 }, (_unused, index) =>
      index === 1999 ? "The end" : "x".repeat(99),
    );
    const body = lines.join("\n");
    await open([makeCard({ id: A })], { bodies: { [A]: body } });
    const text = field("Text") as HTMLTextAreaElement;
    expect(text.value).toBe(body);
    expect(text.value.endsWith("The end")).toBe(true);
    // Save and Close are outside the part that scrolls.
    const scroller = dialog().querySelector(".pn-body");
    expect(scroller?.contains(within(dialog()).getByRole("button", { name: "Save" }))).toBe(false);
    expect(scroller?.contains(within(dialog()).getByRole("button", { name: "Close" }))).toBe(false);
  });

  test("a card of the board that is edited elsewhere keeps showing its own dependencies' lanes", async () => {
    await open(
      [makeCard({ id: A, lane: "verify" }), makeCard({ id: C, depends_on: [A, "not-an-id"] })],
      { id: C },
    );
    const picked = within(dialog()).getByRole("list", { name: "Picked dependencies" });
    expect(picked.textContent).toContain("Verify");
    expect(picked.textContent).toContain("unreadable dependency");
  });

  test("a card with Windows line breaks in its text is not dirty on opening", async () => {
    await open([makeCard({ id: A })], { bodies: { [A]: "one\r\ntwo" } });
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
    expect(within(dialog()).getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(
      true,
    );
  });

  test("a card with a custom single-token type displays and keeps its type", async () => {
    await open([makeCard({ id: A, type: "slack-amy" })]);
    expect(value("Type")).toBe("slack-amy");
    expect(within(dialog()).queryByLabelText("Duty name")).toBeNull();
  });
});
