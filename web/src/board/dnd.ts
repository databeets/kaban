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
 * or on a closed rail. Position inside a lane is ignored. A lane takes the card only when
 * `accepts` says the workflow allows that move; the drop is also checked where it is handled.
 */
export function useDnd(
  onDrop: (id: string, lane: LaneSlug) => void,
  accepts: (id: string, lane: LaneSlug) => boolean,
): Dnd {
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [overLane, setOverLane] = useState<LaneSlug | null>(null);

  const end = useCallback(() => {
    setDraggingId(null);
    setOverLane(null);
  }, []);

  // A lane that refuses the dragged card by now (the workflow changed mid-drag) is not over.
  const over =
    draggingId !== null && overLane !== null && accepts(draggingId, overLane) ? overLane : null;

  return {
    draggingId,
    overLane: over,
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
        // The dragged card is known from its start: a lane that would refuse it does not take it.
        if (draggingId !== null && !accepts(draggingId, slug)) return;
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
        if (id !== "") onDrop(id, slug);
      },
    }),
  };
}
