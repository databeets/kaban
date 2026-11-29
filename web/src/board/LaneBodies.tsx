import { useState } from "react";
import type { ReactNode } from "react";
import type { Card } from "../api/types";
import type { Lane } from "../workflow/types";
import { ALWAYS_BLOCKED_SECTION, wordingFor } from "../workflow/wording";
import { Icon } from "../ui/Icon";
import { CardTile } from "./CardTile";
import { useBoardApi } from "./context";

/** What an empty lane says; the first card of a board is invited in the start lane. */
export function EmptyNote({ lane, first }: { lane: Lane; first?: boolean }) {
  const wording = wordingFor(lane);
  const [title, text] = first
    ? ["This board is empty", "Press N or use New card to add its first card. Cards land here."]
    : [wording.emptyTitle, wording.emptyHint];
  // The generic title speaks of the lane by name: the name is isolated for text direction.
  const named = !first && title === `${lane.name} is empty`;
  return (
    <div className={first === true ? "empty first" : "empty"}>
      <b>
        {named ? (
          <>
            <bdi>{lane.name}</bdi> is empty
          </>
        ) : (
          title
        )}
      </b>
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

interface BodyProps {
  lane: Lane;
  /** Shown above the cards: the composer, in the start lane. */
  top?: ReactNode;
  /** The board has no card, so its start lane invites the first one. */
  boardEmpty: boolean;
  /** A card is dragged over this lane and the workflow lets it land here. */
  target: boolean;
}

/** The body of a lane of any kind that has no section of its own. */
export function PlainBody({ lane, top, boardEmpty, target }: BodyProps) {
  const { view, filtering } = useBoardApi();
  const cards = view.lanes[lane.slug] ?? [];
  return (
    <div className="lane-b">
      {top}
      {target ? (
        <div className="slot">
          Move to <bdi>{lane.name}</bdi>
        </div>
      ) : null}
      <CardList cards={cards} inBlocked={false} />
      {cards.length === 0 ? (
        filtering ? (
          <div className="empty slim">No matching cards</div>
        ) : (
          <EmptyNote lane={lane} first={lane.slug === view.workflow.start && boardEmpty} />
        )
      ) : null}
    </div>
  );
}

/**
 * A lane of kind `agent`: its workable cards, and the Blocked section docked at the bottom. The
 * section is always there in `implement`, and in any other agent lane only while it holds a
 * blocked card or a blocked card is dragged over it.
 */
export function AgentBody({ lane, top, boardEmpty, target }: BodyProps) {
  const { view, dnd, filtering } = useBoardApi();
  const [folded, setFolded] = useState(false);
  const work = view.work[lane.slug] ?? [];
  const blocked = view.blocked[lane.slug] ?? [];
  const total = work.length + blocked.length;

  // What the dragged card would wait on, shown before it is dropped.
  const dragged = dnd.draggingId === null ? undefined : view.cardOf(dnd.draggingId);
  const draggedBlockers =
    target && dragged !== undefined && view.laneOf(dragged.id) !== lane.slug
      ? view.blockersOf(dragged)
      : [];
  const receiving = draggedBlockers.length > 0;
  // The section is there while a blocked card is on its way in, so that it can say so.
  const section = lane.slug === ALWAYS_BLOCKED_SECTION || blocked.length > 0 || receiving;

  return (
    <>
      <div className="lane-b work">
        {top}
        {target && !receiving ? (
          <div className="slot">
            Move to <bdi>{lane.name}</bdi>
          </div>
        ) : null}
        <CardList cards={work} inBlocked={false} />
        {total === 0 ? (
          filtering ? (
            <div className="empty slim">No matching cards</div>
          ) : (
            <EmptyNote lane={lane} first={lane.slug === view.workflow.start && boardEmpty} />
          )
        ) : null}
        {total > 0 && work.length === 0 ? (
          <div className="empty slim">Nothing workable: every card here waits on another card.</div>
        ) : null}
      </div>
      {section ? (
        <div
          className={[
            "blk",
            blocked.length === 0 ? "none" : "",
            folded && blocked.length > 0 ? "collapsed" : "",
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
            disabled={blocked.length === 0}
            aria-expanded={blocked.length === 0 ? undefined : !folded}
            onClick={() => {
              setFolded((value) => !value);
            }}
          >
            <Icon name="lock" />
            <span className="bn">Blocked</span>
            <span className="cnt">{blocked.length}</span>
            {blocked.length === 0 ? (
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
                  {draggedBlockers.map((blocker, at) => (
                    <span key={blocker.id}>
                      {at > 0 ? ", " : ""}
                      {blocker.id} (
                      {blocker.lane === null ? (
                        "unknown lane"
                      ) : (
                        <bdi>{view.nameOf(blocker.lane)}</bdi>
                      )}
                      )
                    </span>
                  ))}
                </span>
              </div>
            ) : null}
            <CardList cards={blocked} inBlocked />
          </div>
        </div>
      ) : null}
    </>
  );
}

/** A lane of kind `done`: cards older than a week are hidden behind a toggle. */
export function DoneBody({ lane, top, target }: BodyProps) {
  const { view, olderShown, toggleOlder, filtering } = useBoardApi();
  const recent = view.recent[lane.slug] ?? [];
  const older = view.older[lane.slug] ?? [];
  const showOlder = olderShown.has(lane.slug);
  // Every older card was updated before every recent one, so the two parts read as one list.
  const shown = showOlder ? [...recent, ...older] : recent;
  return (
    <div className="lane-b">
      {top}
      {target ? (
        <div className="slot">
          Move to <bdi>{lane.name}</bdi>
        </div>
      ) : null}
      <CardList cards={shown} inBlocked={false} />
      {shown.length === 0 ? (
        <div className="empty slim">
          {filtering && older.length === 0 ? "No matching cards" : wordingFor(lane).quiet}
        </div>
      ) : null}
      {older.length > 0 ? (
        <button
          type="button"
          className="arch-more"
          onClick={() => {
            toggleOlder(lane.slug);
          }}
        >
          {showOlder ? "Hide" : "Show"} {older.length} older than a week
          <Icon name={showOlder ? "chevronUp" : "chevron"} />
        </button>
      ) : null}
    </div>
  );
}
