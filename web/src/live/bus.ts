import type { StreamEvent } from "../api/types";

/** Hands the stream's events to whichever board is shown. */
export interface EventBus {
  subscribe(listener: (event: StreamEvent) => void): () => void;
  emit: (event: StreamEvent) => void;
}

export function createBus(): EventBus {
  const listeners = new Set<(event: StreamEvent) => void>();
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
