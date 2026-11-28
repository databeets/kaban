/**
 * Coalesces re-reads: at most one run in flight and one queued, however often it is triggered.
 */
export function createCoalescer(run: () => Promise<void>): () => void {
  let running = false;
  let queued = false;
  const start = () => {
    running = true;
    void run()
      .catch(() => undefined)
      .finally(() => {
        running = false;
        if (queued) {
          queued = false;
          start();
        }
      });
  };
  return () => {
    if (running) queued = true;
    else start();
  };
}
