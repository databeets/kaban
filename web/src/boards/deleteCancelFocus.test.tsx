import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import { FakeServer, board, renderApp, settle } from "../test/harness";

// "Cancel deletes nothing": after the dialog closes without a delete, the focus is on `More`.
// Browsers do not let an element inside an inert part of the page take the focus, and the page
// behind the dialog is inert while it is open; jsdom does not know that, so it is taught here.

const focusing = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "focus");
beforeEach(() => {
  const real = focusing?.value as (this: HTMLElement, options?: FocusOptions) => void;
  Object.defineProperty(HTMLElement.prototype, "focus", {
    ...focusing,
    value: function focus(this: HTMLElement, options?: FocusOptions) {
      if (this.closest("[inert]") !== null) return;
      real.call(this, options);
    },
  });
});
afterEach(() => {
  if (focusing !== undefined) Object.defineProperty(HTMLElement.prototype, "focus", focusing);
});

async function openDialog(by: "mouse" | "keyboard") {
  const user = userEvent.setup();
  const more = screen.getByRole("button", { name: "More" });
  if (by === "mouse") {
    await user.click(more);
    await user.click(screen.getByRole("menuitem", { name: "Delete this board" }));
  } else {
    more.focus();
    await user.keyboard("{Enter}");
    await user.keyboard("{ArrowUp}");
    expect(document.activeElement?.textContent).toBe("Delete this board");
    await user.keyboard("{Enter}");
  }
  await user.type(screen.getByRole("textbox", { name: "Type beta to confirm" }), "beta");
  return user;
}

describe("the focus after the delete dialog closes without a delete", () => {
  for (const by of ["mouse", "keyboard"] as const) {
    for (const closing of ["Cancel", "Escape"] as const) {
      test(`opened by ${by}, closed by ${closing}: focus on More`, async () => {
        const server = new FakeServer([board("alpha"), board("beta")]);
        await renderApp(server, { path: "/boards/beta" });
        const user = await openDialog(by);
        if (closing === "Escape") await user.keyboard("{Escape}");
        else if (by === "mouse") await user.click(screen.getByRole("button", { name: "Cancel" }));
        else {
          await user.tab();
          await user.tab();
          expect(document.activeElement?.textContent).toBe("Cancel");
          await user.keyboard("{Enter}");
        }
        await settle(4);
        expect(screen.queryByRole("dialog")).toBeNull();
        expect(server.count("deleteBoard")).toBe(0);
        expect(window.location.pathname).toBe("/boards/beta");
        expect(document.activeElement).toBe(screen.getByRole("button", { name: "More" }));
      });
    }
  }
});
