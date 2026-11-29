import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { drag } from "../test/drag";
import { makeCard, makeEvent } from "../test/factory";
import { FakeServer, FakeSource, board, laneCount, renderApp, settle } from "../test/harness";
import { DEFAULT_JSON } from "../workflow/fixtures";

const lane = (name: string) => screen.getByRole("group", { name });
const card = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const inLane = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const dialog = () => screen.queryByRole("dialog");
const A = "task-0001";

async function open(cards: ReturnType<typeof makeCard>[], boards = ["alpha"]) {
  const server = new FakeServer(
    boards.map((key) => board(key)),
    cards,
  );
  const page = await renderApp(server, { path: "/boards/alpha" });
  return { server, page, user: userEvent.setup() };
}

describe("a confirmation and the connection (must fix 1)", () => {
  test("a confirmed gate move is not sent while disconnected, and says why", async () => {
    const { server, page, user } = await open([makeCard({ id: A, lane: "approve" })]);
    drag(card(A), lane("Implement"));
    await settle();
    expect(dialog()).toBeTruthy();
    act(() => {
      page.source().fail();
    });
    await settle();
    const confirm = screen.getByRole<HTMLButtonElement>("button", { name: "Approve" });
    expect(confirm.disabled).toBe(true);
    expect(
      within(dialog() as HTMLElement).getByText(/connection to the Kaban server is down/),
    ).toBeTruthy();
    await user.click(confirm);
    await user.keyboard("{Enter}");
    await settle();
    expect(server.count("moveCard")).toBe(0);
    // Cancel still works.
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(dialog()).toBeNull();
    expect(inLane("Approve")).toEqual([A]);
  });
});

describe("a confirmation and a change elsewhere (must fix 2)", () => {
  test("closes with a notice and sends nothing when the card moved elsewhere", async () => {
    const { server, page } = await open([makeCard({ id: A, lane: "approve" })]);
    drag(card(A), lane("Implement"));
    await settle();
    expect(within(dialog() as HTMLElement).getByRole("button", { name: "Approve" })).toBeTruthy();
    await page.deliver(server.moveElsewhere(A, "verify"));
    expect(dialog()).toBeNull();
    const notice = screen.getByRole("alert");
    expect(notice.textContent).toContain(A);
    expect(notice.textContent).toContain("changed");
    expect(server.count("moveCard")).toBe(0);
    expect(inLane("Verify")).toEqual([A]);
  });

  test("closes when the card disappears from the board", async () => {
    const { server, page } = await open([makeCard({ id: A, lane: "approve" })]);
    drag(card(A), lane("Implement"));
    await settle();
    server.cards = [];
    act(() => {
      page.source().fail();
    });
    await settle();
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await waitFor(() => {
      expect(dialog()).toBeNull();
    });
    expect(server.count("moveCard")).toBe(0);
  });
});

describe("a slow re-read (should fix 3)", () => {
  test("cannot remove a card the owner created while it was in flight", async () => {
    const { server, page, user } = await open([makeCard({ id: "task-0001" })]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    const held = server.holdNext("listCards");
    const elsewhere = makeCard({ id: "task-0005", title: "From an agent" });
    await page.deliver(server.createElsewhere(elsewhere));
    await user.type(screen.getByLabelText("Title"), "Mine{Enter}");
    await settle(8);
    expect(inLane("Inbox")).toContain("task-0002");
    // The stale list: has the other client's card, not the owner's.
    act(() => {
      held.release({
        ok: true,
        value: [makeCard({ id: "task-0001" }), elsewhere],
      });
    });
    await settle(8);
    expect(inLane("Inbox")).toEqual(["task-0001", "task-0002", "task-0005"]);
  });
});

describe("events for an unknown board (should fix 4)", () => {
  test("a burst of 30 causes at most two rounds of reads", async () => {
    const { server, page } = await open([]);
    server.boards.push(board("zeta"));
    const listsBefore = server.count("listBoards");
    const events = Array.from({ length: 30 }, (_, index) =>
      makeEvent(`task-${String(index + 10).padStart(4, "0")}`, "inbox", 1, { board: "zeta" }),
    );
    await page.deliver(...events);
    await settle(12);
    expect(server.count("listBoards") - listsBefore).toBeGreaterThanOrEqual(1);
    expect(server.count("listBoards") - listsBefore).toBeLessThanOrEqual(2);
    const zetaReads = server.callsOf("listCards").filter((call) => call.board === "zeta").length;
    expect(zetaReads).toBeGreaterThanOrEqual(1);
    expect(zetaReads).toBeLessThanOrEqual(2);
  });
});

describe("focus (should fix 5)", () => {
  test("goes back to the card after a refused move", async () => {
    const { server } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "lane: invalid",
    });
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(document.activeElement).toBe(card(A));
  });

  test("goes back to the card after an unreachable server", async () => {
    const { server } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", { ok: false, kind: "unreachable" });
    drag(card(A), lane("Propose"));
    await settle(8);
    expect(document.activeElement).toBe(card(A));
  });

  test("after closing a notice, returns to where it was", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "lane: invalid",
    });
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle(8);
    await user.click(screen.getByRole("button", { name: "Close notice" }));
    expect(document.activeElement).toBe(card(A));
  });
});

describe("assistive technology", () => {
  test("losing the connection is announced, and the banner is an alert (should fix 6)", async () => {
    const { page } = await open([makeCard({ id: A })]);
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(screen.getByRole("alert").textContent).toContain("may be out of date");
    expect(screen.getByRole("status").textContent).toContain(
      "connection to the Kaban server was lost",
    );
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await settle(6);
    expect(screen.getByRole("status").textContent).toContain("connection is back");
  });

  test("a card's name starts with id and title; state and keys are in its description (7)", async () => {
    const { server, user } = await open([
      makeCard({ id: "task-0001", lane: "approve" }),
      makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0001"] }),
      makeCard({ id: "task-0003" }),
    ]);
    const description = (id: string) => {
      const ids = card(id).getAttribute("aria-describedby") ?? "";
      return document.getElementById(ids)?.textContent ?? "";
    };
    expect(card("task-0003").getAttribute("aria-label")).toBe("task-0003 Card task-0003");
    expect(description("task-0003")).toContain("Shift with the left or right arrow");
    expect(description("task-0003")).toContain("Enter opens the card");
    expect(description("task-0002")).toContain("blocked by task-0001 in Approve");
    const held = server.holdNext("moveCard");
    await user.click(within(card("task-0003")).getByRole("button", { name: "Move task-0003" }));
    await user.click(screen.getByRole("menuitem", { name: "Propose" }));
    await settle();
    expect(description("task-0003")).toContain("moving");
    act(() => {
      held.release();
    });
    await settle();
  });

  test("a marked card says so in its description", async () => {
    const { server, page } = await open([makeCard({ id: A })]);
    await page.deliver(server.moveElsewhere(A, "verify"));
    const id = card(A).getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(id)?.textContent).toContain("Marked updated");
  });

  test("the notices container is a labelled region, the Archive close button's name has its text (14)", async () => {
    await open([
      makeCard({
        id: A,
        lane: "archive",
        updated: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
      }),
    ]);
    expect(screen.getByRole("region", { name: "Notices" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /Open Archive/ }));
    const close = screen.getByRole("button", { name: /Close/ });
    expect(close.textContent).toBe("Close");
    expect(close.getAttribute("aria-label")).toContain(close.textContent);
  });

  test("a long title is also available as a tooltip (14)", async () => {
    await open([makeCard({ id: A, title: "x".repeat(200) })]);
    expect(card(A).querySelector(".c-title")?.getAttribute("title")).toBe("x".repeat(200));
  });
});

describe("the N key (9)", () => {
  test("does nothing while a confirmation or a move menu is open", async () => {
    const { user } = await open([
      makeCard({ id: A, lane: "approve" }),
      makeCard({ id: "task-0002" }),
    ]);
    drag(card(A), lane("Implement"));
    await settle();
    await user.keyboard("n");
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
    expect(dialog()).toBeTruthy();
    await user.keyboard("{Escape}");
    await user.click(within(card("task-0002")).getByRole("button", { name: "Move task-0002" }));
    document.body.focus();
    await user.keyboard("n");
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
  });
});

describe("the composer (13)", () => {
  test("a duty name with a space is caught at the field", async () => {
    const { server, user } = await open([]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Something");
    await user.selectOptions(screen.getByLabelText("Type"), "duty");
    await user.type(screen.getByLabelText("Duty name"), "two words");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    const id = screen.getByLabelText("Duty name").getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(id)?.textContent).toContain("spaces");
    expect(server.count("createCard")).toBe(0);
  });

  test("composer stays open with typed values and disabled Add card while waiting, then closes on 201", async () => {
    const { server, user } = await open([]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    const held = server.holdNext("createCard");
    await user.type(screen.getByLabelText("Title"), "First{Enter}");
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("First");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(true);
    act(() => {
      held.release();
    });
    await settle(8);
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
    expect(laneCount("Inbox")).toBe("1");
  });

  test("a failed create keeps the typed values and re-enables Add card", async () => {
    const { server, user } = await open([]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    server.failNext("createCard", { ok: false, kind: "unreachable" });
    await user.type(screen.getByLabelText("Title"), "Keep me{Enter}");
    await settle(8);
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Keep me");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(
      false,
    );
  });
});

describe("the clock (11)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("new marks are not hidden after the system clock steps backwards", async () => {
    const { server, page } = await open([
      makeCard({ id: "task-0001" }),
      makeCard({ id: "task-0002" }),
    ]);
    await page.deliver(server.moveElsewhere("task-0001", "verify"));
    act(() => {
      vi.setSystemTime(Date.now() - 3 * 3600 * 1000);
      vi.advanceTimersByTime(31_000);
    });
    await page.deliver(server.moveElsewhere("task-0002", "propose"));
    expect(card("task-0002").getAttribute("data-marker")).toBe("updated");
  });
});

describe("amendments: the last board gone (8.2)", () => {
  test("an emptied board list after a reconnect shows No boards yet and the create form", async () => {
    const { server, page } = await open([makeCard({ id: A })]);
    server.boards = [];
    act(() => {
      page.source().fail();
    });
    await settle(8);
    expect(screen.getByText("No boards yet")).toBeTruthy();
    expect(screen.queryByText(/not found/)).toBeNull();
    expect(screen.getByLabelText("Key")).toBeTruthy();
    expect(screen.getByLabelText("Name")).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Inbox" })).toBeNull();
  });
});

describe("amendments: texts the specs name (8.3)", () => {
  test("connection loss and return are in the status region, with the word connection", async () => {
    const { page } = await open([makeCard({ id: A })]);
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(screen.getByRole("status").textContent).toMatch(/connection/);
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await settle(6);
    const said = [...screen.getByRole("status").querySelectorAll("p")].map((p) => p.textContent);
    expect(said).toHaveLength(2);
    expect(said.every((text) => /connection/.test(text ?? ""))).toBe(true);
  });

  test("the disconnected confirmation says until the connection is back", async () => {
    const { page } = await open([makeCard({ id: A, lane: "approve" })]);
    drag(card(A), lane("Implement"));
    await settle();
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(within(dialog() as HTMLElement).getByText(/until the connection is back/)).toBeTruthy();
  });

  test("the changed-card notice says not sent, and the card has focus", async () => {
    const { server, page } = await open([makeCard({ id: A, lane: "approve" })]);
    drag(card(A), lane("Implement"));
    await settle();
    await page.deliver(server.moveElsewhere(A, "propose"));
    expect(screen.getByRole("alert").textContent).toMatch(/not sent/);
    expect(document.activeElement).toBe(card(A));
  });

  test("the indicator reads Connecting before the stream first opens, and New card does nothing", async () => {
    const server = new FakeServer([board("alpha")], []);
    await renderApp(server, { path: "/boards/alpha", connect: false });
    expect(document.querySelector(".live .st")?.textContent).toBe("Connecting");
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
  });

  test("another address shows Page not found and no lane", async () => {
    const server = new FakeServer([board("alpha")], []);
    await renderApp(server, { path: "/somewhere/else" });
    expect(screen.getByText(/Page not found/)).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Inbox" })).toBeNull();
  });

  test("card descriptions say blocked by <id> in <lane>, moving, updated, unblocked and Shift", async () => {
    const { server, page } = await open([
      makeCard({ id: "task-0001", lane: "approve" }),
      makeCard({ id: "task-0002", lane: "implement", depends_on: ["task-0001"] }),
      makeCard({ id: "task-0003" }),
      makeCard({ id: "task-0004", lane: "verify" }),
      makeCard({ id: "task-0005", lane: "implement", depends_on: ["task-0004"] }),
    ]);
    const description = (id: string) =>
      document.getElementById(card(id).getAttribute("aria-describedby") ?? "")?.textContent ?? "";
    expect(description("task-0002")).toContain("blocked by task-0001 in Approve");
    expect(description("task-0003")).toContain("Shift");
    await page.deliver(server.moveElsewhere("task-0004", "archive"));
    expect(description("task-0005")).toContain("unblocked");
    const held = server.holdNext("moveCard");
    drag(card("task-0003"), lane("Propose"));
    await settle();
    expect(description("task-0003")).toContain("moving");
    act(() => {
      held.release();
    });
    await settle();
    await page.deliver(server.moveElsewhere("task-0003", "propose"));
    expect(description("task-0003")).toContain("updated");
  });
});

describe("amendments: More within 5 seconds, marks on a forward-only clock (8.4)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test("shows a board created elsewhere even when the board-list answer takes 4 seconds", async () => {
    const { server } = await open([]);
    server.boards.push(board("zeta"));
    const held = server.holdNext("listBoards");
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4_000);
    });
    act(() => {
      held.release();
    });
    await settle(6);
    expect(screen.getByRole("menuitem", { name: /\(zeta\)/ })).toBeTruthy();
  });

  test("marks end two minutes after they were set, whatever is done to the wall clock", async () => {
    const { server, page } = await open([makeCard({ id: "task-0001" })]);
    await page.deliver(server.moveElsewhere("task-0001", "verify"));
    act(() => {
      vi.setSystemTime(Date.now() - 6 * 3600 * 1000);
      vi.advanceTimersByTime(119_000);
    });
    expect(card("task-0001").getAttribute("data-marker")).toBe("updated");
    act(() => {
      vi.advanceTimersByTime(1_500);
    });
    expect(card("task-0001").getAttribute("data-marker")).toBeNull();
  });
});

describe("third round", () => {
  test("keyboard focus is on the card after a refused move made with the keyboard, and after closing its notice", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    // The answer comes after the card was shown in its new lane and focused there, as on a real server.
    const held = server.holdNext("moveCard");
    // Enter on the card opens its panel; the move control is the next stop and opens the list.
    within(card(A))
      .getByRole("button", { name: `Move ${A}` })
      .focus();
    await user.keyboard("{Enter}");
    await user.keyboard("{ArrowDown}{Enter}");
    await settle(4);
    expect(inLane("Propose")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
    act(() => {
      held.release({ ok: false, kind: "refused", status: 400, error: "lane: invalid" });
    });
    await settle(8);
    expect(inLane("Inbox")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
    await user.tab();
    await user.tab();
    const close = screen.getByRole("button", { name: "Close notice" });
    close.focus();
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(document.activeElement).toBe(card(A));
  });

  test("keyboard focus is on the card after a refused Shift-arrow move", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    const held = server.holdNext("moveCard");
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle(4);
    expect(document.activeElement).toBe(card(A));
    act(() => {
      held.release({ ok: false, kind: "unreachable" });
    });
    await settle(8);
    expect(inLane("Inbox")).toEqual([A]);
    expect(document.activeElement).toBe(card(A));
  });

  test("a notice says not sent when the card is gone after a re-read while its confirmation is open", async () => {
    const { server, page } = await open([makeCard({ id: A, lane: "verify" })]);
    drag(card(A), lane("Archive"));
    await settle();
    expect(dialog()).toBeTruthy();
    server.cards = [];
    act(() => {
      page.source().fail();
    });
    await settle();
    await userEvent.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await waitFor(() => {
      expect(dialog()).toBeNull();
      const text = screen
        .queryAllByRole("alert")
        .map((node) => node.textContent)
        .join(" ");
      expect(text).toContain(A);
      expect(text).toContain("not sent");
    });
    expect(server.count("moveCard")).toBe(0);
  });
});

/** The whole app on the real client, with a `fetch` the test controls. */
async function renderWithFetch(
  handler: (path: string) => { status?: number; body: unknown },
): Promise<{ sources: FakeSource[] }> {
  const sources: FakeSource[] = [];
  const fetchStub = (path: string) => {
    // Every board has the default workflow here; the test's handler speaks of the rest.
    const { status = 200, body } = path.endsWith("/workflow")
      ? { body: DEFAULT_JSON }
      : handler(path);
    return Promise.resolve(Response.json(body, { status }));
  };
  window.history.replaceState(null, "", "/boards/alpha");
  const { render } = await import("@testing-library/react");
  const { App } = await import("./App");
  const { createClient } = await import("../api/client");
  render(
    <App
      deps={{
        client: createClient(fetchStub),
        createSource: (url) => {
          const source = new FakeSource(url);
          sources.push(source);
          return source;
        },
      }}
    />,
  );
  await settle(10);
  return { sources };
}

const alphaBoards = { boards: [{ key: "alpha", name: "alpha", created: "2026-01-01T00:00:00Z" }] };

describe("round 9", () => {
  test("a malformed dependency id blocks, shows unreadable dependency, and unblocks once a read drops it", async () => {
    let dependsOn = ["not-an-id"];
    let revision = 1;
    const { sources } = await renderWithFetch((path) =>
      path === "/api/v1/boards"
        ? { body: alphaBoards }
        : {
            body: {
              cards: [makeCard({ id: A, lane: "implement", depends_on: dependsOn, revision })],
            },
          },
    );
    const blocked = within(lane("Blocked")).getByRole("listitem", { name: new RegExp(`^${A}`) });
    expect(within(blocked).getByText("unreadable dependency")).toBeTruthy();
    const description = document.getElementById(blocked.getAttribute("aria-describedby") ?? "");
    expect(description?.textContent).toContain("unreadable dependency");
    // A later read no longer has the entry.
    dependsOn = [];
    revision = 2;
    act(() => {
      sources[0]?.open();
    });
    await settle(10);
    const work = lane("Implement").querySelector(".lane-b.work") as HTMLElement;
    const freed = within(work).getByRole("listitem", { name: new RegExp(`^${A}`) });
    expect(freed.getAttribute("data-marker")).toBe("unblocked");
    expect(within(lane("Blocked")).queryAllByRole("listitem")).toEqual([]);
  });

  test("a refused first card read is shown with the server's text, not as unreachable", async () => {
    await renderWithFetch((path) =>
      path === "/api/v1/boards"
        ? { body: alphaBoards }
        : { status: 500, body: { error: "store failed" } },
    );
    expect(screen.getByText(/store failed/)).toBeTruthy();
    expect(screen.queryByText(/Cannot reach the Kaban server/)).toBeNull();
    expect(screen.queryByText(/Could not reach the Kaban server/)).toBeNull();
  });

  test("a refused create names its card by title, keeps the typed values, and offers only Close", async () => {
    const { server, user } = await open([]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    const held = server.holdNext("createCard");
    await user.type(screen.getByLabelText("Title"), "Something{Enter}");
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Something");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(true);
    act(() => {
      held.release({ ok: false, kind: "refused", status: 400, error: "title: invalid" });
    });
    await settle(8);
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Something");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(
      false,
    );
    const notice = screen.getByRole("alert");
    expect(notice.textContent).toContain("Something");
    expect(notice.textContent).toContain("title: invalid");
    expect(
      within(notice)
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label")),
    ).toEqual(["Close notice"]);
    expect(laneCount("Inbox")).toBe("0");
  });

  test("an unreachable create names its card and keeps the typed values", async () => {
    const { server, user } = await open([]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    const held = server.holdNext("createCard");
    await user.type(screen.getByLabelText("Title"), "Something{Enter}");
    act(() => {
      held.release({ ok: false, kind: "unreachable" });
    });
    await settle(8);
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Something");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add card" }).disabled).toBe(
      false,
    );
    expect(screen.getByRole("alert").textContent).toContain("Something");
    expect(screen.getByRole("alert").textContent).toContain("Could not reach the Kaban server");
  });

  test("a voided confirmation leaves focus where it was (the composer's Title)", async () => {
    const { server, page, user } = await open([makeCard({ id: A, lane: "approve" })]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    drag(card(A), lane("Implement"));
    await settle();
    expect(dialog()).toBeTruthy();
    screen.getByLabelText("Title").focus();
    await page.deliver(server.moveElsewhere(A, "propose"));
    expect(dialog()).toBeNull();
    expect(document.activeElement).toBe(screen.getByLabelText("Title"));
    expect(screen.getByRole("alert").textContent).toContain("not sent");
  });

  test("closing a notice about a card focuses that notice's own card, with two refused moves in a row", async () => {
    const B = "task-0002";
    const { server, user } = await open([makeCard({ id: A }), makeCard({ id: B })]);
    const refuse = () =>
      server.failNext("moveCard", {
        ok: false,
        kind: "refused",
        status: 400,
        error: "lane: invalid",
      });
    refuse();
    card(A).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle(8);
    refuse();
    card(B).focus();
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    await settle(8);
    const [first, second] = screen.getAllByRole("button", { name: "Close notice" });
    expect(second).toBeTruthy();
    (first as HTMLElement).focus();
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(card(A));
    screen.getByRole("button", { name: "Close notice" }).focus();
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(card(B));
  });
});
