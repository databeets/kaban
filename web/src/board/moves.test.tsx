import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { drag, dragOver, makeDataTransfer } from "../test/drag";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const inLane = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));

const A = "task-0001";

async function open(cards: ReturnType<typeof makeCard>[], connect = true) {
  const server = new FakeServer([board("alpha")], cards);
  const page = await renderApp(server, { path: "/boards/alpha", connect });
  return { server, page };
}

describe("dragging a card to another lane", () => {
  test("one move is sent, and the card is shown in the new lane", async () => {
    const { server } = await open([makeCard({ id: A })]);
    drag(card(A), lane("Propose"));
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "propose" },
    ]);
    expect(inLane("Propose")).toEqual([A]);
    expect(inLane("Inbox")).toEqual([]);
    expect(server.cards[0]?.lane).toBe("propose");
    expect(laneCount("Propose")).toBe("1");
  });

  test("dropping on its own lane sends nothing", async () => {
    const { server } = await open([makeCard({ id: A })]);
    drag(card(A), lane("Inbox"));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Inbox")).toEqual([A]);
  });

  test("dropping outside the lanes sends nothing", async () => {
    const { server } = await open([makeCard({ id: A })]);
    drag(card(A), null);
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Inbox")).toEqual([A]);
  });

  test("a drop that does not carry the private type is ignored", async () => {
    const { server } = await open([makeCard({ id: A })]);
    const foreign = makeDataTransfer(false);
    foreign.setData("text/plain", A);
    fireEvent.dragOver(lane("Propose"), { dataTransfer: foreign });
    fireEvent.drop(lane("Propose"), { dataTransfer: foreign });
    await settle();
    expect(server.count("moveCard")).toBe(0);
  });

  test("an empty lane accepts a dropped card", async () => {
    const { server } = await open([makeCard({ id: A })]);
    expect(laneCount("Needs input")).toBe("0");
    drag(card(A), lane("Needs input"));
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("needs-input");
    expect(inLane("Needs input")).toEqual([A]);
    expect(laneCount("Needs input")).toBe("1");
  });

  test("a drop on the closed Archive rail moves the card without opening the rail", async () => {
    const { server } = await open([makeCard({ id: A, lane: "implement" })]);
    drag(card(A), lane("Archive"));
    await settle();
    expect(server.callsOf("moveCard")[0]?.lane).toBe("archive");
    expect(inLane("Implement")).toEqual([]);
    expect(screen.getByRole("button", { name: /Open Archive/ })).toBeTruthy();
    expect(laneCount("Archive")).toBe("1/1");
  });
});

describe("dropping a blocked card on Implement", () => {
  const cards = () => [
    makeCard({ id: "task-0002", lane: "approve" }),
    makeCard({ id: A, lane: "inbox", depends_on: ["task-0002"] }),
  ];

  test("the hint names each open dependency and its lane before release", async () => {
    await open(cards());
    dragOver(card(A), lane("Implement"));
    const hint = await screen.findByText(/Lands in Blocked/);
    expect(hint.textContent).toContain("task-0002");
    expect(hint.textContent).toContain("Approve");
  });

  test("the card lands in Blocked, and the move is an ordinary one", async () => {
    const { server } = await open(cards());
    drag(card(A), lane("Implement"));
    await settle();
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "alpha", id: A, lane: "implement" },
    ]);
    expect(inLane("Blocked")).toEqual([A]);
    expect(lane("Implement").querySelector(".bpill")?.textContent).toContain("1 blocked");
  });
});

describe("a move in flight", () => {
  test("shows at once, marked as moving, offering no move control, then settles", async () => {
    const { server } = await open([makeCard({ id: A })]);
    const held = server.holdNext("moveCard");
    drag(card(A), lane("Propose"));
    await settle();
    const moving = within(lane("Propose")).getByRole("listitem");
    expect(moving.getAttribute("data-moving")).toBe("true");
    expect(within(moving).queryByRole("button", { name: /Move/ })).toBeNull();
    expect(moving.getAttribute("draggable")).toBe("false");
    expect(laneCount("Propose")).toBe("1");
    act(() => {
      held.release();
    });
    await settle();
    expect(within(lane("Propose")).getByRole("listitem").getAttribute("data-moving")).toBeNull();
  });

  test("the success is announced with the id and the lane", async () => {
    await open([makeCard({ id: A })]);
    drag(card(A), lane("Implement"));
    await waitFor(() => {
      const text = screen.getByRole("status").textContent;
      expect(text).toContain(A);
      expect(text).toContain("Implement");
    });
  });
});

describe("while the connection is lost", () => {
  test("cards are not draggable and a drop sends nothing", async () => {
    const { server, page } = await open([makeCard({ id: A })]);
    expect(card(A).getAttribute("draggable")).toBe("true");
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(card(A).getAttribute("draggable")).toBe("false");
    drag(card(A), lane("Propose"));
    await settle();
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Inbox")).toEqual([A]);
  });
});

describe("a refused move", () => {
  test.each([
    [400, "lane: invalid"],
    [404, "card not found"],
    [415, "content type must be application/json"],
  ])("a %i puts the card back, shows a notice and re-reads", async (status, error) => {
    const { server } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", { ok: false, kind: "refused", status, error });
    const listsBefore = server.count("listCards");
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(inLane("Inbox")).toEqual([A]);
    expect(laneCount("Propose")).toBe("0");
    const notice = screen.getByRole("alert");
    expect(notice.textContent).toContain(A);
    expect(notice.textContent).toContain(error);
    await waitFor(() => {
      expect(server.count("listCards")).toBeGreaterThan(listsBefore);
    });
  });

  test("a 403 also shows the address advice", async () => {
    const { server } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", {
      ok: false,
      kind: "address",
      status: 403,
      error: "origin not allowed",
    });
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(inLane("Inbox")).toEqual([A]);
    const text = screen.getByRole("alert").textContent ?? "";
    expect(text).toContain("http://127.0.0.1:");
    expect(text).toContain("http://localhost:");
  });

  test("an unreachable server puts the card back with its own notice", async () => {
    const { server } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", { ok: false, kind: "unreachable" });
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(inLane("Inbox")).toEqual([A]);
    const text = screen.getByRole("alert").textContent ?? "";
    expect(text).toContain(A);
    expect(text).toContain("Could not reach the Kaban server");
  });

  test("a notice stays until it is closed", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    const { server, page } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "lane: invalid",
    });
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(screen.getByRole("alert")).toBeTruthy();
    // The live stream keeps getting its pings, as from a real server, so it stays live.
    for (let elapsed = 0; elapsed < 30; elapsed += 5) {
      act(() => {
        vi.advanceTimersByTime(5_000);
        page.source().ping();
      });
    }
    expect(screen.getByRole("alert")).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Close notice" }), {
      advanceTimers: vi.advanceTimersByTime,
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
