import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Card, OverviewEntry, OverviewGroupId } from "../api/types";
import { blockersWith } from "../board/derive";
import type { WaitingIndex } from "../boards/waiting";
import { lanesOfKind } from "../workflow/rules";
import { addressAdvice, useDeps } from "../app/deps";
import { GateConfirm } from "../board/GateConfirm";
import { asksFirst, movedText, moveOutcome, moveTargets } from "../board/moves";
import type { EventBus } from "../live/bus";
import type { ConnectionInfo } from "../live/stream";
import { useNow } from "../ui/clock";
import { useFeedback } from "../ui/notices";
import type { WorkflowEntries, WorkflowStore } from "../workflow/store";
import type { LaneSlug, Workflow } from "../workflow/types";
import { Entry } from "./Entry";
import {
  GROUP_NAMES,
  askedStillHolds,
  notYetShown,
  decisionBoards,
  entryKey,
  entrySelector,
} from "./model";
import type { Asked, Decided } from "./model";
import { focusAfterRemoval, withoutBoards } from "./model";
import { useOverview } from "./useOverview";

const NO_BOARDS: ReadonlySet<string> = new Set();

/** The element of the page's heading, which takes the focus when nothing else on the page can. */
const HEADING = "[data-overview-heading]";

/**
 * The cards a card waits on, as the board's own confirmation names them: its dependencies not in
 * a lane of kind `done`. While the page does not hold where its board's cards are, it cannot name
 * them: `unknown` then says only that it has dependencies.
 */
export function waitsOnOf(
  card: Card,
  workflow: Workflow,
  lanes: WaitingIndex[string] | undefined,
): { on: string[]; unknown: boolean } {
  if (card.depends_on.length === 0) return { on: [], unknown: false };
  if (lanes === undefined) return { on: [], unknown: true };
  const known = new Set(workflow.lanes.map((lane) => lane.slug));
  const laneOf = (id: string) => {
    const lane = lanes[id]?.lane;
    return lane !== undefined && known.has(lane) ? lane : undefined;
  };
  return {
    // Full ids: on the overview the card's board is not on screen, and the spec names each id.
    on: blockersWith(card, laneOf, lanesOfKind(workflow, "done")).map((blocker) => blocker.id),
    unknown: false,
  };
}

/** Puts the focus on the card's first entry in the page's order, or on the page's heading. */
function focusEntryOrHeading(board: string, id: string) {
  (
    document.querySelector<HTMLElement>(entrySelector(board, id)) ??
    document.querySelector<HTMLElement>(HEADING)
  )?.focus({ preventScroll: false });
}

function Decisions({
  entry,
  workflow,
  disabled,
  onDecide,
}: {
  entry: OverviewEntry;
  workflow: Workflow | null;
  disabled: boolean;
  onDecide: (to: LaneSlug, button: HTMLElement) => void;
}) {
  // Until the board's workflow is held, the page cannot know which moves it allows.
  if (workflow === null) return null;
  const { card } = entry;
  const targets = moveTargets(workflow, card.lane, card.previous_lane);
  if (targets.length === 0) return <p className="ov-none">No moves allowed</p>;
  return (
    <div className="ov-decide" role="group" aria-label={`Decisions for ${card.id}`}>
      {targets.map((slug) => {
        const name = workflow.lanes.find((lane) => lane.slug === slug)?.name ?? slug;
        return (
          <button
            key={slug}
            type="button"
            className="btn"
            aria-label={`Move ${card.id} to ${name}`}
            disabled={disabled}
            onClick={(event) => {
              onDecide(slug, event.currentTarget);
            }}
          >
            <bdi>{name}</bdi>
          </button>
        );
      })}
    </div>
  );
}

/**
 * The overview page: the five groups of `GET /api/v1/overview` across all boards, kept current by
 * the reader, with the decisions out of `Waiting on me` in the list.
 */
export function OverviewPage({
  live,
  openSeq,
  bus,
  workflows,
  workflowEntries,
  locked,
  writeSeq,
  cardLanes,
  missingBoard,
  panelFor,
  onOpenCard,
  goneBoards = NO_BOARDS,
}: {
  live: ConnectionInfo;
  openSeq: number;
  bus: EventBus;
  /** The page's workflows: the decisions are judged by each board's own. */
  workflows: WorkflowStore;
  /** The store's entries as last drawn, so that a workflow read redraws the page. */
  workflowEntries: WorkflowEntries;
  /** Writes are disabled: the live connection is not up. */
  locked: boolean;
  /** Counts up after every successful write in the panel over the page. */
  writeSeq: number;
  /** Where every card of every board is, as the page last read or heard: for dependencies. */
  cardLanes: WaitingIndex;
  /** The key of a board the address names and the page does not know. */
  missingBoard: string | null;
  /** The card whose panel lies over the page, if any. */
  panelFor: { board: string; id: string } | null;
  onOpenCard: (board: string, id: string) => void;
  /** Boards the page learned were deleted and has not listed again: none of their entries show. */
  goneBoards?: ReadonlySet<string>;
}) {
  const { client } = useDeps();
  const { notify, announce } = useFeedback();
  const now = useNow();
  const { snapshot, request } = useOverview({ live, openSeq, bus });
  const { answer: read, status, failure } = snapshot;
  const answer = useMemo(() => withoutBoards(read, goneBoards), [read, goneBoards]);
  const [asked, setAsked] = useState<
    | (Asked & {
        workflow: Workflow;
        button: HTMLElement;
        /** Where the board's cards are, read for this confirmation when the page held none. */
        lanes?: WaitingIndex[string];
      })
    | null
  >(null);
  /** Decisions in flight, by entry key. */
  const [pending, setPending] = useState<Record<string, true>>({});
  /**
   * Decisions whose move succeeded while the list still shows the card as it was: their buttons
   * stay disabled until an answer shows the card changed or gone, so a second click cannot send
   * the old revision again.
   */
  const [decided, setDecided] = useState<Record<string, Decided>>({});
  const [decidedFor, setDecidedFor] = useState(answer);
  if (decidedFor !== answer) {
    setDecidedFor(answer);
    const kept = notYetShown(decided, answer);
    if (Object.keys(kept).length !== Object.keys(decided).length) setDecided(kept);
  }
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  // The page's own writes in the panel: the entries behind it follow at once.
  const seenWrites = useRef(writeSeq);
  useEffect(() => {
    if (writeSeq === seenWrites.current) return;
    seenWrites.current = writeSeq;
    request();
  }, [writeSeq, request]);

  // The workflow of every board with an entry in `Waiting on me`: read when the page holds none
  // and none is being read; a failed read is tried again with the next answer.
  useEffect(() => {
    for (const key of decisionBoards(answer)) {
      if (workflows.get(key).workflow === null && !workflows.reading(key)) void workflows.read(key);
    }
  }, [answer, workflows]);

  // A confirmation applies to the card as it was, under the rules it was asked under: when the
  // newest answer or the board's workflow says otherwise, it closes and nothing is sent.
  const [voided, setVoided] = useState<{ seq: number; board: string; id: string } | null>(null);
  if (
    asked !== null &&
    !(
      askedStillHolds(asked, answer) &&
      (workflowEntries[asked.board]?.workflow ?? null) === asked.workflow
    )
  ) {
    setAsked(null);
    setVoided({ seq: (voided?.seq ?? 0) + 1, board: asked.board, id: asked.id });
  }
  const voidedSeen = useRef(0);
  useEffect(() => {
    if (voided === null || voided.seq <= voidedSeen.current) return;
    voidedSeen.current = voided.seq;
    // The confirmation is gone: the focus it held fell to the page, and goes to the card.
    const active = document.activeElement;
    if (active === null || active === document.body) focusEntryOrHeading(voided.board, voided.id);
    notify(
      `${voided.id} changed while you were deciding, so the move was not sent. Check where it is now and try again.`,
      voided.id,
    );
  }, [voided, notify]);

  // The element that holds the keyboard focus on the page, with the entry and group it is in. The
  // page moves the focus only when an answer removed that element while it had the focus: never
  // when the focus was elsewhere or on the page itself (a click on empty space lets it go).
  const focused = useRef<{
    element: HTMLElement;
    entry: { board: string; id: string; key: string; group: OverviewGroupId } | null;
  } | null>(null);
  const pageRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const onFocus = (event: FocusEvent) => {
      const target = event.target;
      focused.current = null;
      if (!(target instanceof HTMLElement) || pageRef.current?.contains(target) !== true) return;
      const item = target.closest<HTMLElement>("[data-entry]");
      const key = item?.dataset["entry"];
      const group = target.closest<HTMLElement>("[data-group]")?.dataset["group"];
      const slash = key?.indexOf("/") ?? -1;
      focused.current = {
        element: target,
        entry:
          key === undefined || slash < 0 || group === undefined
            ? null
            : {
                board: key.slice(0, slash),
                id: key.slice(slash + 1),
                key,
                group: group as OverviewGroupId,
              },
      };
    };
    const onBlur = (event: FocusEvent) => {
      const target = event.target;
      // Let go by the user (still on the page, focus now on nothing): forget it.
      setTimeout(() => {
        if (
          focused.current?.element === target &&
          target instanceof HTMLElement &&
          target.isConnected &&
          document.activeElement !== target
        ) {
          focused.current = null;
        }
      }, 0);
    };
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
    return () => {
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onBlur);
    };
  }, []);
  /** The card whose panel just closed, until an answer has been drawn after it. */
  const returnTo = useRef<{ board: string; id: string } | null>(null);
  const previousAnswer = useRef(answer);
  useLayoutEffect(() => {
    const before = previousAnswer.current;
    previousAnswer.current = answer;
    const last = focused.current;
    const active = document.activeElement;
    const back = returnTo.current;
    if (before !== answer) returnTo.current = null;
    if (last === null || last.element.isConnected) return;
    if (active !== null && active !== document.body) return;
    focused.current = null;
    if (last.entry === null) {
      // `Retry`, gone with the message once an answer is shown.
      document.querySelector<HTMLElement>(HEADING)?.focus();
      return;
    }
    // The panel's own rule: to where its card now is, or to the page's heading.
    if (back !== null && back.board === last.entry.board && back.id === last.entry.id) {
      focusEntryOrHeading(back.board, back.id);
      return;
    }
    const target = focusAfterRemoval(before, answer, last.entry.group, last.entry.key);
    const group = document.querySelector(`[data-group="${target.group}"]`);
    const element =
      target.kind === "entry"
        ? group?.querySelector<HTMLElement>(
            `[data-entry="${target.key.replace(/["\\]/g, "\\$&")}"]`,
          )
        : group?.querySelector<HTMLElement>("h2");
    (element ?? document.querySelector<HTMLElement>(HEADING))?.focus();
  }, [answer, status]);

  // Closing the panel gives the focus to the card's first entry, or to the heading.
  const panelBefore = useRef(panelFor);
  useEffect(() => {
    const before = panelBefore.current;
    panelBefore.current = panelFor;
    if (before === null || panelFor !== null) return;
    if (goneBoards.has(before.board)) {
      // The panel closed because its board was deleted: the entry went away, so the focus
      // follows the rule for an entry that went away, from where the card's entry was.
      const was = read?.groups
        .flatMap((group) => group.entries.map((entry) => ({ group: group.group, entry })))
        .find(({ entry }) => entry.card.board === before.board && entry.card.id === before.id);
      if (was === undefined) {
        document.querySelector<HTMLElement>(HEADING)?.focus();
        return;
      }
      const target = focusAfterRemoval(read, answer, was.group, entryKey(before.board, before.id));
      const group = document.querySelector(`[data-group="${target.group}"]`);
      const element =
        target.kind === "entry"
          ? group?.querySelector<HTMLElement>(
              `[data-entry="${target.key.replace(/["\\]/g, "\\$&")}"]`,
            )
          : group?.querySelector<HTMLElement>("h2");
      (element ?? document.querySelector<HTMLElement>(HEADING))?.focus();
      return;
    }
    returnTo.current = before;
    focusEntryOrHeading(before.board, before.id);
  }, [panelFor, goneBoards, read, answer]);

  /** The entry still shows the card as it was before a decision on it succeeded. */
  const awaitsList = (entry: OverviewEntry): boolean => {
    const was = decided[entryKey(entry.card.board, entry.card.id)];
    return (
      was !== undefined && was.revision === entry.card.revision && was.lane === entry.card.lane
    );
  };

  const start = (entry: OverviewEntry, to: LaneSlug, workflow: Workflow) => {
    const { card } = entry;
    const key = entryKey(card.board, card.id);
    if (locked || pending[key] === true || awaitsList(entry)) return;
    setPending((current) => ({ ...current, [key]: true }));
    void client.moveCard(card.board, card.id, to, card.revision).then((result) => {
      if (!alive.current) return;
      setPending((current) => {
        const next = { ...current };
        delete next[key];
        return next;
      });
      const outcome = moveOutcome(card.id, result, addressAdvice);
      if (outcome.ok) {
        setDecided((current) => ({
          ...current,
          [key]: { revision: card.revision, lane: card.lane },
        }));
        const name = workflow.lanes.find((lane) => lane.slug === to)?.name ?? to;
        announce(movedText(card.id, name));
        request();
        return;
      }
      notify(outcome.notice, card.id);
      if (outcome.rereadCards) request();
      if (outcome.rereadWorkflow) void workflows.read(card.board);
    });
  };

  const decide = (entry: OverviewEntry, to: LaneSlug, button: HTMLElement) => {
    const { card } = entry;
    const workflow = workflows.get(card.board).workflow;
    if (workflow === null || locked) return;
    if (!moveTargets(workflow, card.lane, card.previous_lane).includes(to)) return;
    if (asksFirst(workflow, card.lane)) {
      const ask = (lanes?: WaitingIndex[string]) => {
        setAsked({
          board: card.board,
          id: card.id,
          from: card.lane,
          to,
          revision: card.revision,
          workflow,
          button,
          ...(lanes === undefined ? {} : { lanes }),
        });
      };
      // Its Blocked sentence needs where the card's dependencies are: when the page does not hold
      // that board's cards yet, it reads them before it asks, so the sentence is right.
      if (card.depends_on.length === 0 || cardLanes[card.board] !== undefined) {
        ask();
        return;
      }
      void client.listCards(card.board).then((result) => {
        if (!alive.current) return;
        ask(
          result.ok
            ? Object.fromEntries(
                result.value.map((item) => [
                  item.id,
                  { lane: item.lane, revision: item.revision, stamp: 0 },
                ]),
              )
            : undefined,
        );
      });
      return;
    }
    start(entry, to, workflow);
  };

  let confirm = null;
  if (asked !== null) {
    const entry = answer?.groups
      .find((group) => group.group === "waiting-on-me")
      ?.entries.find((item) => item.card.board === asked.board && item.card.id === asked.id);
    const from = asked.workflow.lanes.find((lane) => lane.slug === asked.from);
    const to = asked.workflow.lanes.find((lane) => lane.slug === asked.to);
    if (entry !== undefined && from !== undefined && to !== undefined) {
      const waits = waitsOnOf(entry.card, asked.workflow, cardLanes[asked.board] ?? asked.lanes);
      const back = () => {
        if (asked.button.isConnected && !asked.button.hasAttribute("disabled")) {
          asked.button.focus();
        } else {
          focusEntryOrHeading(asked.board, asked.id);
        }
      };
      confirm = (
        <GateConfirm
          card={entry.card}
          from={from}
          to={to}
          waitsOn={waits.on}
          mayWait={waits.unknown}
          nameOf={(slug) => asked.workflow.lanes.find((lane) => lane.slug === slug)?.name ?? slug}
          locked={locked}
          anchor={entrySelector(asked.board, asked.id)}
          onConfirm={() => {
            if (locked) return;
            setAsked(null);
            start(entry, asked.to, asked.workflow);
            focusEntryOrHeading(asked.board, asked.id);
          }}
          onCancel={() => {
            setAsked(null);
            back();
          }}
        />
      );
    }
  }

  const failureMessage =
    failure === null ? null : failure.kind === "unreachable" ? (
      "Could not reach the Kaban server."
    ) : (
      <>
        The server refused to give the overview:{" "}
        {failure.error !== ""
          ? failure.error
          : `the server answered ${"status" in failure ? String(failure.status) : "409"}`}
        {failure.kind === "address" ? ` ${addressAdvice()}` : ""}
      </>
    );

  return (
    <main className="overview-page" ref={pageRef} aria-labelledby="overview-heading">
      <h1 id="overview-heading" tabIndex={-1} data-overview-heading="">
        Overview
      </h1>
      {missingBoard !== null ? (
        <p className="ov-message">
          Board <bdi>{missingBoard}</bdi> not found
        </p>
      ) : null}
      {status === "loading" && answer === null ? <p className="ov-message">Loading…</p> : null}
      {status !== "shown" && failureMessage !== null ? (
        <div className="ov-message ov-failure">
          <p>{failureMessage}</p>
          <button type="button" className="btn primary" onClick={request}>
            Retry
          </button>
        </div>
      ) : null}
      {answer !== null ? (
        <div className="ov-groups">
          {answer.groups.map((group) => {
            const nameId = `ov-group-${group.group}`;
            const more = group.count - group.entries.length;
            return (
              <section
                key={group.group}
                className="ov-group"
                aria-labelledby={nameId}
                data-group={group.group}
              >
                <h2 tabIndex={-1}>
                  <span id={nameId}>{GROUP_NAMES[group.group]}</span>{" "}
                  <span className="cnt">{group.count}</span>
                </h2>
                {group.count === 0 ? (
                  <p className="ov-empty">Nothing here</p>
                ) : (
                  <ul className="ov-list">
                    {group.entries.map((entry) => {
                      const { card } = entry;
                      const key = entryKey(card.board, card.id);
                      return (
                        <Entry
                          key={key}
                          group={group.group}
                          entry={entry}
                          now={now}
                          isOpen={panelFor?.board === card.board && panelFor.id === card.id}
                          onOpen={() => {
                            onOpenCard(card.board, card.id);
                          }}
                        >
                          {group.group === "waiting-on-me" ? (
                            <Decisions
                              entry={entry}
                              workflow={workflowEntries[card.board]?.workflow ?? null}
                              disabled={locked || pending[key] === true || awaitsList(entry)}
                              onDecide={(to, button) => {
                                decide(entry, to, button);
                              }}
                            />
                          ) : null}
                        </Entry>
                      );
                    })}
                  </ul>
                )}
                {more > 0 ? <p className="ov-more">{`${String(more)} more not shown`}</p> : null}
              </section>
            );
          })}
        </div>
      ) : null}
      {confirm}
    </main>
  );
}
