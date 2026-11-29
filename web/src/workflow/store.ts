import type { ApiResult, Failure } from "../api/client";
import type { Workflow } from "./types";

/** What the page holds of one board's workflow. */
export interface WorkflowEntry {
  /** `loading` until the first read ends; `failed` when it ended without a workflow. */
  status: "loading" | "ready" | "failed";
  /** The last good workflow: kept when a later read fails. */
  workflow: Workflow | null;
  /** The newest read's failure, cleared by a success. */
  failure: Failure | null;
}

export type WorkflowEntries = Readonly<Record<string, WorkflowEntry>>;

const LOADING: WorkflowEntry = { status: "loading", workflow: null, failure: null };

export interface WorkflowStore {
  /** The entry of a board; a board never read is `loading`. */
  get: (key: string) => WorkflowEntry;
  /** All entries as one immutable value that changes whenever any entry does. */
  snapshot: () => WorkflowEntries;
  subscribe: (listener: () => void) => () => void;
  /**
   * Reads the board's workflow. At most one read per board is in flight and one waits: a call
   * while one waits shares it. Settles when the read it asked for has ended.
   */
  read: (key: string) => Promise<void>;
  /** Settles when the read in flight for the board, if any, has ended; reads nothing. */
  settled: (key: string) => Promise<void>;
  /** A read of the board's workflow is in flight. */
  reading: (key: string) => boolean;
  /** Forgets the boards that are not in `keys`. */
  keep: (keys: readonly string[]) => void;
}

function sameWorkflow(a: Workflow | null, b: Workflow | null): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

interface Slot {
  /** The read in flight, if any. */
  current: Promise<void> | null;
  /** The one read waiting for the one in flight to end. */
  queued: Promise<void> | null;
}

/**
 * The workflows of the boards the page knows, in memory only. An answer is applied only when no
 * read that started later has been applied already, so an old answer never replaces a newer one.
 */
export function createWorkflowStore(
  fetchWorkflow: (key: string) => Promise<ApiResult<Workflow>>,
): WorkflowStore {
  let entries: WorkflowEntries = {};
  const listeners = new Set<() => void>();
  const slots = new Map<string, Slot>();
  const applied = new Map<string, number>();
  let started = 0;

  const set = (key: string, entry: WorkflowEntry) => {
    entries = { ...entries, [key]: entry };
    for (const listener of listeners) listener();
  };

  const apply = (key: string, order: number, result: ApiResult<Workflow>) => {
    if (order < (applied.get(key) ?? 0)) return;
    applied.set(key, order);
    const before = entries[key] ?? LOADING;
    if (result.ok) {
      // An equal workflow keeps the object the page already holds, so nothing redraws for it.
      const workflow = sameWorkflow(before.workflow, result.value) ? before.workflow : result.value;
      if (before.status === "ready" && before.failure === null && workflow === before.workflow) {
        return;
      }
      set(key, { status: "ready", workflow, failure: null });
      return;
    }
    set(key, {
      status: before.workflow === null ? "failed" : "ready",
      workflow: before.workflow,
      failure: result,
    });
  };

  const run = async (key: string): Promise<void> => {
    started += 1;
    const order = started;
    const result = await fetchWorkflow(key);
    apply(key, order, result);
  };

  const slotOf = (key: string): Slot => {
    let slot = slots.get(key);
    if (slot === undefined) {
      slot = { current: null, queued: null };
      slots.set(key, slot);
    }
    return slot;
  };

  const startRead = (key: string, slot: Slot): Promise<void> => {
    const current = run(key)
      .catch(() => undefined)
      .finally(() => {
        slot.current = null;
      });
    slot.current = current;
    return current;
  };

  return {
    get: (key) => entries[key] ?? LOADING,
    snapshot: () => entries,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    read: (key) => {
      const slot = slotOf(key);
      if (slot.current === null) return startRead(key, slot);
      slot.queued ??= slot.current.then(() => {
        slot.queued = null;
        return startRead(key, slot);
      });
      return slot.queued;
    },
    settled: (key) => slots.get(key)?.current ?? Promise.resolve(),
    reading: (key) => (slots.get(key)?.current ?? null) !== null,
    keep: (keys) => {
      const kept = Object.fromEntries(
        Object.entries(entries).filter(([key]) => keys.includes(key)),
      );
      if (Object.keys(kept).length === Object.keys(entries).length) return;
      entries = kept;
      for (const listener of listeners) listener();
    },
  };
}
