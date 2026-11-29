import { createContext, useContext } from "react";
import type { LaneSlug } from "../workflow/types";
import type { Density } from "../ui/settings";
import type { BoardView } from "./derive";
import type { Dnd } from "./dnd";

/** What the cards and lanes of the shown board need from `Board`. */
export interface BoardApi {
  density: Density;
  now: number;
  view: BoardView;
  /** True while a search query or filter chip is narrowing the visible cards. */
  filtering: boolean;
  /** Cards being moved: id to target lane. */
  pending: Record<string, LaneSlug>;
  /** Writes are disabled: the live connection is not up. */
  locked: boolean;
  dnd: Dnd;
  /** A card just jumped to, shown with a short highlight. */
  flashId: string | null;
  /** A card waiting for the owner's confirmation, shown as the dragged-away original. */
  confirmingId: string | null;
  /** The card whose panel is currently open, if any. */
  openCardId: string | null;
  /**
   * Starts a move, asking first when it leaves a gate. `keyboard` returns focus to the card.
   * `revision` is the one the move is based on, sent so that a changed card refuses the move; the
   * card panel gives it, the board does not.
   */
  requestMove: (id: string, to: LaneSlug, keyboard: boolean, revision?: number) => void;
  /** Opens the card's panel. */
  openCard: (id: string) => void;
  /** Brings a card into view and focuses it, opening its rail and showing its older cards when needed. */
  jumpTo: (id: string) => void;
  /** The rails the user has opened; every rail is closed whenever the board is shown. */
  openRails: ReadonlySet<LaneSlug>;
  /** The lanes of kind `done` that show their cards older than a week. */
  olderShown: ReadonlySet<LaneSlug>;
  openRail: (slug: LaneSlug) => void;
  closeRail: (slug: LaneSlug) => void;
  toggleOlder: (slug: LaneSlug) => void;
}

export const BoardContext = createContext<BoardApi | null>(null);

export function useBoardApi(): BoardApi {
  const api = useContext(BoardContext);
  if (api === null) throw new Error("BoardContext is missing");
  return api;
}
