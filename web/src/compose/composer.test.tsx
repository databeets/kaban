import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";

const inbox = () => screen.getByRole("group", { name: "Inbox" });
const composer = () => screen.queryByRole("form", { name: "New card" });
const title = () => screen.getByLabelText<HTMLInputElement>("Title");
const sent = (server: FakeServer) => server.callsOf("createCard").map((call) => call.body);

async function open(cards: ReturnType<typeof makeCard>[] = []) {
  const server = new FakeServer([board("alpha")], cards);
  const page = await renderApp(server, { path: "/boards/alpha" });
  const user = userEvent.setup();
  return { server, page, user };
}

/** Opens `More fields` with the keyboard: it has focus after a Tab from Urgency, or by click. */
async function openMore(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /More fields/ }));
}

async function openComposer(cards: ReturnType<typeof makeCard>[] = []) {
  const ctx = await open(cards);
  await ctx.user.click(screen.getByRole("button", { name: /New card/ }));
  return ctx;
}

describe("opening the composer", () => {
  test("New card opens it in Inbox with focus in Title", async () => {
    await openComposer();
    expect(within(inbox()).getByRole("form", { name: "New card" })).toBeTruthy();
    expect(document.activeElement).toBe(title());
  });

  test("N opens it from a card", async () => {
    const { user } = await open([makeCard({ id: "task-0001" })]);
    screen.getByRole("listitem").focus();
    await user.keyboard("n");
    expect(composer()).toBeTruthy();
    expect(document.activeElement).toBe(title());
  });

  test("N is typed into a text field and opens nothing", async () => {
    const { user } = await open();
    await user.click(screen.getByRole("button", { name: "More" }));
    await user.click(screen.getByRole("menuitem", { name: "New board" }));
    await user.click(screen.getByLabelText("Name"));
    await user.keyboard("N");
    expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("N");
    expect(composer()).toBeNull();
  });

  test("N with a modifier key held opens nothing", async () => {
    const { user } = await open();
    await user.keyboard("{Control>}n{/Control}");
    expect(composer()).toBeNull();
  });

  test("Escape closes it without sending anything", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Draft");
    await user.keyboard("{Escape}");
    expect(composer()).toBeNull();
    expect(server.count("createCard")).toBe(0);
  });
});

describe("the fields", () => {
  test("Title, Type, Goal, Impact and Urgency are there, with More fields; the rest after opening it", async () => {
    const { user } = await openComposer();
    for (const name of ["Title", "Type", "Goal", "Impact", "Urgency"]) {
      expect(screen.getByLabelText(name)).toBeTruthy();
    }
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
    for (const name of ["Repo", "Source", "Depends on"]) {
      expect(screen.queryByLabelText(name)).toBeNull();
    }
    await openMore(user);
    for (const name of ["Repo", "Source", "Depends on"]) {
      expect(screen.getByLabelText(name)).toBeTruthy();
    }
  });

  test("a dependency is picked by title, shown as a chip and not offered again", async () => {
    const { user } = await openComposer([makeCard({ id: "task-0001", title: "Card store" })]);
    await openMore(user);
    await user.type(screen.getByLabelText("Depends on"), "Card st");
    await user.click(screen.getByRole("option", { name: /task-0001/ }));
    const chips = screen.getByRole("list", { name: "Picked dependencies" });
    expect(within(chips).getByText("task-0001")).toBeTruthy();
    await user.click(screen.getByLabelText("Depends on"));
    expect(screen.queryByRole("option", { name: /task-0001/ })).toBeNull();
    await user.click(within(chips).getByRole("button", { name: "Remove task-0001" }));
    expect(screen.queryByRole("list", { name: "Picked dependencies" })).toBeNull();
  });

  test("Goal, Repo and Source offer the board's existing values and accept others", async () => {
    const { server, user } = await openComposer([
      makeCard({ id: "task-0001", goal: "g1", repo: "a/b", source: "chat" }),
      makeCard({ id: "task-0002", goal: "g2", repo: "a/b" }),
    ]);
    const options = (label: string) => {
      const list = screen.getByLabelText(label).getAttribute("list") ?? "";
      return Array.from(document.getElementById(list)?.querySelectorAll("option") ?? []).map(
        (option) => option.value,
      );
    };
    expect(options("Goal")).toEqual(["g1", "g2"]);
    await openMore(user);
    expect(options("Repo")).toEqual(["a/b"]);
    expect(options("Source")).toEqual(["chat"]);
    await user.type(title(), "Something");
    await user.type(screen.getByLabelText("Goal"), "g9");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(sent(server)).toEqual([{ title: "Something", goal: "g9" }]);
  });
});

describe("the create request", () => {
  test("title only, trimmed, sent with Enter", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "  Write the release notes  {Enter}");
    await settle();
    expect(sent(server)).toEqual([{ title: "Write the release notes" }]);
  });

  test("every field", async () => {
    const { server, user } = await openComposer([
      makeCard({ id: "task-0001", title: "Card store" }),
    ]);
    await user.type(title(), "Export times out");
    await user.selectOptions(screen.getByLabelText("Type"), "duty");
    await user.type(screen.getByLabelText("Duty name"), "triage");
    await user.type(screen.getByLabelText("Goal"), "g2");
    await user.selectOptions(screen.getByLabelText("Impact"), "2");
    await user.selectOptions(screen.getByLabelText("Urgency"), "3");
    await openMore(user);
    await user.type(screen.getByLabelText("Repo"), "ledger-sync");
    await user.type(screen.getByLabelText("Source"), "chat");
    await user.type(screen.getByLabelText("Depends on"), "task-0001");
    await user.click(screen.getByRole("option", { name: /task-0001/ }));
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(sent(server)).toEqual([
      {
        title: "Export times out",
        type: "duty:triage",
        goal: "g2",
        impact: 2,
        urgency: 3,
        repo: "ledger-sync",
        source: "chat",
        depends_on: ["task-0001"],
      },
    ]);
  });

  test("accents and emoji are sent as they are", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Café déjà vu 👩‍💻{Enter}");
    await settle();
    expect(sent(server)).toEqual([{ title: "Café déjà vu 👩‍💻" }]);
  });

  test("submitting never lets the browser submit the form", async () => {
    await openComposer();
    const form = screen.getByRole("form", { name: "New card" });
    expect(fireEvent.submit(form)).toBe(false);
  });

  test("description sends body when non-empty, closes the composer, and resets both fields on reopen", async () => {
    const { server, user } = await openComposer();
    const description = screen.getByLabelText<HTMLTextAreaElement>("Description");
    await user.type(title(), "Write migration guide");
    await user.type(description, "## Steps{Enter}- First step");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(sent(server)).toEqual([
      { title: "Write migration guide", body: "## Steps\n- First step" },
    ]);
    expect(composer()).toBeNull();
    expect(document.activeElement).toBe(
      within(inbox()).getByRole("listitem", { name: "task-0001 Write migration guide" }),
    );
    await user.click(screen.getByRole("button", { name: /New card/ }));
    expect(title().value).toBe("");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Description").value).toBe("");
    expect(document.activeElement).toBe(title());
  });

  test("whitespace-only description omits body from the create request", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Quick task");
    await user.type(screen.getByLabelText("Description"), "   {Enter}  ");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(sent(server)).toEqual([{ title: "Quick task" }]);
  });

  test("Control with Enter in Description submits the card and closes the composer", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Shortcut task");
    await user.type(screen.getByLabelText("Description"), "Details{Control>}{Enter}{/Control}");
    await settle();
    expect(sent(server)).toEqual([{ title: "Shortcut task", body: "Details" }]);
    expect(composer()).toBeNull();
  });

  test("a control character in Description is rejected and sends nothing", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Has bad char");
    const description = screen.getByLabelText("Description");
    await user.click(description);
    await user.paste("line\u0007bell");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    expect(description.getAttribute("aria-invalid")).toBe("true");
    expect(server.count("createCard")).toBe(0);
  });

  test("a failed create restores both Title and Description", async () => {
    const { server, user } = await openComposer();
    server.failNext("createCard", { ok: false, kind: "unreachable" });
    const description = screen.getByLabelText<HTMLTextAreaElement>("Description");
    await user.type(title(), "Retry me");
    await user.type(description, "Keep this text");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(6);
    expect(title().value).toBe("Retry me");
    expect(description.value).toBe("Keep this text");
  });
});

describe("input is checked before sending", () => {
  const messageAt = (field: string) => {
    const element = screen.getByLabelText(field);
    const id = element.getAttribute("aria-describedby");
    return id === null ? null : document.getElementById(id)?.textContent;
  };

  test("a blank title", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "   {Enter}");
    expect(messageAt("Title")).toBeTruthy();
    expect(server.count("createCard")).toBe(0);
  });

  test("a duty without a name", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Nightly check");
    await user.selectOptions(screen.getByLabelText("Type"), "duty");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    expect(messageAt("Duty name")).toBeTruthy();
    expect(server.count("createCard")).toBe(0);
  });

  test("a tab pasted into the title", async () => {
    const { server, user } = await openComposer();
    await user.click(title());
    await user.paste("First\tSecond");
    await user.keyboard("{Enter}");
    expect(messageAt("Title")).toBeTruthy();
    expect(server.count("createCard")).toBe(0);
  });

  test("a line separator in the source", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Something");
    await openMore(user);
    await user.click(screen.getByLabelText("Source"));
    await user.paste("chat\u2028log");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    expect(messageAt("Source")).toBeTruthy();
    expect(server.count("createCard")).toBe(0);
  });
});

describe("a new card is shown", () => {
  test("once, in Inbox, with the composer closed and focus on the new card", async () => {
    const { user } = await openComposer([
      makeCard({ id: "task-0001" }),
      makeCard({ id: "task-0002" }),
    ]);
    expect(laneCount("Inbox")).toBe("2");
    await user.type(title(), "Write the release notes");
    await user.selectOptions(screen.getByLabelText("Impact"), "2");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await waitFor(() => {
      expect(laneCount("Inbox")).toBe("3");
    });
    const matching = within(inbox())
      .getAllByRole("listitem")
      .filter((item) => item.getAttribute("aria-label") === "task-0003 Write the release notes");
    expect(matching).toHaveLength(1);
    expect(composer()).toBeNull();
    expect(document.activeElement).toBe(matching[0]);
    // Pressing N immediately reopens a clean composer.
    await user.keyboard("n");
    expect(composer()).toBeTruthy();
    expect(title().value).toBe("");
    expect(document.activeElement).toBe(title());
    expect(screen.getByLabelText<HTMLSelectElement>("Impact").value).toBe("");
  });

  test("two cards in a row by pressing N after the first closes", async () => {
    const { user } = await openComposer();
    await user.type(title(), "First{Enter}");
    await waitFor(() => {
      expect(laneCount("Inbox")).toBe("1");
    });
    expect(composer()).toBeNull();
    await user.keyboard("n");
    await user.type(title(), "Second{Enter}");
    await waitFor(() => {
      expect(laneCount("Inbox")).toBe("2");
    });
    expect(composer()).toBeNull();
    expect(
      within(inbox())
        .getAllByRole("listitem")
        .map((item) => item.getAttribute("aria-label")?.slice(10)),
    ).toEqual(["First", "Second"]);
  });

  test("focus falls back to New card when an active filter hides the created card", async () => {
    const { user } = await open([makeCard({ id: "task-0001", title: "Backend job" })]);
    await user.type(screen.getByPlaceholderText("Search cards…"), "Backend");
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await user.type(title(), "Frontend task{Enter}");
    await settle(8);
    expect(composer()).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /New card/ }));
  });

  test("focus moved elsewhere while waiting is left untouched when 201 arrives", async () => {
    const { server, user } = await openComposer([
      makeCard({ id: "task-0001", title: "Existing card" }),
    ]);
    const held = server.holdNext("createCard");
    await user.type(title(), "New task{Enter}");
    const existing = within(inbox()).getByRole("listitem", { name: "task-0001 Existing card" });
    existing.focus();
    expect(document.activeElement).toBe(existing);
    held.release();
    await settle(8);
    expect(composer()).toBeNull();
    expect(laneCount("Inbox")).toBe("2");
    expect(document.activeElement).toBe(existing);
  });
});

describe("a refused or failed create", () => {
  test("a 400 keeps the values, adds no card and shows the API's text", async () => {
    const { server, user } = await openComposer();
    server.failNext("createCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "depends_on: unknown card",
    });
    await user.type(title(), "Something");
    await user.type(screen.getByLabelText("Goal"), "g1");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(6);
    expect(title().value).toBe("Something");
    expect(screen.getByLabelText<HTMLInputElement>("Goal").value).toBe("g1");
    expect(laneCount("Inbox")).toBe("0");
    expect(screen.getByRole("alert").textContent).toContain("depends_on: unknown card");
  });

  test("a 413 shows its text", async () => {
    const { server, user } = await openComposer();
    server.failNext("createCard", {
      ok: false,
      kind: "refused",
      status: 413,
      error: "request too large",
    });
    await user.type(title(), "Something{Enter}");
    await settle(6);
    expect(title().value).toBe("Something");
    expect(screen.getByRole("alert").textContent).toContain("request too large");
  });

  test("an unreachable server keeps the values and says so", async () => {
    const { server, user } = await openComposer();
    server.failNext("createCard", { ok: false, kind: "unreachable" });
    await user.type(title(), "Something{Enter}");
    await settle(6);
    expect(title().value).toBe("Something");
    expect(laneCount("Inbox")).toBe("0");
    expect(screen.getByRole("alert").textContent).toContain("Could not reach the Kaban server");
  });
});

describe("More fields (keyboard only)", () => {
  const focusMore = () => {
    screen.getByRole("button", { name: /More fields/ }).focus();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /More fields/ }));
  };

  test("closed on opening: the hidden fields are not shown and Tab never reaches them", async () => {
    const { user } = await openComposer();
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
    title().focus();
    for (let step = 0; step < 14; step += 1) {
      await user.tab();
      const label = (document.activeElement as HTMLElement | null)?.id;
      expect(
        ["Repo", "Source", "Depends on"].some(
          (name) =>
            label !== undefined &&
            document.querySelector(`label[for="${label}"]`)?.textContent === name,
        ),
      ).toBe(false);
    }
  });

  test("Enter opens it and Space closes it, exposing the state", async () => {
    const { user } = await openComposer();
    focusMore();
    await user.keyboard("{Enter}");
    const toggle = screen.getByRole("button", { name: "More fields" });
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    for (const name of ["Repo", "Source", "Depends on"])
      expect(screen.getByLabelText(name)).toBeTruthy();
    toggle.focus();
    await user.keyboard(" ");
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
    expect(screen.queryByLabelText("Repo")).toBeNull();
  });

  test("values entered there are kept and sent while it is closed, and the control counts them", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Deploy notes");
    focusMore();
    await user.keyboard("{Enter}");
    await user.type(screen.getByLabelText("Repo"), "kaban");
    await user.type(screen.getByLabelText("Source"), "chat");
    screen.getByRole("button", { name: "More fields" }).focus();
    await user.keyboard(" ");
    expect(screen.getByRole("button", { name: "More fields (2)" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle();
    expect(sent(server)).toEqual([{ title: "Deploy notes", repo: "kaban", source: "chat" }]);
  });

  test("a dependency counts as one", async () => {
    const { user } = await openComposer([makeCard({ id: "task-0001", title: "Card store" })]);
    await openMore(user);
    await user.type(screen.getByLabelText("Depends on"), "Card{Enter}");
    await user.click(screen.getByRole("button", { name: "More fields" }));
    expect(screen.getByRole("button", { name: "More fields (1)" })).toBeTruthy();
  });

  test("opens by itself when a check flags a field inside it", async () => {
    const { server, user } = await openComposer();
    await user.type(title(), "Something");
    await openMore(user);
    await user.click(screen.getByLabelText("Source"));
    await user.paste("chat\tlog");
    await user.click(screen.getByRole("button", { name: "More fields" }));
    expect(screen.queryByLabelText("Source")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Add card" }));
    expect(screen.getByRole("button", { name: /More fields/ }).getAttribute("aria-expanded")).toBe(
      "true",
    );
    const id = screen.getByLabelText("Source").getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(id)?.textContent).toBeTruthy();
    expect(server.count("createCard")).toBe(0);
  });

  test("opens by itself when a refused create puts a value back into it", async () => {
    const { server, user } = await openComposer([
      makeCard({ id: "task-0001", title: "Card store" }),
    ]);
    server.failNext("createCard", {
      ok: false,
      kind: "refused",
      status: 400,
      error: "depends_on: unknown card",
    });
    await user.type(title(), "Something");
    await openMore(user);
    await user.type(screen.getByLabelText("Depends on"), "Card{Enter}");
    await user.click(screen.getByRole("button", { name: "More fields" }));
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(8);
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "true",
    );
    expect(screen.getByRole("list", { name: "Picked dependencies" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("depends_on: unknown card");
  });

  test("an unreachable server also opens it", async () => {
    const { server, user } = await openComposer();
    server.failNext("createCard", { ok: false, kind: "unreachable" });
    await user.type(title(), "Something");
    await openMore(user);
    await user.type(screen.getByLabelText("Repo"), "kaban");
    await user.click(screen.getByRole("button", { name: "More fields" }));
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(8);
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "true",
    );
    expect(screen.getByLabelText<HTMLInputElement>("Repo").value).toBe("kaban");
  });

  test("closes after a successful create, and is collapsed with values gone on reopen", async () => {
    const { user } = await openComposer();
    await user.type(title(), "Deploy notes");
    await openMore(user);
    await user.type(screen.getByLabelText("Repo"), "kaban");
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(8);
    expect(composer()).toBeNull();
    await user.click(screen.getByRole("button", { name: /New card/ }));
    expect(title().value).toBe("");
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
    await openMore(user);
    expect(screen.getByLabelText<HTMLInputElement>("Repo").value).toBe("");
  });

  test("closed on every opening of the composer", async () => {
    const { user } = await openComposer();
    await openMore(user);
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /New card/ }));
    expect(screen.getByRole("button", { name: "More fields" }).getAttribute("aria-expanded")).toBe(
      "false",
    );
  });

  test("the dependency list closes after a pick and Add card still sends the pick (8.1)", async () => {
    const { server, user } = await openComposer([
      makeCard({ id: "task-0001", title: "Card store" }),
    ]);
    await user.type(title(), "Needs it");
    await openMore(user);
    await user.type(screen.getByLabelText("Depends on"), "Card st");
    await user.click(screen.getByRole("option", { name: /task-0001/ }));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(document.activeElement).toBe(screen.getByLabelText("Depends on"));
    await user.click(screen.getByRole("button", { name: "Add card" }));
    await settle(6);
    expect(sent(server)).toEqual([{ title: "Needs it", depends_on: ["task-0001"] }]);
    expect(composer()).toBeNull();
    await user.click(screen.getByRole("button", { name: /New card/ }));
    await openMore(user);
    await user.type(screen.getByLabelText("Depends on"), "x");
    expect(screen.getByRole("listbox")).toBeTruthy();
  });
});
