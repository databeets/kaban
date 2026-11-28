import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const B = "task-0002";
const dialogs = () => screen.queryAllByRole("dialog");
const dialog = () => screen.getByRole("dialog");
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });

/** Opens the panel with a click on the card, so that going back has somewhere to go. */
async function open() {
  const server = new FakeServer(
    [board("alpha")],
    [makeCard({ id: A, title: "Pick a store" }), makeCard({ id: B, title: "Other" })],
  );
  const page = await renderApp(server, { path: "/boards/alpha" });
  const user = userEvent.setup();
  await user.click(within(tile(A)).getByText("Pick a store"));
  await settle(8);
  return { server, page, user };
}

const goBack = async () => {
  act(() => {
    window.history.back();
  });
  await new Promise((resolve) => setTimeout(resolve, 20));
  await settle(6);
};

describe("closing the panel", () => {
  test("Close with nothing changed closes it, sends nothing and shows the board's path", async () => {
    const { server, user } = await open();
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(server.count("editCard")).toBe(0);
  });

  test("Escape closes an open list first and the panel second", async () => {
    const { user } = await open();
    await user.click(field("Depends on"));
    expect(within(dialog()).getByRole("listbox")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(within(dialog()).queryByRole("listbox")).toBeNull();
    expect(dialogs()).toHaveLength(1);
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
  });

  test("Escape closes the move control's list first", async () => {
    const { user } = await open();
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    expect(within(dialog()).getByRole("menu")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(within(dialog()).queryByRole("menu")).toBeNull();
    expect(dialogs()).toHaveLength(1);
    expect(document.activeElement).toBe(
      within(dialog()).getByRole("button", { name: `Move ${A}` }),
    );
  });

  test("Escape with the gate confirmation open cancels the confirmation, not the panel", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, lane: "approve" })]);
    await renderApp(server, { path: `/boards/alpha/cards/${A}` });
    await settle(8);
    const user = userEvent.setup();
    await user.click(within(dialog()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(dialog()).getByRole("menuitem", { name: "Implement" }));
    expect(dialogs()).toHaveLength(2);
    await user.keyboard("{Escape}");
    expect(dialogs()).toHaveLength(1);
    expect(dialog().getAttribute("aria-modal")).toBe("true");
    expect(server.count("moveCard")).toBe(0);
  });
});

describe("closing with unsaved changes", () => {
  test("Close asks in the page, with Discard and Keep editing, and no browser dialog", async () => {
    const confirm = vi.spyOn(window, "confirm");
    const { user } = await open();
    await user.type(field("Goal"), "Draft");
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    const ask = within(dialog()).getByRole("alertdialog");
    expect(ask.textContent).toContain("unsaved changes");
    expect(within(ask).getByRole("button", { name: "Discard" })).toBeTruthy();
    expect(within(ask).getByRole("button", { name: "Keep editing" })).toBeTruthy();
    expect(document.activeElement).toBe(within(ask).getByRole("button", { name: "Keep editing" }));
    expect(confirm).not.toHaveBeenCalled();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
  });

  test("Keep editing returns to the fields as typed", async () => {
    const { user } = await open();
    await user.type(field("Goal"), "Draft");
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await user.click(within(dialog()).getByRole("button", { name: "Keep editing" }));
    expect(within(dialog()).queryByRole("alertdialog")).toBeNull();
    expect(value("Goal")).toBe("Draft");
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
  });

  test("Escape in the question means Keep editing", async () => {
    const { user } = await open();
    await user.type(field("Goal"), "Draft");
    await user.keyboard("{Escape}");
    expect(within(dialog()).getByRole("alertdialog")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(within(dialog()).queryByRole("alertdialog")).toBeNull();
    expect(dialogs()).toHaveLength(1);
    expect(value("Goal")).toBe("Draft");
  });

  test("Discard closes the panel, sends nothing and shows the board's path", async () => {
    const { server, user } = await open();
    await user.type(field("Goal"), "Draft");
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await user.click(within(dialog()).getByRole("button", { name: "Discard" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
    expect(window.location.pathname).toBe("/boards/alpha");
    expect(server.count("editCard")).toBe(0);
  });

  test("going back asks too, and the card's path comes back", async () => {
    const { user } = await open();
    await user.type(field("Goal"), "Draft");
    await goBack();
    expect(within(dialog()).getByRole("alertdialog").textContent).toContain("unsaved changes");
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
    expect(value("Goal")).toBe("Draft");
    // Discarding after that still leaves the board's path and no entry that reopens the card.
    await user.click(within(dialog()).getByRole("button", { name: "Discard" }));
    await new Promise((resolve) => setTimeout(resolve, 20));
    await settle(6);
    expect(dialogs()).toEqual([]);
    expect(window.location.pathname).toBe("/boards/alpha");
  });

  test("a card that was saved has nothing left to ask about", async () => {
    const { user } = await open();
    await user.type(field("Goal"), "Draft");
    await user.click(within(dialog()).getByRole("button", { name: "Save" }));
    await settle(8);
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(dialogs()).toEqual([]);
    });
  });
});
