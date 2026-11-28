import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { FakeServer, board, laneCount, renderApp, settle } from "../test/harness";
import { documentReview, variant } from "../workflow/fixtures";

const lane = (name: string) => screen.getByRole("group", { name });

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

  test("a start lane shown as a closed rail opens, and its draft survives closing the rail", async () => {
    const asRail = variant(documentReview, (copy) => {
      const drafted = copy.lanes.find((candidate) => candidate.slug === "drafted");
      if (drafted !== undefined) drafted.display = "rail";
    });
    const server = new FakeServer([board("queue1")]);
    server.workflows["queue1"] = asRail;
    await renderApp(server, { path: "/boards/queue1" });
    expect(screen.getByRole("button", { name: "Open Drafted, 0" })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: /New card/ }));
    const title = within(lane("Drafted")).getByLabelText("Title");
    expect(document.activeElement).toBe(title);
    await userEvent.type(title, "Half typed");
    await userEvent.click(screen.getByRole("button", { name: "Close Drafted" }));
    expect(screen.queryByLabelText("Title")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Open Drafted/ }));
    expect(screen.getByLabelText<HTMLInputElement>("Title").value).toBe("Half typed");
  });
});
