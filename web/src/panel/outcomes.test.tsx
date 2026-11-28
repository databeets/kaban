import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const dialog = () => screen.getByRole("dialog");
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const save = () =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name: /^Sav(e|ing)$/ });
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const revision = () => within(dialog()).getByText("Revision").nextElementSibling?.textContent;

async function open(card = makeCard({ id: A, title: "Pick a store", revision: 1 })) {
  const server = new FakeServer([board("alpha")], [card]);
  const page = await renderApp(server, { path: `/boards/alpha/cards/${card.id}` });
  await settle(8);
  return { server, page, user: userEvent.setup() };
}

async function replace(user: ReturnType<typeof userEvent.setup>, name: string, text: string) {
  const element = field(name);
  await user.clear(element);
  if (text !== "") await user.type(element, text);
}

/** The state of "Draft kept over a stale save": mine typed, theirs saved, then Save. */
async function stale() {
  const opened = await open();
  await replace(opened.user, "Title", "Mine");
  opened.server.editElsewhere(A, { title: "Theirs", goal: "g9" });
  await opened.user.click(save());
  await settle(8);
  return opened;
}

describe("a stale save", () => {
  test("keeps what he typed, takes the rest, and says it changed elsewhere", async () => {
    await stale();
    expect(within(dialog()).getByRole("status").textContent).toContain("changed elsewhere");
    expect(revision()).toBe("2");
    expect(value("Title")).toBe("Mine");
    expect(value("Goal")).toBe("g9");
  });

  test("shows the current value beside the field both changed, and only there", async () => {
    await stale();
    const beside = within(dialog()).getByText("Current:").closest(".pn-current") as HTMLElement;
    expect(beside.textContent).toContain("Theirs");
    expect(beside.closest(".cf-field")?.querySelector("label")?.textContent).toBe("Title");
    expect(within(dialog()).getByRole("button", { name: "Use current Title" })).toBeTruthy();
    expect(within(dialog()).queryByRole("button", { name: "Use current Goal" })).toBeNull();
  });

  test("Use current puts the value in the field and leaves nothing to save", async () => {
    const { user } = await stale();
    await user.click(within(dialog()).getByRole("button", { name: "Use current Title" }));
    expect(value("Title")).toBe("Theirs");
    expect(within(dialog()).queryByRole("button", { name: "Use current Title" })).toBeNull();
    expect(save().disabled).toBe(true);
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
  });

  test("saving again sends only what still differs, on the current revision", async () => {
    const { server, user } = await stale();
    await user.click(save());
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 1, title: "Mine" },
      { revision: 2, title: "Mine" },
    ]);
    expect(server.detail(A).title).toBe("Mine");
    expect(server.detail(A).goal).toBe("g9");
    expect(revision()).toBe("3");
    expect(within(dialog()).queryByRole("button", { name: "Use current Title" })).toBeNull();
  });

  test("the text conflicts as a whole: both texts are shown and the person chooses", async () => {
    const { server, user } = await open(makeCard({ id: A, revision: 1 }));
    server.bodies[A] = "base";
    await user.type(field("Text"), "mine");
    server.editElsewhere(A, { body: "theirs" });
    await user.click(save());
    await settle(8);
    expect(value("Text")).toBe("mine");
    const current = within(dialog()).getByRole("group", { name: "Current text" });
    expect(current.textContent).toContain("theirs");
    await user.click(within(dialog()).getByRole("button", { name: "Use current Text" }));
    expect(value("Text")).toBe("theirs");
    expect(within(dialog()).queryByRole("group", { name: "Current text" })).toBeNull();
  });

  test("the board learns the current card from the refusal", async () => {
    await stale();
    expect(tile(A).getAttribute("data-marker")).toBe("updated");
    expect(within(tile(A)).getByText("Theirs")).toBeTruthy();
  });
});

describe("a card file changed by hand", () => {
  test("shows the server's text, keeps the fields and keeps Save enabled", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    server.failNext("editCard", {
      ok: false,
      kind: "conflict",
      error: "the card file was changed outside Kaban; restart it to pick the change up",
      card: null,
    });
    await user.click(save());
    await settle(8);
    expect(within(dialog()).getByRole("status").textContent).toContain(
      "the card file was changed outside Kaban",
    );
    expect(value("Goal")).toBe("g2");
    expect(save().disabled).toBe(false);
  });
});

describe("other refused saves", () => {
  test("a 400 shows its text and keeps what was typed", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    server.failNext("editCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "depends_on: cycle",
    });
    await user.click(save());
    await settle(8);
    expect(within(dialog()).getByText("depends_on: cycle")).toBeTruthy();
    expect(value("Goal")).toBe("g2");
    expect(save().disabled).toBe(false);
  });

  test("a 404 says the card no longer exists, keeps the fields and disables Save", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    server.failNext("editCard", {
      ok: false,
      kind: "refused",
      status: 404,
      error: "card not found",
    });
    await user.click(save());
    await settle(8);
    expect(dialog().textContent).toContain("no longer exists");
    expect(value("Goal")).toBe("g2");
    expect(save().disabled).toBe(true);
    expect(
      within(dialog()).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled,
    ).toBe(true);
  });

  test("a refusal for the wrong address tells which address to open", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    server.failNext("editCard", { ok: false, kind: "address", status: 421, error: "host" });
    await user.click(save());
    await settle(8);
    expect(dialog().textContent).toMatch(/Open Kaban at http:\/\/127\.0\.0\.1/);
  });
});

describe("a save without an answer", () => {
  test("says the server could not be reached, keeps the fields and lets him save again", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    server.failNext("editCard", { ok: false, kind: "unreachable" });
    await user.click(save());
    await settle(8);
    expect(dialog().textContent).toContain("Could not reach the Kaban server");
    expect(value("Goal")).toBe("g2");
    expect(save().disabled).toBe(false);
    await user.click(save());
    await settle(8);
    expect(server.count("editCard")).toBe(2);
    expect(revision()).toBe("2");
    expect(dialog().textContent).not.toContain("Could not reach");
  });

  test("a save that did go through but was not answered merges cleanly on the next try", async () => {
    const { server, user } = await open();
    await replace(user, "Goal", "g2");
    // The server applied the edit, but the answer never came.
    server.failNext("editCard", { ok: false, kind: "unreachable" });
    server.editElsewhere(A, { goal: "g2" });
    await user.click(save());
    await settle(8);
    await user.click(save());
    await settle(8);
    // The second try is based on the old revision: refused with the current card, which agrees.
    expect(value("Goal")).toBe("g2");
    expect(within(dialog()).queryByRole("button", { name: /Use current/ })).toBeNull();
    expect(save().disabled).toBe(true);
    expect(revision()).toBe("2");
  });
});
