import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { drag } from "../test/drag";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import type { LaneSlug } from "../workflow/types";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const inLane = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const confirmation = () => screen.queryByRole("dialog");

const A = "task-0001";

async function open(cardLane: LaneSlug) {
  const server = new FakeServer([board("alpha")], [makeCard({ id: A, lane: cardLane })]);
  const page = await renderApp(server, { path: "/boards/alpha" });
  return { server, page, user: userEvent.setup() };
}

describe("leaving a gate asks first", () => {
  test("a drag out of Approve shows the confirmation and sends nothing yet", async () => {
    const { server } = await open("approve");
    drag(card(A), lane("Implement"));
    await settle();
    const dialog = confirmation() as HTMLElement;
    expect(dialog.textContent).toContain(A);
    expect(dialog.textContent).toContain("Approve");
    expect(dialog.textContent).toContain("Implement");
    expect(within(dialog).getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toBeTruthy();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Approve")).toEqual([A]);
  });

  test("confirming sends the move", async () => {
    const { server, user } = await open("approve");
    drag(card(A), lane("Implement"));
    await settle();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "implement" },
    ]);
    expect(inLane("Implement")).toEqual([A]);
    expect(confirmation()).toBeNull();
  });

  test("Cancel and Escape close it, send nothing and leave the card", async () => {
    const { server, user } = await open("verify");
    drag(card(A), lane("Archive"));
    await settle();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(confirmation()).toBeNull();
    drag(card(A), lane("Archive"));
    await settle();
    await user.keyboard("{Escape}");
    expect(confirmation()).toBeNull();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Verify")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
  });

  test("Enter confirms", async () => {
    const { server, user } = await open("verify");
    drag(card(A), lane("Archive"));
    await settle();
    await user.keyboard("{Enter}");
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("archive");
  });

  test("a keyboard move out of Verify asks too", async () => {
    const { server, user } = await open("verify");
    await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Needs input" }));
    const dialog = confirmation() as HTMLElement;
    expect(dialog.textContent).toContain(A);
    expect(dialog.textContent).toContain("Verify");
    expect(dialog.textContent).toContain("Needs input");
    expect(server.count("moveCard")).toBe(0);
  });

  test("entering a gate needs no confirmation", async () => {
    const { server } = await open("propose");
    drag(card(A), lane("Approve"));
    await settle();
    expect(confirmation()).toBeNull();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("approve");
  });

  test("a move from another lane needs no confirmation", async () => {
    const { server } = await open("implement");
    drag(card(A), lane("Verify"));
    await settle();
    expect(confirmation()).toBeNull();
    expect(server.count("moveCard")).toBe(1);
  });
});

describe("the confirm control names the decision", () => {
  test("out of Approve", async () => {
    const { user } = await open("approve");
    const expected: [string, string][] = [
      ["Implement", "Approve"],
      ["Propose", "Send back"],
      ["Inbox", "Send back"],
      ["Archive", "Drop"],
      ["Verify", "Move"],
    ];
    for (const [target, name] of expected) {
      await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
      await user.click(screen.getByRole("menuitem", { name: target }));
      const dialog = confirmation() as HTMLElement;
      expect(within(dialog).getByRole("button", { name })).toBeTruthy();
      await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    }
  });

  test("out of Verify", async () => {
    const { user } = await open("verify");
    const expected: [string, string][] = [
      ["Archive", "Accept"],
      ["Implement", "Reject"],
      ["Needs input", "Move"],
    ];
    for (const [target, name] of expected) {
      await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
      await user.click(screen.getByRole("menuitem", { name: target }));
      const dialog = confirmation() as HTMLElement;
      expect(within(dialog).getByRole("button", { name })).toBeTruthy();
      await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    }
  });
});

describe("moving with the keyboard", () => {
  test("a keyboard-only move: open the control, choose a lane, focus follows the card", async () => {
    const { server, user } = await open("inbox");
    // Enter on the card opens its panel, so the move control is reached by its own stop.
    within(card(A))
      .getByRole("button", { name: `Move ${A}` })
      .focus();
    await user.keyboard("{Enter}");
    const menu = screen.getByRole("menu", { name: /Move/ });
    expect(within(menu).getAllByRole("menuitem")[0]).toBe(document.activeElement);
    await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}");
    expect((document.activeElement as HTMLElement).textContent).toBe("Implement");
    await user.keyboard("{Enter}");
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "implement" },
    ]);
    expect(inLane("Implement")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
  });

  test("the control lists exactly the other seven lanes", async () => {
    const { user } = await open("approve");
    await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
    expect(screen.getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "Backlog",
      "Inbox",
      "Propose",
      "Implement",
      "Verify",
      "Needs input",
      "Archive",
    ]);
  });

  test("Escape closes the control, keeps focus on the card and moves nothing", async () => {
    const { server, user } = await open("inbox");
    await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(card(A));
    expect(server.count("moveCard")).toBe(0);
  });

  test("Shift and the right arrow move to the next lane and keep focus", async () => {
    const { server, user } = await open("inbox");
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "propose" },
    ]);
    expect(inLane("Propose")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
  });

  test("Needs input is followed by Archive", async () => {
    const { server, user } = await open("needs-input");
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("archive");
  });

  test("Shift and the left arrow out of Verify asks first, as Reject", async () => {
    const { server, user } = await open("verify");
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    const dialog = confirmation() as HTMLElement;
    expect(within(dialog).getByRole("button", { name: "Reject" })).toBeTruthy();
    expect(dialog.textContent).toContain("Verify");
    expect(dialog.textContent).toContain("Implement");
    expect(server.count("moveCard")).toBe(0);
  });

  test("Shift and the left arrow from Inbox moves to the closed Backlog rail and focuses it", async () => {
    const { server, user } = await open("inbox");
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("backlog");
    expect(inLane("Inbox")).toEqual([]);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Backlog, 1" }));
  });

  test("nothing happens beyond Backlog", async () => {
    const { server, user } = await open("backlog");
    await user.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Backlog")).toEqual([A]);
  });

  test("a move from the menu is announced", async () => {
    const { user } = await open("inbox");
    await user.click(within(card(A)).getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Implement" }));
    await waitFor(() => {
      expect(screen.getByRole("status").textContent).toContain("Implement");
    });
  });
});
