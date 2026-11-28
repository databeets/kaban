import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { dragOver } from "../test/drag";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { defaultWorkflow, documentReview, factory, variant } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const A = "task-0001";

async function openWith(
  key: string,
  workflow: Workflow | null,
  cards: ReturnType<typeof makeCard>[],
) {
  const server = new FakeServer([board(key), board("other")], cards);
  if (workflow !== null) server.workflows[key] = workflow;
  const page = await renderApp(server, { path: `/boards/${key}` });
  return { server, page, user: userEvent.setup() };
}

const withStart = (workflow: Workflow, start: string) =>
  variant(workflow, (copy) => {
    copy.start = start;
  });

describe("the composer and a start lane that is a rail", () => {
  test("a replacement that makes the start lane a rail opens it, keeps the text and the focus", async () => {
    const { server, page, user } = await openWith("build", factory, []);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    await page.deliver(server.replaceWorkflow("build", withStart(factory, "backlog")));
    const title = within(lane("Backlog")).getByLabelText<HTMLInputElement>("Title");
    expect(title.value).toBe("Half typed");
    expect(document.activeElement).toBe(title);
  });

  test("so does a replacement that draws the start lane as a rail", async () => {
    const { server, page, user } = await openWith("docs", documentReview, []);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    const asRail = variant(documentReview, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "drafted");
      if (found !== undefined) found.display = "rail";
    });
    await page.deliver(server.replaceWorkflow("docs", asRail));
    const title = within(lane("Drafted")).getByLabelText<HTMLInputElement>("Title");
    expect(title.value).toBe("Half typed");
    expect(document.activeElement).toBe(title);
  });
});

describe("the composer's focus through a replacement", () => {
  test("focus in a field other than Title stays in that field", async () => {
    const { server, page, user } = await openWith("build", factory, []);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    const goal = screen.getByLabelText<HTMLInputElement>("Goal");
    await user.click(goal);
    await user.type(goal, "g3");
    await page.deliver(server.replaceWorkflow("build", withStart(factory, "backlog")));
    const after = within(lane("Backlog")).getByLabelText<HTMLInputElement>("Goal");
    expect(after.value).toBe("g3");
    expect(document.activeElement).toBe(after);
    expect(within(lane("Backlog")).getByLabelText<HTMLInputElement>("Title").value).toBe(
      "Half typed",
    );
  });
});

describe("focus that was elsewhere is not moved by a replacement", () => {
  test("a card keeps the focus when the composer moves to a new start lane", async () => {
    const { server, page, user } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Half typed");
    card(A).focus();
    await page.deliver(server.replaceWorkflow("docs", withStart(documentReview, "revising")));
    expect(within(lane("Revising")).getByLabelText<HTMLInputElement>("Title").value).toBe(
      "Half typed",
    );
    expect(document.activeElement).toBe(card(A));
  });

  test("focus dropped to the body is not pulled back by a rename of another lane", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    card(A).focus();
    card(A).blur();
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    const renamed = variant(documentReview, (copy) => {
      for (const found of copy.lanes) {
        if (found.slug === "revising") found.name = "Rewriting";
      }
    });
    await page.deliver(server.replaceWorkflow("docs", renamed));
    expect(document.activeElement).toBe(document.body);
  });

  test("a lane that survives open is left alone even if it lost the focused card", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    card(A).focus();
    await page.deliver(server.replaceWorkflow("docs", withStart(documentReview, "revising")));
    expect(document.activeElement).toBe(card(A));
  });
});

describe("focus and rails", () => {
  test("a keyboard move into a closed rail leaves it closed and focuses its open control", async () => {
    const { user } = await openWith("build", factory, [
      makeCard({ id: A, board: "build", lane: "inbox" }),
    ]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Backlog" }));
    await settle(8);
    const open = screen.getByRole("button", { name: "Open Backlog, 1" });
    expect(document.activeElement).toBe(open);
  });

  test("Shift with an arrow into a closed rail does the same", async () => {
    const { user } = await openWith("build", factory, [
      makeCard({ id: A, board: "build", lane: "verify", previous_lane: "implement" }),
    ]);
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: /^Accept/ }));
    await settle(8);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Archive, 1/1" }));
  });

  test("opening a rail focuses its close control, closing it focuses the open control", async () => {
    const { user } = await openWith("build", factory, [
      makeCard({ id: A, board: "build", lane: "backlog" }),
    ]);
    await user.click(screen.getByRole("button", { name: "Open Backlog, 1" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close Backlog" }));
    await user.click(screen.getByRole("button", { name: "Close Backlog" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Backlog, 1" }));
  });
});

describe("focus when a replacement takes away what held it", () => {
  test("a lane that became a closed rail gives its open control the focus", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    card(A).focus();
    const asRail = variant(documentReview, (copy) => {
      const found = copy.lanes.find((candidate) => candidate.slug === "drafted");
      if (found !== undefined) found.display = "rail";
    });
    await page.deliver(server.replaceWorkflow("docs", asRail));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Drafted, 1" }));
  });

  test("a lane that is gone gives the first lane's heading the focus", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "open-for-comment" }),
    ]);
    card(A).focus();
    const without = variant(documentReview, (copy) => {
      copy.lanes = copy.lanes.filter((candidate) => candidate.slug !== "open-for-comment");
      copy.transitions = [];
    });
    await page.deliver(server.replaceWorkflow("docs", without));
    const heading = within(lane("Drafted")).getByRole("heading", { name: "Drafted" });
    expect(document.activeElement).toBe(heading);
  });

  test("focus in a lane that survives stays", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    card(A).focus();
    await page.deliver(server.replaceWorkflow("docs", withStart(documentReview, "revising")));
    expect(document.activeElement).toBe(card(A));
  });
});

describe("the confirmation names the lanes of the workflow", () => {
  test("in its sentence", async () => {
    const renamed = variant(defaultWorkflow, (copy) => {
      for (const found of copy.lanes) {
        if (found.slug === "implement") found.name = "Build";
      }
    });
    const { user } = await openWith("alpha", renamed, [makeCard({ id: A, lane: "approve" })]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: "Build" }));
    const text = screen.getByRole("dialog").querySelector(".cf-text")?.textContent;
    expect(text).toBe("Approving starts the build: an agent picks the card up in Build.");
  });
});

describe("names from the server inside text", () => {
  const RLO = String.fromCodePoint(0x202e);

  test("a lane name with a direction control is isolated in the confirmation", async () => {
    const odd = variant(documentReview, (copy) => {
      for (const found of copy.lanes) {
        if (found.slug === "decided") found.name = `Do${RLO}ne`;
      }
    });
    const { user } = await openWith("docs", odd, [
      makeCard({ id: A, board: "docs", lane: "awaiting-decision", previous_lane: "revising" }),
    ]);
    await user.click(screen.getByRole("button", { name: `Move ${A}` }));
    await user.click(screen.getByRole("menuitem", { name: `Do${RLO}ne` }));
    const dialog = screen.getByRole("dialog");
    const isolated = [...dialog.querySelectorAll("bdi")].map((element) => element.textContent);
    expect(isolated).toContain(`Do${RLO}ne`);
    expect(dialog.querySelector(".cf-text")?.querySelectorAll("bdi")).toHaveLength(2);
    expect(dialog.getAttribute("aria-label")).toBe(`Move ${A}`);
  });

  test("rail and navigator texts isolate the name, the accessible names stay plain", async () => {
    const odd = variant(factory, (copy) => {
      for (const found of copy.lanes) {
        if (found.slug === "backlog") found.name = `Back${RLO}log`;
      }
    });
    await openWith("build", odd, []);
    const rail = screen.getByRole("button", { name: `Open Back${RLO}log, 0` });
    expect(rail.querySelector(".v bdi")?.textContent).toBe(`Back${RLO}log`);
  });

  test("a failed create names the card's title isolated in its notice", async () => {
    const { server, user } = await openWith("alpha", null, []);
    server.failNext("createCard", { ok: false, kind: "refused", status: 400, error: "no" });
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), `Say${RLO}hi{Enter}`);
    await settle(10);
    const text = screen.getByRole("alert").textContent ?? "";
    const FSI = String.fromCodePoint(0x2068);
    const PDI = String.fromCodePoint(0x2069);
    expect(text).toContain(`"${FSI}Say${RLO}hi${PDI}"`);
  });
});

describe("a drag when the workflow changes under it", () => {
  test("the hint goes once the lane refuses the card", async () => {
    const { server, page } = await openWith("docs", documentReview, [
      makeCard({ id: A, board: "docs", lane: "drafted" }),
    ]);
    dragOver(card(A), lane("Open for comment"));
    await settle();
    expect(document.querySelector(".slot")).not.toBeNull();
    const none = variant(documentReview, (copy) => {
      copy.transitions = [];
    });
    await page.deliver(server.replaceWorkflow("docs", none));
    expect(document.querySelector(".slot")).toBeNull();
  });
});
