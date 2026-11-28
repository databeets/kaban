import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const A = "task-0001";
const dialog = () => screen.getByRole("dialog");
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const revision = () => within(dialog()).getByText("Revision").nextElementSibling?.textContent;
const lane = () => within(dialog()).getByText("Lane").nextElementSibling?.textContent;
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });

async function open(extra: ReturnType<typeof makeCard>[] = []) {
  const server = new FakeServer(
    [board("alpha"), board("beta")],
    [makeCard({ id: A, title: "Old", goal: "g1" }), ...extra],
  );
  const page = await renderApp(server, { path: `/boards/alpha/cards/${A}` });
  await settle(8);
  return { server, page, user: userEvent.setup() };
}

describe("changes elsewhere without unsaved changes", () => {
  test("an edit of the text shows in the panel", async () => {
    const { server, page } = await open();
    await page.deliver(server.editElsewhere(A, { body: "Decided: yes" }));
    await waitFor(() => {
      expect(value("Text")).toBe("Decided: yes");
    });
    expect(revision()).toBe("2");
  });

  test("a move shows in the panel's Lane", async () => {
    const { server, page } = await open();
    expect(lane()).toBe("Inbox");
    await page.deliver(server.moveElsewhere(A, "verify"));
    await waitFor(() => {
      expect(lane()).toBe("Verify");
    });
    expect(revision()).toBe("2");
  });

  test("an answer that comes after typing started leaves the typing alone and says so", async () => {
    const { server, page, user } = await open();
    const held = server.holdNext("getCard");
    await page.deliver(server.editElsewhere(A, { goal: "theirs" }));
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "mine");
    act(() => {
      held.release();
    });
    await settle(8);
    expect(value("Goal")).toBe("mine");
    expect(dialog().textContent).toContain("changed elsewhere");
  });
});

describe("changes elsewhere while editing", () => {
  test("keeps every field as typed, reads nothing into them and says so", async () => {
    const { server, page, user } = await open();
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "mine");
    const reads = server.count("getCard");
    await page.deliver(server.editElsewhere(A, { goal: "theirs", title: "Theirs" }));
    expect(dialog().textContent).toContain("changed elsewhere");
    expect(value("Goal")).toBe("mine");
    expect(value("Title")).toBe("Old");
    expect(revision()).toBe("1");
    // Only the board reads the card, for its tile; nothing of it goes into the panel's fields.
    expect(server.count("getCard")).toBe(reads + 1);
  });

  test("typing the changes back out then shows the new card", async () => {
    const { server, page, user } = await open();
    await user.type(field("Goal"), "x");
    await page.deliver(server.editElsewhere(A, { title: "Theirs" }));
    expect(value("Title")).toBe("Old");
    await user.type(field("Goal"), "{Backspace}");
    await waitFor(() => {
      expect(value("Title")).toBe("Theirs");
    });
  });
});

describe("a card that is gone", () => {
  test("a re-read of the board's cards without it says so, keeps the fields and disables Save and Move", async () => {
    const { server, page, user } = await open([makeCard({ id: "task-0002" })]);
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "g2");
    server.cards = server.cards.filter((card) => card.id !== A);
    act(() => {
      page.source().open();
    });
    await settle(10);
    expect(dialog().textContent).toContain("no longer exists");
    expect(value("Goal")).toBe("g2");
    expect(within(dialog()).getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(
      true,
    );
    expect(
      within(dialog()).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled,
    ).toBe(true);
  });
});

describe("saving waits for the connection", () => {
  test("with the stream down, Save and Move are disabled, the fields stay editable and Control Enter sends nothing", async () => {
    const { server, page, user } = await open();
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "g2");
    act(() => {
      page.source().fail();
    });
    await settle();
    const save = within(dialog()).getByRole<HTMLButtonElement>("button", { name: "Save" });
    expect(save.disabled).toBe(true);
    expect(
      within(dialog()).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled,
    ).toBe(true);
    expect(dialog().textContent).toContain("until the connection is back");
    expect(value("Goal")).toBe("g2");
    await user.type(field("Goal"), "3{Control>}{Enter}{/Control}");
    expect(server.count("editCard")).toBe(0);
    expect(value("Goal")).toBe("g23");
  });

  test("once the connection is back, Save is enabled and sends the typed value", async () => {
    const { server, page, user } = await open();
    await user.clear(field("Goal"));
    await user.type(field("Goal"), "g2");
    act(() => {
      page.source().fail();
    });
    await settle();
    await user.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await settle(8);
    const save = within(dialog()).getByRole<HTMLButtonElement>("button", { name: "Save" });
    expect(save.disabled).toBe(false);
    await user.click(save);
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 1, goal: "g2" },
    ]);
  });
});

describe("edits made elsewhere reach the board", () => {
  async function openBoard(extra: ReturnType<typeof makeCard>[] = []) {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: A, title: "Old" }), ...extra],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    return { server, page };
  }

  test("the tile shows the new title within the event, marked updated", async () => {
    const { server, page } = await openBoard();
    await page.deliver(server.editElsewhere(A, { title: "New" }));
    expect(within(tile(A)).getByText("New")).toBeTruthy();
    expect(within(tile(A)).queryByText("Old")).toBeNull();
    expect(tile(A).getAttribute("data-marker")).toBe("updated");
  });

  test("only the edited card is read, never the whole list", async () => {
    const { server, page } = await openBoard([makeCard({ id: "task-0002" })]);
    const lists = server.count("listCards");
    await page.deliver(server.editElsewhere(A, { goal: "g9" }));
    expect(server.callsOf("getCard")).toEqual([{ kind: "getCard", board: "alpha", id: A }]);
    expect(server.count("listCards")).toBe(lists);
    expect(within(tile(A)).getByText("g9")).toBeTruthy();
  });

  test("a burst of ten edits of one card costs at most two reads", async () => {
    const { server, page } = await openBoard();
    const events = Array.from({ length: 10 }, (_unused, index) =>
      server.editElsewhere(A, { title: `Title ${String(index)}` }),
    );
    await page.deliver(...events);
    await settle(8);
    expect(server.count("getCard")).toBeLessThanOrEqual(2);
    expect(within(tile(A)).getByText("Title 9")).toBeTruthy();
  });

  test("an edit of a card the page does not hold reads the list", async () => {
    const { server, page } = await openBoard();
    const other = makeCard({ id: "task-0007", title: "New one" });
    server.cards.push(other);
    const lists = server.count("listCards");
    await page.deliver({
      id: "evt",
      at: other.updated,
      source: "board",
      kind: "card.updated",
      board: "alpha",
      card: other.id,
      lane: "inbox",
      revision: 2,
      fields: ["title"],
      key: "k",
      actor: "x",
    });
    await settle(8);
    expect(server.count("listCards")).toBeGreaterThan(lists);
    expect(within(tile("task-0007")).getByText("New one")).toBeTruthy();
  });

  test("an event that is not newer than the page's card changes nothing", async () => {
    const { server, page } = await openBoard();
    const event = server.editElsewhere(A, { title: "New" });
    await page.deliver(event);
    const reads = server.count("getCard");
    await page.deliver(event, { ...event, revision: 1 });
    expect(server.count("getCard")).toBe(reads);
  });

  test("an edit on another board does not show and does not change that board's waiting count", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [
        makeCard({ id: A }),
        makeCard({ id: "task-0005", board: "beta", title: "Beta card", lane: "approve" }),
      ],
    );
    const page = await renderApp(server, { path: "/boards/alpha" });
    const betaTab = () => screen.getByRole("button", { name: /beta/ }).textContent;
    const before = betaTab();
    await page.deliver(server.editElsewhere("task-0005", { title: "Beta edited" }));
    expect(screen.queryByText("Beta card")).toBeNull();
    expect(screen.queryByText("Beta edited")).toBeNull();
    expect(betaTab()).toBe(before);
    expect(laneCount("Inbox")).toBe("1");
  });
});
