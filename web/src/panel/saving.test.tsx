import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";

const A = "task-0001";
const C = "task-0003";
const dialog = () => screen.getByRole("dialog");
const field = (name: string) => within(dialog()).getByLabelText(name);
const value = (name: string) => (field(name) as HTMLInputElement).value;
const save = () =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name: /^Sav(e|ing)$/ });
const tile = (id: string) => screen.getByRole("listitem", { name: new RegExp(`^${id}`) });
const patches = (server: FakeServer) => server.callsOf("editCard").map((call) => call.body);

async function open(
  cards: ReturnType<typeof makeCard>[],
  options: { bodies?: Record<string, string>; id?: string } = {},
) {
  const server = new FakeServer([board("alpha")], cards);
  server.bodies = options.bodies ?? {};
  const page = await renderApp(server, { path: `/boards/alpha/cards/${options.id ?? A}` });
  await settle(8);
  return { server, page, user: userEvent.setup() };
}

async function replace(user: ReturnType<typeof userEvent.setup>, name: string, text: string) {
  const element = field(name);
  await user.clear(element);
  if (text !== "") await user.type(element, text);
}

describe("what Save sends", () => {
  test("only the changed field, with the revision the panel read", async () => {
    const { server, user } = await open(
      [makeCard({ id: A, title: "Pick a store", goal: "g1", revision: 1 })],
      { bodies: { [A]: "Steps" } },
    );
    await replace(user, "Title", "Pick the store");
    await user.click(save());
    await settle();
    expect(patches(server)).toEqual([{ revision: 1, title: "Pick the store" }]);
  });

  test("Enter in a single-line field saves; Enter in the text starts a line", async () => {
    const { server, user } = await open([makeCard({ id: A, revision: 1 })]);
    await user.type(field("Text"), "Yes{Enter}Go ahead");
    await settle();
    expect(server.count("editCard")).toBe(0);
    expect(value("Text")).toBe("Yes\nGo ahead");
    await user.type(field("Goal"), "g2{Enter}");
    await settle();
    expect(server.count("editCard")).toBe(1);
    expect(patches(server)[0]).toEqual({ revision: 1, goal: "g2", body: "Yes\nGo ahead" });
  });

  test("Control with Enter in the text saves from there", async () => {
    const { server, user } = await open([makeCard({ id: A, revision: 1 })]);
    await user.type(field("Text"), "Yes{Enter}Go ahead{Control>}{Enter}{/Control}");
    await settle();
    expect(patches(server)).toEqual([{ revision: 1, body: "Yes\nGo ahead" }]);
  });

  test("Command with Enter saves too", async () => {
    const { server, user } = await open([makeCard({ id: A, revision: 1 })]);
    await user.type(field("Goal"), "g2{Meta>}{Enter}{/Meta}");
    await settle();
    expect(patches(server)).toEqual([{ revision: 1, goal: "g2" }]);
  });

  test("a text left alone is not sent, whatever its line breaks were", async () => {
    const { server, user } = await open([makeCard({ id: A, revision: 1 })], {
      bodies: { [A]: "one\r\ntwo" },
    });
    await replace(user, "Goal", "g2");
    await user.click(save());
    await settle();
    expect(patches(server)).toEqual([{ revision: 1, goal: "g2" }]);
  });

  test("cleared fields are sent as null", async () => {
    const { server, user } = await open(
      [makeCard({ id: C, revision: 2, goal: "g1", impact: 2, type: "note" })],
      { id: C },
    );
    await replace(user, "Goal", "");
    await user.selectOptions(field("Impact"), "");
    await user.selectOptions(field("Type"), "");
    await user.click(save());
    await settle();
    expect(patches(server)).toEqual([{ revision: 2, goal: null, impact: null, type: null }]);
  });

  test("every field changed, trimmed and typed in the API's form", async () => {
    const { server, user } = await open([makeCard({ id: A }), makeCard({ id: C, title: "Old" })], {
      id: C,
    });
    await replace(user, "Title", "  New  ");
    await user.selectOptions(field("Type"), "duty");
    await user.type(field("Duty name"), "triage");
    await replace(user, "Goal", "g2");
    await user.selectOptions(field("Impact"), "2");
    await user.selectOptions(field("Urgency"), "3");
    await replace(user, "Source", "chat");
    await replace(user, "Repo", "ledger-sync");
    await replace(user, "Change", "add-x");
    await user.type(field("Depends on"), "task-0001");
    await user.click(
      within(within(dialog()).getByRole("listbox", { name: "Matching cards" })).getByRole(
        "option",
        { name: /task-0001/ },
      ),
    );
    await replace(user, "AI budget", "2.5");
    await replace(user, "External reference", "ABC-1");
    await user.type(field("Text"), "Why{Enter}now");
    await user.click(save());
    await settle();
    expect(patches(server)).toEqual([
      {
        revision: 1,
        title: "New",
        type: "duty:triage",
        goal: "g2",
        impact: 2,
        urgency: 3,
        source: "chat",
        repo: "ledger-sync",
        change: "add-x",
        depends_on: [A],
        ai_budget_usd: 2.5,
        external_ref: "ABC-1",
        body: "Why\nnow",
      },
    ]);
  });
});

describe("unsaved changes are shown", () => {
  test("nothing to save until a field differs, and again nothing when typed back", async () => {
    const { user } = await open([makeCard({ id: A, title: "Pick a store" })]);
    expect(save().disabled).toBe(true);
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
    await user.type(field("Title"), " now");
    expect(within(dialog()).getByText("Unsaved changes")).toBeTruthy();
    expect(save().disabled).toBe(false);
    await user.type(field("Title"), "{Backspace}{Backspace}{Backspace}{Backspace}");
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
    expect(save().disabled).toBe(true);
  });

  test("a change of spaces alone is no change", async () => {
    const { user } = await open([makeCard({ id: A, title: "Pick a store" })]);
    await user.type(field("Title"), "   ");
    expect(save().disabled).toBe(true);
  });
});

describe("problems at the field", () => {
  const described = (name: string) => {
    const element = field(name);
    const ids = element.getAttribute("aria-describedby") ?? "";
    return ids
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent ?? "")
      .join(" ");
  };

  test("a blank title is marked invalid with its message, has the focus, and sends nothing", async () => {
    const { server, user } = await open([makeCard({ id: A, title: "Pick a store" })]);
    await replace(user, "Title", "   ");
    await user.click(save());
    await settle();
    expect(field("Title").getAttribute("aria-invalid")).toBe("true");
    expect(described("Title")).toContain("A title is required.");
    expect(document.activeElement).toBe(field("Title"));
    expect(server.count("editCard")).toBe(0);
  });

  test("the focus goes to the first field with a problem, in the form's order", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    await replace(user, "AI budget", "-1");
    await user.type(field("Goal"), "ok");
    await user.type(field("Goal"), "{Tab}");
    await replace(user, "Title", " ");
    await user.click(save());
    expect(document.activeElement).toBe(field("Title"));
    expect(field("AI budget").getAttribute("aria-invalid")).toBe("true");
    expect(server.count("editCard")).toBe(0);
  });

  test("a tab pasted into a single-line field", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    await user.click(field("External reference"));
    await user.paste("ABC\t123");
    await user.click(save());
    expect(
      within(dialog()).getByText(
        "Contains a control character or a line break, which cannot be sent.",
      ),
    ).toBeTruthy();
    expect(server.count("editCard")).toBe(0);
  });

  test("a duty name with a space", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    await user.selectOptions(field("Type"), "duty");
    await user.type(field("Duty name"), "night check");
    await user.click(save());
    expect(within(dialog()).getByText("A duty name cannot contain spaces.")).toBeTruthy();
    expect(server.count("editCard")).toBe(0);
  });

  test("a duty without a name", async () => {
    const { user } = await open([makeCard({ id: A })]);
    await user.selectOptions(field("Type"), "duty");
    await user.click(save());
    expect(within(dialog()).getByText("A duty needs a name.")).toBeTruthy();
  });

  test("a control character in the text", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    await user.click(field("Text"));
    await user.paste("Ring\u0007");
    await user.click(save());
    expect(
      within(dialog()).getByText("Contains a control character, which cannot be sent."),
    ).toBeTruthy();
    expect(server.count("editCard")).toBe(0);
  });

  test("a negative budget", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    await replace(user, "AI budget", "-1");
    await user.click(save());
    expect(
      within(dialog()).getByText("Enter an amount of 0 or more, or leave it empty."),
    ).toBeTruthy();
    expect(server.count("editCard")).toBe(0);
  });

  test("a message goes away when its field is edited", async () => {
    const { user } = await open([makeCard({ id: A })]);
    await replace(user, "AI budget", "-1");
    await user.click(save());
    await replace(user, "AI budget", "1");
    expect(
      within(dialog()).queryByText("Enter an amount of 0 or more, or leave it empty."),
    ).toBeNull();
    expect(field("AI budget").getAttribute("aria-invalid")).toBeNull();
  });

  test("a text over the limit of 1 MB is not sent, with its message at the text", async () => {
    const { server, user } = await open([makeCard({ id: A })]);
    fireEvent.change(field("Text"), { target: { value: "a".repeat(1_100_000) } });
    await user.click(save());
    expect(
      within(dialog()).getByText("Too long to save: a card edit can be at most 1 MB."),
    ).toBeTruthy();
    expect(field("Text").getAttribute("aria-invalid")).toBe("true");
    expect(server.count("editCard")).toBe(0);
  });
});

describe("while a save waits", () => {
  test("Save reads Saving and is disabled, the fields take no change, and one PATCH is sent", async () => {
    const { server, user } = await open([makeCard({ id: A, goal: "g1" })]);
    const held = server.holdNext("editCard");
    await replace(user, "Goal", "g2");
    await user.click(save());
    await user.keyboard("{Control>}{Enter}{/Control}");
    await user.type(field("Goal"), "x");
    await settle();
    expect(save().textContent).toBe("Saving");
    expect(save().disabled).toBe(true);
    expect(value("Goal")).toBe("g2");
    expect(server.count("editCard")).toBe(1);
    act(() => {
      held.release();
    });
    await settle(8);
    expect(server.count("editCard")).toBe(1);
  });
});

describe("saved", () => {
  test("the panel stays open with the returned card, and the status region says so", async () => {
    const { user } = await open([makeCard({ id: A, goal: "g1", revision: 1 })]);
    await replace(user, "Goal", "g2");
    await user.click(save());
    await settle(8);
    expect(dialog()).toBeTruthy();
    const list = within(dialog()).getByText("Revision").nextElementSibling;
    expect(list?.textContent).toBe("2");
    expect(value("Goal")).toBe("g2");
    expect(save().disabled).toBe(true);
    expect(within(dialog()).queryByText("Unsaved changes")).toBeNull();
    const status = screen
      .getAllByRole("status")
      .map((element) => element.textContent)
      .join(" ");
    expect(status).toContain(`${A} saved`);
  });

  test("the tile follows the save at once, and is not marked updated, even later", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = await open([makeCard({ id: A, title: "Pick a store" })]);
    await replace(user, "Title", "Pick the store");
    await user.click(save());
    await settle(8);
    await user.click(within(dialog()).getByRole("button", { name: "Close" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(within(tile(A)).getByText("Pick the store")).toBeTruthy();
    expect(within(tile(A)).queryByText("Pick a store")).toBeNull();
    expect(tile(A).getAttribute("data-marker")).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    expect(tile(A).getAttribute("data-marker")).toBeNull();
  });

  test("an event of the page's own save that arrives before the answer is not marked", async () => {
    const { server, page, user } = await open([makeCard({ id: A, title: "Pick a store" })]);
    const held = server.holdNext("editCard");
    await replace(user, "Title", "Pick the store");
    await user.click(save());
    await settle();
    // The server made the edit and its event came ahead of the answer.
    const event = server.editElsewhere(A, { title: "Pick the store" });
    await page.deliver(event);
    expect(server.count("getCard")).toBe(1);
    act(() => {
      held.release({ ok: true, value: server.detail(A) });
    });
    await settle(8);
    expect(within(tile(A)).getByText("Pick the store")).toBeTruthy();
    expect(tile(A).getAttribute("data-marker")).toBeNull();
    expect(server.count("getCard")).toBe(1);
  });
});
