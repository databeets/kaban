import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const C = "task-0003";
const dialog = () => screen.getByRole("dialog", { name: /^task-/ });
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const lane = () => within(dialog()).getByText("Lane").nextElementSibling?.textContent;
const moveButton = () =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` });
const inLane = (name: string) =>
  within(screen.getByRole("group", { name }))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));

async function open(cardLane: "inbox" | "approve", extra: Record<string, unknown> = {}) {
  const server = new FakeServer(
    [board("alpha")],
    [makeCard({ id: A, lane: cardLane, revision: 1, ...extra })],
  );
  const page = await renderApp(server, { path: `/boards/alpha/cards/${A}` });
  await settle(8);
  return { server, page, user: userEvent.setup() };
}

describe("moving from the panel", () => {
  test("offers the seven other lanes and sends the move with the revision the panel read", async () => {
    const { server, user } = await open("inbox");
    await user.click(moveButton());
    expect(
      within(dialog())
        .getAllByRole("menuitem")
        .map((item) => item.textContent),
    ).toEqual(["Backlog", "Propose", "Approve", "Implement", "Verify", "Needs input", "Archive"]);
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle(8);
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "propose", revision: 1 },
    ]);
    expect(dialog()).toBeTruthy();
    expect(lane()).toBe("Propose");
    expect(inLane("Propose")).toEqual([A]);
    expect(document.activeElement).toBe(moveButton());
  });

  test("leaving a gate asks first, in a confirmation above the panel", async () => {
    const { server, user } = await open("approve");
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Implement" }));
    const confirm = screen.getByRole("dialog", { name: `Approve ${A}` });
    expect(confirm.textContent).toContain("Approve");
    expect(confirm.textContent).toContain("Implement");
    expect(within(confirm).getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(within(confirm).getByRole("button", { name: "Cancel" })).toBeTruthy();
    // The confirmation is not inside the inert board.
    expect(confirm.closest("[inert]")).toBeNull();
    expect(server.count("moveCard")).toBe(0);
    await user.click(within(confirm).getByRole("button", { name: "Approve" }));
    await settle(8);
    expect(server.callsOf("moveCard")[0]).toMatchObject({ lane: "implement", revision: 1 });
    expect(lane()).toBe("Implement");
    expect(document.activeElement).toBe(moveButton());
  });

  test("cancelling the confirmation sends nothing and gives the focus back to the move control", async () => {
    const { server, user } = await open("approve");
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Implement" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(document.activeElement).toBe(moveButton());
    expect(lane()).toBe("Approve");
  });

  test("unsaved changes survive the move, and the next save is based on the move's revision", async () => {
    const { server, user } = await open("inbox");
    await user.type(field("Goal"), "g2");
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle(8);
    expect(value("Goal")).toBe("g2");
    expect(lane()).toBe("Propose");
    expect(within(dialog()).getByText("Unsaved changes")).toBeTruthy();
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 2, goal: "g2" },
    ]);
  });

  test("a move refused because the card changed leaves the card and the fields as they were, with a notice", async () => {
    const { server, user } = await open("approve");
    await user.type(field("Goal"), "g2");
    // Someone edits the text meanwhile; no event reaches the page.
    server.editElsewhere(A, { body: "changed" });
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Implement" }));
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await settle(8);
    expect(screen.getAllByRole("alert").some((item) => item.textContent?.includes(A))).toBe(true);
    expect(inLane("Approve")).toEqual([A]);
    expect(value("Goal")).toBe("g2");
    expect(lane()).toBe("Approve");
  });

  test("closing the notice about a refused move puts the focus in the panel, not on the inert board", async () => {
    const { server, user } = await open("inbox");
    server.failNext("moveCard", { ok: false, kind: "refused", status: 400, error: "nope" });
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Propose" }));
    await settle(8);
    const close = screen.getByRole("button", { name: "Close notice" });
    await user.click(close);
    expect(screen.queryByRole("button", { name: "Close notice" })).toBeNull();
    expect(dialog().contains(document.activeElement)).toBe(true);
  });

  test("a notice about a move whose control is gone falls back to the panel's heading", async () => {
    const { server, user } = await open("approve");
    server.editElsewhere(A, { body: "changed" });
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Implement" }));
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await settle(8);
    // The confirmation that held the focus is gone, and the card's tile is in the inert board.
    await user.click(screen.getByRole("button", { name: "Close notice" }));
    expect(document.activeElement).toBe(within(dialog()).getByRole("heading", { level: 2 }));
  });

  test("the move control is disabled while the connection is down", async () => {
    const { page } = await open("inbox");
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(moveButton().disabled).toBe(true);
  });

  test("a card on a board where the move changes the lane shows it in the panel", async () => {
    const { server, user } = await open("inbox", { title: "Pick a store" });
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Archive" }));
    await waitFor(() => {
      expect(lane()).toBe("Archive");
    });
    expect(server.detail(A).lane).toBe("archive");
  });
});

describe("dependencies in the panel", () => {
  async function openChain(id: string, cards: ReturnType<typeof makeCard>[]) {
    const server = new FakeServer([board("alpha")], cards);
    await renderApp(server, { path: `/boards/alpha/cards/${id}` });
    await settle(8);
    return { server, user: userEvent.setup() };
  }
  const options = () =>
    within(screen.getByRole("listbox", { name: "Matching cards" }))
      .queryAllByRole("option")
      .map((option) => option.textContent?.slice(0, 9));

  test("a picked card shows its id and its lane, with a control to remove it", async () => {
    await openChain(C, [
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: C, depends_on: [A] }),
    ]);
    const chips = within(dialog()).getByRole("list", { name: "Picked dependencies" });
    expect(chips.textContent).toContain(A);
    expect(chips.textContent).toContain("Approve");
    expect(within(chips).getByRole("button", { name: `Remove ${A}` })).toBeTruthy();
  });

  test("the card itself and the cards that depend on it are not offered", async () => {
    const { user } = await openChain(C, [
      makeCard({ id: A, title: "Task A" }),
      makeCard({ id: "task-0002", title: "Task B", depends_on: [C] }),
      makeCard({ id: C, title: "Task C" }),
    ]);
    await user.type(field("Depends on"), "task");
    expect(options()).toEqual([A]);
  });

  test("a chain of three: a card that depends on it through another is not offered either", async () => {
    // task-0001 depends on task-0002, which depends on task-0003 (the open card).
    const { user } = await openChain(C, [
      makeCard({ id: A, title: "Top", depends_on: ["task-0002"] }),
      makeCard({ id: "task-0002", title: "Middle", depends_on: [C] }),
      makeCard({ id: C, title: "Bottom" }),
      makeCard({ id: "task-0004", title: "Free" }),
    ]);
    await user.type(field("Depends on"), "t");
    expect(options()).toEqual(["task-0004"]);
  });

  test("a card already picked is not offered again", async () => {
    const { user } = await openChain(C, [
      makeCard({ id: A, title: "Task A" }),
      makeCard({ id: "task-0002", title: "Task B" }),
      makeCard({ id: C, title: "Task C", depends_on: [A] }),
    ]);
    await user.type(field("Depends on"), "task");
    expect(options()).toEqual(["task-0002"]);
  });

  test("removing the last dependency sends an empty list", async () => {
    const { server, user } = await openChain(C, [
      makeCard({ id: A }),
      makeCard({ id: C, depends_on: [A], revision: 1 }),
    ]);
    await user.click(within(dialog()).getByRole("button", { name: `Remove ${A}` }));
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    await settle(8);
    expect(server.callsOf("editCard").map((call) => call.body)).toEqual([
      { revision: 1, depends_on: [] },
    ]);
  });
});
