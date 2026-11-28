import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { documentReview, variant } from "../workflow/fixtures";

const lane = (name: string) => screen.getByRole("group", { name });
const railStart = variant(documentReview, (copy) => {
  const drafted = copy.lanes.find((candidate) => candidate.slug === "drafted");
  if (drafted !== undefined) drafted.display = "rail";
});

describe("the composer in the start lane", () => {
  test("opens in Drafted on a document-review board, with focus in Title", async () => {
    const server = new FakeServer([board("docs")]);
    server.workflows["docs"] = documentReview;
    await renderApp(server, { path: "/boards/docs" });
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    const composer = within(lane("Drafted")).getByRole("form", { name: "New card" });
    expect(document.activeElement).toBe(within(composer).getByLabelText("Title"));
  });

  test("a new card is created in the start lane and shown there", async () => {
    const server = new FakeServer([board("docs")]);
    server.workflows["docs"] = documentReview;
    await renderApp(server, { path: "/boards/docs" });
    expect(laneCount("Drafted")).toBe("0");
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    await userEvent.type(screen.getByLabelText("Title"), "Storage design review{Enter}");
    await settle(10);
    expect(server.callsOf("createCard")[0]?.body).toEqual({ title: "Storage design review" });
    expect(laneCount("Drafted")).toBe("1");
    expect(within(lane("Drafted")).getByRole("listitem").getAttribute("aria-label")).toContain(
      "Storage design review",
    );
    expect(screen.getByRole("status").textContent).toContain("added to Drafted");
  });

  test("a start lane shown as a closed rail opens for the composer", async () => {
    const server = new FakeServer([board("queue1")]);
    server.workflows["queue1"] = railStart;
    await renderApp(server, { path: "/boards/queue1" });
    expect(screen.getByRole("button", { name: "Open Drafted, 0" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    const title = within(lane("Drafted")).getByLabelText("Title");
    expect(document.activeElement).toBe(title);
  });

  test("closing that rail closes the composer without a request and focuses the open control", async () => {
    const server = new FakeServer([board("queue1")]);
    server.workflows["queue1"] = railStart;
    await renderApp(server, { path: "/boards/queue1" });
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    await userEvent.type(within(lane("Drafted")).getByLabelText("Title"), "Half typed");
    await userEvent.click(screen.getByRole("button", { name: "Close Drafted" }));
    await settle(8);
    expect(screen.queryByLabelText("Title")).toBeNull();
    expect(server.count("createCard")).toBe(0);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Drafted, 0" }));
    await userEvent.click(screen.getByRole("button", { name: "Open Drafted, 0" }));
    expect(screen.queryByLabelText("Title")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("");
  });
});

describe("a create that fails after the composer was closed", () => {
  test("does not refill the composer when it opens again", async () => {
    const server = new FakeServer([board("alpha")]);
    await renderApp(server, { path: "/boards/alpha" });
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    const held = server.holdNext("createCard");
    await userEvent.type(screen.getByLabelText("Title"), "Lost{Enter}");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByLabelText("Title")).toBeNull();
    held.release({ ok: false, kind: "refused", status: 400, error: "title: invalid" });
    await settle(10);
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("");
  });
});
