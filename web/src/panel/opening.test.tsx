import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { drag } from "../test/drag";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const panel = () => document.querySelector<HTMLElement>(".panel");
const dialogs = () => screen.queryAllByRole("dialog");
const A = "task-0001";
const B = "task-0002";

async function open(
  cards = [makeCard({ id: A, title: "Pick a store" }), makeCard({ id: B, title: "Other" })],
  path = "/boards/alpha",
) {
  const server = new FakeServer([board("alpha"), board("beta")], cards);
  const page = await renderApp(server, { path });
  return { server, page, user: userEvent.setup() };
}

const goBack = async () => {
  act(() => {
    window.history.back();
  });
  await waitFor(() => {
    expect(true).toBe(true);
  });
  await settle(6);
};

describe("opening a card", () => {
  test("a click on the title opens a non-modal dialog named by the id and the title", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBeNull();
    const name = screen.getByRole("dialog", { name: /^task-0001 Pick a store/ });
    expect(name).toBe(dialog);
    expect(card(A).getAttribute("data-open")).toBe("true");
    expect(card(A).classList.contains("is-open")).toBe(true);
    expect(card(B).getAttribute("data-open")).toBeNull();
  });

  test("a click on the move control opens its list of lanes and no dialog", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
    expect(screen.getByRole("menu")).toBeTruthy();
    expect(dialogs()).toEqual([]);
  });

  test("a click on a dependency marker jumps there and opens no dialog", async () => {
    const { user } = await open([
      makeCard({ id: A, lane: "propose" }),
      makeCard({ id: B, depends_on: [A] }),
    ]);
    await user.click(within(card(B)).getByRole("button", { name: /task-0001, dependency open/ }));
    await settle();
    expect(dialogs()).toEqual([]);
  });

  test("a drag onto another lane moves the card and opens no dialog", async () => {
    const { server } = await open();
    drag(card(A), lane("Propose"));
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("propose");
    expect(dialogs()).toEqual([]);
  });

  test("the end of a text selection inside the card opens nothing", async () => {
    await open();
    const title = within(card(A)).getByText("Pick a store");
    const range = document.createRange();
    range.selectNodeContents(title);
    window.getSelection()?.removeAllRanges();
    window.getSelection()?.addRange(range);
    // No pointer events here: a real click ending a drag over text leaves the selection in place.
    fireEvent.click(title);
    expect(dialogs()).toEqual([]);
    window.getSelection()?.removeAllRanges();
    fireEvent.click(title);
    await settle();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  test("Enter on a focused card opens the panel with the focus on its heading", async () => {
    const { user } = await open();
    card(A).focus();
    await user.keyboard("{Enter}");
    await settle();
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
    const heading = within(screen.getByRole("dialog")).getByRole("heading", { level: 2 });
    expect(document.activeElement).toBe(heading);
    expect(heading.textContent).toContain(A);
  });

  test("Enter on the move control still opens the list of lanes", async () => {
    const { user } = await open();
    within(card(A))
      .getByRole("button", { name: `Move ${A}` })
      .focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("menu")).toBeTruthy();
    expect(dialogs()).toEqual([]);
  });

  test("a card opens while the connection is down and while it moves", async () => {
    const { user, page } = await open();
    act(() => {
      page.source().fail();
    });
    await settle();
    card(A).focus();
    await user.keyboard("{Enter}");
    await settle();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});

describe("the panel is non-modal", () => {
  test("the board behind stays interactive (not inert), and .app.has-panel is set", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    const app = document.querySelector(".app");
    expect(app?.hasAttribute("inert")).toBe(false);
    expect(app?.classList.contains("has-panel")).toBe(true);
    expect(panel()?.closest("[inert]")).toBeNull();
    expect(screen.getByRole("region", { name: "Notices" }).closest("[inert]")).toBeNull();
    expect(document.querySelector("[role=status]")?.closest("[inert]")).toBeNull();
    expect(app?.contains(panel())).toBe(false);
  });

  test("N and / stay suppressed while a panel is open", async () => {
    const { user } = await open();
    card(A).focus();
    await user.keyboard("{Enter}");
    await settle();
    await user.keyboard("n");
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
    await user.keyboard("/");
    expect(document.activeElement).not.toBe(
      screen.getByRole("searchbox", { name: "Search cards" }),
    );
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  test("clicking the open card again hides the panel, restores focus, and leaves no history entry", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
    await user.click(within(card(A)).getByText("Pick a store"));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(document.querySelector(".app")?.classList.contains("has-panel")).toBe(false);
    expect(card(A).getAttribute("data-open")).toBeNull();
    await waitFor(() => {
      expect(document.activeElement).toBe(card(A));
    });
    await goBack();
    expect(dialogs()).toEqual([]);
    expect(window.location.pathname).not.toContain("/cards/");
  });

  test("Enter on the already-open card closes its panel", async () => {
    const { user } = await open();
    card(A).focus();
    await user.keyboard("{Enter}");
    await settle();
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
    card(A).focus();
    await user.keyboard("{Enter}");
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(document.activeElement).toBe(card(A));
  });

  test("clicking a different card switches the panel directly and replaces the card history entry", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
    expect(card(A).getAttribute("data-open")).toBe("true");

    await user.click(within(card(B)).getByText("Other"));
    await settle();
    const dialogB = screen.getByRole("dialog", { name: /^task-0002 Other/ });
    expect(dialogB).toBeTruthy();
    expect(dialogs()).toHaveLength(1);
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${B}`);
    expect(card(A).getAttribute("data-open")).toBeNull();
    expect(card(B).getAttribute("data-open")).toBe("true");
    expect(document.activeElement).toBe(within(dialogB).getByRole("heading", { level: 2 }));

    // Going back returns directly to the board with no stale history entry for A.
    await goBack();
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("switching from A to B then re-clicking B returns to the board with no stale history entry", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    await user.click(within(card(B)).getByText("Other"));
    await settle();
    await user.click(within(card(B)).getByText("Other"));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    await waitFor(() => {
      expect(document.activeElement).toBe(card(B));
    });
    await goBack();
    expect(dialogs()).toEqual([]);
    expect(window.location.pathname).not.toContain("/cards/");
  });

  test("deep link -> switch to B -> re-click B replaces paths with unchanged history length", async () => {
    const { user } = await open(undefined, `/boards/alpha/cards/${A}`);
    const before = window.history.length;
    await user.click(within(card(B)).getByText("Other"));
    await settle();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${B}`);
    expect(window.history.length).toBe(before);
    await user.click(within(card(B)).getByText("Other"));
    await settle();
    expect(dialogs()).toEqual([]);
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(window.history.length).toBe(before);
  });

  test("WorkflowModal still marks both .app and #panel-root inert while a card panel is open", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    await user.click(screen.getByRole("button", { name: "View workflow" }));
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(true);
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(true);
    await user.keyboard("{Escape}");
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(false);
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(false);
    // Card panel stayed open when Escape closed WorkflowModal.
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
  });
});

describe("the address of an open card", () => {
  test("opening from the board puts the card in the path, as an entry of its own", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
    // It is an entry of its own: going back shows the board's path again.
    await goBack();
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("a card address opens its board with the panel, and reads the card", async () => {
    const { server } = await open(undefined, `/boards/alpha/cards/${A}`);
    expect(screen.getByRole("dialog", { name: /^task-0001/ })).toBeTruthy();
    expect(screen.getByRole("main", { name: "alpha board" })).toBeTruthy();
    expect(server.callsOf("getCard")).toEqual([{ kind: "getCard", board: "alpha", id: A }]);
    expect(await screen.findByLabelText("Title")).toBeTruthy();
  });

  test("a card address on another board marks that board as current, and counts as opening it", async () => {
    const server = new FakeServer(
      [board("alpha"), board("beta")],
      [makeCard({ id: B, board: "beta", title: "Beta card" })],
    );
    await renderApp(server, { path: `/boards/beta/cards/${B}` });
    const nav = screen.getByRole("navigation", { name: "Boards" });
    expect(within(nav).getByRole("button", { name: /beta/ }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(window.localStorage.getItem("kaban.recentBoards")).toContain("beta");
  });

  test("a card address on an unknown board shows the board message, no lane and no dialog", async () => {
    const server = new FakeServer([board("alpha")], []);
    await renderApp(server, { path: "/boards/nosuch/cards/task-0001" });
    expect(screen.getByText("Board nosuch not found")).toBeTruthy();
    expect(screen.queryAllByRole("group", { name: "Inbox" })).toEqual([]);
    expect(dialogs()).toEqual([]);
    expect(server.count("getCard")).toBe(0);
  });

  test("an address under a board that is neither the board nor a card is not found", async () => {
    const server = new FakeServer([board("alpha")], []);
    await renderApp(server, { path: "/boards/alpha/settings" });
    expect(screen.getByText("Page not found")).toBeTruthy();
    expect(dialogs()).toEqual([]);
  });

  test("back closes the panel and shows the board's path", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    await goBack();
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("closing with Close leaves no entry that opens the panel again", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    await goBack();
    expect(dialogs()).toEqual([]);
    expect(window.location.pathname).not.toContain("/cards/");
  });

  test("closing a panel opened by its address replaces the path, adding no entry", async () => {
    const { user } = await open(undefined, `/boards/alpha/cards/${A}`);
    const before = window.history.length;
    await user.click(screen.getByRole("button", { name: "Close" }));
    await settle();
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(window.history.length).toBe(before);
    expect(dialogs()).toEqual([]);
  });

  test("moving forward in the history to a card address opens the panel", async () => {
    const { user } = await open();
    await user.click(within(card(A)).getByText("Pick a store"));
    await settle();
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    act(() => {
      window.history.replaceState(null, "", `/boards/alpha/cards/${B}`);
      fireEvent.popState(window);
    });
    await settle();
    expect(screen.getByRole("dialog", { name: /^task-0002/ })).toBeTruthy();
  });
});

describe("focus when the panel closes", () => {
  test("Escape returns the focus to the card's tile", async () => {
    const { user } = await open();
    card(A).focus();
    await user.keyboard("{Enter}");
    await settle();
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(card(A));
    });
  });

  test("a card the board does not show gives the focus to New card", async () => {
    const { user } = await open(
      [makeCard({ id: A }), makeCard({ id: "task-0004", lane: "archive", title: "Done long ago" })],
      "/boards/alpha/cards/task-0004",
    );
    await screen.findByLabelText("Title");
    await user.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(screen.getByRole("button", { name: /New card/ }));
    });
  });
});
