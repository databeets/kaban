// The section `Comments` of the card panel: reading, the list, plain text, open questions, a failed
// read and comments made elsewhere (task 6.1).
import { screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { settle } from "../test/harness";
import {
  A,
  answerField,
  button,
  dialog,
  itemFor,
  items,
  newComment,
  openPanel,
  queryButton,
  section,
} from "./commentsHelpers";

describe("comments are read with the card", () => {
  test("opening the panel reads the card's comments", async () => {
    const { server } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Started");
      },
    });
    expect(server.callsOf("listComments")).toEqual([
      { kind: "listComments", board: "alpha", id: A },
    ]);
    expect(server.count("getCard")).toBe(1);
  });

  test("while the read waits, the card's fields show and the section says it is loading", async () => {
    const { server } = await openPanel({
      wait: false,
      before: (s) => {
        s.holdNext("listComments");
      },
    });
    await settle(8);
    expect(within(dialog()).getByLabelText<HTMLInputElement>("Title").value).toBe(`Card ${A}`);
    expect(section().textContent).toContain("Loading comments");
    expect(server.count("listComments")).toBe(1);
  });
});

describe("comments in order", () => {
  test("three comments as items, oldest first, each with its id, author, text and time", async () => {
    const { server } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Started", { author: "agent:writer" });
        s.commentElsewhere(A, "Which store?", { kind: "question", author: "agent:writer" });
        s.commentElsewhere(A, "Files", { kind: "answer", answers: "c2", author: "owner" });
      },
    });
    const list = within(section()).getByRole("list", { name: `Comments on ${A}` });
    const listed = within(list).getAllByRole("listitem");
    expect(listed).toHaveLength(3);
    const [first, second, third] = listed.map((item) => item.textContent ?? "");
    expect(first).toContain("c1");
    expect(first).toContain("agent:writer");
    expect(first).toContain("Started");
    expect(second).toContain("c2");
    expect(second).toContain("Question");
    expect(second).toContain("Which store?");
    expect(third).toContain("c3");
    expect(third).toContain("owner");
    expect(third).toContain("Answer to c2");
    expect(third).toContain("Files");
    server.commentsOf(A).forEach((comment, index) => {
      const time = listed[index]?.querySelector("time");
      expect(time?.getAttribute("datetime")).toBe(comment.created);
    });
  });

  test("a card without comments says so and lists nothing", async () => {
    await openPanel();
    expect(section().textContent).toContain("No comments yet");
    expect(within(section()).queryAllByRole("listitem")).toEqual([]);
  });
});

describe("comment text renders safe Markdown", () => {
  test("formats bold and http(s) links, keeps raw HTML as text, and blocks unsafe schemes", async () => {
    const text =
      '**Bold** <img src="/y.png">\n[safe](https://example.com/doc) [bad](javascript:alert(1))';
    await openPanel({
      before: (s) => {
        s.commentElsewhere(A, text);
      },
    });
    const shown = itemFor("c1").querySelector(".cm-text") as HTMLElement;
    expect(shown.querySelector("strong")?.textContent).toBe("Bold");
    expect(shown.textContent).toContain('<img src="/y.png">');
    expect(dialog().querySelector("img")).toBeNull();
    const links = within(shown).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]?.textContent).toBe("safe");
    expect(links[0]?.getAttribute("href")).toBe("https://example.com/doc");
    expect(links[0]?.getAttribute("target")).toBe("_blank");
    expect(links[0]?.getAttribute("rel")).toBe("noopener noreferrer");
    expect(shown.textContent).toContain("bad");
  });
});

describe("open questions in the panel", () => {
  test("an open question shows `Open question` and `Answer <id>`; an answered one neither", async () => {
    await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "First?", { kind: "question" });
        s.commentElsewhere(A, "Second?", { kind: "question" });
        s.commentElsewhere(A, "Yes", { kind: "answer", answers: "c1", author: "owner" });
      },
    });
    expect(itemFor("c2").textContent).toContain("Open question");
    expect(within(itemFor("c2")).getByRole("button", { name: "Answer c2" })).toBeTruthy();
    expect(itemFor("c1").textContent).not.toContain("Open question");
    expect(queryButton("Answer c1")).toBeNull();
  });
});

describe("a failed read of the comments", () => {
  test("unreachable: the section says so and offers Retry comments; the card still shows", async () => {
    await openPanel({
      before: (s) => {
        s.failNext("listComments", { ok: false, kind: "unreachable" });
      },
    });
    expect(section().textContent).toContain("Could not reach the Kaban server");
    expect(button("Retry comments")).toBeTruthy();
    expect(within(dialog()).getByLabelText<HTMLInputElement>("Title").value).toBe(`Card ${A}`);
  });

  test("refused: the section shows the server's words", async () => {
    await openPanel({
      before: (s) => {
        s.failNext("listComments", {
          ok: false,
          kind: "refused",
          status: 500,
          error: "comments unreadable",
        });
      },
    });
    expect(section().textContent).toContain("comments unreadable");
    expect(button("Retry comments")).toBeTruthy();
    expect(within(dialog()).getByLabelText<HTMLInputElement>("Title").value).toBe(`Card ${A}`);
  });

  test("Retry comments reads them again and lists them", async () => {
    const { server, user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Started");
        s.failNext("listComments", { ok: false, kind: "unreachable" });
      },
    });
    await user.click(button("Retry comments"));
    await settle(8);
    expect(server.count("listComments")).toBe(2);
    expect(items().map((item) => item.querySelector(".cm-text")?.textContent)).toEqual(["Started"]);
    expect(queryButton("Retry comments")).toBeNull();
  });
});

describe("comments made elsewhere", () => {
  test("a question from elsewhere is listed, and the typed comment stays", async () => {
    const { server, page, user } = await openPanel();
    await user.type(newComment(), "Draft");
    await page.deliver(server.commentElsewhere(A, "Which store?", { kind: "question" }));
    await settle(8);
    expect(itemFor("c1").textContent).toContain("Which store?");
    expect(itemFor("c1").textContent).toContain("Open question");
    expect(button("Answer c1")).toBeTruthy();
    expect(newComment().value).toBe("Draft");
  });

  test("an event for another card reads nothing", async () => {
    const { server, page } = await openPanel({
      cards: [makeCard({ id: A }), makeCard({ id: "task-0002" })],
    });
    await page.deliver(server.commentElsewhere("task-0002", "Elsewhere"));
    expect(server.count("listComments")).toBe(1);
    expect(screen.queryByText("Elsewhere")).toBeNull();
    expect(answerField("c1")).toBeNull();
  });
});

// Review round 1, item 3: the author and the question id an answer names are each in a `bdi`.
describe("other people's text in a comment's header", () => {
  test("the author and the answered question's id are isolated in direction", async () => {
    const RLO = String.fromCodePoint(0x202e);
    await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Why?", { kind: "question", author: `x${RLO}y` });
        s.commentElsewhere(A, "Because.", { kind: "answer", answers: "c1", author: "owner" });
      },
    });
    const author = itemFor("c1").querySelector(".cm-author bdi");
    expect(author?.textContent).toBe(`x${RLO}y`);
    const answered = itemFor("c2").querySelector(".cm-kind bdi");
    expect(answered?.textContent).toBe("c1");
    expect(itemFor("c2").querySelector(".cm-kind")?.textContent).toBe("Answer to c1");
  });
});
