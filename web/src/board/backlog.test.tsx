import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { drag } from "../test/drag";
import { iso, makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { defaultWorkflow, documentReview, factory } from "../workflow/fixtures";
import type { Lane } from "../workflow/types";
import { railSideOf } from "./Lane";

const DAY = 24 * 3600 * 1000;
const backlogGroup = () => screen.getByRole("group", { name: "Backlog" });
const archiveGroup = () => screen.getByRole("group", { name: "Archive" });
const openBacklog = () => screen.getByRole("button", { name: /^Open Backlog,/ });
const openArchive = () => screen.getByRole("button", { name: /^Open Archive,/ });
const idsIn = (name: string) =>
  within(screen.getByRole("group", { name }))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const iconPath = (element: Element) => element.querySelector("svg path")?.getAttribute("d");

async function openDefault(cards: ReturnType<typeof makeCard>[] = []) {
  const server = new FakeServer([board("alpha")], cards);
  const page = await renderApp(server, { path: "/boards/alpha" });
  return { server, page, user: userEvent.setup() };
}

describe("railSideOf", () => {
  test("assigns start to leading rails and end to trailing rails", () => {
    expect(railSideOf(defaultWorkflow.lanes, 0)).toBe("start");
    expect(railSideOf(defaultWorkflow.lanes, defaultWorkflow.lanes.length - 1)).toBe("end");
    expect(railSideOf(factory.lanes, 0)).toBe("start");
    expect(railSideOf(factory.lanes, factory.lanes.length - 1)).toBe("end");
    expect(railSideOf(documentReview.lanes, documentReview.lanes.length - 1)).toBe("end");
  });

  test("handles multiple leading rails and all-rail workflows", () => {
    const twoLeft: Lane[] = [
      { slug: "icebox", name: "Icebox", kind: "queue", display: "rail" },
      { slug: "backlog", name: "Backlog", kind: "queue", display: "rail" },
      { slug: "inbox", name: "Inbox", kind: "queue", display: "column" },
      { slug: "archive", name: "Archive", kind: "done", display: "rail" },
    ];
    expect(railSideOf(twoLeft, 0)).toBe("start");
    expect(railSideOf(twoLeft, 1)).toBe("start");
    expect(railSideOf(twoLeft, 3)).toBe("end");

    const allRails: Lane[] = [
      { slug: "backlog", name: "Backlog", kind: "queue", display: "rail" },
      { slug: "archive", name: "Archive", kind: "done", display: "rail" },
    ];
    expect(railSideOf(allRails, 0)).toBe("start");
    expect(railSideOf(allRails, 1)).toBe("end");
  });
});

describe("the left Backlog rail on the default board", () => {
  test("renders symmetrically to the right Archive rail with directional chevrons and ARIA state", async () => {
    await openDefault([
      makeCard({ id: "task-0001", lane: "backlog", updated: iso(10 * DAY) }),
      makeCard({ id: "task-0002", lane: "backlog", updated: iso(0) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(0) }),
    ]);

    const lanes = [...document.querySelectorAll("[data-lane]")];
    expect(lanes[0]?.getAttribute("data-lane")).toBe("backlog");
    expect(lanes[lanes.length - 1]?.getAttribute("data-lane")).toBe("archive");

    expect(backlogGroup().getAttribute("data-rail-side")).toBe("start");
    expect(backlogGroup().classList.contains("rail-start")).toBe(true);
    expect(backlogGroup().classList.contains("collapsed")).toBe(true);

    expect(archiveGroup().getAttribute("data-rail-side")).toBe("end");
    expect(archiveGroup().classList.contains("rail-end")).toBe(true);
    expect(archiveGroup().classList.contains("collapsed")).toBe(true);

    const backlogBtn = openBacklog();
    const archiveBtn = openArchive();
    expect(backlogBtn.getAttribute("aria-expanded")).toBe("false");
    expect(archiveBtn.getAttribute("aria-expanded")).toBe("false");
    expect(laneCount("Backlog")).toBe("2");
    expect(laneCount("Archive")).toBe("1/1");
    // Left rail points right to expand; right rail points left to expand.
    expect(iconPath(backlogBtn)).toBe("M6 4l4 4-4 4");
    expect(iconPath(archiveBtn)).toBe("M10 4l-4 4 4 4");
  });

  test("expands and collapses cleanly with directional close buttons and all cards shown", async () => {
    const { user } = await openDefault([
      makeCard({ id: "task-0001", lane: "backlog", updated: iso(14 * DAY) }),
      makeCard({ id: "task-0002", lane: "backlog", updated: iso(0) }),
      makeCard({ id: "task-0003", lane: "archive", updated: iso(0) }),
    ]);

    await user.click(openBacklog());
    expect(backlogGroup().classList.contains("expanded")).toBe(true);
    expect(idsIn("Backlog")).toEqual(["task-0001", "task-0002"]);
    expect(screen.queryByRole("button", { name: /older than a week/ })).toBeNull();
    const closeBacklog = screen.getByRole("button", { name: "Close Backlog" });
    expect(closeBacklog.getAttribute("aria-expanded")).toBe("true");
    expect(closeBacklog.textContent).toBe("Close");
    expect(iconPath(closeBacklog)).toBe("M10 4l-4 4 4 4");
    expect(document.activeElement).toBe(closeBacklog);

    await user.click(openArchive());
    const closeArchive = screen.getByRole("button", { name: "Close Archive" });
    expect(closeArchive.getAttribute("aria-expanded")).toBe("true");
    expect(closeArchive.textContent).toBe("Close");
    expect(iconPath(closeArchive)).toBe("M6 4l4 4-4 4");

    await user.click(closeBacklog);
    expect(idsIn("Backlog")).toEqual([]);
    expect(backlogGroup().classList.contains("collapsed")).toBe(true);
    expect(document.activeElement).toBe(openBacklog());
  });

  test("shows Backlog empty copy and subtitle when opened empty", async () => {
    window.localStorage.setItem("kaban.density", "comfortable");
    const { user } = await openDefault([makeCard({ id: "task-0001", lane: "inbox" })]);
    await user.click(openBacklog());
    expect(backlogGroup().querySelector(".empty b")?.textContent).toBe("Backlog is empty");
    expect(
      within(backlogGroup()).getByText("Move cards here to park them for later."),
    ).toBeTruthy();
    expect(within(backlogGroup()).getByText("Parked for later, not yet queued")).toBeTruthy();
  });

  test("supports dragging cards into collapsed Backlog and back out to Inbox", async () => {
    const { server, user } = await openDefault([makeCard({ id: "task-0001", lane: "inbox" })]);
    expect(laneCount("Backlog")).toBe("0");

    drag(screen.getByRole("listitem", { name: /^task-0001/ }), backlogGroup());
    await settle();

    expect(server.callsOf("moveCard")[0]?.lane).toBe("backlog");
    expect(laneCount("Backlog")).toBe("1");
    expect(backlogGroup().classList.contains("collapsed")).toBe(true);
    expect(idsIn("Inbox")).toEqual([]);

    await user.click(openBacklog());
    expect(idsIn("Backlog")).toEqual(["task-0001"]);

    drag(
      screen.getByRole("listitem", { name: /^task-0001/ }),
      screen.getByRole("group", { name: "Inbox" }),
    );
    await settle();

    expect(server.callsOf("moveCard")[1]?.lane).toBe("inbox");
    expect(idsIn("Inbox")).toEqual(["task-0001"]);
    expect(laneCount("Backlog")).toBe("0");
  });

  test("supports moving out of open Backlog with Shift+ArrowRight and move menu", async () => {
    const { server, user } = await openDefault([
      makeCard({ id: "task-0001", lane: "backlog" }),
      makeCard({ id: "task-0002", lane: "backlog" }),
    ]);

    await user.click(openBacklog());
    const first = screen.getByRole("listitem", { name: /^task-0001/ });
    first.focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle();
    expect(server.callsOf("moveCard")[0]).toMatchObject({ id: "task-0001", lane: "inbox" });
    expect(idsIn("Inbox")).toEqual(["task-0001"]);

    await user.click(screen.getByRole("button", { name: "Move task-0002" }));
    await user.click(screen.getByRole("menuitem", { name: "Propose" }));
    await settle();
    expect(server.callsOf("moveCard")[1]).toMatchObject({ id: "task-0002", lane: "propose" });
    expect(idsIn("Propose")).toEqual(["task-0002"]);
    expect(laneCount("Backlog")).toBe("0");
  });
});
