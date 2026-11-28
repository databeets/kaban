import { expect, test } from "vitest";
import { createCoalescer } from "./reread";

test("five triggers while one read is in flight make exactly two reads", async () => {
  let reads = 0;
  let release: () => void = () => undefined;
  const trigger = createCoalescer(
    () =>
      new Promise<void>((resolve) => {
        reads += 1;
        release = resolve;
      }),
  );
  trigger();
  for (let index = 0; index < 4; index += 1) trigger();
  expect(reads).toBe(1);
  release();
  await Promise.resolve();
  await Promise.resolve();
  expect(reads).toBe(2);
  release();
  await Promise.resolve();
  await Promise.resolve();
  expect(reads).toBe(2);
});

test("a read after the last one finished starts a new one", async () => {
  let reads = 0;
  const trigger = createCoalescer(() => {
    reads += 1;
    return Promise.resolve();
  });
  trigger();
  await Promise.resolve();
  await Promise.resolve();
  trigger();
  expect(reads).toBe(2);
});
