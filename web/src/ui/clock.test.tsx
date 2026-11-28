import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { TICK_MS, useNow } from "./clock";

function Show() {
  return <p>{new Date(useNow()).toISOString()}</p>;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-02-01T00:00:00Z"));
});
afterEach(() => {
  vi.useRealTimers();
});

test("the page's time moves on every tick", () => {
  render(<Show />);
  expect(screen.getByText("2026-02-01T00:00:00.000Z")).toBeTruthy();
  act(() => {
    vi.advanceTimersByTime(TICK_MS * 4);
  });
  expect(screen.getByText("2026-02-01T00:02:00.000Z")).toBeTruthy();
});
