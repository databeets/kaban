import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp } from "../test/harness";

const pressed = (name: string) =>
  screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

async function open(cards: ReturnType<typeof makeCard>[] = []) {
  return renderApp(new FakeServer([board("alpha")], cards), { path: "/boards/alpha" });
}

describe("density", () => {
  test("Compact by default, with the Compact face", async () => {
    await open([makeCard({ id: "task-0001", change: "add-web-board" })]);
    expect(pressed("Compact")).toBe(true);
    expect(pressed("Comfortable")).toBe(false);
    expect(document.documentElement.dataset["density"]).toBe("compact");
    expect(screen.queryByText("add-web-board")).toBeNull();
  });

  test("switching to Comfortable shows more of the same cards in the same lanes", async () => {
    await open([makeCard({ id: "task-0001", change: "add-web-board" })]);
    await userEvent.click(screen.getByRole("button", { name: "Comfortable" }));
    expect(pressed("Comfortable")).toBe(true);
    expect(document.documentElement.dataset["density"]).toBe("comfortable");
    expect(screen.getByText("add-web-board")).toBeTruthy();
    expect(screen.getByRole("group", { name: "Inbox" }).querySelectorAll("li")).toHaveLength(1);
  });
});

describe("theme", () => {
  test("Auto by default, set on the root so the stylesheet follows the system", async () => {
    await open();
    expect(pressed("Auto")).toBe(true);
    expect(document.documentElement.dataset["theme"]).toBe("auto");
  });

  test("Light and Dark are marked and set on the root", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Dark" }));
    expect(pressed("Dark")).toBe(true);
    expect(document.documentElement.dataset["theme"]).toBe("dark");
    await userEvent.click(screen.getByRole("button", { name: "Light" }));
    expect(pressed("Light")).toBe(true);
    expect(document.documentElement.dataset["theme"]).toBe("light");
  });
});

describe("remembering", () => {
  test("the choices are applied when the app is next opened", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Comfortable" }));
    await userEvent.click(screen.getByRole("button", { name: "Dark" }));
    cleanup();
    await open();
    expect(pressed("Comfortable")).toBe(true);
    expect(pressed("Dark")).toBe(true);
  });

  test("storage that refuses everything leaves the defaults, and a choice still applies", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    await open();
    expect(pressed("Compact")).toBe(true);
    expect(pressed("Auto")).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: "Dark" }));
    expect(document.documentElement.dataset["theme"]).toBe("dark");
    expect(pressed("Dark")).toBe(true);
  });
});
