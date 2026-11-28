import { useState } from "react";
import type { ReactNode } from "react";
import { compareCardIds } from "../api/ids";
import type { Card } from "../api/types";
import { laneName } from "../lanes";
import type { LaneDef } from "../lanes";
import { Icon } from "../ui/Icon";
import { CardTile } from "./CardTile";
import { useBoardApi } from "./context";

const EMPTY_TEXT: Record<string, [string, string]> = {
  inbox: ["Inbox is clear", "Signals from chat, pull requests and incidents land here."],
  propose: ["No proposals in progress", "Drag a card here to ask an agent for a proposal."],
  approve: ["Nothing to approve", "Proposals that need your yes arrive here."],
  implement: ["Nothing being built", "Approved cards move here."],
  verify: ["Nothing to verify", "Built work waits here for your check."],
  "needs-input": ["No agent is waiting on you", "Questions from agents park their card here."],
  archive: ["Archive is empty", "Finished cards end up here."],
};

function EmptyNote({ slug, first }: { slug: string; first?: boolean }) {
  const [title, text] = first
    ? ["This board is empty", "Press N or use New card to add its first card. Cards land here."]
    : (EMPTY_TEXT[slug] ?? ["Empty", ""]);
  return (
    <div className={first === true ? "empty first" : "empty"}>
      <b>{title}</b>
      {text}
    </div>
  );
}

function CardList({ cards, inBlocked }: { cards: Card[]; inBlocked: boolean }) {
  return (
    <ul className="cards">
      {cards.map((card) => (
        <CardTile key={card.id} card={card} inBlocked={inBlocked} />
      ))}
    </ul>
  );
}

/** A lane other than Implement and Archive. */
export function Lane({
  def,
  cards,
  boardEmpty,
  top,
}: {
  def: LaneDef;
  cards: Card[];
  boardEmpty: boolean;
  /** Shown above the cards: the composer, in Inbox. */
  top?: ReactNode;
}) {
  const { dnd } = useBoardApi();
  const target = dnd.draggingId !== null && dnd.overLane === def.slug;
  const classes = ["lane", def.kind === "plain" ? "" : def.kind, target ? "is-target" : ""]
    .filter((name) => name !== "")
    .join(" ");
  return (
    <div
      className={classes}
      role="group"
      aria-label={def.name}
      data-lane={def.slug}
      {...dnd.laneProps(def.slug)}
    >
      <div className="lane-h">
        <h2 className="nm">{def.name}</h2>
        <span className="cnt">{cards.length}</span>
        {def.tag !== undefined ? <span className="tag">{def.tag}</span> : null}
      </div>
      <div className="lane-sub">{def.sub}</div>
      <div className="lane-b">
        {top}
        {target ? <div className="slot">Move to {def.name}</div> : null}
        <CardList cards={cards} inBlocked={false} />
        {cards.length === 0 ? (
          <EmptyNote slug={def.slug} first={def.slug === "inbox" && boardEmpty} />
        ) : null}
      </div>
    </div>
  );
}

/** Implement: its workable cards, and the Blocked section docked at the bottom. */
export function ImplementLane({ def }: { def: LaneDef }) {
  const { view, dnd } = useBoardApi();
  const [folded, setFolded] = useState(false);
  const total = view.lanes.implement.length;
  const blockedCount = view.blocked.length;
  const target = dnd.draggingId !== null && dnd.overLane === "implement";

  // What the dragged card would wait on, shown before it is dropped.
  const dragged = dnd.draggingId === null ? undefined : view.cardOf(dnd.draggingId);
  const draggedBlockers =
    target && dragged !== undefined && view.laneOf(dragged.id) !== "implement"
      ? view.blockersOf(dragged)
      : [];

  const classes = ["lane", target ? "is-target" : "", view.work.length === 0 ? "work-empty" : ""]
    .filter((name) => name !== "")
    .join(" ");
  const receiving = draggedBlockers.length > 0;
  return (
    <div
      className={classes}
      role="group"
      aria-label={def.name}
      data-lane={def.slug}
      {...dnd.laneProps(def.slug)}
    >
      <div className="lane-h">
        <h2 className="nm">{def.name}</h2>
        <span className="cnt">{total}</span>
        {blockedCount > 0 ? (
          <span
            className="bpill"
            title={`${String(blockedCount)} of ${String(total)} cards wait on other cards`}
          >
            <Icon name="lock" />
            {blockedCount} blocked
          </span>
        ) : null}
      </div>
      <div className="lane-sub">{def.sub}</div>
      <div className="lane-b work">
        {target && !receiving ? <div className="slot">Move to Implement</div> : null}
        <CardList cards={view.work} inBlocked={false} />
        {total === 0 ? <EmptyNote slug="implement" /> : null}
        {total > 0 && view.work.length === 0 ? (
          <div className="empty slim">Nothing workable: every card here waits on another card.</div>
        ) : null}
      </div>
      <div
        className={[
          "blk",
          blockedCount === 0 ? "none" : "",
          folded && blockedCount > 0 ? "collapsed" : "",
          receiving ? "receiving" : "",
        ]
          .filter((name) => name !== "")
          .join(" ")}
        role="group"
        aria-label="Blocked"
      >
        <button
          type="button"
          className="blk-h"
          disabled={blockedCount === 0}
          aria-expanded={blockedCount === 0 ? undefined : !folded}
          onClick={() => {
            setFolded((value) => !value);
          }}
        >
          <Icon name="lock" />
          <span className="bn">Blocked</span>
          <span className="cnt">{blockedCount}</span>
          {blockedCount === 0 ? (
            <span className="bx">none</span>
          ) : (
            <Icon name="chevron" className="chev" />
          )}
        </button>
        <div className="lane-b blk-b">
          {receiving ? (
            <div className="slot to-blk">
              <Icon name="lock" />
              <span>
                Lands in Blocked: waits on{" "}
                {draggedBlockers
                  .map(
                    (blocker) =>
                      `${blocker.id} (${blocker.lane === null ? "unknown lane" : laneName(blocker.lane)})`,
                  )
                  .join(", ")}
              </span>
            </div>
          ) : null}
          <CardList cards={view.blocked} inBlocked />
        </div>
      </div>
    </div>
  );
}

/** Archive: a thin rail that opens; cards older than a week are hidden behind a toggle. */
export function ArchiveRail({
  def,
  open,
  onOpen,
  onClose,
  showOlder,
  onToggleOlder,
}: {
  def: LaneDef;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  showOlder: boolean;
  onToggleOlder: () => void;
}) {
  const { view, dnd } = useBoardApi();
  const recent = view.archiveRecent;
  const older = view.archiveOlder;
  const total = recent.length + older.length;
  const count = `${String(recent.length)}/${String(total)}`;
  const target = dnd.draggingId !== null && dnd.overLane === "archive";
  const shown = showOlder
    ? [...recent, ...older].sort((a, b) => compareCardIds(a.id, b.id))
    : recent;

  return (
    <div
      className={["lane", "archive", open ? "" : "collapsed", target ? "is-target" : ""]
        .filter((name) => name !== "")
        .join(" ")}
      role="group"
      aria-label={def.name}
      data-lane={def.slug}
      {...dnd.laneProps(def.slug)}
    >
      {open ? (
        <>
          <div className="lane-h">
            <h2 className="nm">{def.name}</h2>
            <span className="cnt">{count}</span>
            <span className="sp" />
            <button
              type="button"
              className="collapse-btn"
              aria-label="Close Archive"
              title="Close Archive"
              onClick={onClose}
            >
              Close
            </button>
          </div>
          <div className="lane-sub">{def.sub}</div>
          <div className="lane-b">
            {target ? <div className="slot">Move to Archive</div> : null}
            <CardList cards={shown} inBlocked={false} />
            {shown.length === 0 ? (
              <div className="empty slim">Nothing archived in the last 7 days.</div>
            ) : null}
            {older.length > 0 ? (
              <button type="button" className="arch-more" onClick={onToggleOlder}>
                {showOlder ? "Hide" : "Show"} {older.length} older than a week
                <Icon name={showOlder ? "chevronUp" : "chevron"} />
              </button>
            ) : null}
          </div>
        </>
      ) : (
        <button
          type="button"
          className="rail"
          aria-label={`Open Archive, ${count}`}
          title="Open Archive"
          onClick={onOpen}
        >
          <Icon name="chevronRight" />
          <span className="v">{def.name}</span>
          <span className="cnt">{count}</span>
        </button>
      )}
    </div>
  );
}
