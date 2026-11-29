// Answering a question in the card panel, alone or with the move back to the previous lane, and
// the focus rules of the answer field (tasks 6.3 and 6.7).
import { act, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { settle } from "../test/harness";
import type { FakeServer } from "../test/harness";
import { factory, variant } from "../workflow/fixtures";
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
  statusText,
} from "./commentsHelpers";

const BACK = "Send answer and send back to Propose";
const lane = () => within(dialog()).getByText("Lane").nextElementSibling?.textContent;
const inLane = (name: string) =>
  within(screen.getByRole("group", { name }))
    .queryAllByRole("listitem")
    .map((element) => element.getAttribute("aria-label")?.slice(0, 9));
const field = (question: string): HTMLTextAreaElement => {
  const found = answerField(question);
  if (found === null) throw new Error(`no answer field for ${question}`);
  return found;
};
const asked = (server: FakeServer) => {
  server.commentElsewhere(A, "Which store?", { kind: "question" });
};

/** Card `A` on `build` (the factory workflow), in `needs-input` after `propose`, at revision 3. */
function onBuild(before: (server: FakeServer) => void = asked) {
  return openPanel({
    boardKey: "build",
    workflow: factory,
    cards: [
      makeCard({
        id: A,
        board: "build",
        lane: "needs-input",
        previous_lane: "propose",
        revision: 3,
      }),
    ],
    before,
  });
}

describe("answering a question", () => {
  test("Answer opens the field, which takes the focus, and Send answer sends the answer", async () => {
    const { server, user } = await openPanel({ before: asked });
    await user.click(button("Answer c1"));
    expect(document.activeElement).toBe(field("c1"));
    await user.type(field("c1"), "Use files.");
    await user.click(button("Send answer"));
    await settle(8);
    expect(server.callsOf("addComment").map((call) => call.body)).toEqual([
      { actor: "owner", kind: "answer", answers: "c1", text: "Use files." },
    ]);
  });

  test("Enter in the answer field starts a new line", async () => {
    const { server, user } = await openPanel({ before: asked });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Use{Enter}files.");
    await user.click(button("Send answer"));
    await settle(8);
    expect(server.callsOf("addComment").map((call) => call.body)).toEqual([
      { actor: "owner", kind: "answer", answers: "c1", text: "Use\nfiles." },
    ]);
  });

  test("Cancel removes the field and its text, sends nothing, and gives the focus back", async () => {
    const { server, user } = await openPanel({ before: asked });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Maybe");
    await user.click(within(section()).getByRole("button", { name: "Cancel" }));
    expect(answerField("c1")).toBeNull();
    expect(document.activeElement).toBe(button("Answer c1"));
    expect(server.count("addComment")).toBe(0);
    await user.click(button("Answer c1"));
    expect(field("c1").value).toBe("");
  });

  test("a saved answer closes the field, is listed, answers the question and moves the focus", async () => {
    const { user } = await openPanel({ before: asked });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Yes");
    await user.click(button("Send answer"));
    await settle(8);
    expect(answerField("c1")).toBeNull();
    expect(itemFor("c1").textContent).not.toContain("Open question");
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(statusText()).toContain(`${A} answered`);
    expect(document.activeElement).toBe(newComment());
  });

  test("a blank answer is refused at its field", async () => {
    const { server, user } = await openPanel({ before: asked });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "  ");
    await user.click(button("Send answer"));
    expect(field("c1").getAttribute("aria-invalid")).toBe("true");
    expect(section().textContent).toContain("Write something first.");
    expect(document.activeElement).toBe(field("c1"));
    expect(server.count("addComment")).toBe(0);
  });
});

describe("send back offered with the answer", () => {
  test("in Needs input on the factory board, back to Propose", async () => {
    const { user } = await onBuild();
    await user.click(button("Answer c1"));
    expect(button(BACK)).toBeTruthy();
  });

  test("not outside a gate lane", async () => {
    const { user } = await openPanel({
      cards: [makeCard({ id: A, lane: "implement", previous_lane: "propose", revision: 3 })],
      before: asked,
    });
    await user.click(button("Answer c1"));
    expect(button("Send answer")).toBeTruthy();
    expect(
      within(dialog())
        .queryAllByRole("button")
        .some((element) => element.textContent?.startsWith("Send answer and send back")),
    ).toBe(false);
  });

  test("not when the workflow does not let the owner make that move", async () => {
    const desk = variant(factory, (copy) => {
      copy.actors = { owner: ["desk"], dispatcher: ["dispatcher"] };
    });
    const { user } = await openPanel({
      boardKey: "build",
      workflow: desk,
      cards: [
        makeCard({
          id: A,
          board: "build",
          lane: "needs-input",
          previous_lane: "propose",
          revision: 3,
        }),
      ],
      before: asked,
    });
    await user.click(button("Answer c1"));
    expect(button("Send answer")).toBeTruthy();
    expect(queryButton(BACK)).toBeNull();
  });
});

describe("answer, then send back", () => {
  test("the move follows the answer's 201, with the revision the panel read", async () => {
    const { server, user } = await onBuild();
    const held = server.holdNext("addComment");
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Use files.");
    await user.click(button(BACK));
    await settle(8);
    expect(server.count("addComment")).toBe(1);
    expect(server.count("moveCard")).toBe(0);
    expect(within(section()).getByRole("button", { name: "Sending" })).toBeTruthy();
    act(() => {
      held.release();
    });
    await settle(8);
    expect(server.callsOf("moveCard")).toEqual([
      { kind: "moveCard", board: "build", id: A, lane: "propose", revision: 3 },
    ]);
    expect(dialog()).toBeTruthy();
    expect(lane()).toBe("Propose");
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(inLane("Propose")).toEqual([A]);
    expect(document.activeElement).toBe(newComment());
  });

  test("leaving a gate asks after the answer; Cancel moves nothing and focuses New comment", async () => {
    const { server, user } = await openPanel({
      cards: [makeCard({ id: A, lane: "approve", previous_lane: "propose", revision: 3 })],
      before: asked,
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Yes");
    await user.click(button(BACK));
    await settle(8);
    const confirm = screen.getByRole("dialog", { name: `Send back ${A}` });
    expect(confirm.textContent).toContain(A);
    expect(confirm.textContent).toContain("Approve");
    expect(confirm.textContent).toContain("Propose");
    expect(within(confirm).getByRole("button", { name: "Send back" })).toBeTruthy();
    expect(server.count("moveCard")).toBe(0);
    await user.click(within(confirm).getByRole("button", { name: "Cancel" }));
    await settle(8);
    expect(screen.queryByRole("dialog", { name: `Send back ${A}` })).toBeNull();
    expect(server.count("moveCard")).toBe(0);
    expect(lane()).toBe("Approve");
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(itemFor("c1").textContent).not.toContain("Open question");
    expect(answerField("c1")).toBeNull();
    expect(document.activeElement).toBe(newComment());
    expect(inLane("Approve")).toEqual([A]);
  });

  test("confirming the move back after the answer also gives the focus to New comment", async () => {
    const { server, user } = await openPanel({
      cards: [makeCard({ id: A, lane: "approve", previous_lane: "propose", revision: 3 })],
      before: asked,
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Yes");
    await user.click(button(BACK));
    await settle(8);
    await user.click(screen.getByRole("button", { name: "Send back" }));
    await settle(8);
    expect(server.callsOf("moveCard")[0]).toMatchObject({ lane: "propose", revision: 3 });
    expect(lane()).toBe("Propose");
    expect(document.activeElement).toBe(newComment());
  });

  test("a refused move keeps the answer and the card in its lane, with a notice", async () => {
    const { server, user } = await onBuild();
    server.failNext("moveCard", {
      ok: false,
      kind: "refused",
      status: 409,
      error: "the card is at revision 4, not the revision sent",
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Yes");
    await user.click(button(BACK));
    await settle(8);
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(itemFor("c1").textContent).not.toContain("Open question");
    expect(screen.getAllByRole("alert").some((item) => item.textContent?.includes(A))).toBe(true);
    expect(inLane("Needs input")).toEqual([A]);
  });

  test("an unanswered move keeps the answer, with a notice that says so", async () => {
    const { server, user } = await onBuild();
    server.failNext("moveCard", { ok: false, kind: "unreachable" });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Yes");
    await user.click(button(BACK));
    await settle(8);
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(
      screen
        .getAllByRole("alert")
        .some(
          (item) =>
            item.textContent?.includes(A) === true &&
            item.textContent.includes("Could not reach the Kaban server"),
        ),
    ).toBe(true);
    expect(inLane("Needs input")).toEqual([A]);
  });
});

describe("a question answered elsewhere", () => {
  test("first: the send is refused, nothing moves, the text stays and the other answer shows", async () => {
    const { server, user } = await onBuild();
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Mine");
    server.commentElsewhere(A, "Theirs", { kind: "answer", answers: "c1", author: "owner" });
    await user.click(button(BACK));
    await settle(8);
    expect(dialog().textContent).toContain("question c1 already has an answer");
    expect(field("c1").value).toBe("Mine");
    expect(server.count("moveCard")).toBe(0);
    const theirs = items().find((item) => item.textContent?.includes("Theirs"));
    expect(theirs?.textContent).toContain("Answer to c1");
  });

  test("while typing: the field stays with its text and controls, and says so", async () => {
    const { server, page, user } = await onBuild();
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Mine");
    await page.deliver(
      server.commentElsewhere(A, "Theirs", { kind: "answer", answers: "c1", author: "owner" }),
    );
    await settle(8);
    const theirs = items().find((item) => item.textContent?.includes("Theirs"));
    expect(theirs?.textContent).toContain("Answer to c1");
    expect(itemFor("c1").textContent).not.toContain("Open question");
    expect(dialog().textContent).toContain("already answered");
    expect(field("c1").value).toBe("Mine");
    expect(button("Send answer")).toBeTruthy();
    expect(button(BACK)).toBeTruthy();
  });
});

// Review round 1, item 2: an answer saved whose move back is then not sent says so.
describe("an answer saved but not sent back", () => {
  test("the card moved elsewhere while the answer was sent: no move, and a notice", async () => {
    const { server, page, user } = await onBuild();
    const held = server.holdNext("addComment");
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Use files.");
    await user.click(button(BACK));
    await settle(8);
    await page.deliver(server.moveElsewhere(A, "archive"));
    act(() => {
      held.release();
    });
    await settle(8);
    expect(server.count("moveCard")).toBe(0);
    const notices = screen.getByRole("region", { name: /Notices/ });
    const notice = within(notices)
      .getAllByText(/not sent back/)
      .at(0);
    // Said once, in the Notices region only.
    expect(dialog().textContent).not.toContain("not sent back");
    expect(notice?.textContent).toContain(A);
    expect(notice?.textContent).toContain("Archive");
    expect(items().at(-1)?.textContent).toContain("Answer to c1");
    expect(document.activeElement).toBe(newComment());
    // It stays until closed; closing it keeps the focus in the open panel.
    await settle(8);
    expect(
      within(screen.getByRole("region", { name: /Notices/ })).getByText(/not sent back/),
    ).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Close notice" }));
    expect(screen.queryByText(/not sent back/)).toBeNull();
    expect(dialog().contains(document.activeElement)).toBe(true);
  });

  test("the connection was lost while the answer was sent: no move, and a notice", async () => {
    const { server, page, user } = await onBuild();
    const held = server.holdNext("addComment");
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Use files.");
    await user.click(button(BACK));
    await settle(8);
    act(() => {
      page.source().fail();
    });
    await settle();
    act(() => {
      held.release();
    });
    await settle(8);
    expect(server.count("moveCard")).toBe(0);
    const notices = screen.getByRole("region", { name: /Notices/ });
    const notice = within(notices)
      .getAllByText(/not sent back/)
      .at(0);
    // Said once, in the Notices region only.
    expect(dialog().textContent).not.toContain("not sent back");
    expect(notice?.textContent).toContain("connection");
    expect(notice?.textContent).toContain(A);
    expect(document.activeElement).toBe(newComment());
  });
});
