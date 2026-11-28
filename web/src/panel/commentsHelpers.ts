// What the comment tests of the card panel share: opening a panel on a fake server, and finding
// the parts of its section `Comments`.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Card } from "../api/types";
import { makeCard } from "../test/factory";
import { FakeServer, board, renderApp, settle } from "../test/harness";
import type { Workflow } from "../workflow/types";

export const A = "task-0001";

export const dialog = () => screen.getByRole("dialog", { name: /^task-/ });
export const section = () => within(dialog()).getByRole("region", { name: "Comments" });
export const items = () =>
  within(section())
    .queryAllByRole("listitem")
    .filter((item) => item.hasAttribute("data-comment"));
export const itemFor = (id: string): HTMLElement => {
  const found = items().find((item) => item.getAttribute("data-comment") === id);
  if (found === undefined) throw new Error(`no item for ${id}`);
  return found;
};
export const newComment = () =>
  within(section()).getByLabelText<HTMLTextAreaElement>("New comment");
export const answerField = (question: string) =>
  within(section()).queryByLabelText<HTMLTextAreaElement>(`Answer to ${question}`);
export const button = (name: string) =>
  within(dialog()).getByRole<HTMLButtonElement>("button", { name });
export const queryButton = (name: string) =>
  within(dialog()).queryByRole<HTMLButtonElement>("button", { name });
export const statusText = () =>
  screen
    .getAllByRole("status")
    .map((element) => element.textContent)
    .join(" ");

/** Opens the panel of card `A` (or `cards[0]`) on `board`, after `before` set up the server. */
export async function openPanel({
  cards = [makeCard({ id: A })],
  boardKey = "alpha",
  workflow,
  before,
  wait = true,
}: {
  cards?: Card[];
  boardKey?: string;
  workflow?: Workflow;
  before?: (server: FakeServer) => void;
  wait?: boolean;
} = {}) {
  const server = new FakeServer([board(boardKey)], cards);
  if (workflow !== undefined) server.workflows[boardKey] = workflow;
  before?.(server);
  const id = cards[0]?.id ?? A;
  const page = await renderApp(server, { path: `/boards/${boardKey}/cards/${id}` });
  if (wait) await settle(8);
  return { server, page, user: userEvent.setup() };
}
