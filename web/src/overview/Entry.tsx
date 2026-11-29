import type { KeyboardEvent, MouseEvent, ReactNode } from "react";
import type { OverviewEntry, OverviewGroupId } from "../api/types";
import { formatStamp, relativeTime } from "../board/format";
import { entryKey, reasonText } from "./model";

/** A time with the API's timestamp as its machine-readable value, shown as on the card face. */
export function Stamp({ iso, now }: { iso: string; now: number }) {
  return (
    <time dateTime={iso} title={formatStamp(iso)}>
      {relativeTime(iso, now)}
    </time>
  );
}

/** What the entry shows for its group, and the same in words for its description. */
function details(
  group: OverviewGroupId,
  entry: OverviewEntry,
  now: number,
): { shown: ReactNode; said: ReactNode } {
  const { card } = entry;
  const since = <Stamp iso={entry.lane_entered} now={now} />;
  const sinceSaid = (
    <>
      in <bdi>{entry.lane_name}</bdi> since {formatStamp(entry.lane_entered)}
    </>
  );
  if (group === "agents-working") {
    const run = card.run;
    if (run === null || run === undefined) return { shown: null, said: null };
    const state = run.state === "claimed" ? "Claimed" : "Running";
    const at = run.started ?? run.claimed;
    return {
      shown: (
        <>
          <span className={`ov-run run-${run.state === "claimed" ? "claimed" : "running"}`}>
            {state}
          </span>
          <span className="ov-runner">
            {run.runner === null ? "No runner" : <bdi>{run.runner}</bdi>}
          </span>
          <span>
            {run.started === null ? "claimed " : "started "}
            <Stamp iso={at} now={now} />
          </span>
        </>
      ),
      said: (
        <>
          {state}, {run.runner === null ? "No runner" : <bdi>{run.runner}</bdi>}, since{" "}
          {formatStamp(at)}.
        </>
      ),
    };
  }
  if (group === "recently-done") {
    return {
      shown: (
        <span>
          Done <Stamp iso={entry.lane_entered} now={now} />
        </span>
      ),
      said: `Done ${formatStamp(entry.lane_entered)}.`,
    };
  }
  if (group === "stuck") {
    const ended = card.run?.ended ?? null;
    const etaNote = card.eta_note?.trim() ?? "";
    return {
      shown: (
        <>
          <ul className="ov-reasons" aria-label="Why it is stuck">
            {entry.reasons.map((reason) => (
              <li key={reason} className="ov-reason">
                {reason === "lane-aged" ? (
                  <>
                    In <bdi>{entry.lane_name}</bdi> too long
                  </>
                ) : (
                  reasonText(reason, entry.lane_name)
                )}
                {reason === "run-stalled" && etaNote !== "" ? (
                  <span className="ov-reason-note">
                    {" · "}
                    <bdi>{etaNote}</bdi>
                  </span>
                ) : null}
                {(reason === "run-failed" || reason === "outcome-not-moved") && ended !== null ? (
                  <>
                    {" "}
                    <Stamp iso={ended} now={now} />
                  </>
                ) : null}
              </li>
            ))}
          </ul>
          <span>Entered {since}</span>
        </>
      ),
      said: (
        <>
          {entry.reasons.map((reason, at) => (
            <span key={reason}>
              {at > 0 ? ", " : ""}
              {reason === "lane-aged" ? (
                <>
                  In <bdi>{entry.lane_name}</bdi> too long
                </>
              ) : (
                reasonText(reason, entry.lane_name)
              )}
              {reason === "run-stalled" && etaNote !== "" ? (
                <>
                  {" — "}
                  <bdi>{etaNote}</bdi>
                </>
              ) : null}
            </span>
          ))}
          ; {sinceSaid}.
        </>
      ),
    };
  }
  return {
    shown: <span>Entered {since}</span>,
    said: <>Waiting {sinceSaid}.</>,
  };
}

/**
 * One card in one group: a list item named like a card on a board (its id, then its title),
 * which opens the card's panel on a click outside its buttons or on Enter.
 */
export function Entry({
  group,
  entry,
  now,
  isOpen = false,
  onOpen,
  children,
}: {
  group: OverviewGroupId;
  entry: OverviewEntry;
  now: number;
  /** True while this entry's card panel is currently open. */
  isOpen?: boolean;
  onOpen: () => void;
  /** The decision buttons, in `Waiting on me`. */
  children?: ReactNode;
}) {
  const { card } = entry;
  const questions = card.open_questions?.length ?? 0;
  const stuck = group !== "stuck" && entry.reasons.length > 0;
  const { shown, said } = details(group, entry, now);
  const descriptionId = `ov-${group}-${card.board}-${card.id}`.replace(/[^a-zA-Z0-9_-]/g, "_");

  const onKeyDown = (event: KeyboardEvent<HTMLLIElement>) => {
    if (event.target !== event.currentTarget || event.key !== "Enter") return;
    event.preventDefault();
    onOpen();
  };
  const onClick = (event: MouseEvent<HTMLLIElement>) => {
    if (!(event.target instanceof Element)) return;
    if (event.target.closest("button, a, dialog") !== null) return;
    const selection = window.getSelection();
    if (
      selection !== null &&
      !selection.isCollapsed &&
      event.currentTarget.contains(selection.anchorNode)
    ) {
      return;
    }
    onOpen();
  };

  return (
    <li
      className={isOpen ? "ov-entry is-open" : "ov-entry"}
      tabIndex={0}
      aria-label={`${card.id} ${card.title}`}
      aria-describedby={descriptionId}
      data-entry={entryKey(card.board, card.id)}
      data-open={isOpen ? "true" : undefined}
      onKeyDown={onKeyDown}
      onClick={onClick}
    >
      <div className="ov-top">
        <span className="c-id">{card.id}</span>
        <span className="ov-where">
          <bdi className="ov-board">{entry.board_name}</bdi>
          <span aria-hidden="true"> · </span>
          <bdi className="ov-lane">{entry.lane_name}</bdi>
        </span>
        {questions > 0 ? <span className="question-tag">Question</span> : null}
        {stuck ? <span className="stuck-tag">Stuck</span> : null}
      </div>
      <div className="ov-title">
        <bdi>{card.title}</bdi>
      </div>
      {shown !== null ? <div className="ov-detail">{shown}</div> : null}
      <span className="sr-only" id={descriptionId}>
        On <bdi>{entry.board_name}</bdi>, in <bdi>{entry.lane_name}</bdi>. {said}
        {questions > 0 ? " Has an open question." : ""}
        {stuck ? " Stuck." : ""}
        {isOpen ? " Panel open. Enter closes the card." : " Enter opens the card."}
      </span>
      {children}
    </li>
  );
}
