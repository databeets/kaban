import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard, makeEvent } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const B = "task-0002";
const dialog = () => screen.getByRole("dialog", { name: /^task-/ });
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const lane = () => within(dialog()).getByText("Lane").nextElementSibling?.textContent;
const revision = () => within(dialog()).getByText("Revision").nextElementSibling?.textContent;
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const save = () =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name: /^Sav(e|ing)$/ });

async function open(cards: ReturnType<typeof makeCard>[], id = A) {
  const server = new FakeServer([board("alpha")], cards);
  const page = await renderApp(server, { path: "/boards/alpha" });
  const user = userEvent.setup();
  await user.click(tile(id).querySelector(".c-title") as HTMLElement);
  await settle(8);
  return { server, page, user };
}

describe("a move's answer belongs to the card that moved", () => {
  test("an answer that comes after another card was opened does not touch its panel", async () => {
    const { server, user } = await open([
      makeCard({ id: A, revision: 3 }),
      makeCard({ id: B, revision: 1 }),
    ]);
    const held = server.holdNext("moveCard");
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await settle(10);
    await new Promise((resolve) => setTimeout(resolve, 20));
    await user.click(tile(B).querySelector(".c-title") as HTMLElement);
    await settle(8);
    expect(dialog().textContent).toContain(B);
    act(() => {
      held.release();
    });
    await settle(8);
    expect(lane()).toBe("Inbox");
    expect(revision()).toBe("1");
    await user.type(field("Goal"), "g2");
    await user.click(save());
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 1, goal: "g2" },
    ]);
  });
});

describe("an event during the page's own save", () => {
  test("an edit by another client that lands while the save waits is read afterwards", async () => {
    const { server, page, user } = await open([makeCard({ id: A, title: "Old", revision: 1 })]);
    const held = server.holdNext("editCard");
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "mine");
    await user.click(save());
    await settle();
    // The save lands (revision 2), then another client edits on top (revision 3) and its event
    // reaches the page before the save's answer does.
    const own = server.editElsewhere(A, { goal: "mine" });
    const saved = server.detail(A);
    const theirs = server.editElsewhere(A, { title: "Theirs" });
    await page.deliver(own, theirs);
    act(() => {
      held.release({ ok: true, value: saved });
    });
    await settle(10);
    expect(revision()).toBe("3");
    expect(value("Title")).toBe("Theirs");
    expect(within(tile(A)).getByText("Theirs")).toBeTruthy();
  });

  test("the same after a save that failed to answer", async () => {
    const { server, page, user } = await open([makeCard({ id: A, title: "Old", revision: 1 })]);
    const held = server.holdNext("editCard");
    await user.type(field("Goal"), "mine");
    await user.click(save());
    await settle();
    await page.deliver(server.editElsewhere(A, { title: "Theirs" }));
    act(() => {
      held.release({ ok: false, kind: "unreachable" });
    });
    await settle(10);
    expect(within(tile(A)).getByText("Theirs")).toBeTruthy();
  });
});

describe("the page's own move", () => {
  test("never says the card changed elsewhere, and keeps the unsaved changes", async () => {
    const { server, page, user } = await open([makeCard({ id: A, revision: 1 })]);
    await user.type(field("Goal"), "g2");
    const held = server.holdNext("moveCard");
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle();
    // The stream's event for the move comes before the answer.
    await page.deliver(makeEvent(A, "propose", 2));
    act(() => {
      held.release();
    });
    await settle(10);
    expect(dialog().textContent).not.toContain("changed elsewhere");
    expect(value("Goal")).toBe("g2");
    expect(lane()).toBe("Propose");
  });
});

describe("focus never falls to the page", () => {
  test("while a move from the panel waits, the focus is still in the panel", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    const held = server.holdNext("moveCard");
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle();
    expect(dialog().contains(document.activeElement)).toBe(true);
    await user.keyboard("{Escape}");
    await new Promise((resolve) => setTimeout(resolve, 20));
    await settle(6);
    expect(screen.queryByRole("dialog", { name: /^task-/ })).toBeNull();
    act(() => {
      held.release();
    });
    await settle(6);
  });

  test("when the card becomes gone while Move has the focus", async () => {
    const { server, page } = await open([makeCard({ id: A }), makeCard({ id: B })]);
    within(dialog())
      .getByRole("button", { name: `Move ${A}` })
      .focus();
    server.cards = server.cards.filter((card) => card.id !== A);
    act(() => {
      page.source().open();
    });
    await settle(10);
    expect(dialog().textContent).toContain("no longer exists");
    expect(dialog().contains(document.activeElement)).toBe(true);
  });

  test("Escape on a notice's close button closes the panel", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", { ok: false, kind: "refused", status: 400, error: "nope" });
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle(8);
    screen.getByRole("button", { name: "Close notice" }).focus();
    await user.keyboard("{Escape}");
    await new Promise((resolve) => setTimeout(resolve, 20));
    await settle(6);
    expect(screen.queryByRole("dialog", { name: /^task-/ })).toBeNull();
  });
});

describe("conflicts and messages for assistive technology", () => {
  test("a conflict is part of its field's description, and the notice is one stable live region", async () => {
    const { server, user } = await open([makeCard({ id: A, title: "Old" })]);
    const region = within(dialog()).getByRole("status");
    await user.clear(field("Title"));
    await user.type(field("Title"), "Mine");
    server.editElsewhere(A, { title: "Theirs" });
    await user.click(save());
    await settle(8);
    const ids = (field("Title").getAttribute("aria-describedby") ?? "").split(" ");
    const text = ids.map((id) => document.getElementById(id)?.textContent ?? "").join(" ");
    expect(text).toContain("Theirs");
    expect(within(dialog()).getByRole("status")).toBe(region);
    expect(region.textContent).toContain("changed elsewhere");
    expect(within(dialog()).getAllByRole("status")).toHaveLength(1);
  });

  test("a save is announced once: by the page's status region, not the panel's", async () => {
    const { user } = await open([makeCard({ id: A })]);
    await user.type(field("Goal"), "g2");
    await user.click(save());
    await settle(8);
    const saved = screen.getAllByRole("status").filter((el) => el.textContent?.includes("saved"));
    expect(saved).toHaveLength(1);
    expect(within(dialog()).getByRole("status").textContent).toBe("");
  });
});

describe("what the owner sees is what the card holds", () => {
  test("a dependency cannot be picked while a save waits", async () => {
    const { server, user } = await open([makeCard({ id: A }), makeCard({ id: B, title: "Other" })]);
    const held = server.holdNext("editCard");
    await user.type(field("Goal"), "g2");
    await user.click(save());
    await settle();
    expect((field("Depends on") as HTMLInputElement).readOnly).toBe(true);
    act(() => {
      held.release();
    });
    await settle(8);
  });

  test("a type the control has no option for is shown as it is", async () => {
    await open([makeCard({ id: A, type: "bug", impact: 5 })]);
    expect(value("Type")).toBe("bug");
    expect(value("Impact")).toBe("5");
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
  });
});
