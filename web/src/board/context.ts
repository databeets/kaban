import { createContext, useContext } from "react";
import type { LaneSlug } from "../lanes";
import type { Density } from "../ui/settings";
import type { BoardView } from "./derive";
import type { Dnd } from "./dnd";

/** What the cards and lanes of the shown board need from `Board`. */
export interface BoardApi {
  density: Density;
  now: number;
  view: BoardView;
  /** Cards being moved: id to target lane. */
  pending: Record<string, LaneSlug>;
  /** Writes are disabled: the live connection is not up. */
  locked: boolean;
  dnd: Dnd;
  /** A card just jumped to, shown with a short highlight. */
  flashId: string | null;
  /** A card waiting for the owner's confirmation, shown as the dragged-away original. */
  confirmingId: string | null;
  /** Starts a move, asking first when it leaves a gate. `keyboard` returns focus to the card. */
  requestMove: (id: string, to: LaneSlug, keyboard: boolean) => void;
  /** Brings a card into view and focuses it, opening the Archive rail when needed. */
  jumpTo: (id: string) => void;
}

export const BoardContext = createContext<BoardApi | null>(null);

export function useBoardApi(): BoardApi {
  const api = useContext(BoardContext);
  if (api === null) throw new Error("BoardContext is missing");
  return api;
}
