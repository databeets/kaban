import { describe, expect, test } from "vitest";
import type { ApiResult } from "../api/client";
import type { Overview } from "../api/types";
import { AGING_READ_MS, READ_SPACING_MS, accepts, createOverviewReader } from "./reader";
import { AGING_CHECK_MS } from "./useOverview";
import type { ReaderSnapshot } from "./reader";

const answer = (last: string | null, mark = ""): Overview => ({
  at: `2026-01-01T00:00:00Z${mark}`,
  last_event: last,
  groups: [],
});

/** A fake clock with timers the test runs by advancing it, and a fake API whose reads it answers. */
function setup() {
  let now = 0;
  const timers: { at: number; callback: () => void; id: number }[] = [];
  let nextId = 1;
  const reads: { answer: (result: ApiResult<Overview>) => Promise<void>; startedAt: number }[] = [];
  const snapshots: ReaderSnapshot[] = [];
  const reader = createOverviewReader({
    fetch: () =>
      new Promise((resolve) => {
        reads.push({
          startedAt: now,
          answer: async (result) => {
            resolve(result);
            await flush();
          },
        });
      }),
    mono: () => now,
    setTimer: (callback, ms) => {
      const id = nextId;
      nextId += 1;
      timers.push({ at: now + ms, callback, id });
      return id;
    },
    clearTimer: (handle) => {
      const at = timers.findIndex((timer) => timer.id === handle);
      if (at >= 0) timers.splice(at, 1);
    },
    onChange: (snapshot) => snapshots.push(snapshot),
  });
  const flush = async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  };
  const advance = async (ms: number) => {
    const end = now + ms;
    for (;;) {
      timers.sort((a, b) => a.at - b.at);
      const due = timers[0];
      if (due === undefined || due.at > end) break;
      timers.shift();
      now = due.at;
      due.callback();
      await flush();
    }
    now = end;
  };
  const shown = () => reader.snapshot().answer;
  const last = () => {
    const read = reads.at(-1);
    if (read === undefined) throw new Error("no read");
    return read;
  };
  const ok = (value: Overview): ApiResult<Overview> => ({ ok: true, value });
  return { reader, reads, advance, shown, last, ok, snapshots, now: () => now };
}

describe("the first read", () => {
  test("waits for the stream to connect, then starts at once, showing Loading meanwhile", async () => {
    const { reader, reads, last, ok, shown } = setup();
    reader.event("0001");
    reader.request();
    reader.becameVisible();
    expect(reads).toHaveLength(0);
    expect(reader.snapshot().status).toBe("loading");
    reader.connected();
    expect(reads).toHaveLength(1);
    await last().answer(ok(answer("0001")));
    expect(shown()?.last_event).toBe("0001");
    expect(reader.snapshot().status).toBe("shown");
  });
});

describe("events", () => {
  test("an event already reflected reads nothing; a newer one reads again", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0005")));
    reader.event("0004");
    reader.event("0005");
    await advance(5_000);
    expect(reads).toHaveLength(1);
    reader.event("0006");
    expect(reads).toHaveLength(2);
  });

  test("while last_event is null, any event reads again", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer(null)));
    await advance(READ_SPACING_MS);
    reader.event("0001");
    expect(reads).toHaveLength(2);
  });

  test("an event during a read, newer than what the read answers, makes one more read", async () => {
    const { reader, reads, last, ok, advance, shown } = setup();
    reader.connected();
    reader.event("0002");
    reader.event("0003");
    expect(reads).toHaveLength(1);
    await last().answer(ok(answer("0001")));
    expect(shown()?.last_event).toBe("0001");
    await advance(READ_SPACING_MS);
    expect(reads).toHaveLength(2);
    await last().answer(ok(answer("0003")));
    await advance(10_000);
    expect(reads).toHaveLength(2);
  });

  test("an event during a read that the answer already reflects reads nothing more", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    reader.event("0002");
    await last().answer(ok(answer("0002")));
    await advance(10_000);
    expect(reads).toHaveLength(1);
  });

  test("a burst of 40 events makes at most one read a second, and the last answer is shown", async () => {
    const { reader, reads, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0000")));
    for (let n = 1; n <= 40; n += 1) {
      reader.event(String(n).padStart(4, "0"));
      // Each read answers 50 ms later with what was there when it arrived.
      if (reads.length > 0 && n % 4 === 0) {
        await advance(50);
        const read = reads.at(-1);
        if (read !== undefined) await read.answer(ok(answer(String(n).padStart(4, "0"))));
      }
      await advance(100);
    }
    await advance(READ_SPACING_MS);
    if (reads.length > 0) await last().answer(ok(answer("0040")));
    await advance(READ_SPACING_MS * 2);
    const starts = reads.map((read) => read.startedAt);
    for (let i = 1; i < starts.length; i += 1) {
      expect((starts[i] ?? 0) - (starts[i - 1] ?? 0)).toBeGreaterThanOrEqual(READ_SPACING_MS);
    }
    expect(reads.length).toBeLessThanOrEqual(7);
    expect(shown()?.last_event).toBe("0040");
  });

  test("at most one read runs at a time, however many reasons there are", async () => {
    const { reader, reads, advance } = setup();
    reader.connected();
    reader.event("0001");
    reader.request();
    reader.becameVisible();
    await advance(5_000);
    expect(reads).toHaveLength(1);
  });
});

describe("which answer is shown", () => {
  test("a late answer with an older last_event never replaces a newer one", () => {
    expect(accepts(answer("0005"), answer("0004"), false)).toBe(false);
    expect(accepts(answer("0005"), answer("0005", "b"), false)).toBe(true);
    expect(accepts(answer("0005"), answer("0006"), false)).toBe(true);
    expect(accepts(answer("0005"), answer(null), false)).toBe(false);
    expect(accepts(answer(null), answer(null), false)).toBe(true);
    expect(accepts(answer(null), answer("0001"), false)).toBe(true);
    expect(accepts(null, answer("0001"), false)).toBe(true);
  });

  test("after a reconnect, an answer counts whatever its last_event (the server restarted)", () => {
    expect(accepts(answer("0005"), answer(null), true)).toBe(true);
    expect(accepts(answer("0005"), answer("0001"), true)).toBe(true);
  });

  test("a late answer from before the events arrives, then the read after them", async () => {
    // The scenario "An older answer arrives late": two moves while a read waits 3 seconds.
    const { reader, reads, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    await advance(READ_SPACING_MS);
    reader.event("0002");
    expect(reads).toHaveLength(2);
    reader.event("0003");
    await advance(3_000);
    await last().answer(ok(answer("0001", "late")));
    expect(shown()?.at).toContain("late");
    await advance(READ_SPACING_MS);
    expect(reads).toHaveLength(3);
    await last().answer(ok(answer("0003")));
    expect(shown()?.last_event).toBe("0003");
  });
});

describe("reconnecting", () => {
  test("every connect after the first reads again, and its null last_event counts", async () => {
    const { reader, reads, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0009")));
    await advance(READ_SPACING_MS);
    reader.connected();
    expect(reads).toHaveLength(2);
    await last().answer(ok(answer(null, "restarted")));
    expect(shown()?.at).toContain("restarted");
  });

  test("a reconnect during a read: the read in flight answers first, then the reconnect's read", async () => {
    const { reader, reads, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0009")));
    await advance(READ_SPACING_MS);
    reader.event("0010");
    const during = last();
    expect(reads).toHaveLength(2);
    reader.connected();
    expect(reads).toHaveLength(2);
    // The read from before the loss answers with an older view: dropped by the usual rule.
    await during.answer(ok(answer("0008")));
    expect(shown()?.last_event).toBe("0009");
    await advance(READ_SPACING_MS);
    expect(reads).toHaveLength(3);
    await last().answer(ok(answer(null, "after")));
    expect(shown()?.at).toContain("after");
  });

  test("a reconnect during a read whose answer is the newest: both are shown in turn", async () => {
    const { reader, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0009")));
    await advance(READ_SPACING_MS);
    reader.event("0010");
    const during = last();
    reader.connected();
    await during.answer(ok(answer("0010")));
    expect(shown()?.last_event).toBe("0010");
    await advance(READ_SPACING_MS);
    await last().answer(ok(answer("0010", "after")));
    expect(shown()?.at).toContain("after");
  });

  test("a reconnect's read that fails leaves the next read counting whatever it says", async () => {
    const { reader, last, ok, advance, shown } = setup();
    reader.connected();
    await last().answer(ok(answer("0009")));
    await advance(READ_SPACING_MS);
    reader.connected();
    await last().answer({ ok: false, kind: "unreachable" });
    await advance(READ_SPACING_MS);
    reader.request();
    await last().answer(ok(answer(null, "after")));
    expect(shown()?.at).toContain("after");
  });
});

describe("aging", () => {
  test.each([0, 1, 250, 500, 999])(
    "looking every second, the read comes 60 to 62 seconds after the last, timer phase %i ms",
    async (phase) => {
      const { reader, reads, last, ok, advance, now } = setup();
      await advance(phase);
      reader.connected();
      const startedAt = now();
      await last().answer(ok(answer("0001")));
      // The page's looks fall on whole seconds; the read started `phase` ms after one.
      await advance(AGING_CHECK_MS - phase);
      for (let look = 0; look < 70 && reads.length === 1; look += 1) {
        reader.tick(true, true);
        if (reads.length === 1) await advance(AGING_CHECK_MS);
      }
      const gap = (reads[1]?.startedAt ?? Number.POSITIVE_INFINITY) - startedAt;
      expect(gap).toBeGreaterThanOrEqual(60_000);
      expect(gap).toBeLessThan(62_000);
    },
  );

  test("no look before 60 seconds reads, and looks while hidden or not live read nothing", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    for (let t = 0; t < 59; t += 1) {
      await advance(AGING_CHECK_MS);
      reader.tick(true, true);
    }
    expect(reads).toHaveLength(1);
    for (let t = 0; t < 120; t += 1) {
      await advance(AGING_CHECK_MS);
      reader.tick(false, true);
      reader.tick(true, false);
    }
    expect(reads).toHaveLength(1);
  });

  test("visible and live, it reads again 60 seconds after the last read", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    for (let t = 0; t < AGING_READ_MS - 5_000; t += 5_000) {
      await advance(5_000);
      reader.tick(true, true);
    }
    expect(reads).toHaveLength(1);
    await advance(5_000);
    reader.tick(true, true);
    expect(reads).toHaveLength(2);
  });

  test("not while the stream is lost", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    await advance(AGING_READ_MS * 3);
    reader.tick(true, false);
    expect(reads).toHaveLength(1);
  });

  test("a hidden page reads nothing for 10 minutes, and reads when it is shown again", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    for (let t = 0; t < 600_000; t += 5_000) {
      await advance(5_000);
      reader.tick(false, true);
    }
    expect(reads).toHaveLength(1);
    reader.becameVisible();
    expect(reads).toHaveLength(2);
  });
});

describe("failures", () => {
  test("no usable answer is unreachable; with no answer yet there is none to show", async () => {
    const { reader, last } = setup();
    reader.connected();
    await last().answer({ ok: false, kind: "unreachable" });
    expect(reader.snapshot()).toMatchObject({ status: "unreachable", answer: null });
  });

  test("a refusal keeps the answer shown and says why; Retry reads again", async () => {
    const { reader, reads, last, ok, advance } = setup();
    reader.connected();
    await last().answer(ok(answer("0001")));
    await advance(READ_SPACING_MS);
    reader.request();
    await last().answer({ ok: false, kind: "refused", status: 500, error: "store failed" });
    expect(reader.snapshot()).toMatchObject({ status: "refused", answer: answer("0001") });
    expect(reader.snapshot().failure).toMatchObject({ error: "store failed" });
    reader.request();
    await advance(READ_SPACING_MS);
    expect(reads).toHaveLength(3);
    await last().answer(ok(answer("0001")));
    expect(reader.snapshot()).toMatchObject({ status: "shown", failure: null });
  });

  test("a failed read does not retry by itself", async () => {
    const { reader, reads, last, advance } = setup();
    reader.connected();
    await last().answer({ ok: false, kind: "refused", status: 404, error: "not found" });
    await advance(60_000);
    expect(reads).toHaveLength(1);
  });

  test("stopped, it reads nothing and says nothing more", async () => {
    const { reader, reads, snapshots, last, ok } = setup();
    reader.connected();
    const read = last();
    reader.stop();
    const count = snapshots.length;
    await read.answer(ok(answer("0001")));
    reader.event("0002");
    expect(reads).toHaveLength(1);
    expect(snapshots).toHaveLength(count);
  });
});
