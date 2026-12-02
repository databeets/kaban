import { useEffect, useRef } from "react";
import type { MutableRefObject } from "react";
import type { Card } from "../api/types";
import type { BoardView } from "../board/derive";
import type { EventBus } from "../live/bus";
import type { LaneSlug } from "../workflow/types";
import { CardPanel } from "./CardPanel";
import { useComments } from "./useComments";
import { usePanelCard } from "./usePanelCard";
import type { PanelSync } from "./usePanelCard";
import { useRuns } from "./useRuns";

/**
 * One open card: its state machine and its dialog. Rendered with the card's id as its `key`, so
 * that opening another card starts from nothing.
 */
export function PanelHost({
  board,
  id,
  boardCard,
  cards,
  view,
  now,
  locked,
  moving,
  askSeq,
  askTargetLabel = null,
  sync,
  movedRef,
  requestMove,
  onOpenCard,
  onClose,
  onConfirmDiscard,
  onCancelAsk,
  onDirtyChange,
  root,
  bus,
}: {
  board: string;
  id: string;
  /** The card as the board's own list holds it, when it holds it. */
  boardCard: Card | undefined;
  cards: readonly Card[];
  view: BoardView;
  now: number;
  locked: boolean;
  /** A move of this card is in flight. */
  moving: boolean;
  askSeq: number;
  askTargetLabel?: string | null;
  sync: PanelSync;
  movedRef: MutableRefObject<((card: Card) => void) | null>;
  requestMove: (
    id: string,
    to: LaneSlug,
    keyboard: boolean,
    revision?: number,
    focusBack?: HTMLElement,
  ) => string | null;
  onOpenCard?: (id: string) => void;
  onClose: () => void;
  onConfirmDiscard?: () => void;
  onCancelAsk?: () => void;
  onDirtyChange: (dirty: boolean) => void;
  root: HTMLElement;
  /** The page's events: the panel follows `card.commented` for its card. */
  bus: EventBus;
}) {
  const panel = usePanelCard({
    board,
    id,
    boardRevision: boardCard?.revision,
    boardHasCard: boardCard !== undefined,
    locked,
    moving,
    sync,
    movedRef,
    bus,
  });
  const comments = useComments({
    board,
    id,
    bus,
    locked,
    cardGone: panel.state.phase === "gone",
  });
  const runs = useRuns({ board, id, bus });
  // Typed comment or answer text asks before closing too, without counting as unsaved fields.
  const dirty = panel.dirty || comments.typed;
  useEffect(() => {
    onDirtyChange(dirty);
    return () => {
      onDirtyChange(false);
    };
  }, [dirty, onDirtyChange]);

  // When a move ends, the move control (disabled while it waited) takes back the focus the
  // confirmation or the list left behind.
  const wasMoving = useRef(false);
  useEffect(() => {
    if (wasMoving.current && !moving) {
      const active = document.activeElement;
      if (
        active === null ||
        active === document.body ||
        active.hasAttribute("data-panel-heading")
      ) {
        document.querySelector<HTMLElement>("[data-panel-move]")?.focus();
      }
    }
    wasMoving.current = moving;
  }, [moving]);

  return (
    <CardPanel
      id={id}
      titleHint={boardCard?.title}
      panel={panel}
      cards={cards}
      view={view}
      now={now}
      locked={locked}
      canMove={boardCard !== undefined && !moving}
      askSeq={askSeq}
      askTargetLabel={askTargetLabel}
      {...(onOpenCard === undefined ? {} : { onOpenCard })}
      onClose={onClose}
      onConfirmDiscard={onConfirmDiscard ?? onClose}
      onCancelAsk={onCancelAsk ?? (() => undefined)}
      onMove={(lane, revision, focusBack) => requestMove(id, lane, true, revision, focusBack)}
      root={root}
      comments={comments}
      runs={runs}
      closeAsks={dirty}
    />
  );
}
