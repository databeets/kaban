import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { parseWorkflow } from "./parse";
import { FACTORY_JSON, defaultWorkflow } from "./fixtures";

describe("read-only workflow viewer modal", () => {
  test("renders lanes in order with skills, runners, aging, transitions, and agent outcomes", async () => {
    const workflow = parseWorkflow({
      ...FACTORY_JSON,
      aging: {
        propose: { stuck_after: "2d", run_stuck_after: "30m" },
        verify: { stuck_after: "24h", run_stuck_after: null },
      },
    });
    expect(workflow).not.toBeNull();
    const server = new FakeServer(
      [board("factory", "Factory Board")],
      [makeCard({ id: "task-0001", board: "factory" })],
    );
    if (workflow !== null) server.workflows["factory"] = workflow;

    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/factory" });
    await settle(6);

    const trigger = screen.getByRole("button", { name: "View workflow" });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: /Workflow · Factory Board/ });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.textContent).toContain("Start lane: inbox");

    // Lanes table shows lanes in workflow order with kind, display, skill, runner, and aging.
    const table = within(dialog).getByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("cell")[1]?.textContent)).toEqual([
      "backlog",
      "inbox",
      "propose",
      "approve",
      "implement",
      "verify",
      "land",
      "needs-input",
      "archive",
    ]);

    const proposeRow = rows[2] as HTMLElement;
    expect(proposeRow.textContent).toContain("Propose");
    expect(proposeRow.textContent).toContain("agent");
    expect(proposeRow.textContent).toContain("column");
    expect(proposeRow.textContent).toContain("openspec-propose");
    expect(proposeRow.textContent).toContain("planner");
    expect(proposeRow.textContent).toContain("lane 2d, run 30m");

    const landRow = rows[6] as HTMLElement;
    expect(landRow.textContent).toContain("Land");
    expect(landRow.textContent).toContain("agent");
    expect(landRow.textContent).toContain("kaban-land");
    expect(landRow.textContent).toContain("lander");

    const archiveRow = rows[8] as HTMLElement;
    expect(archiveRow.textContent).toContain("done");
    expect(archiveRow.textContent).toContain("rail");

    // Transitions list renders endpoints and actor roles.
    const transitionsRegion = within(dialog).getByRole("region", { name: "Allowed transitions" });
    expect(transitionsRegion.textContent).toContain("Inbox (inbox)");
    expect(transitionsRegion.textContent).toContain("Propose (propose)");
    expect(transitionsRegion.textContent).toContain("Previous lane (@previous)");
    expect(transitionsRegion.textContent).toContain("Any lane (*)");
    expect(transitionsRegion.textContent).toContain("owner");
    expect(transitionsRegion.textContent).toContain("dispatcher");

    // Agent outcomes section renders configured mappings.
    const outcomesRegion = within(dialog).getByRole("region", { name: "Agent outcomes" });
    expect(outcomesRegion.textContent).toContain("propose");
    expect(outcomesRegion.textContent).toContain("done → approve");
    expect(outcomesRegion.textContent).toContain("needs-input → needs-input");
    expect(outcomesRegion.textContent).toContain("failed → needs-input");
    expect(outcomesRegion.textContent).toContain("implement");
    expect(outcomesRegion.textContent).toContain("done → verify");
    expect(outcomesRegion.textContent).toContain("land");
    expect(outcomesRegion.textContent).toContain("done → archive");
  });

  test("omits Agent outcomes section and Aging column when none are configured", async () => {
    const server = new FakeServer([board("alpha", "Alpha")]);
    server.workflows["alpha"] = defaultWorkflow;

    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/alpha" });
    await settle(6);

    await user.click(screen.getByRole("button", { name: "View workflow" }));
    const dialog = screen.getByRole("dialog", { name: /Workflow · Alpha/ });
    expect(within(dialog).queryByRole("region", { name: "Agent outcomes" })).toBeNull();
    expect(within(dialog).queryByRole("region", { name: "Skill routing" })).toBeNull();
    expect(within(dialog).queryByRole("columnheader", { name: "Aging" })).toBeNull();
  });

  test("renders Skill routing section when lanes configure skills_by_type", async () => {
    const lanes = FACTORY_JSON["lanes"] as Record<string, unknown>[];
    const workflow = parseWorkflow({
      ...FACTORY_JSON,
      lanes: lanes.map((lane) =>
        lane["slug"] === "propose"
          ? {
              ...lane,
              skills_by_type: {
                "slack-amy": { skill: "amy-slack-intake", runner: null },
                "inbox:email": { skill: "amy-untrusted-triage", runner: "amy-untrusted" },
              },
            }
          : lane,
      ),
    });
    expect(workflow).not.toBeNull();
    const server = new FakeServer([board("routed", "Routed")]);
    if (workflow !== null) server.workflows["routed"] = workflow;

    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/routed" });
    await settle(6);

    await user.click(screen.getByRole("button", { name: "View workflow" }));
    const dialog = screen.getByRole("dialog", { name: /Workflow · Routed/ });
    const skillRouting = within(dialog).getByRole("region", { name: "Skill routing" });
    expect(skillRouting.textContent).toContain("propose");
    expect(skillRouting.textContent).toContain("slack-amy → amy-slack-intake");
    expect(skillRouting.textContent).toContain(
      "inbox:email → amy-untrusted-triage (amy-untrusted)",
    );
  });

  test("marks .app and #panel-root inert while open, and Escape & Close restore focus", async () => {
    const server = new FakeServer([board("alpha", "Alpha")], [makeCard({ id: "task-0001" })]);
    const user = userEvent.setup();
    await renderApp(server, { path: "/boards/alpha" });
    await settle(6);

    const trigger = screen.getByRole("button", { name: "View workflow" });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: /Workflow · Alpha/ });
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(true);
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(true);
    expect(dialog.closest("[inert]")).toBeNull();
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Close" }));

    // Pressing N does not open the composer while the modal is open.
    await user.keyboard("n");
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();

    // Escape closes the modal, removes inert, and returns focus to the Workflow button.
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: /Workflow/ })).toBeNull();
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(false);
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(false);
    expect(document.activeElement).toBe(trigger);

    // Close button also closes cleanly and restores focus.
    await user.click(trigger);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog", { name: /Workflow/ })).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
