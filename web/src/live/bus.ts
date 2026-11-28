import type { CardMovedEvent } from "../api/types";

/** Hands the stream's events to whichever board is shown. */
export interface EventBus {
  subscribe(listener: (event: CardMovedEvent) => void): () => void;
  emit: (event: CardMovedEvent) => void;
}

export function createBus(): EventBus {
  const listeners = new Set<(event: CardMovedEvent) => void>();
  return {
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    emit(event) {
      for (const listener of listeners) listener(event);
    },
  };
}
