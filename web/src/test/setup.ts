import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  cleanup();
  // The app makes its panel root when the page has none: a new test starts without it, so that it
  // comes after the test's own page, as `#panel-root` does in `index.html`.
  document.getElementById("panel-root")?.remove();
  vi.restoreAllMocks();
  vi.useRealTimers();
});
