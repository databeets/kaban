import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import type { Lane } from "../workflow/types";
import { wordingFor } from "../workflow/wording";
import { Icon } from "../ui/Icon";
import { AgentBody, DoneBody, PlainBody } from "./LaneBodies";
import { useBoardApi } from "./context";
import { countText } from "./derive";

/** Which edge of the board a rail expands from: `start` (left) expands rightward; `end` (right) expands leftward. */
export type RailSide = "start" | "end";

/**
 * Determines which side of the board a rail sits on: rails before the first column lane expand
 * rightward from the left (`start`), while rails after it expand leftward from the right (`end`).
 * When every lane is a rail, the first half expands from `start` and the rest from `end`.
 */
export function railSideOf(lanes: readonly Lane[], index: number): RailSide {
  const firstColumn = lanes.findIndex((candidate) => candidate.display !== "rail");
  const split = firstColumn === -1 ? Math.ceil(lanes.length / 2) : firstColumn;
  return index < split ? "start" : "end";
}

/**
 * One lane of the board's workflow: a column, or, when its display is `rail`, a narrow rail that
 * opens into a column. Its body depends on its kind.
 */
export function LaneView({
  lane,
  railSide = "end",
  top,
  boardEmpty,
}: {
  lane: Lane;
  /** Which side of the board this rail sits on (`start` on the left, `end` on the right). */
  railSide?: RailSide;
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
    if (which === "close" && typeof group.current?.scrollIntoView === "function") {
      group.current.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    group.current
      ?.querySelector<HTMLElement>(which === "close" ? ".collapse-btn" : ".rail")
      ?.focus();
  }, [open]);
  const count = countText(view, lane.slug);
  // The lane lights up as a target only when the workflow allows the dragged card here,
  // and as denied when hovered over a disallowed lane.
  const hovered = dnd.draggingId !== null && dnd.overLane === lane.slug;
  const target = hovered && dnd.overAllowed;
  const denied = hovered && !dnd.overAllowed;
  const blockedCount = view.blocked[lane.slug]?.length ?? 0;
  const classes = [
    "lane",
    wording.tone === "plain" ? "" : wording.tone === "done" ? "tone-done" : wording.tone,
    isRail ? "rail-lane" : "",
    isRail ? `rail-${railSide}` : "",
    isRail && !open ? "collapsed" : "",
    isRail && open ? "expanded" : "",
    target ? "is-target" : "",
    denied ? "is-denied" : "",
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
        aria-expanded={false}
        aria-label={`Open ${lane.name}, ${count}`}
        title={`Open ${lane.name}`}
        onClick={() => {
          focusAfter.current = "close";
          openRail(lane.slug);
        }}
      >
        <Icon name={railSide === "start" ? "chevronRight" : "chevronLeft"} />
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
                aria-expanded={true}
                aria-label={`Close ${lane.name}`}
                title={`Close ${lane.name}`}
                onClick={() => {
                  focusAfter.current = "open";
                  closeRail(lane.slug);
                }}
              >
                {railSide === "start" ? <Icon name="chevronLeft" /> : null}
                <span>Close</span>
                {railSide === "end" ? <Icon name="chevronRight" /> : null}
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
      data-rail-side={isRail ? railSide : undefined}
      {...dnd.laneProps(lane.slug)}
    >
      {content}
    </div>
  );
}
