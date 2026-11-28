import { describe, expect, test } from "vitest";
import type { ApiResult } from "../api/client";
import { defaultWorkflow, documentReview } from "./fixtures";
import { createWorkflowStore } from "./store";
import type { Workflow } from "./types";

/** A fetch the test answers by hand, one call at a time. */
function held() {
  const calls: { key: string; answer: (result: ApiResult<Workflow>) => void }[] = [];
  const fetchWorkflow = (key: string) =>
    new Promise<ApiResult<Workflow>>((resolve) => {
      calls.push({ key, answer: resolve });
    });
  return { calls, fetchWorkflow };
}

const ok = (value: Workflow): ApiResult<Workflow> => ({ ok: true, value });
const tick = async () => {
  for (let at = 0; at < 6; at += 1) await Promise.resolve();
};

describe("reading", () => {
  test("a board never read is loading", () => {
    const store = createWorkflowStore(held().fetchWorkflow);
    expect(store.get("docs")).toEqual({ status: "loading", workflow: null, failure: null });
  });

  test("at most one read per board is in flight and one waits", async () => {
    const { calls, fetchWorkflow } = held();
    const store = createWorkflowStore(fetchWorkflow);
    void store.read("docs");
    void store.read("docs");
    void store.read("docs");
    void store.read("docs");
    await tick();
    expect(calls).toHaveLength(1);
    calls[0]?.answer(ok(documentReview));
    await tick();
    expect(calls).toHaveLength(2);
    calls[1]?.answer(ok(documentReview));
    await tick();
    expect(calls).toHaveLength(2);
    expect(store.get("docs").status).toBe("ready");
  });

  test("boards are read independently", async () => {
    const { calls, fetchWorkflow } = held();
    const store = createWorkflowStore(fetchWorkflow);
    void store.read("docs");
    void store.read("alpha");
    await tick();
    expect(calls.map((call) => call.key)).toEqual(["docs", "alpha"]);
  });

  test("the promise settles when the read it asked for has ended", async () => {
    const { calls, fetchWorkflow } = held();
    const store = createWorkflowStore(fetchWorkflow);
    let done = false;
    void store.read("docs").then(() => {
      done = true;
    });
    await tick();
    expect(done).toBe(false);
    calls[0]?.answer(ok(documentReview));
    await tick();
    expect(done).toBe(true);
  });

  test("an answer that arrives after a newer one is ignored", async () => {
    // Two reads in flight at once cannot happen through `read`; the order guard is still kept.
    let first: ((result: ApiResult<Workflow>) => void) | undefined;
    let calls = 0;
    const store = createWorkflowStore(() => {
      calls += 1;
      if (calls === 1) {
        return new Promise<ApiResult<Workflow>>((resolve) => {
          first = resolve;
        });
      }
      return Promise.resolve(ok(documentReview));
    });
    void store.read("docs");
    await tick();
    first?.(ok(defaultWorkflow));
    await tick();
    expect(store.get("docs").workflow).toEqual(defaultWorkflow);
    await store.read("docs");
    expect(store.get("docs").workflow).toEqual(documentReview);
  });
});

describe("failures", () => {
  test("a failure with no workflow is failed, and Retry reads again", async () => {
    let answers: ApiResult<Workflow>[] = [{ ok: false, kind: "unreachable" }, ok(documentReview)];
    const store = createWorkflowStore(() =>
      Promise.resolve(answers.shift() as ApiResult<Workflow>),
    );
    await store.read("docs");
    expect(store.get("docs")).toEqual({
      status: "failed",
      workflow: null,
      failure: { ok: false, kind: "unreachable" },
    });
    await store.read("docs");
    expect(store.get("docs")).toMatchObject({ status: "ready", failure: null });
    answers = [];
  });

  test("a failure after a success keeps the workflow and records the failure", async () => {
    const answers: ApiResult<Workflow>[] = [
      ok(documentReview),
      { ok: false, kind: "refused", status: 500, error: "store failed" },
    ];
    const store = createWorkflowStore(() =>
      Promise.resolve(answers.shift() as ApiResult<Workflow>),
    );
    await store.read("docs");
    await store.read("docs");
    const entry = store.get("docs");
    expect(entry.status).toBe("ready");
    expect(entry.workflow).toEqual(documentReview);
    expect(entry.failure).toMatchObject({ kind: "refused", error: "store failed" });
  });
});

describe("subscribers and sharing", () => {
  test("subscribers hear every change, and an equal workflow changes nothing", async () => {
    const store = createWorkflowStore(() => Promise.resolve(ok(documentReview)));
    let heard = 0;
    const stop = store.subscribe(() => {
      heard += 1;
    });
    await store.read("docs");
    const held = store.get("docs").workflow;
    expect(heard).toBe(1);
    await store.read("docs");
    expect(heard).toBe(1);
    expect(store.get("docs").workflow).toBe(held);
    stop();
  });

  test("an equal workflow keeps the held object after a failure, a different one replaces it", async () => {
    const answers: ApiResult<Workflow>[] = [
      ok(documentReview),
      { ok: false, kind: "unreachable" },
      ok(structuredClone(documentReview)),
      ok(defaultWorkflow),
    ];
    const store = createWorkflowStore(() =>
      Promise.resolve(answers.shift() as ApiResult<Workflow>),
    );
    await store.read("docs");
    const first = store.get("docs").workflow;
    await store.read("docs");
    await store.read("docs");
    expect(store.get("docs").workflow).toBe(first);
    expect(store.get("docs").failure).toBeNull();
    await store.read("docs");
    expect(store.get("docs").workflow).toEqual(defaultWorkflow);
  });

  test("keep forgets the boards that are gone", async () => {
    const store = createWorkflowStore(() => Promise.resolve(ok(documentReview)));
    await store.read("docs");
    await store.read("alpha");
    store.keep(["docs"]);
    expect(Object.keys(store.snapshot())).toEqual(["docs"]);
  });
});
