// `New comment` and `Add comment`: the request, the checks before it, while it waits, and its
// answers (task 6.2).
import { act, fireEvent, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { settle } from "../test/harness";
import {
  A,
  button,
  dialog,
  items,
  newComment,
  openPanel,
  section,
  statusText,
} from "./commentsHelpers";

const BELL = String.fromCodePoint(0x07);
const LONE_SURROGATE = String.fromCharCode(0xd800);

const addButton = () => button("Add comment");
const description = (element: HTMLElement) =>
  (element.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" ");

describe("adding a comment", () => {
  test("Add comment sends the field as typed, line breaks included", async () => {
    const { server, user } = await openPanel();
    await user.type(newComment(), "Looks fine{Enter}Go on");
    await user.click(addButton());
    await settle(8);
    expect(server.callsOf("addComment")).toEqual([
      {
        kind: "addComment",
        board: "alpha",
        id: A,
        body: { actor: "owner", text: "Looks fine\nGo on" },
      },
    ]);
  });

  test("Command with Enter sends it too, and does not save the card", async () => {
    const { server, user } = await openPanel();
    await user.type(newComment(), "Hi{Meta>}{Enter}{/Meta}");
    await settle(8);
    expect(server.callsOf("addComment").map((call) => call.body)).toEqual([
      { actor: "owner", text: "Hi" },
    ]);
    expect(server.count("editCard")).toBe(0);
  });

  test("a 201 empties the field, lists the comment, says so and keeps unsaved fields", async () => {
    const { user } = await openPanel();
    const goal = within(dialog()).getByLabelText<HTMLInputElement>("Goal");
    await user.type(goal, "g2");
    await user.type(newComment(), "Looks fine");
    await user.click(addButton());
    await settle(8);
    expect(newComment().value).toBe("");
    const last = items().at(-1);
    expect(last?.textContent).toContain("Looks fine");
    expect(last?.textContent).toContain("owner");
    expect(goal.value).toBe("g2");
    expect(within(dialog()).getByText("Unsaved changes")).toBeTruthy();
    expect(statusText()).toContain(`${A} comment added`);
  });
});

describe("checks before sending", () => {
  test("a blank comment is refused at the field, which takes the focus", async () => {
    const { server, user } = await openPanel();
    await user.type(newComment(), "   ");
    await user.click(addButton());
    expect(newComment().getAttribute("aria-invalid")).toBe("true");
    expect(description(newComment())).toContain("Write something first.");
    expect(document.activeElement).toBe(newComment());
    expect(server.count("addComment")).toBe(0);
  });

  test("a control character is refused", async () => {
    const { server, user } = await openPanel();
    fireEvent.change(newComment(), { target: { value: `Ring${BELL}` } });
    await user.click(addButton());
    expect(section().textContent).toContain("Contains a control character, which cannot be sent.");
    expect(server.count("addComment")).toBe(0);
  });

  test("a broken character is refused", async () => {
    const { server, user } = await openPanel();
    fireEvent.change(newComment(), { target: { value: `a${LONE_SURROGATE}b` } });
    await user.click(addButton());
    expect(section().textContent).toContain("Contains a broken character, which cannot be sent.");
    expect(server.count("addComment")).toBe(0);
  });

  test("a comment over the request limit is refused", async () => {
    const { server, user } = await openPanel();
    fireEvent.change(newComment(), { target: { value: "a".repeat(1_100_000) } });
    await user.click(addButton());
    expect(section().textContent).toContain("Too long to send: a comment can be at most 1 MB.");
    expect(server.count("addComment")).toBe(0);
  });
});

describe("while a comment is sent", () => {
  test("Add comment reads Sending and is disabled, the field takes no change, one POST", async () => {
    const { server, user } = await openPanel();
    const held = server.holdNext("addComment");
    await user.type(newComment(), "Hi");
    await user.click(addButton());
    await user.type(newComment(), "{Control>}{Enter}{/Control}x");
    const sending = within(section()).getByRole<HTMLButtonElement>("button", { name: "Sending" });
    expect(sending.disabled).toBe(true);
    expect(newComment().value).toBe("Hi");
    expect(server.count("addComment")).toBe(1);
    act(() => {
      held.release();
    });
    await settle(8);
    expect(addButton().disabled).toBe(false);
  });
});

describe("a comment refused or unanswered", () => {
  test("refused: the server's words, the text kept, and the comments read again", async () => {
    const { server, user } = await openPanel();
    server.failNext("addComment", {
      ok: false,
      kind: "refused",
      status: 409,
      error: "the card holds 500 comments",
    });
    await user.type(newComment(), "One more");
    await user.click(addButton());
    await settle(8);
    expect(dialog().textContent).toContain("the card holds 500 comments");
    expect(newComment().value).toBe("One more");
    expect(server.count("listComments")).toBe(2);
  });

  test("a card that is gone: `no longer exists`, the text kept, Add comment disabled", async () => {
    const { server, user } = await openPanel();
    server.failNext("addComment", {
      ok: false,
      kind: "refused",
      status: 404,
      error: "card not found",
    });
    await user.type(newComment(), "Hi");
    await user.click(addButton());
    await settle(8);
    expect(dialog().textContent).toContain("no longer exists");
    expect(newComment().value).toBe("Hi");
    expect(addButton().disabled).toBe(true);
  });

  test("unreachable: said so, the text kept, Add comment enabled again", async () => {
    const { server, user } = await openPanel();
    server.failNext("addComment", { ok: false, kind: "unreachable" });
    await user.type(newComment(), "Hi");
    await user.click(addButton());
    await settle(8);
    expect(dialog().textContent).toContain("Could not reach the Kaban server");
    expect(newComment().value).toBe("Hi");
    expect(addButton().disabled).toBe(false);
    expect(server.count("listComments")).toBe(1);
  });

  test("a send the client gave up on (no answer within 10 seconds) is shown as unreachable", async () => {
    const { server, user } = await openPanel();
    // The client's own limit ends a request that is never answered after 10 seconds, as
    // unreachable (see the client's tests); here the held request ends that way.
    const held = server.holdNext("addComment");
    await user.type(newComment(), "Hi");
    await user.click(addButton());
    expect(within(section()).getByRole("button", { name: "Sending" })).toBeTruthy();
    act(() => {
      held.release({ ok: false, kind: "unreachable" });
    });
    await settle(8);
    expect(dialog().textContent).toContain("Could not reach the Kaban server");
    expect(newComment().value).toBe("Hi");
    expect(addButton().disabled).toBe(false);
  });
});
