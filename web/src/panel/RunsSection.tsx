import { useId } from "react";
import { failureText } from "../api/client";
import type { Run } from "../api/types";
import { addressAdvice } from "../app/deps";
import type { BoardView } from "../board/derive";
import { formatStamp, relativeTime } from "../board/format";
import { MarkdownView } from "./MarkdownView";
import type { PanelRuns } from "./useRuns";

/** Formats a run's cost in US dollars (`$0.42`, `$1.50`, or 4 decimals for sub-cent values). */
export function formatCostUsd(value: number): string {
  if (value > 0 && value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

/** Formats the elapsed duration between two ISO timestamps (`12s`, `3m 15s`, `1h 4m`). */
export function formatDuration(startIso: string, endIso: string): string | null {
  const start = Date.parse(startIso);
  const end = Date.parse(endIso);
  if (Number.isNaN(start) || Number.isNaN(end)) return null;
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  if (seconds < 60) return `${String(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  const remSeconds = seconds % 60;
  if (minutes < 60) {
    return remSeconds === 0 ? `${String(minutes)}m` : `${String(minutes)}m ${String(remSeconds)}s`;
  }
  const hours = Math.floor(minutes / 60);
  const remMinutes = minutes % 60;
  return remMinutes === 0 ? `${String(hours)}h` : `${String(hours)}h ${String(remMinutes)}m`;
}

function stateLabel(state: Run["state"]): string {
  switch (state) {
    case "claimed":
      return "Claimed";
    case "running":
      return "Running";
    case "done":
      return "Done";
    case "needs-input":
      return "Needs input";
    case "failed":
      return "Failed";
  }
}

function stateTone(state: Run["state"]): "working" | "done" | "ask" | "failed" {
  switch (state) {
    case "claimed":
    case "running":
      return "working";
    case "done":
      return "done";
    case "needs-input":
      return "ask";
    case "failed":
      return "failed";
  }
}

/**
 * The card's run history inside the card panel, newest first: state pill, runner, lane, cost,
 * timing/duration, end reason, and rendered Markdown note.
 */
export function RunsSection({
  id,
  runs,
  view,
  now,
}: {
  id: string;
  runs: PanelRuns;
  view: BoardView;
  now: number;
}) {
  const ids = useId();
  const headingId = `${ids}-heading`;
  const { runs: list, read } = runs;

  return (
    <section className="pn-runs" aria-labelledby={headingId}>
      <h3 id={headingId}>
        Runs
        {list !== null && list.length > 0 ? (
          <span className="mono rn-cnt">{String(list.length)}</span>
        ) : null}
      </h3>
      {list === null && read.kind === "loading" ? <p className="pn-msg">Loading runs…</p> : null}
      {read.kind === "failed" ? (
        <div className="rn-failed" role="alert">
          <p>
            {failureText(read.failure)}
            {read.failure.kind === "address" ? ` ${addressAdvice()}` : ""}
          </p>
          <button type="button" className="btn" onClick={runs.retry}>
            Retry runs
          </button>
        </div>
      ) : null}
      {list !== null && list.length === 0 ? <p className="rn-none">No runs yet</p> : null}
      {list !== null && list.length > 0 ? (
        <ul className="rn-list" aria-label={`Runs on ${id}`}>
          {list.map((run) => {
            const stamp = run.ended ?? run.started ?? run.claimed;
            const duration =
              run.ended !== null ? formatDuration(run.started ?? run.claimed, run.ended) : null;
            return (
              <li key={run.id} className="rn-item" data-run={run.id} data-run-state={run.state}>
                <div className="rn-head">
                  <span className={`rn-pill rn-${stateTone(run.state)}`}>
                    {stateLabel(run.state)}
                  </span>
                  <span className="mono rn-id">{run.id}</span>
                  <span className="rn-lane">{view.nameOf(run.lane)}</span>
                  <span
                    className="rn-runner"
                    title={run.runner === null ? `Claimed by ${run.claimed_by}` : undefined}
                  >
                    <bdi>{run.runner ?? run.claimed_by}</bdi>
                  </span>
                  {run.skill !== null ? (
                    <span className="mono rn-skill">
                      <bdi>{run.skill}</bdi>
                    </span>
                  ) : null}
                  <span className="sp" />
                  {run.cost_usd !== null ? (
                    <span className="mono rn-cost" title="Run cost">
                      {formatCostUsd(run.cost_usd)}
                    </span>
                  ) : null}
                </div>
                <div className="rn-meta">
                  <time dateTime={stamp} title={relativeTime(stamp, now)}>
                    {formatStamp(stamp)}
                  </time>
                  {duration !== null ? <span className="mono rn-dur">{duration}</span> : null}
                  {run.end_reason !== null ? (
                    <span className="rn-reason">{run.end_reason}</span>
                  ) : null}
                  {run.question !== null ? (
                    <span className="rn-question">
                      Question <bdi>{run.question}</bdi>
                    </span>
                  ) : null}
                </div>
                {run.note !== null && run.note.trim() !== "" ? (
                  <div className="rn-note">
                    <MarkdownView text={run.note} />
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}
