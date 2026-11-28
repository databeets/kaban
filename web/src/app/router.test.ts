import { expect, test } from "vitest";
import { boardPath, cardPath, parsePath, routeBoardKey } from "./router";

test("the root and /index.html are the root", () => {
  expect(parsePath("/")).toEqual({ kind: "root" });
  expect(parsePath("/index.html")).toEqual({ kind: "root" });
});

test("/boards/<key> is a board, with or without a trailing slash", () => {
  expect(parsePath("/boards/alpha")).toEqual({ kind: "board", key: "alpha" });
  expect(parsePath("/boards/alpha/")).toEqual({ kind: "board", key: "alpha" });
});

test("/boards/<key>/cards/<id> is a card on that board, with or without a trailing slash", () => {
  expect(parsePath("/boards/alpha/cards/task-0001")).toEqual({
    kind: "card",
    key: "alpha",
    id: "task-0001",
  });
  expect(parsePath("/boards/alpha/cards/task-0001/")).toEqual({
    kind: "card",
    key: "alpha",
    id: "task-0001",
  });
});

test("an id that is not a card id still parses as a card, for the panel to say so", () => {
  expect(parsePath("/boards/alpha/cards/nonsense")).toEqual({
    kind: "card",
    key: "alpha",
    id: "nonsense",
  });
});

test("any other path under a board is not ours", () => {
  expect(parsePath("/boards/alpha/settings")).toEqual({
    kind: "other",
    path: "/boards/alpha/settings",
  });
  expect(parsePath("/boards/alpha/cards")).toEqual({ kind: "other", path: "/boards/alpha/cards" });
  expect(parsePath("/boards/alpha/cards/task-0001/extra")).toEqual({
    kind: "other",
    path: "/boards/alpha/cards/task-0001/extra",
  });
  expect(parsePath("/settings")).toEqual({ kind: "other", path: "/settings" });
});

test("a broken escape is not ours", () => {
  expect(parsePath("/boards/%E0%A4%A")).toEqual({ kind: "other", path: "/boards/%E0%A4%A" });
  expect(parsePath("/boards/alpha/cards/%E0%A4%A")).toEqual({
    kind: "other",
    path: "/boards/alpha/cards/%E0%A4%A",
  });
});

test("paths are built and parsed back", () => {
  expect(boardPath("a b")).toBe("/boards/a%20b");
  expect(cardPath("a b", "task-0001")).toBe("/boards/a%20b/cards/task-0001");
  expect(parsePath(cardPath("a b", "task-0001"))).toEqual({
    kind: "card",
    key: "a b",
    id: "task-0001",
  });
});

test("a board and a card route name their board; the others name none", () => {
  expect(routeBoardKey(parsePath("/boards/alpha"))).toBe("alpha");
  expect(routeBoardKey(parsePath("/boards/alpha/cards/task-0001"))).toBe("alpha");
  expect(routeBoardKey(parsePath("/"))).toBeNull();
  expect(routeBoardKey(parsePath("/other"))).toBeNull();
});
