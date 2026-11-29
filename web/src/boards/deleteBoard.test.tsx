import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import type { Rendered } from "../test/harness";
import { cardsWording } from "./DeleteBoardDialog";

// The `web-board-delete` scenarios: boards `alpha` (`Alpha project`) and `beta` (`Beta work`),
// `beta` holding three cards, the user on `/boards/beta` with the live connection up.

const nav = () => screen.getByRole("navigation", { name: "Boards" });
const tabs = () =>
  within(nav())
    .queryAllByRole("button")
    .map((button) => /\(([a-z0-9]+)\)/.exec(button.getAttribute("aria-label") ?? "")?.[1])
    .filter((key): key is string => key !== undefined);
const status = () => document.querySelector('[role="status"]')?.textContent ?? "";

function standard(): FakeServer {
  return new FakeServer(
    [board("alpha", "Alpha project"), board("beta", "Beta work")],
    [
      makeCard({ id: "task-0001", board: "beta", title: "One" }),
      makeCard({ id: "task-0002", board: "beta", title: "Two", lane: "propose" }),
      makeCard({ id: "task-0003", board: "beta", title: "Three", lane: "archive" }),
      makeCard({ id: "task-0004", board: "alpha", title: "Alpha card" }),
    ],
  );
}

async function openDialog(): Promise<HTMLElement> {
  await userEvent.click(screen.getByRole("button", { name: "More" }));
  await userEvent.click(screen.getByRole("menuitem", { name: "Delete this board" }));
  return screen.getByRole("dialog", { name: /^Delete board / });
}

const field = (dialog: HTMLElement) => within(dialog).getByRole<HTMLInputElement>("textbox");
const deleteButton = (dialog: HTMLElement) =>
  within(dialog).getByRole<HTMLButtonElement>("button", { name: "Delete board" });

describe("Delete control in More", () => {
  test("is the last control, after New board and set apart from it", async () => {
    await renderApp(standard(), { path: "/boards/beta" });
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    const items = screen.getAllByRole("menuitem");
    expect(items.at(-1)?.textContent).toBe("Delete this board");
    expect(items.at(-2)?.textContent).toContain("New board");
    expect(items.at(-1)?.previousElementSibling?.className).toBe("sep");
  });

  test("is not offered when no board is shown", async () => {
    await renderApp(standard(), { path: "/boards/nosuch" });
    expect(screen.getByText("Board nosuch not found")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.queryByRole("menuitem", { name: "Delete this board" })).toBeNull();
  });

  test("nothing outside More is named Delete", async () => {
    await renderApp(standard(), { path: "/boards/beta" });
    await screen.findByText("One");
    const named = [...document.querySelectorAll("button, a, [role=button], input")].filter(
      (element) =>
        (element.getAttribute("aria-label") ?? element.textContent ?? "").includes("Delete"),
    );
    expect(named).toEqual([]);
  });
});

describe("The delete dialog", () => {
  test("a modal dialog named after the board, with what goes and where it is kept", async () => {
    await renderApp(standard(), { path: "/boards/beta" });
    await screen.findByText("One");
    const dialog = await openDialog();
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(screen.getByRole("dialog", { name: "Delete board Beta work" })).toBe(dialog);
    expect(dialog.textContent).toContain("beta");
    expect(dialog.textContent).toContain("Its 3 cards go with it.");
    expect(dialog.textContent).toContain("Nothing is erased: its data is kept in the database.");
    expect(document.activeElement).toBe(
      within(dialog).getByRole("textbox", { name: "Type beta to confirm" }),
    );
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeTruthy();
    // The board behind it is inert while it is open.
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(true);
  });

  test("the wording for one card and for none", async () => {
    expect(cardsWording(0)).toBe("It has no cards.");
    expect(cardsWording(1)).toBe("Its 1 card goes with it.");
    expect(cardsWording(2)).toBe("Its 2 cards go with it.");
    const server = new FakeServer(
      [board("alpha"), board("empty")],
      [makeCard({ id: "task-0001", board: "alpha" })],
    );
    await renderApp(server, { path: "/boards/alpha" });
    await settle();
    expect((await openDialog()).textContent).toContain("Its 1 card goes with it.");
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(nav()).getByRole("button", { name: /\(empty\)/ }));
    await settle();
    expect((await openDialog()).textContent).toContain("It has no cards.");
  });

  test("the board's name is isolated for text direction in the heading", async () => {
    const name = `\u202eevil`;
    const server = new FakeServer([board("rtl", name)]);
    await renderApp(server, { path: "/boards/rtl" });
    const dialog = await openDialog();
    const heading = within(dialog).getByRole("heading");
    const isolated = [...heading.querySelectorAll("bdi")].find((el) => el.textContent === name);
    expect(isolated).toBeTruthy();
    expect(screen.getByRole("dialog", { name: `Delete board ${name}` })).toBe(dialog);
  });
});

describe("Typing the key enables the delete", () => {
  test("disabled until the key is typed, and Enter sends nothing meanwhile", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "bet");
    expect(deleteButton(dialog).disabled).toBe(true);
    await userEvent.keyboard("{Enter}");
    expect(server.count("deleteBoard")).toBe(0);
    expect(screen.getByRole("dialog")).toBe(dialog);
  });

  test("letter case and spaces count", async () => {
    await renderApp(standard(), { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "Beta");
    expect(deleteButton(dialog).disabled).toBe(true);
    await userEvent.clear(field(dialog));
    await userEvent.type(field(dialog), "beta ");
    expect(deleteButton(dialog).disabled).toBe(true);
    await userEvent.type(field(dialog), "{Backspace}");
    expect(deleteButton(dialog).disabled).toBe(false);
    await userEvent.type(field(dialog), "x");
    expect(deleteButton(dialog).disabled).toBe(true);
  });

  test("enabled by the exact key", async () => {
    await renderApp(standard(), { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    expect(deleteButton(dialog).disabled).toBe(false);
  });
});

describe("Cancel deletes nothing", () => {
  test("Cancel after typing the key", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("deleteBoard")).toBe(0);
    expect(window.location.pathname).toBe("/boards/beta");
    expect(screen.getByText("One")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "More" }));
  });

  test("Escape", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    await openDialog();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.count("deleteBoard")).toBe(0);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "More" }));
  });
});

describe("The delete request", () => {
  test("one request with the owner and the key", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    expect(server.callsOf("deleteBoard")).toEqual([
      { kind: "deleteBoard", key: "beta", body: { actor: "owner", confirm: "beta" } },
    ]);
  });

  test("while the delete waits, the field and the button are disabled and nothing more is sent", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    const held = server.holdNext("deleteBoard");
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await userEvent.click(deleteButton(dialog));
    await userEvent.keyboard("{Enter}");
    expect(deleteButton(dialog).disabled).toBe(true);
    expect(field(dialog).disabled).toBe(true);
    expect(server.count("deleteBoard")).toBe(1);
    await act(async () => {
      held.release();
      await Promise.resolve();
    });
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("After a delete", () => {
  test("the page goes to the default board and says so", async () => {
    window.localStorage.setItem("kaban.recentBoards", JSON.stringify(["alpha"]));
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    await screen.findByText("One");
    const seen: string[] = [];
    const watcher = new MutationObserver(() => {
      seen.push(document.body.textContent);
    });
    watcher.observe(document.body, { subtree: true, childList: true, characterData: true });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    watcher.disconnect();
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(await screen.findByText("Alpha card")).toBeTruthy();
    expect(tabs()).toEqual(["alpha"]);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.queryByRole("menuitem", { name: /\(beta\)/ })).toBeNull();
    expect(status()).toContain("Board beta deleted.");
    expect(seen.some((text) => text.includes("Board beta not found"))).toBe(false);
    // The recency list no longer names it.
    expect(window.localStorage.getItem("kaban.recentBoards")).not.toContain("beta");
  });

  test("the event arriving before the answer shows no not-found either", async () => {
    const server = standard();
    const page = await renderApp(server, { path: "/boards/beta" });
    const held = server.holdNext("deleteBoard");
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await page.deliver(server.deleteElsewhere("beta"));
    expect(screen.queryByText("Board beta not found")).toBeNull();
    expect(screen.getByRole("dialog")).toBe(dialog);
    await act(async () => {
      held.release({
        ok: true,
        value: { board: board("beta", "Beta work"), cards: 3, deleted_at: "2026-01-01T00:00:00Z" },
      });
      await Promise.resolve();
    });
    await settle();
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(screen.queryByText("Board beta not found")).toBeNull();
    expect(status()).toContain("Board beta deleted.");
    expect(status()).not.toContain("was deleted");
  });

  test("Back does not return to the deleted board", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/alpha" });
    await screen.findByText("Alpha card");
    await userEvent.click(within(nav()).getByRole("button", { name: /\(beta\)/ }));
    await screen.findByText("One");
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    expect(window.location.pathname).toBe("/boards/alpha");
    await act(async () => {
      window.history.back();
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    await settle();
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(screen.getByText("Alpha card")).toBeTruthy();
  });
});

describe("Deleting the last board", () => {
  test("No boards yet, the create form, nothing in the top bar and no lanes", async () => {
    const server = new FakeServer([board("beta")], [makeCard({ id: "task-0001", board: "beta" })]);
    await renderApp(server, { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    expect(screen.getByText("No boards yet")).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Key" })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Name" })).toBeTruthy();
    expect(tabs()).toEqual([]);
    expect(document.querySelectorAll('[role="group"].lane, .lane').length).toBe(0);
  });
});

describe("Refused delete", () => {
  async function refusedWith(server: FakeServer, failure: Parameters<FakeServer["failNext"]>[1]) {
    await renderApp(server, { path: "/boards/beta" });
    await screen.findByText("One");
    server.failNext("deleteBoard", failure);
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    return dialog;
  }

  test("an agent is working: the dialog stays with the key and the server's words", async () => {
    const server = standard();
    const dialog = await refusedWith(server, {
      ok: false,
      kind: "refused",
      status: 409,
      error: "board beta cannot be deleted while an agent is working on task-0002",
    });
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(field(dialog).value).toBe("beta");
    expect(dialog.textContent).toContain("task-0002");
    expect(screen.getByText("Two")).toBeTruthy();
    expect(deleteButton(dialog).disabled).toBe(false);
  });

  test("not an owner", async () => {
    const dialog = await refusedWith(standard(), {
      ok: false,
      kind: "address",
      status: 403,
      error: "only an owner of board beta may delete it",
    });
    expect(dialog.textContent).toContain("only an owner of board beta may delete it");
    expect(tabs()).toContain("beta");
  });

  test("the server failed", async () => {
    const dialog = await refusedWith(standard(), {
      ok: false,
      kind: "refused",
      status: 500,
      error: "could not move the folder",
    });
    expect(dialog.textContent).toContain("could not move the folder");
  });

  test("server text stays text", async () => {
    const dialog = await refusedWith(standard(), {
      ok: false,
      kind: "refused",
      status: 409,
      error: "<b>bold</b>",
    });
    expect(dialog.querySelector("b")).toBeNull();
    expect(dialog.textContent).toContain("<b>bold</b>");
  });
});

describe("Delete without an answer", () => {
  test("the dialog stays, says so, and the button is enabled again", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    server.failNext("deleteBoard", { ok: false, kind: "unreachable" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await settle();
    expect(screen.getByRole("dialog")).toBe(dialog);
    expect(dialog.textContent).toContain("Could not reach the Kaban server");
    expect(deleteButton(dialog).disabled).toBe(false);
  });

  test("the page follows the server when the board's event came meanwhile", async () => {
    const server = standard();
    const page = await renderApp(server, { path: "/boards/beta" });
    const held = server.holdNext("deleteBoard");
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    await userEvent.click(deleteButton(dialog));
    await page.deliver(server.deleteElsewhere("beta"));
    await act(async () => {
      held.release({ ok: false, kind: "unreachable" });
      await Promise.resolve();
    });
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(window.location.pathname).toBe("/boards/alpha");
  });
});

describe("Delete waits for the connection", () => {
  test("disabled with the reason while lost, the typed key kept, enabled again when live", async () => {
    const server = standard();
    const page: Rendered = await renderApp(server, { path: "/boards/beta" });
    const dialog = await openDialog();
    await userEvent.type(field(dialog), "beta");
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(deleteButton(dialog).disabled).toBe(true);
    expect(dialog.textContent).toContain("until the connection is back");
    expect(field(dialog).value).toBe("beta");
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 1100));
    });
    await page.connect();
    await waitFor(() => {
      expect(deleteButton(screen.getByRole("dialog")).disabled).toBe(false);
    });
    expect(field(screen.getByRole("dialog")).value).toBe("beta");
  });
});

describe("Delete by keyboard alone", () => {
  test("open More, reach the control, type the key, Tab to Delete board and press Enter", async () => {
    const server = standard();
    await renderApp(server, { path: "/boards/beta" });
    await screen.findByText("One");
    screen.getByRole("button", { name: "More" }).focus();
    await userEvent.keyboard("{Enter}");
    // The first item has the focus; the delete control is the last: ArrowUp wraps to it.
    await userEvent.keyboard("{ArrowUp}");
    expect(document.activeElement?.textContent).toBe("Delete this board");
    await userEvent.keyboard("{Enter}");
    const dialog = screen.getByRole("dialog");
    await userEvent.keyboard("beta");
    const outside: Element[] = [];
    for (let step = 0; step < 6; step += 1) {
      await userEvent.tab();
      if (!dialog.contains(document.activeElement)) outside.push(document.activeElement as Element);
      if (document.activeElement === deleteButton(dialog)) break;
    }
    // Round the dialog more than once: Tab never leaves it.
    for (let step = 0; step < 6; step += 1) {
      await userEvent.tab();
      if (!dialog.contains(document.activeElement)) outside.push(document.activeElement as Element);
    }
    expect(outside).toEqual([]);
    while (document.activeElement !== deleteButton(dialog)) await userEvent.tab();
    await userEvent.keyboard("{Enter}");
    await settle();
    expect(server.count("deleteBoard")).toBe(1);
  });
});
