import { useCallback, useState } from "react";
import type { DragEvent } from "react";
import type { LaneSlug } from "../workflow/types";

/** The private drag type: drops from anywhere else carry none and are ignored. */
export const CARD_MIME = "application/x-kaban-card";

function carriesCard(event: DragEvent): boolean {
  return Array.from(event.dataTransfer.types).includes(CARD_MIME);
}

export interface Dnd {
  /** The card being dragged, kept from dragstart to dragend (browsers hide drag data in dragover). */
  draggingId: string | null;
  overLane: LaneSlug | null;
  /** Whether the hovered lane accepts the dragged card under the workflow. */
  overAllowed: boolean;
  cardProps(
    id: string,
    enabled: boolean,
  ): {
    draggable: boolean;
    onDragStart: (event: DragEvent) => void;
    onDragEnd: () => void;
  };
  laneProps(slug: LaneSlug): {
    onDragOver: (event: DragEvent) => void;
    onDragLeave: (event: DragEvent) => void;
    onDrop: (event: DragEvent) => void;
  };
}

/**
 * Platform drag and drop: a card is dragged by its id under a private type, and dropped on a lane
 * or on a closed rail. Position inside a lane is ignored. Any lane other than the card's current
 * lane accepts the browser drop event so disallowed drops can explain why the move was refused;
 * same-lane drops stay silent cancels.
 */
export function useDnd(
  onDrop: (id: string, lane: LaneSlug) => void,
  accepts: (id: string, lane: LaneSlug) => boolean,
  laneOf: (id: string) => LaneSlug | undefined,
  onDisallowedDrop: (id: string, lane: LaneSlug) => void,
): Dnd {
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [overLane, setOverLane] = useState<LaneSlug | null>(null);

  const end = useCallback(() => {
    setDraggingId(null);
    setOverLane(null);
  }, []);

  const over =
    draggingId !== null && overLane !== null && laneOf(draggingId) !== overLane ? overLane : null;
  const overAllowed = draggingId !== null && over !== null && accepts(draggingId, over);

  return {
    draggingId,
    overLane: over,
    overAllowed,
    cardProps: (id, enabled) => ({
      draggable: enabled,
      onDragStart: (event) => {
        if (!enabled) {
          event.preventDefault();
          return;
        }
        event.dataTransfer.setData(CARD_MIME, id);
        event.dataTransfer.effectAllowed = "move";
        setDraggingId(id);
      },
      onDragEnd: end,
    }),
    laneProps: (slug) => ({
      onDragOver: (event) => {
        if (!carriesCard(event)) return;
        // Same-lane hover stays a silent cancel: do not accept drop or highlight the lane.
        if (draggingId !== null && laneOf(draggingId) === slug) {
          setOverLane((current) => (current === slug ? null : current));
          return;
        }
        event.preventDefault();
        event.dataTransfer.dropEffect = "move";
        setOverLane(slug);
      },
      onDragLeave: (event) => {
        const next = event.relatedTarget;
        if (next instanceof Node && event.currentTarget.contains(next)) return;
        setOverLane((current) => (current === slug ? null : current));
      },
      onDrop: (event) => {
        if (!carriesCard(event)) return;
        event.preventDefault();
        const id = event.dataTransfer.getData(CARD_MIME);
        end();
        if (id === "" || laneOf(id) === slug) return;
        if (accepts(id, slug)) onDrop(id, slug);
        else onDisallowedDrop(id, slug);
      },
    }),
  };
}
