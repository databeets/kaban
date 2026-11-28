// The open-question marker on a card, and `card.commented` events on the board (tasks 5.2, 5.3).
import { screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp } from "../test/harness";

const A = "task-0001";
const B = "task-0002";
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const description = (id: string) =>
  document.getElementById(tile(id).getAttribute("aria-describedby") ?? "")?.textContent ?? "";
const showsQuestion = (id: string) => within(tile(id)).queryByText("Question") !== null;

function setup(density: "compact" | "comfortable" = "compact") {
  window.localStorage.setItem("kaban.density", density);
  const server = new FakeServer(
    [board("alpha"), board("beta")],
    [makeCard({ id: A }), makeCard({ id: B }), makeCard({ id: "task-0003", board: "beta" })],
  );
  return server;
}

describe("the open question marker", () => {
  for (const density of ["compact", "comfortable"] as const) {
    test(`a card with an open question shows it, one with answered questions does not (${density})`, async () => {
      const server = setup(density);
      server.commentElsewhere(A, "Which store?", { kind: "question" });
      server.commentElsewhere(B, "Why?", { kind: "question" });
      server.commentElsewhere(B, "Because.", { kind: "answer", answers: "c1", author: "owner" });
      await renderApp(server, { path: "/boards/alpha" });
      expect(showsQuestion(A)).toBe(true);
      expect(description(A)).toContain("open question");
      expect(showsQuestion(B)).toBe(false);
      expect(description(B)).not.toContain("open question");
      // The marker comes from the card list: the page read no comments for it.
      expect(server.count("listComments")).toBe(0);
    });
  }

  test("a list entry without the comment keys shows no marker", async () => {
    const server = setup();
    server.commentElsewhere(A, "Which store?", { kind: "question" });
    const card = server.cards.find((candidate) => candidate.id === A);
    if (card !== undefined) {
      delete card.comment_count;
      delete card.open_questions;
    }
    await renderApp(server, { path: "/boards/alpha" });
    expect(tile(A)).toBeTruthy();
    expect(showsQuestion(A)).toBe(false);
    expect(description(A)).not.toContain("open question");
  });
});

describe("comments made elsewhere", () => {
  test("a question asked elsewhere shows the marker without a read and without `updated`", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/boards/alpha" });
    const reads = server.calls.length;
    await page.deliver(server.commentElsewhere(A, "Which store?", { kind: "question" }));
    expect(showsQuestion(A)).toBe(true);
    expect(tile(A).getAttribute("data-marker")).toBeNull();
    expect(within(tile(A)).queryByText("updated")).toBeNull();
    expect(server.calls.slice(reads)).toEqual([]);
  });

  test("a question answered elsewhere takes the marker away", async () => {
    const server = setup();
    server.commentElsewhere(A, "Which store?", { kind: "question" });
    const page = await renderApp(server, { path: "/boards/alpha" });
    expect(showsQuestion(A)).toBe(true);
    await page.deliver(
      server.commentElsewhere(A, "Files.", { kind: "answer", answers: "c1", author: "owner" }),
    );
    expect(showsQuestion(A)).toBe(false);
  });

  test("a question on another board changes nothing here", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/boards/alpha" });
    await page.deliver(server.commentElsewhere("task-0003", "Why?", { kind: "question" }));
    expect(screen.queryAllByText("Question")).toEqual([]);
  });

  test("a question on a card the page does not hold shows no card and no marker", async () => {
    const server = setup();
    const page = await renderApp(server, { path: "/boards/alpha" });
    server.cards.push(makeCard({ id: "task-0004" }));
    const reads = server.count("listCards");
    await page.deliver(server.commentElsewhere("task-0004", "Why?", { kind: "question" }));
    expect(screen.queryByRole("listitem", { name: /^task-0004/ })).toBeNull();
    expect(screen.queryAllByText("Question")).toEqual([]);
    expect(server.count("listCards")).toBe(reads);
  });
});
