// @vitest-environment-options {"url": "http://127.0.0.1:3000/"}
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { createClient } from "../api/client";
import { TOKEN_STORAGE_KEY, forgetToken } from "../api/token";
import type { Card } from "../api/types";
import { drag } from "../test/drag";
import { DEFAULT_JSON, FACTORY_JSON } from "../workflow/fixtures";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { madeUpToken } from "../test/tokens";
import { AccessTokenDialog } from "./AccessTokenDialog";

const A = "task-0001";
const REFUSAL = "a valid access token is needed for changes: send Authorization: Bearer <token>";

interface Seen {
  method: string;
  path: string;
  authorization: string | undefined;
}

/**
 * A Kaban server behind `fetch`, with identity on when it is given tokens: writes need one of them
 * (401 otherwise), reads need nothing. It records every request with its Authorization header.
 */
function identityServer(
  tokens: string[] | null,
  cards: Card[],
  workflows: Record<string, unknown> = {},
) {
  const seen: Seen[] = [];
  const valid = new Set(tokens ?? []);
  const answer = (status: number, body: unknown) =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  const fetchImpl = (path: string, init: RequestInit) => {
    const method = init.method ?? "GET";
    const headers = (init.headers ?? {}) as Record<string, string>;
    const authorization = headers["Authorization"];
    seen.push({ method, path, authorization });
    const one = /\/cards\/(task-[0-9]+)$/.exec(path);
    const found = cards.find((candidate) => candidate.id === one?.[1]);
    if (method === "GET") {
      if (path === "/api/v1/boards") return answer(200, { boards: [board("alpha")] });
      if (path.endsWith("/workflow")) return answer(200, workflows[path] ?? DEFAULT_JSON);
      if (one !== null) {
        return found === undefined
          ? answer(404, { error: "card not found" })
          : answer(200, { ...found, body: "" });
      }
      return answer(200, { cards });
    }
    if (tokens !== null) {
      const token = authorization?.replace(/^Bearer /, "") ?? "";
      if (!valid.has(token)) return answer(401, { error: REFUSAL });
    }
    if (method === "PATCH" && found !== undefined) {
      const edit = JSON.parse(init.body as string) as Record<string, unknown>;
      if (edit["revision"] !== found.revision) {
        return answer(409, { error: "stale", card: { ...found, body: "" } });
      }
      const changes = Object.fromEntries(
        Object.entries(edit).filter(([key]) => key !== "revision" && key !== "actor"),
      );
      Object.assign(found, changes, { revision: found.revision + 1 });
      return answer(200, { ...found, body: "" });
    }
    const move = /\/cards\/([^/]+)\/move$/.exec(path);
    if (move !== null) {
      const card = cards.find((candidate) => candidate.id === move[1]);
      if (card === undefined) return answer(404, { error: "card not found" });
      const body = JSON.parse(init.body as string) as { lane: Card["lane"] };
      card.lane = body.lane;
      card.revision += 1;
      return answer(200, card);
    }
    const body = JSON.parse(init.body as string) as { title: string };
    const created = makeCard({ id: `task-000${String(cards.length + 1)}`, title: body.title });
    cards.push(created);
    return answer(201, { ...created, body: "" });
  };
  return { seen, fetchImpl, writes: () => seen.filter((request) => request.method !== "GET") };
}

async function openBoard(tokens: string[] | null, path = "/boards/alpha") {
  const cards = [makeCard({ id: A, revision: 1 })];
  const server = identityServer(tokens, cards);
  const fake = new FakeServer([board("alpha")], cards);
  fake.client = createClient(server.fetchImpl);
  const page = await renderApp(fake, { path });
  await settle(8);
  return { server, page, cards, user: userEvent.setup() };
}

const lane = (name: string) => screen.getByRole("group", { name });
const cardOf = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const inLane = (name: string) =>
  within(lane(name))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const tokenDialog = () => screen.queryByRole("dialog", { name: "Access token" });
const notices = () => screen.getByRole("region", { name: "Notices" }).textContent ?? "";

async function moveA() {
  drag(cardOf(A), lane("Propose"));
  await settle(8);
  // The shell's notice and dialog follow the board's own undo, in a later task.
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  await settle(4);
}

/** Text and every attribute value on the page, to look for a token in. */
function everythingShown(): string {
  const parts = [document.body.textContent ?? ""];
  for (const element of document.querySelectorAll("*")) {
    for (const attribute of element.attributes) parts.push(attribute.value);
  }
  for (const input of document.querySelectorAll("input")) parts.push(input.value);
  return parts.join("\n");
}

let O: string;
let D: string;
let X: string;
beforeEach(() => {
  forgetToken();
  O = madeUpToken();
  D = madeUpToken();
  X = madeUpToken();
});
afterEach(() => {
  forgetToken();
});

// 5.3 the dialog on its own

describe("the dialog", () => {
  function renderDialog(hasSaved = false) {
    const onSave = vi.fn();
    const onForget = vi.fn();
    const onClose = vi.fn();
    render(
      <AccessTokenDialog
        hasSaved={hasSaved}
        onSave={onSave}
        onForget={onForget}
        onClose={onClose}
      />,
    );
    return { onSave, onForget, onClose, user: userEvent.setup() };
  }

  test("the field hides what is typed, with autocomplete and spellcheck off", () => {
    renderDialog();
    const field = screen.getByLabelText<HTMLInputElement>("Token");
    expect(field.type).toBe("password");
    expect(field.getAttribute("autocomplete")).toBe("off");
    expect(field.getAttribute("spellcheck")).toBe("false");
    expect(document.activeElement).toBe(field);
    expect(screen.getByRole("button", { name: "Save token" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Forget token" })).toBeNull();
    expect(screen.queryByText(/will not remember/)).toBeNull();
  });

  test("a pasted token is trimmed and saved", async () => {
    const { onSave, user } = renderDialog();
    await user.click(screen.getByLabelText("Token"));
    await user.paste(`  ${O} `);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(onSave).toHaveBeenCalledWith(O);
  });

  test("Enter saves too", async () => {
    const { onSave, user } = renderDialog();
    await user.click(screen.getByLabelText("Token"));
    await user.paste(O);
    await user.keyboard("{Enter}");
    expect(onSave).toHaveBeenCalledWith(O);
  });

  test("not a token: a message at the field, and nothing kept", async () => {
    const { onSave, user } = renderDialog();
    await user.type(screen.getByLabelText("Token"), "my-password");
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(onSave).not.toHaveBeenCalled();
    const field = screen.getByLabelText("Token");
    expect(field.getAttribute("aria-invalid")).toBe("true");
    const message = document.getElementById(field.getAttribute("aria-describedby") ?? "");
    expect(message?.textContent).toContain("kaban_");
    expect(tokenDialog()).toBeTruthy();
  });

  test("when a token is saved: the saved text, Forget token, and an empty field", async () => {
    const { onForget, user } = renderDialog(true);
    expect(screen.getByText(/saved/)).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Token").value).toBe("");
    await user.click(screen.getByRole("button", { name: "Forget token" }));
    expect(onForget).toHaveBeenCalled();
  });

  test("Escape and Cancel close it", async () => {
    const { onClose, user } = renderDialog();
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  test("Tab stays inside the dialog", async () => {
    const { user } = renderDialog(true);
    const field = screen.getByLabelText("Token");
    const forget = screen.getByRole("button", { name: "Forget token" });
    forget.focus();
    await user.tab();
    expect(document.activeElement).toBe(field);
    await user.tab({ shift: true });
    expect(document.activeElement).toBe(forget);
  });

  test("the focus goes back where it was when the dialog closes", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const view = render(
      <AccessTokenDialog hasSaved={false} onSave={vi.fn()} onForget={vi.fn()} onClose={vi.fn()} />,
    );
    expect(document.activeElement).toBe(screen.getByLabelText("Token"));
    view.unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });

  test("with storage that reads but refuses writes, it says the token will not be remembered", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    renderDialog();
    expect(
      screen.getByText("This browser will not remember the token after a reload."),
    ).toBeTruthy();
  });
});

// 5.4 the shell

describe("nothing new without identity", () => {
  test("a move succeeds with no Authorization header and no Access token control", async () => {
    const { server } = await openBoard(null);
    await moveA();
    expect(inLane("Propose")).toEqual([A]);
    expect(server.writes()).toEqual([
      { method: "POST", path: `/api/v1/boards/alpha/cards/${A}/move`, authorization: undefined },
    ]);
    expect(screen.queryByRole("button", { name: "Access token" })).toBeNull();
    expect(tokenDialog()).toBeNull();
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
  });
});

describe("asked for when a write is refused", () => {
  test("the first move is undone, a notice says why, and the dialog opens on Token", async () => {
    const alert = vi.spyOn(window, "alert").mockImplementation(() => undefined);
    const prompt = vi.spyOn(window, "prompt").mockImplementation(() => null);
    const { server } = await openBoard([O, D]);
    await moveA();
    expect(inLane("Inbox")).toEqual([A]);
    expect(laneCount("Propose")).toBe("0");
    expect(notices()).toContain("access token");
    const dialog = tokenDialog();
    expect(dialog).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog as HTMLElement).getByLabelText("Token"));
    expect(server.writes()).toHaveLength(1);
    expect(alert).not.toHaveBeenCalled();
    expect(prompt).not.toHaveBeenCalled();
  });

  test("the control stays available after Cancel", async () => {
    const { user } = await openBoard([O]);
    await moveA();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(tokenDialog()).toBeNull();
    await user.click(screen.getByRole("button", { name: "Access token" }));
    expect(tokenDialog()).toBeTruthy();
  });

  test("save and repeat the move", async () => {
    const { server, user } = await openBoard([O, D]);
    await moveA();
    await user.click(screen.getByLabelText("Token"));
    await user.paste(`${O} `);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(tokenDialog()).toBeNull();
    await moveA();
    expect(server.writes().map((request) => request.authorization)).toEqual([
      undefined,
      `Bearer ${O}`,
    ]);
    expect(inLane("Propose")).toEqual([A]);
  });

  test("not a token keeps nothing in local storage", async () => {
    const { user } = await openBoard([O]);
    await moveA();
    await user.type(screen.getByLabelText("Token"), "my-password");
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(tokenDialog()).toBeTruthy();
    const field = screen.getByLabelText("Token");
    const message = document.getElementById(field.getAttribute("aria-describedby") ?? "");
    expect(message?.textContent).toContain("kaban_");
    for (let index = 0; index < window.localStorage.length; index += 1) {
      const key = window.localStorage.key(index) ?? "";
      expect(window.localStorage.getItem(key) ?? "").not.toContain("my-password");
    }
  });

  test("the undo after a 401 is the undo after any refusal, and the cards are read again", async () => {
    const { server } = await openBoard([O]);
    const readsBefore = server.seen.filter((request) => request.path.endsWith("/cards")).length;
    await moveA();
    expect(inLane("Inbox")).toEqual([A]);
    expect(notices()).toContain(`${A} was not moved: ${REFUSAL}`);
    await waitFor(() => {
      const reads = server.seen.filter((request) => request.path.endsWith("/cards")).length;
      expect(reads).toBeGreaterThan(readsBefore);
    });
  });
});

describe("the token is sent on writes only", () => {
  test("a create carries the token", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server, user } = await openBoard([O]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Plain{Enter}");
    await settle(8);
    expect(server.writes()).toEqual([
      { method: "POST", path: "/api/v1/boards/alpha/cards", authorization: `Bearer ${O}` },
    ]);
    expect(inLane("Inbox")).toContain("task-0002");
  });

  test("reads carry no token", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server } = await openBoard([O]);
    const reads = server.seen.filter((request) => request.method === "GET");
    expect(reads.length).toBeGreaterThan(0);
    expect(reads.every((request) => request.authorization === undefined)).toBe(true);
  });
});

describe("remembered in this browser", () => {
  test("a saved token is used after a reload without asking", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server } = await openBoard([O]);
    await moveA();
    expect(server.writes().map((request) => request.authorization)).toEqual([`Bearer ${O}`]);
    expect(inLane("Propose")).toEqual([A]);
    expect(tokenDialog()).toBeNull();
    expect(screen.getByRole("button", { name: "Access token" })).toBeTruthy();
  });

  test("storage that reads but refuses writes: never said to be saved in this browser", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const { server, user } = await openBoard([O]);
    await moveA();
    expect(
      screen.getByText("This browser will not remember the token after a reload."),
    ).toBeTruthy();
    await user.click(screen.getByLabelText("Token"));
    await user.paste(O);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    await user.click(screen.getByRole("button", { name: "Access token" }));
    const dialog = tokenDialog() as HTMLElement;
    expect(dialog.textContent).not.toContain("saved in this browser");
    expect(dialog.textContent).toContain("saved for this page");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await moveA();
    expect(server.writes().at(-1)?.authorization).toBe(`Bearer ${O}`);
  });

  test("at 127.0.0.1 the dialog holds no link to another address", async () => {
    const { user } = await openBoard([O]);
    await moveA();
    expect(within(tokenDialog() as HTMLElement).queryAllByRole("link")).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
  });

  test("with storage refused, the token lasts for the page only", async () => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(refuse);
    const { server, user } = await openBoard([O]);
    await moveA();
    expect(
      screen.getByText("This browser will not remember the token after a reload."),
    ).toBeTruthy();
    await user.click(screen.getByLabelText("Token"));
    await user.paste(O);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    await moveA();
    expect(inLane("Propose")).toEqual([A]);
    expect(server.writes().map((request) => request.authorization)).toEqual([
      undefined,
      `Bearer ${O}`,
    ]);
    // A reload starts the page's scripts afresh: the page's own copy is gone.
    cleanup();
    forgetToken();
    const again = await openBoard([O]);
    await moveA();
    expect(again.server.writes().map((request) => request.authorization)).toEqual([undefined]);
    expect(tokenDialog()).toBeTruthy();
  });
});

describe("the saved token is never shown", () => {
  test("the dialog after saving says so, with an empty field and no trace of the token", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { user } = await openBoard([O]);
    await user.click(screen.getByRole("button", { name: "Access token" }));
    expect(within(tokenDialog() as HTMLElement).getByText(/saved/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Forget token" })).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("Token").value).toBe("");
    const shown = everythingShown();
    expect(shown).not.toContain(O);
    expect(shown).not.toContain(O.slice("kaban_".length));
  });
});

describe("replace or forget the token", () => {
  test("a new token replaces the saved one", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, D);
    const { server, user } = await openBoard([O, D]);
    await user.click(screen.getByRole("button", { name: "Access token" }));
    await user.click(screen.getByLabelText("Token"));
    await user.paste(O);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    await moveA();
    expect(server.writes().map((request) => request.authorization)).toEqual([`Bearer ${O}`]);
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(O);
  });

  test("Forget token removes it, and the next write goes without one", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server, user } = await openBoard([O]);
    await user.click(screen.getByRole("button", { name: "Access token" }));
    await user.click(screen.getByRole("button", { name: "Forget token" }));
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    expect(tokenDialog()).toBeNull();
    await moveA();
    expect(server.writes().map((request) => request.authorization)).toEqual([undefined]);
    expect(inLane("Inbox")).toEqual([A]);
  });
});

describe("a saved token refused", () => {
  test("the move is undone, the notice says refused, the dialog opens, the token stays", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, X);
    const { server } = await openBoard([O]);
    await moveA();
    expect(server.writes().map((request) => request.authorization)).toEqual([`Bearer ${X}`]);
    expect(inLane("Inbox")).toEqual([A]);
    expect(notices()).toContain("refused");
    expect(tokenDialog()).toBeTruthy();
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(X);
    expect(everythingShown()).not.toContain(X.slice("kaban_".length));
  });
});

// The card panel's writes carry the token like the board's

const panel = () => screen.getByRole("dialog", { name: /^task-/ });
const panelField = (name: string) => within(panel()).getByLabelText<HTMLInputElement>(name);
const panelSave = () =>
  within(panel()).getByRole<HTMLButtonElement>("button", { name: /^Sav(e|ing)$/ });

/** Lets the shell's notice and dialog follow the panel's own handling of the answer. */
async function afterAnswer() {
  await settle(8);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  await settle(4);
}

describe("the card panel with identity", () => {
  test("without identity, a panel edit carries no Authorization header", async () => {
    const { server, user } = await openBoard(null, `/boards/alpha/cards/${A}`);
    await user.type(panelField("Goal"), "g2");
    await user.click(panelSave());
    await afterAnswer();
    expect(server.writes()).toEqual([
      { method: "PATCH", path: `/api/v1/boards/alpha/cards/${A}`, authorization: undefined },
    ]);
    expect(screen.queryByRole("button", { name: "Access token" })).toBeNull();
  });

  test("a refused edit keeps the draft and opens the token dialog; the retry carries the token", async () => {
    const { server, cards, user } = await openBoard([O], `/boards/alpha/cards/${A}`);
    await user.type(panelField("Goal"), "Draft");
    await user.click(panelSave());
    await afterAnswer();
    // The panel's own handling of a refused save: open, every field as typed, the error shown.
    expect(panelField("Goal").value).toBe("Draft");
    expect(within(panel()).getByText(new RegExp(REFUSAL.replace(/[<>]/g, ".")))).toBeTruthy();
    expect(panelSave().disabled).toBe(false);
    // Then the shell's: a notice, and the dialog with the focus in Token.
    expect(notices()).toContain("access token");
    const dialog = tokenDialog() as HTMLElement;
    expect(dialog).toBeTruthy();
    expect(document.activeElement).toBe(within(dialog).getByLabelText("Token"));
    await user.paste(O);
    await user.click(within(dialog).getByRole("button", { name: "Save token" }));
    expect(tokenDialog()).toBeNull();
    expect(panelField("Goal").value).toBe("Draft");
    await user.click(panelSave());
    await afterAnswer();
    expect(server.writes().map((request) => [request.method, request.authorization])).toEqual([
      ["PATCH", undefined],
      ["PATCH", `Bearer ${O}`],
    ]);
    expect(cards[0]?.goal).toBe("Draft");
    expect(tokenDialog()).toBeNull();
  });

  test("create and edit carry the token (the web-access-token scenario in full)", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server, cards, user } = await openBoard([O]);
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(screen.getByLabelText("Title"), "Plain{Enter}");
    await settle(8);
    expect(screen.queryByRole("form", { name: "New card" })).toBeNull();
    // Open the card's panel with a click on its title, as the user does.
    await user.click(within(cardOf(A)).getByText(cards[0]?.title ?? ""));
    await settle(8);
    await user.type(panelField("Goal"), "g2");
    await user.click(panelSave());
    await afterAnswer();
    expect(server.writes().map((request) => [request.method, request.authorization])).toEqual([
      ["POST", `Bearer ${O}`],
      ["PATCH", `Bearer ${O}`],
    ]);
    expect(tokenDialog()).toBeNull();
  });

  test("a move from the panel carries the token", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, O);
    const { server, user } = await openBoard([O], `/boards/alpha/cards/${A}`);
    await user.click(within(panel()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(panel()).getByRole("menuitem", { name: "Propose" }));
    await afterAnswer();
    expect(server.writes()).toEqual([
      {
        method: "POST",
        path: `/api/v1/boards/alpha/cards/${A}/move`,
        authorization: `Bearer ${O}`,
      },
    ]);
  });

  test("a move from the panel refused for the token opens the dialog over the panel", async () => {
    const { user } = await openBoard([O], `/boards/alpha/cards/${A}`);
    await user.type(panelField("Goal"), "Draft");
    await user.click(within(panel()).getByRole("button", { name: `Move ${A}` }));
    await user.click(within(panel()).getByRole("menuitem", { name: "Propose" }));
    await afterAnswer();
    expect(tokenDialog()).toBeTruthy();
    expect(panelField("Goal").value).toBe("Draft");
    // Escape closes the token dialog only; the panel and its draft stay.
    await user.keyboard("{Escape}");
    expect(tokenDialog()).toBeNull();
    expect(panelField("Goal").value).toBe("Draft");
  });

  test("a saved token refused on a panel edit says refused, and the draft stays", async () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, X);
    const { user } = await openBoard([O], `/boards/alpha/cards/${A}`);
    await user.type(panelField("Goal"), "Draft");
    await user.click(panelSave());
    await afterAnswer();
    expect(notices()).toContain("refused");
    expect(tokenDialog()).toBeTruthy();
    expect(panelField("Goal").value).toBe("Draft");
  });
});

describe("the token dialog over the card panel", () => {
  async function refusedPanelSave() {
    const opened = await openBoard([O], `/boards/alpha/cards/${A}`);
    await opened.user.type(panelField("Goal"), "Draft");
    await opened.user.click(panelSave());
    await afterAnswer();
    expect(tokenDialog()).toBeTruthy();
    return opened;
  }

  const panelControls = () =>
    Array.from(panel().querySelectorAll<HTMLElement>("button, input, textarea, select, a[href]"));

  test("everything behind the dialog is inert, the panel's root included", async () => {
    await refusedPanelSave();
    expect(panelControls().length).toBeGreaterThan(0);
    for (const control of panelControls()) expect(control.closest("[inert]")).not.toBeNull();
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(true);
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(true);
    expect((tokenDialog() as HTMLElement).closest("[inert]")).toBeNull();
    expect(screen.getByRole("region", { name: "Notices" }).closest("[inert]")).toBeNull();
  });

  test("Escape in the dialog closes the dialog only", async () => {
    const { user } = await refusedPanelSave();
    await user.keyboard("{Escape}");
    expect(tokenDialog()).toBeNull();
    expect(panel()).toBeTruthy();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
    expect(panelField("Goal").value).toBe("Draft");
    expect(document.getElementById("panel-root")?.hasAttribute("inert")).toBe(false);
    expect(panel().contains(document.activeElement)).toBe(true);
  });

  test("Escape on a notice's control closes the dialog only, not the panel", async () => {
    const { user } = await refusedPanelSave();
    const close = within(screen.getByRole("region", { name: "Notices" })).getAllByRole("button", {
      name: "Close notice",
    })[0];
    close?.focus();
    expect(document.activeElement).toBe(close);
    await user.keyboard("{Escape}");
    expect(tokenDialog()).toBeNull();
    expect(panel()).toBeTruthy();
    expect(window.location.pathname).toBe(`/boards/alpha/cards/${A}`);
    expect(panelField("Goal").value).toBe("Draft");
    // The panel did not take the Escape: it did not ask about closing with unsaved changes.
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  test("Tab stays inside the dialog while the panel is behind it", async () => {
    const { user } = await refusedPanelSave();
    const dialog = tokenDialog() as HTMLElement;
    for (let step = 0; step < 6; step += 1) {
      await user.tab();
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
  });
});

describe("a board with the factory workflow", () => {
  test("a menu move is refused, the dialog makes rails and all inert, the move then succeeds", async () => {
    const cards = [makeCard({ id: A, revision: 1 })];
    const server = identityServer([O], cards, { "/api/v1/boards/alpha/workflow": FACTORY_JSON });
    const fake = new FakeServer([board("alpha")], cards);
    fake.client = createClient(server.fetchImpl);
    await renderApp(fake, { path: "/boards/alpha" });
    await settle(8);
    const user = userEvent.setup();
    // The workflow read carries no token, like every read.
    const reads = server.seen.filter((request) => request.path.endsWith("/workflow"));
    expect(reads.length).toBeGreaterThan(0);
    expect(reads.every((request) => request.authorization === undefined)).toBe(true);
    expect(document.querySelector('[data-lane="backlog"]')).not.toBeNull(); // a rail
    const moveBy = async () => {
      await user.click(within(cardOf(A)).getByRole("button", { name: `Move ${A}` }));
      await user.click(screen.getByRole("menuitem", { name: "Propose" }));
      await afterAnswer();
    };
    await moveBy();
    expect(tokenDialog()).toBeTruthy();
    for (const element of document.querySelectorAll<HTMLElement>(
      "[data-lane], .lane-nav, [role='listitem'] button",
    )) {
      expect(element.closest("[inert]")).not.toBeNull();
    }
    await user.click(within(tokenDialog() as HTMLElement).getByLabelText("Token"));
    await user.paste(O);
    await user.click(screen.getByRole("button", { name: "Save token" }));
    expect(document.querySelector(".app")?.hasAttribute("inert")).toBe(false);
    await moveBy();
    expect(server.writes().map((request) => request.authorization)).toEqual([
      undefined,
      `Bearer ${O}`,
    ]);
    expect(cards[0]?.lane).toBe("propose");
  });
});
