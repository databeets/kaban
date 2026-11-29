import type { StreamEvent } from "../api/types";

/** Hands the stream's events to whichever board is shown. */
export interface EventBus {
  subscribe(listener: (event: StreamEvent) => void): () => void;
  emit: (event: StreamEvent) => void;
  /** The id of every message on the stream that carries one, of any kind, parsed or not. */
  subscribeIds(listener: (id: string) => void): () => void;
  emitId: (id: string) => void;
}

export function createBus(): EventBus {
  const listeners = new Set<(event: StreamEvent) => void>();
  const idListeners = new Set<(id: string) => void>();
  return {
    subscribeIds(listener) {
      idListeners.add(listener);
      return () => {
        idListeners.delete(listener);
      };
    },
    emitId(id) {
      for (const listener of idListeners) listener(id);
    },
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
