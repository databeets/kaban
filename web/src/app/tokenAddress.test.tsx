// The page's address decides whether it may hold a token. These tests run at the default test
// address, http://localhost:3000: plain HTTP away from 127.0.0.1.
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createClient } from "../api/client";
import {
  TOKEN_STORAGE_KEY,
  forgetToken,
  getToken,
  saveToken,
  tokenAllowedHere,
} from "../api/token";
import type { Card } from "../api/types";
import { drag } from "../test/drag";
import { DEFAULT_JSON } from "../workflow/fixtures";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import { madeUpToken } from "../test/tokens";

const A = "task-0001";
const REFUSAL = "a valid access token is needed for changes: send Authorization: Bearer <token>";

function server401(cards: Card[]) {
  const writes: (string | undefined)[] = [];
  const answer = (status: number, body: unknown) =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  const fetchImpl = (path: string, init: RequestInit) => {
    if ((init.method ?? "GET") === "GET") {
      if (path === "/api/v1/boards") return answer(200, { boards: [board("alpha")] });
      if (path.endsWith("/workflow")) return answer(200, DEFAULT_JSON);
      return answer(200, { cards });
    }
    writes.push((init.headers as Record<string, string> | undefined)?.["Authorization"]);
    return answer(401, { error: REFUSAL });
  };
  return { writes, fetchImpl };
}

let token: string;
beforeEach(() => {
  token = madeUpToken();
  forgetToken();
});
afterEach(() => {
  forgetToken();
});

test("the test page is at localhost, where no token is allowed", () => {
  expect(window.location.hostname).toBe("localhost");
  expect(tokenAllowedHere()).toBe(false);
});

test("a stored token is not even read, and nothing is saved", () => {
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  const reads = vi.spyOn(Storage.prototype, "getItem");
  expect(getToken()).toBeNull();
  expect(reads.mock.calls.some(([key]) => key === TOKEN_STORAGE_KEY)).toBe(false);
  window.localStorage.clear();
  saveToken(token);
  expect(window.localStorage.length).toBe(0);
});

test("writes carry no token, and the dialog offers only the link to 127.0.0.1", async () => {
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  const cards = [makeCard({ id: A, revision: 1 })];
  const api = server401(cards);
  const fake = new FakeServer([board("alpha")], cards);
  fake.client = createClient(api.fetchImpl);
  await renderApp(fake, { path: "/boards/alpha?view=1" });
  await settle(8);
  drag(
    screen.getByRole("listitem", { name: new RegExp(`^${A}`) }),
    screen.getByRole("group", { name: "Propose" }),
  );
  await settle(8);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  await settle(4);
  expect(api.writes).toEqual([undefined]);
  const dialog = screen.getByRole("dialog", { name: "Access token" });
  expect(within(dialog).queryByLabelText("Token")).toBeNull();
  expect(within(dialog).queryByRole("button", { name: "Save token" })).toBeNull();
  expect(dialog.textContent).toContain("http://127.0.0.1:3000");
  const link = within(dialog).getByRole("link");
  expect(link.getAttribute("href")).toBe("http://127.0.0.1:3000/boards/alpha?view=1");
  expect(document.activeElement).toBe(link);
  expect(dialog.textContent).not.toContain(token.slice("kaban_".length));
  // The control stays, and opens the same dialog.
  await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await userEvent.click(screen.getByRole("button", { name: "Access token" }));
  expect(
    within(screen.getByRole("dialog", { name: "Access token" })).getByRole("link"),
  ).toBeTruthy();
});
