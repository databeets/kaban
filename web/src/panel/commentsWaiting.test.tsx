// Comments while the connection is down, closing with typed comment text, and the section by
// keyboard alone (tasks 6.4 and 6.5).
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import {
  A,
  answerField,
  button,
  dialog,
  items,
  newComment,
  openPanel,
  section,
} from "./commentsHelpers";

const field = (question: string): HTMLTextAreaElement => {
  const found = answerField(question);
  if (found === null) throw new Error(`no answer field for ${question}`);
  return found;
};

describe("comments wait for the connection", () => {
  test("offline: Send answer is disabled, the text stays, Control Enter sends nothing", async () => {
    const { server, page, user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Which store?", { kind: "question" });
      },
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Later");
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(button("Send answer").disabled).toBe(true);
    expect(dialog().textContent).toContain("until the connection is back");
    expect(field("c1").value).toBe("Later");
    await user.type(field("c1"), "{Control>}{Enter}{/Control}");
    expect(server.count("addComment")).toBe(0);
    await user.click(screen.getByRole("button", { name: "Retry now" }));
    act(() => {
      page.source().open();
    });
    await settle(8);
    expect(button("Send answer").disabled).toBe(false);
  });

  test("offline: Add comment is disabled, the comments stay, and the field takes typing", async () => {
    const { page, user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Started");
      },
    });
    await user.type(newComment(), "Later");
    act(() => {
      page.source().fail();
    });
    await settle();
    expect(button("Add comment").disabled).toBe(true);
    expect(items().map((item) => item.querySelector(".cm-text")?.textContent)).toEqual(["Started"]);
    expect(newComment().value).toBe("Later");
    await user.type(newComment(), " on");
    expect(newComment().value).toBe("Later on");
  });
});

describe("closing with typed comment text asks first", () => {
  test("a typed answer does not enable Save or show Unsaved changes", async () => {
    const { user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Which store?", { kind: "question" });
      },
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Half an answer");
    expect(button("Save").disabled).toBe(true);
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
  });

  test("Close with a typed answer asks; Keep editing keeps it", async () => {
    const { user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Which store?", { kind: "question" });
      },
    });
    await user.click(button("Answer c1"));
    await user.type(field("c1"), "Half an answer");
    await user.click(button("Close"));
    expect(dialog().textContent).toContain("unsaved changes");
    expect(button("Discard")).toBeTruthy();
    await user.click(button("Keep editing"));
    expect(field("c1").value).toBe("Half an answer");
  });

  test("Close with a typed comment asks; Keep editing keeps it, Discard closes", async () => {
    const { user } = await openPanel();
    await user.type(newComment(), "Draft");
    await user.click(button("Close"));
    expect(dialog().textContent).toContain("unsaved changes");
    await user.click(button("Keep editing"));
    expect(newComment().value).toBe("Draft");
    await user.click(button("Close"));
    await user.click(button("Discard"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  test("only white space typed closes without asking", async () => {
    const { user } = await openPanel();
    await user.type(newComment(), "   ");
    await user.click(button("Close"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });
});

describe("comments by keyboard alone", () => {
  test("open with Enter, Tab to Answer c1, Enter, type, Control with Enter", async () => {
    const server = new FakeServer([board("alpha")], [makeCard({ id: A })]);
    server.commentElsewhere(A, "Which store?", { kind: "question" });
    await renderApp(server, { path: "/boards/alpha" });
    const user = userEvent.setup();
    screen.getByRole("listitem", { name: new RegExp(`^${A}`) }).focus();
    await user.keyboard("{Enter}");
    await settle(8);
    const answer = within(section()).getByRole("button", { name: "Answer c1" });
    for (let step = 0; step < 60 && document.activeElement !== answer; step += 1) {
      await user.tab();
    }
    expect(document.activeElement).toBe(answer);
    await user.keyboard("{Enter}");
    await user.keyboard("Yes{Control>}{Enter}{/Control}");
    await settle(8);
    expect(server.callsOf("addComment").map((call) => call.body)).toEqual([
      { actor: "owner", kind: "answer", answers: "c1", text: "Yes" },
    ]);
  });

  test("every field and control of the section can be reached with Tab", async () => {
    const { user } = await openPanel({
      before: (s) => {
        s.commentElsewhere(A, "Which store?", { kind: "question" });
      },
    });
    await user.click(button("Answer c1"));
    const reached = new Set<Element | null>();
    for (let step = 0; step < 60; step += 1) {
      await user.tab();
      reached.add(document.activeElement);
    }
    const expected = [...section().querySelectorAll("textarea, button:not(:disabled)")];
    expect(expected.length).toBeGreaterThanOrEqual(5);
    for (const element of expected) expect(reached.has(element)).toBe(true);
  });
});
