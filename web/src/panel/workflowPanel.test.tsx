import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { documentReview, variant } from "../workflow/fixtures";
import type { Workflow } from "../workflow/types";

const A = "task-0001";
const dialog = () => screen.getByRole("dialog", { name: /^task-/ });
const moveButton = () =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name: `Move ${A}` });

async function open(
  laneSlug: string,
  extra: Record<string, unknown> = {},
  workflow: Workflow = documentReview,
) {
  const server = new FakeServer(
    [board("docs")],
    [makeCard({ id: A, board: "docs", lane: laneSlug, revision: 1, ...extra })],
  );
  server.workflows["docs"] = workflow;
  await renderApp(server, { path: `/boards/docs/cards/${A}` });
  await settle(8);
  return { server, user: userEvent.setup() };
}

describe("the panel's move control on a board's own workflow", () => {
  test("offers every other lane for the owner, and moves with the revision it read", async () => {
    const { server, user } = await open("drafted");
    await user.click(moveButton());
    expect(
      within(dialog())
        .getAllByRole("menuitem")
        .map((item) => item.textContent),
    ).toEqual(["Open for comment", "Revising", "Awaiting decision", "Decided"]);
    await user.click(within(dialog()).getByRole("menuitem", { name: "Open for comment" }));
    await settle(8);
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "docs", id: A, lane: "open-for-comment", revision: 1 },
    ]);
    expect(within(dialog()).getByText("Lane").nextElementSibling?.textContent).toBe(
      "Open for comment",
    );
  });

  test("is disabled when the workflow allows no move", async () => {
    const restricted = variant(documentReview, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["dispatcher"] };
    });
    await open("revising", { previous_lane: "open-for-comment" }, restricted);
    expect(moveButton().disabled).toBe(true);
  });

  test("leaving a gate asks first, with Move", async () => {
    const { server, user } = await open("awaiting-decision", { previous_lane: "revising" });
    await user.click(moveButton());
    await user.click(within(dialog()).getByRole("menuitem", { name: "Decided" }));
    const confirm = screen.getByRole("dialog", { name: `Move ${A}` });
    expect(confirm.textContent).toContain("Awaiting decision");
    expect(within(confirm).getByRole("button", { name: "Move" })).toBeTruthy();
    expect(server.count("moveCard")).toBe(0);
  });

  test("shows the lane by its workflow name", async () => {
    await open("open-for-comment");
    expect(within(dialog()).getByText("Lane").nextElementSibling?.textContent).toBe(
      "Open for comment",
    );
  });
});
