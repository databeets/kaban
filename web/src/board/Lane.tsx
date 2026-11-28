import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import type { Lane } from "../workflow/types";
import { wordingFor } from "../workflow/wording";
import { Icon } from "../ui/Icon";
import { AgentBody, DoneBody, PlainBody } from "./LaneBodies";
import { useBoardApi } from "./context";
import { countText } from "./derive";

/**
 * One lane of the board's workflow: a column, or, when its display is `rail`, a narrow rail that
 * opens into a column. Its body depends on its kind.
 */
export function LaneView({
  lane,
  top,
  boardEmpty,
}: {
  lane: Lane;
  /** Shown above the cards: the composer, in the start lane. */
  top?: ReactNode;
  boardEmpty: boolean;
}) {
  const { view, dnd, openRails, openRail, closeRail } = useBoardApi();
  const wording = wordingFor(lane);
  const isRail = lane.display === "rail";
  const open = !isRail || openRails.has(lane.slug);
  // Activating a rail's control moves the focus to the control that undoes it.
  const group = useRef<HTMLDivElement>(null);
  const focusAfter = useRef<"close" | "open" | null>(null);
  useEffect(() => {
    const which = focusAfter.current;
    focusAfter.current = null;
    if (which === null) return;
    group.current
      ?.querySelector<HTMLElement>(which === "close" ? ".collapse-btn" : ".rail")
      ?.focus();
  }, [open]);
  const count = countText(view, lane.slug);
  // The lane lights up only while the dragged card is over it and the workflow lets it land here.
  const target = dnd.draggingId !== null && dnd.overLane === lane.slug;
  const blockedCount = view.blocked[lane.slug]?.length ?? 0;
  const classes = [
    "lane",
    wording.tone === "plain" ? "" : wording.tone === "done" ? "tone-done" : wording.tone,
    isRail ? "rail-lane" : "",
    isRail && !open ? "collapsed" : "",
    target ? "is-target" : "",
    lane.kind === "agent" && (view.work[lane.slug]?.length ?? 0) === 0 ? "work-empty" : "",
  ]
    .filter((name) => name !== "")
    .join(" ");

  let content: ReactNode;
  if (!open) {
    content = (
      <button
        type="button"
        className="rail"
        aria-label={`Open ${lane.name}, ${count}`}
        title={`Open ${lane.name}`}
        onClick={() => {
          focusAfter.current = "close";
          openRail(lane.slug);
        }}
      >
        <Icon name="chevronRight" />
        <span className="v">
          <bdi>{lane.name}</bdi>
        </span>
        <span className="cnt">{count}</span>
      </button>
    );
  } else {
    const body = { lane, top, boardEmpty, target };
    content = (
      <>
        <div className="lane-h">
          <h2 className="nm" tabIndex={-1}>
            <bdi>{lane.name}</bdi>
          </h2>
          <span className="cnt">{count}</span>
          {wording.tag !== undefined ? <span className="tag">{wording.tag}</span> : null}
          {blockedCount > 0 ? (
            <span
              className="bpill"
              title={`${String(blockedCount)} of ${String(view.lanes[lane.slug]?.length ?? 0)} cards wait on other cards`}
            >
              <Icon name="lock" />
              {blockedCount} blocked
            </span>
          ) : null}
          {isRail ? (
            <>
              <span className="sp" />
              <button
                type="button"
                className="collapse-btn"
                aria-label={`Close ${lane.name}`}
                title={`Close ${lane.name}`}
                onClick={() => {
                  focusAfter.current = "open";
                  closeRail(lane.slug);
                }}
              >
                Close
              </button>
            </>
          ) : null}
        </div>
        {wording.sub !== "" ? <div className="lane-sub">{wording.sub}</div> : null}
        {lane.kind === "agent" ? (
          <AgentBody {...body} />
        ) : lane.kind === "done" ? (
          <DoneBody {...body} />
        ) : (
          <PlainBody {...body} />
        )}
      </>
    );
  }

  return (
    <div
      ref={group}
      className={classes}
      role="group"
      aria-label={lane.name}
      data-lane={lane.slug}
      {...dnd.laneProps(lane.slug)}
    >
      {content}
    </div>
  );
}
