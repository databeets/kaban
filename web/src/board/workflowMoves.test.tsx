import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { drag, dragOver } from "../test/drag";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { defaultWorkflow, documentReview, factory, variant } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const idsIn = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const A = "task-0001";

async function openWith(key: string, workflow: Workflow, cards: ReturnType<typeof makeCard>[]) {
  const server = new FakeServer([board(key)], cards);
  server.workflows[key] = workflow;
  const page = await renderApp(server, { path: `/boards/${key}` });
  return { server, page };
}

const docs = (laneSlug: string, extra = {}) =>
  openWith("docs", documentReview, [makeCard({ id: A, board: "docs", lane: laneSlug, ...extra })]);
const build = (laneSlug: string, extra = {}) =>
  openWith("build", factory, [makeCard({ id: A, board: "build", lane: laneSlug, ...extra })]);

async function menuOf(id: string): Promise<string[]> {
  await userEvent.click(screen.getByRole("button", { name: `Move ${id}` }));
  const names = within(screen.getByRole("menu", { name: `Move ${id} to` }))
    .getAllByRole("menuitem")
    .map((item) => item.textContent ?? "");
  await userEvent.keyboard("{Escape}");
  return names;
}

describe("the moves a menu offers", () => {
  test("out of Drafted only Open for comment", async () => {
    await docs("drafted");
    expect(await menuOf(A)).toEqual(["Open for comment"]);
  });

  test("out of Awaiting decision three lanes, in the workflow's order", async () => {
    await docs("awaiting-decision", { previous_lane: "revising" });
    expect(await menuOf(A)).toEqual(["Open for comment", "Revising", "Decided"]);
  });

  test("the way back from Needs input includes backlog, inbox, propose, previous lane, and archive", async () => {
    await build("needs-input", { previous_lane: "propose" });
    expect(await menuOf(A)).toEqual(["Backlog", "Inbox", "Propose", "Archive"]);
  });

  test("out of Inbox on the factory board", async () => {
    await build("inbox");
    expect(await menuOf(A)).toEqual(["Backlog", "Propose", "Archive"]);
  });

  test("out of Approve on the default board, the seven other lanes", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A, lane: "approve" })]);
    await renderApp(server, { path: "/boards/alpha" });
    expect(await menuOf(A)).toEqual([
      "Backlog",
      "Inbox",
      "Propose",
      "Implement",
      "Verify",
      "Needs input",
      "Archive",
    ]);
  });

  test("a name the workflow lists as a dispatcher is offered the dispatcher's moves", async () => {
    const dispatcherOwner = variant(documentReview, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["owner"] };
    });
    const { server } = await openWith("docs2", dispatcherOwner, [
      makeCard({ id: A, board: "docs2", lane: "revising" }),
    ]);
    expect(await menuOf(A)).toEqual(["Awaiting decision"]);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Awaiting decision" }));
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "docs2", id: A, lane: "awaiting-decision" },
    ]);
  });

  test("a name the workflow does not list counts as an agent: nothing is offered", async () => {
    const agentOwner = variant(documentReview, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["dispatcher"] };
    });
    await openWith("docs3", agentOwner, [makeCard({ id: A, board: "docs3", lane: "drafted" })]);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled).toBe(
      true,
    );
  });
});

describe("a card with no allowed move", () => {
  test("has its control disabled, says why, and Shift with an arrow sends nothing", async () => {
    const { server } = await docs("revising", { previous_lane: "open-for-comment" });
    const moveButton = screen.getByRole<HTMLButtonElement>("button", { name: `Move ${A}` });
    expect(moveButton.disabled).toBe(true);
    expect(moveButton.title).toBe("No moves allowed from Revising");
    const description = document.getElementById(card(A).getAttribute("aria-describedby") ?? "");
    expect(description?.textContent).toContain("No moves allowed");
    card(A).focus();
    await userEvent.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.count("moveCard")).toBe(0);
  });
});

describe("dropping a card", () => {
  test("on an allowed lane sends one move", async () => {
    const { server } = await docs("drafted");
    drag(card(A), lane("Open for comment"));
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "docs", id: A, lane: "open-for-comment" },
    ]);
    expect(idsIn("Open for comment")).toEqual([A]);
  });

  test("on a lane the workflow does not allow sets is-denied without a slot hint and opens the explainer", async () => {
    const { server } = await docs("drafted");
    dragOver(card(A), lane("Revising"));
    await settle();
    expect(lane("Revising").classList.contains("is-denied")).toBe(true);
    expect(lane("Revising").classList.contains("is-target")).toBe(false);
    expect(screen.queryByText("Move to Revising")).toBeNull();
    drag(card(A), lane("Revising"));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(idsIn("Drafted")).toEqual([A]);
    const dialog = screen.getByRole("dialog", { name: `Cannot move ${A} to Revising` });
    expect(dialog.textContent).toContain("does not allow moving cards from Drafted to Revising");
    expect(within(dialog).getByRole("button", { name: "Open for comment" })).toBeTruthy();
  });

  test("shows the hint on an allowed lane", async () => {
    await docs("drafted");
    dragOver(card(A), lane("Open for comment"));
    await settle();
    expect(lane("Open for comment").classList.contains("is-target")).toBe(true);
    expect(lane("Open for comment").classList.contains("is-denied")).toBe(false);
    expect(document.querySelector(".slot")?.textContent).toBe("Move to Open for comment");
  });

  test("on a closed rail moves it without opening the rail, and the count follows", async () => {
    const { server } = await build("inbox");
    expect(laneCount("Backlog")).toBe("0");
    drag(card(A), lane("Backlog"));
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("backlog");
    expect(laneCount("Backlog")).toBe("1");
    expect(screen.getByRole("button", { name: "Open Backlog, 1" })).toBeTruthy();
    expect(idsIn("Inbox")).toEqual([]);
  });

  test("from Needs input to Backlog succeeds directly without confirmation", async () => {
    const { server } = await build("needs-input", { previous_lane: "propose" });
    drag(card(A), lane("Backlog"));
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "build", id: A, lane: "backlog" },
    ]);
    expect(laneCount("Backlog")).toBe("1");
    expect(idsIn("Needs input")).toEqual([]);
  });

  test("on a closed rail the workflow does not allow sends nothing and opens the explainer", async () => {
    const { server } = await docs("drafted");
    drag(card(A), lane("Decided"));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(idsIn("Drafted")).toEqual([A]);
    expect(laneCount("Decided")).toBe("0/0");
    expect(screen.getByRole("dialog", { name: `Cannot move ${A} to Decided` })).toBeTruthy();
  });

  test("same-lane drop stays a silent cancel and does not open the explainer", async () => {
    const { server } = await build("propose");
    drag(card(A), lane("Propose"));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(idsIn("Propose")).toEqual([A]);
  });

  test("a card dropped on a blocked-lane hint still names its blockers on an agent lane", async () => {
    const server = new FakeServer(
      [board("alpha")],
      [
        makeCard({ id: "task-0001", lane: "approve" }),
        makeCard({ id: "task-0002", lane: "inbox", depends_on: ["task-0001"] }),
      ],
    );
    await renderApp(server, { path: "/boards/alpha" });
    dragOver(card("task-0002"), lane("Propose"));
    await settle();
    expect(screen.getByText(/Lands in Blocked/).textContent).toContain("task-0001 (Approve)");
  });
});

describe("disallowed move explainer popup", () => {
  test("explains wrong-actor refusal and lets the user pick a valid move", async () => {
    const { server } = await build("propose", { previous_lane: "inbox" });
    drag(card(A), lane("Approve"));
    await settle();
    const dialog = screen.getByRole("dialog", { name: `Cannot move ${A} to Approve` });
    expect(dialog.textContent).toContain("Only dispatcher can move cards from Propose to Approve");
    expect(dialog.textContent).toContain("you are acting as owner");
    expect(
      within(dialog)
        .getAllByRole("button")
        .map((btn) => btn.textContent ?? "")
        .filter((text) => !text.startsWith("Got it")),
    ).toEqual(["Backlog", "Inbox", "Archive"]);

    await userEvent.click(within(dialog).getByRole("button", { name: "Inbox" }));
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "build", id: A, lane: "inbox" },
    ]);
    expect(idsIn("Inbox")).toEqual([A]);
  });

  test("picking a valid target out of a gate opens GateConfirm", async () => {
    const { server } = await build("approve", { previous_lane: "propose" });
    drag(card(A), lane("Verify"));
    await settle();
    const explainer = screen.getByRole("dialog", { name: `Cannot move ${A} to Verify` });
    await userEvent.click(within(explainer).getByRole("button", { name: "Implement" }));
    expect(screen.queryByRole("dialog", { name: `Cannot move ${A} to Verify` })).toBeNull();
    const confirm = screen.getByRole("dialog", { name: `Approve ${A}` });
    expect(within(confirm).getByRole("button", { name: /^Approve/ })).toBeTruthy();
    expect(server.count("moveCard")).toBe(0);
  });

  test("explains @previous context on Needs input", async () => {
    await build("needs-input", { previous_lane: "propose" });
    drag(card(A), lane("Implement"));
    await settle();
    const dialog = screen.getByRole("dialog", { name: `Cannot move ${A} to Implement` });
    expect(dialog.textContent).toContain(
      "Returning to the previous lane only sends this card back to Propose",
    );
    expect(within(dialog).getByRole("button", { name: "Backlog" })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Propose" })).toBeTruthy();
  });

  test("when no moves are allowed for owner, names the actor that can move the card out", async () => {
    await docs("revising", { previous_lane: "open-for-comment" });
    drag(card(A), lane("Decided"));
    await settle();
    const dialog = screen.getByRole("dialog", { name: `Cannot move ${A} to Decided` });
    expect(dialog.textContent).toContain("No moves from Revising are allowed for owner");
    expect(dialog.textContent).toContain("only dispatcher can move cards out");
  });

  test("Escape, Got it, and backdrop close the explainer and restore focus to the card", async () => {
    await build("inbox");
    // Open & close with Escape
    drag(card(A), lane("Implement"));
    await settle();
    expect(screen.getByRole("dialog", { name: `Cannot move ${A} to Implement` })).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(card(A));

    // Open & close with Got it
    drag(card(A), lane("Implement"));
    await settle();
    await userEvent.click(screen.getByRole("button", { name: /^Got it/ }));
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(card(A));

    // Open & close with backdrop click
    drag(card(A), lane("Implement"));
    await settle();
    const backdrop = document.querySelector<HTMLElement>(".confirm-wrap");
    expect(backdrop).not.toBeNull();
    if (backdrop !== null) await userEvent.click(backdrop);
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(card(A));
  });

  test("auto-closes if the card moves elsewhere while the explainer is open", async () => {
    const { server, page } = await build("propose", { previous_lane: "inbox" });
    drag(card(A), lane("Approve"));
    await settle();
    expect(screen.getByRole("dialog", { name: `Cannot move ${A} to Approve` })).toBeTruthy();
    await page.deliver(server.moveElsewhere(A, "approve"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Shift with an arrow key", () => {
  test("asks first out of Verify when moving right to Land", async () => {
    const { server } = await build("verify", { previous_lane: "implement" });
    card(A).focus();
    await userEvent.keyboard("{Shift>}{ArrowRight}{/Shift}");
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /^Land/ })).toBeTruthy();
    expect(dialog.textContent).toContain("Verify");
    expect(dialog.textContent).toContain("Land");
    expect(server.count("moveCard")).toBe(0);
  });

  test("skips lanes the workflow does not allow when moving right out of Land", async () => {
    const { server } = await build("land", { previous_lane: "verify" });
    card(A).focus();
    await userEvent.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("archive");
  });

  test("with no allowed lane on that side nothing happens", async () => {
    const { server } = await docs("drafted");
    card(A).focus();
    await userEvent.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(idsIn("Drafted")).toEqual([A]);
  });

  test("on document-review the way right out of Drafted is Open for comment", async () => {
    const { server } = await docs("drafted");
    card(A).focus();
    await userEvent.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("open-for-comment");
  });
});

describe("the confirmation follows the gate lanes", () => {
  test("out of Awaiting decision it asks, with Move, and Cancel sends nothing", async () => {
    const { server } = await docs("awaiting-decision", { previous_lane: "revising" });
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Decided" }));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain(A);
    expect(dialog.textContent).toContain("Awaiting decision");
    expect(dialog.textContent).toContain("Decided");
    expect(within(dialog).getByRole("button", { name: /^Move/ })).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: /^Cancel/ })).toBeTruthy();
    expect(server.count("moveCard")).toBe(0);
    await userEvent.click(within(dialog).getByRole("button", { name: /^Cancel/ }));
    expect(server.count("moveCard")).toBe(0);
  });

  test("confirmed, the move goes", async () => {
    const { server } = await docs("awaiting-decision", { previous_lane: "revising" });
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Decided" }));
    await userEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: /^Move/ }),
    );
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("decided");
    expect(laneCount("Decided")).toBe("1/1");
  });

  test("out of a waiting lane no confirmation is asked", async () => {
    const { server } = await docs("open-for-comment");
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Revising" }));
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("revising");
  });

  test("out of Needs input no confirmation is asked, on any board", async () => {
    const { server } = await build("needs-input", { previous_lane: "propose" });
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Propose" }));
    await settle();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("propose");
  });

  test("a gate lane that is the default Inbox with kind gate asks, with Move", async () => {
    const inboxGate = variant(defaultWorkflow, (copy) => {
      const inbox = copy.lanes.find((candidate) => candidate.slug === "inbox");
      if (inbox !== undefined) inbox.kind = "gate";
    });
    await openWith("alpha", inboxGate, [makeCard({ id: A, lane: "inbox" })]);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Propose" }));
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: /^Move/ })).toBeTruthy();
  });

  test("the names out of Approve and Verify are unchanged", async () => {
    const { server } = await openWith("build", factory, [
      makeCard({ id: A, board: "build", lane: "approve", previous_lane: "propose" }),
      makeCard({ id: "task-0002", board: "build", lane: "verify", previous_lane: "implement" }),
    ]);
    expect(server.count("moveCard")).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Implement" }));
    expect(
      within(screen.getByRole("dialog")).getByRole("button", { name: /^Approve/ }),
    ).toBeTruthy();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Move task-0002" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
    expect(
      within(screen.getByRole("dialog")).getByRole("button", { name: /^Accept/ }),
    ).toBeTruthy();
  });
});

describe("a move the server refuses", () => {
  test("409 puts the card back and reads the cards and the workflow again", async () => {
    const { server } = await docs("drafted");
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 409,
      error: "move not allowed",
    });
    const cardsBefore = server.count("listCards");
    const workflowBefore = server.count("getWorkflow");
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Open for comment" }));
    await settle(10);
    expect(idsIn("Drafted")).toEqual([A]);
    expect(screen.getByRole("alert").textContent).toContain("move not allowed");
    expect(server.count("listCards")).toBeGreaterThan(cardsBefore);
    expect(server.count("getWorkflow")).toBeGreaterThan(workflowBefore);
  });

  test("403 does the same and keeps the address advice", async () => {
    const { server } = await docs("drafted");
    server.failNext("moveCard", { ok: false, kind: "address", status: 403, error: "wrong kind" });
    const workflowBefore = server.count("getWorkflow");
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Open for comment" }));
    await settle(10);
    const notice = screen.getByRole("alert").textContent;
    expect(notice).toContain("wrong kind");
    expect(notice).toContain("127.0.0.1");
    expect(server.count("getWorkflow")).toBeGreaterThan(workflowBefore);
  });

  test("400 reads the cards but not the workflow", async () => {
    const { server } = await docs("drafted");
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "lane: invalid",
    });
    const workflowBefore = server.count("getWorkflow");
    await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Open for comment" }));
    await settle(10);
    expect(screen.getByRole("alert").textContent).toContain("lane: invalid");
    expect(server.count("getWorkflow")).toBe(workflowBefore);
  });
});

describe("the previous lane stays current", () => {
  test("a move from elsewhere changes the way back", async () => {
    const { server, page } = await openWith("build", factory, [
      makeCard({ id: A, board: "build", lane: "implement", previous_lane: "approve" }),
    ]);
    await page.deliver(server.moveElsewhere(A, "needs-input"));
    expect(idsIn("Needs input")).toEqual([A]);
    expect(await menuOf(A)).toEqual(["Backlog", "Inbox", "Propose", "Implement", "Archive"]);
  });
});

describe("walking a card through document-review", () => {
  test("from Drafted to Decided, the control disabled while it is in Revising", async () => {
    const { server, page } = await docs("drafted");
    const move = async (to: string) => {
      await userEvent.click(screen.getByRole("button", { name: `Move ${A}` }));
      await userEvent.click(screen.getByRole("menuitem", { name: to }));
      await settle();
    };
    await move("Open for comment");
    await move("Revising");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: `Move ${A}` }).disabled).toBe(
      true,
    );
    await page.deliver(server.moveElsewhere(A, "awaiting-decision"));
    await move("Decided");
    await userEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: /^Move/ }),
    );
    await settle();
    expect(server.callsOf("moveCard").map((call) => call.lane)).toEqual([
      "open-for-comment",
      "revising",
      "decided",
    ]);
    expect(laneCount("Decided")).toBe("1/1");
  });
});
