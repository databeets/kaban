import { useContext, useEffect, useState } from "react";
import { ClockContext } from "../ui/clock";
import { connectionLabel } from "./stream";
import type { ConnectionInfo } from "./stream";

/** Always shows the state of the live connection as text, with a dot. */
export function ConnectionStatus({ info }: { info: ConnectionInfo }) {
  const clock = useContext(ClockContext);
  const [now, setNow] = useState(() => clock.now());

  // While lost, look at the clock every second so Reconnecting turns into Offline after 10 s.
  const lost = info.state === "lost";
  useEffect(() => {
    if (!lost) return;
    const timer = setInterval(() => {
      setNow(clock.now());
    }, 1000);
    return () => {
      clearInterval(timer);
    };
  }, [lost, clock]);

  const label = connectionLabel(info, now);
  return (
    <div className={`live ${label.toLowerCase()}`} title="Live connection to the board">
      <span className="dot" aria-hidden="true" />
      <span className="st">{label}</span>
    </div>
  );
}

/** Shown from the moment the stream is lost until it is back. */
export function OfflineBanner({ info, onRetry }: { info: ConnectionInfo; onRetry: () => void }) {
  if (info.state !== "lost") return null;
  return (
    <div className="banner" role="alert">
      <b>Connection lost.</b>
      <span>
        The board may be out of date. Moving and adding cards is paused until the connection is
        back.
      </span>
      <button type="button" className="btn" onClick={onRetry}>
        Retry now
      </button>
    </div>
  );
}
