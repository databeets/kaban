import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent, ReactNode } from "react";
import type { Card } from "../api/types";
import { Icon } from "../ui/Icon";
import type { Workflow } from "../workflow/types";
import { formatShortDate, parseIsoDate } from "./schedule";
import type { DragMode, TimelineRow, TimelineZoom } from "./timelineModel";
import {
  ZOOM_DAY_PX,
  applyScheduleDrag,
  buildTimelineHierarchy,
  buildTimelineTicks,
  computeTimelineWindow,
} from "./timelineModel";

type CssVars = Record<`--${string}`, string>;

/** Applies CSS custom properties via CSSOM (permitted under strict CSP without inline style attrs). */
function useCssVars<T extends HTMLElement>(vars: CssVars) {
  const ref = useRef<T>(null);
  const serialized = JSON.stringify(vars);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el === null) return;
    const parsed = JSON.parse(serialized) as CssVars;
    for (const [key, value] of Object.entries(parsed)) {
      el.style.setProperty(key, value);
    }
  }, [serialized]);
  return ref;
}

function CssVarDiv({
  className,
  vars,
  children,
  ...rest
}: {
  className?: string;
  vars: CssVars;
  children?: ReactNode;
  "data-tl-grid"?: string;
  "data-today-line"?: string;
  "aria-hidden"?: boolean;
}) {
  const ref = useCssVars<HTMLDivElement>(vars);
  return (
    <div ref={ref} className={className} {...rest}>
      {children}
    </div>
  );
}

interface ActiveDrag {
  card: Card;
  mode: DragMode;
  startX: number;
  deltaDays: number;
  moved: boolean;
  start_date: string | null;
  due_date: string | null;
}

function TimelineBar({
  row,
  rangeStartDay,
  dayPx,
  openCardId,
  locked,
  drag,
  onStartDrag,
  onOpenCard,
}: {
  row: TimelineRow;
  rangeStartDay: number;
  dayPx: number;
  openCardId: string | null;
  locked: boolean;
  drag: ActiveDrag | null;
  onStartDrag: (event: ReactPointerEvent<HTMLElement>, card: Card, mode: DragMode) => void;
  onOpenCard: (id: string) => void;
}) {
  const draggingThis = drag !== null && drag.card.id === row.card.id;
  const effectiveStartIso = draggingThis
    ? (drag.start_date ?? drag.due_date ?? row.startIso)
    : row.startIso;
  const effectiveDueIso = draggingThis
    ? (drag.due_date ?? drag.start_date ?? row.dueIso)
    : row.dueIso;

  const startDay = parseIsoDate(effectiveStartIso) ?? row.startDay;
  const dueDay = parseIsoDate(effectiveDueIso) ?? row.dueDay;
  const spanDays = Math.max(1, dueDay - startDay + 1);
  const leftPx = (startDay - rangeStartDay) * dayPx;
  const widthPx = Math.max(row.isMilestone ? dayPx : spanDays * dayPx, 18);

  const isMilestone = draggingThis
    ? drag.start_date === null || drag.due_date === null || drag.start_date === drag.due_date
    : row.isMilestone;

  const dateSummary =
    effectiveStartIso === effectiveDueIso
      ? effectiveDueIso
      : `${effectiveStartIso} -> ${effectiveDueIso}`;
  const tooltip = `${row.card.id}: ${row.card.title} (${row.laneName}) · ${dateSummary}${
    row.isAggregated ? " · aggregated from subtasks" : ""
  }${row.isOverdue ? " · overdue" : ""}`;

  const vars: CssVars = {
    "--tl-left": `${String(leftPx)}px`,
    "--tl-width": `${String(widthPx)}px`,
  };
  const barRef = useCssVars<HTMLDivElement>(vars);

  const barClasses = [
    "tl-bar",
    isMilestone ? "is-milestone" : "",
    row.isAggregated ? "is-aggregated" : `tl-kind-${row.laneKind}`,
    row.isOverdue ? "is-overdue" : "",
    openCardId === row.card.id ? "is-open" : "",
    draggingThis ? "is-dragging" : "",
  ]
    .filter((name) => name !== "")
    .join(" ");

  const canDrag = !row.isAggregated && !locked;

  return (
    <div
      ref={barRef}
      className={barClasses}
      data-timeline-bar={row.card.id}
      data-revision={String(row.card.revision)}
      data-milestone={isMilestone ? "true" : undefined}
      data-aggregated={row.isAggregated ? "true" : undefined}
      data-overdue={row.isOverdue ? "true" : undefined}
      title={tooltip}
    >
      {canDrag ? (
        <span
          className="tl-handle tl-handle-start"
          data-drag-handle="start"
          aria-hidden="true"
          onPointerDown={(event) => {
            onStartDrag(event, row.card, "start");
          }}
        />
      ) : null}
      <button
        type="button"
        className="tl-bar-btn"
        aria-label={`${row.card.id} ${row.card.title}, ${dateSummary}${row.isOverdue ? ", overdue" : ""}`}
        onPointerDown={
          canDrag
            ? (event) => {
                onStartDrag(event, row.card, "move");
              }
            : undefined
        }
        onClick={() => {
          onOpenCard(row.card.id);
        }}
      >
        {isMilestone ? <span className="tl-diamond" aria-hidden="true" /> : null}
        <span className="tl-bar-label">
          {isMilestone ? formatShortDate(effectiveDueIso) : `${row.card.id} · ${row.card.title}`}
        </span>
      </button>
      {canDrag ? (
        <span
          className="tl-handle tl-handle-end"
          data-drag-handle="end"
          aria-hidden="true"
          onPointerDown={(event) => {
            onStartDrag(event, row.card, "end");
          }}
        />
      ) : null}
    </div>
  );
}

/** Interactive hierarchical Gantt timeline view for a single board. */
export function Timeline({
  boardName,
  cards,
  allCardsCount,
  filtering,
  workflow,
  now,
  locked,
  openCardId,
  onOpenCard,
  onScheduleSave,
}: {
  boardName: string;
  /** Cards visible under the active filter. */
  cards: readonly Card[];
  allCardsCount: number;
  filtering: boolean;
  workflow: Workflow;
  now: number;
  locked: boolean;
  openCardId: string | null;
  onOpenCard: (id: string) => void;
  onScheduleSave: (
    card: Card,
    next: { start_date: string | null; due_date: string | null },
  ) => Promise<void> | void;
}) {
  const [zoom, setZoom] = useState<TimelineZoom>("week");
  const [collapsedParents, setCollapsedParents] = useState<Set<string>>(() => new Set());
  const [unscheduledCollapsed, setUnscheduledCollapsed] = useState(false);
  const [drag, setDrag] = useState<ActiveDrag | null>(null);
  const [optimistic, setOptimistic] = useState<
    Record<string, { revision: number; start_date: string | null; due_date: string | null }>
  >({});
  const suppressClickId = useRef<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<ActiveDrag | null>(null);
  const dayPx = ZOOM_DAY_PX[zoom];

  const effectiveCards = useMemo(
    () =>
      cards.map((card) => {
        const pending = optimistic[card.id];
        if (pending !== undefined && pending.revision === card.revision) {
          return { ...card, start_date: pending.start_date, due_date: pending.due_date };
        }
        return card;
      }),
    [cards, optimistic],
  );

  const { rows, unscheduled } = useMemo(
    () => buildTimelineHierarchy(effectiveCards, workflow, collapsedParents, now),
    [effectiveCards, workflow, collapsedParents, now],
  );
  const windowRange = useMemo(() => computeTimelineWindow(rows, zoom, now), [rows, zoom, now]);
  const { months, ticks } = useMemo(
    () => buildTimelineTicks(windowRange, zoom),
    [windowRange, zoom],
  );

  const laneBySlug = useMemo(
    () => new Map(workflow.lanes.map((lane) => [lane.slug, lane])),
    [workflow.lanes],
  );
  const cardById = useMemo(() => new Map(cards.map((card) => [card.id, card])), [cards]);

  const canvasWidthPx = windowRange.totalDays * dayPx;
  const todayOffsetPx = (windowRange.todayDay - windowRange.rangeStartDay) * dayPx;

  const jumpToToday = () => {
    const el = scrollRef.current;
    if (el === null) return;
    const stickyColWidth = 280;
    const visibleCanvasWidth = Math.max(200, el.clientWidth - stickyColWidth);
    el.scrollLeft = Math.max(0, todayOffsetPx - visibleCanvasWidth / 3);
  };

  useEffect(() => {
    dragRef.current = drag;
  }, [drag]);

  const onSaveRef = useRef(onScheduleSave);
  useEffect(() => {
    onSaveRef.current = onScheduleSave;
  }, [onScheduleSave]);

  const startDrag = (event: ReactPointerEvent<HTMLElement>, card: Card, mode: DragMode) => {
    if (event.button !== 0 || locked) return;
    event.stopPropagation();
    const initial: ActiveDrag = {
      card,
      mode,
      startX: event.clientX,
      deltaDays: 0,
      moved: false,
      start_date: card.start_date,
      due_date: card.due_date,
    };
    dragRef.current = initial;
    setDrag(initial);

    const onMove = (moveEvent: PointerEvent) => {
      const current = dragRef.current;
      if (current === null) return;
      const dx = moveEvent.clientX - current.startX;
      const moved = current.moved || Math.abs(dx) >= 4;
      const deltaDays = Math.round(dx / dayPx);
      if (deltaDays === current.deltaDays && moved === current.moved) return;
      const computed = applyScheduleDrag({
        startDate: current.card.start_date,
        dueDate: current.card.due_date,
        mode: current.mode,
        deltaDays,
      });
      const updated: ActiveDrag = {
        ...current,
        deltaDays,
        moved,
        start_date: computed.start_date,
        due_date: computed.due_date,
      };
      dragRef.current = updated;
      setDrag(updated);
    };

    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      const finished = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (finished === null) return;
      if (finished.moved) {
        suppressClickId.current = finished.card.id;
        window.setTimeout(() => {
          if (suppressClickId.current === finished.card.id) {
            suppressClickId.current = null;
          }
        }, 0);
      }
      if (
        finished.deltaDays !== 0 &&
        (finished.start_date !== finished.card.start_date ||
          finished.due_date !== finished.card.due_date)
      ) {
        const nextDates = { start_date: finished.start_date, due_date: finished.due_date };
        const cardId = finished.card.id;
        setOptimistic((prev) => ({
          ...prev,
          [cardId]: { revision: finished.card.revision, ...nextDates },
        }));
        void Promise.resolve(onSaveRef.current(finished.card, nextDates)).finally(() => {
          setOptimistic((prev) => {
            if (!(cardId in prev)) return prev;
            const copy = { ...prev };
            delete copy[cardId];
            return copy;
          });
        });
      }
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  };

  const handleOpenCard = (id: string) => {
    if (suppressClickId.current === id) {
      suppressClickId.current = null;
      return;
    }
    onOpenCard(id);
  };

  const toggleParent = (id: string) => {
    setCollapsedParents((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const emptyMessage =
    allCardsCount === 0
      ? "No cards on this board yet."
      : filtering && cards.length === 0
        ? "No matching cards."
        : null;

  return (
    <main className="timeline" aria-label={`${boardName} timeline`}>
      <div className="tl-toolbar">
        <div className="seg" role="group" aria-label="Timeline zoom">
          <button
            type="button"
            aria-pressed={zoom === "week"}
            onClick={() => {
              setZoom("week");
            }}
          >
            Week
          </button>
          <button
            type="button"
            aria-pressed={zoom === "month"}
            onClick={() => {
              setZoom("month");
            }}
          >
            Month
          </button>
        </div>
        <button type="button" className="btn tl-today-btn" onClick={jumpToToday}>
          Today
        </button>
        {drag !== null && drag.moved ? (
          <span className="tl-drag-readout mono" data-tl-preview="">
            {drag.start_date ?? "?"}
            {drag.due_date !== null && drag.due_date !== drag.start_date
              ? ` -> ${drag.due_date}`
              : ""}
          </span>
        ) : null}
        <span className="sp" />
        <span className="tl-summary">
          {`${String(rows.length)} shown · ${String(unscheduled.length)} unscheduled`}
        </span>
      </div>

      {emptyMessage !== null ? (
        <div className="tl-empty">{emptyMessage}</div>
      ) : (
        <>
          {rows.length > 0 ? (
            <div className="tl-scroll" ref={scrollRef}>
              <CssVarDiv
                className="tl-grid"
                vars={{
                  "--tl-canvas-w": `${String(canvasWidthPx)}px`,
                  "--tl-tick-w": `${String(zoom === "week" ? dayPx : dayPx * 7)}px`,
                }}
                data-tl-grid=""
              >
                <div className="tl-head">
                  <div className="tl-left tl-left-head">Work item</div>
                  <div className="tl-scale">
                    <div className="tl-months">
                      {months.map((m) => (
                        <CssVarDiv
                          key={m.key}
                          className="tl-month"
                          vars={{
                            "--tl-left": `${String(m.leftPx)}px`,
                            "--tl-width": `${String(m.widthPx)}px`,
                          }}
                        >
                          {m.label}
                        </CssVarDiv>
                      ))}
                    </div>
                    <div className="tl-ticks">
                      {ticks.map((t) => (
                        <CssVarDiv
                          key={t.key}
                          className={[
                            "tl-tick",
                            t.isWeekend === true ? "is-weekend" : "",
                            t.isToday === true ? "is-today" : "",
                          ]
                            .filter((x) => x !== "")
                            .join(" ")}
                          vars={{
                            "--tl-left": `${String(t.leftPx)}px`,
                            "--tl-width": `${String(t.widthPx)}px`,
                          }}
                        >
                          {t.subLabel !== undefined ? (
                            <span className="tl-tick-sub">{t.subLabel}</span>
                          ) : null}
                          <span className="tl-tick-num">{t.label}</span>
                        </CssVarDiv>
                      ))}
                    </div>
                  </div>
                </div>

                <div className="tl-rows">
                  <CssVarDiv
                    className="tl-today-line"
                    vars={{ "--tl-today-x": `${String(todayOffsetPx)}px` }}
                    data-today-line=""
                    aria-hidden
                  />
                  {rows.map((row) => (
                    <div
                      key={row.card.id}
                      className={`tl-row${row.hasChildren ? " is-parent" : ""}`}
                      data-timeline-row={row.card.id}
                      data-depth={String(row.depth)}
                    >
                      <CssVarDiv className="tl-left" vars={{ "--tl-depth": String(row.depth) }}>
                        {row.hasChildren ? (
                          <button
                            type="button"
                            className="tl-toggle"
                            aria-expanded={row.expanded}
                            aria-label={`${row.expanded ? "Collapse" : "Expand"} ${row.card.id}`}
                            onClick={() => {
                              toggleParent(row.card.id);
                            }}
                          >
                            <Icon name={row.expanded ? "chevron" : "chevronRight"} />
                          </button>
                        ) : (
                          <span className="tl-toggle-spacer" aria-hidden="true" />
                        )}
                        <button
                          type="button"
                          className={`tl-card-btn${openCardId === row.card.id ? " is-open" : ""}`}
                          onClick={() => {
                            handleOpenCard(row.card.id);
                          }}
                        >
                          <span className="mono tl-row-id">{row.card.id}</span>
                          <span className="tl-row-title" title={row.card.title}>
                            <bdi>{row.card.title}</bdi>
                          </span>
                          <span className={`wf-kind wf-kind-${row.laneKind}`}>{row.laneName}</span>
                        </button>
                      </CssVarDiv>

                      <div className="tl-track">
                        <TimelineBar
                          row={row}
                          rangeStartDay={windowRange.rangeStartDay}
                          dayPx={dayPx}
                          openCardId={openCardId}
                          locked={locked}
                          drag={drag}
                          onStartDrag={startDrag}
                          onOpenCard={handleOpenCard}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </CssVarDiv>
            </div>
          ) : (
            <div className="tl-no-scheduled">
              No scheduled cards yet — schedule items below to place them on the timeline.
            </div>
          )}

          {unscheduled.length > 0 ? (
            <section className="tl-unscheduled" aria-label="Unscheduled cards">
              <button
                type="button"
                className="tl-unscheduled-head"
                aria-expanded={!unscheduledCollapsed}
                onClick={() => {
                  setUnscheduledCollapsed((value) => !value);
                }}
              >
                <Icon name={unscheduledCollapsed ? "chevronRight" : "chevron"} />
                <span>{`Unscheduled (${String(unscheduled.length)})`}</span>
              </button>
              {!unscheduledCollapsed ? (
                <ul className="tl-unscheduled-list">
                  {unscheduled.map((card) => {
                    const lane = laneBySlug.get(card.lane);
                    const laneKind = lane?.kind ?? "queue";
                    const laneName = lane?.name ?? card.lane;
                    const parent =
                      card.parent_id !== null ? cardById.get(card.parent_id) : undefined;
                    return (
                      <li
                        key={card.id}
                        className="tl-unscheduled-item"
                        data-unscheduled-card={card.id}
                      >
                        <span className="mono tl-row-id">{card.id}</span>
                        <span className="tl-unscheduled-title">
                          <bdi>{card.title}</bdi>
                        </span>
                        {parent !== undefined ? (
                          <span className="tl-parent-pill mono">{`subtask of ${parent.id}`}</span>
                        ) : null}
                        <span className={`wf-kind wf-kind-${laneKind}`}>{laneName}</span>
                        <button
                          type="button"
                          className="btn tl-schedule-btn"
                          onClick={() => {
                            onOpenCard(card.id);
                          }}
                        >
                          Schedule
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </section>
          ) : null}
        </>
      )}
    </main>
  );
}
