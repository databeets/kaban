import type { LaneSlug } from "../lanes";
import { laneName } from "../lanes";
import { Icon } from "../ui/Icon";
import { idNumber } from "./format";

/** A dependency of a card outside the Blocked section: open (with its lane) or done. */
export function DependencyRef({
  id,
  done,
  lane,
  unreadable = false,
  full,
  onJump,
}: {
  id: string;
  done: boolean;
  lane: LaneSlug | null;
  /** The entry is not a card id: nothing to look up or jump to. */
  unreadable?: boolean;
  /** Show the whole id (Comfortable) instead of its number. */
  full: boolean;
  onJump: (id: string) => void;
}) {
  if (unreadable) {
    return (
      <span className="m dep unreadable" title="This dependency cannot be read">
        <Icon name="dep" />
        unreadable dependency
      </span>
    );
  }
  const where = lane === null ? "not on this board" : `in ${laneName(lane)}`;
  const label = done ? `${id}, dependency done` : `${id}, dependency open, ${where}`;
  return (
    <button
      type="button"
      className={done ? "m dep done" : "m dep"}
      aria-label={label}
      title={label}
      data-dep={id}
      onClick={() => {
        onJump(id);
      }}
    >
      <Icon name={done ? "check" : "dep"} />
      {full ? id : idNumber(id)}
    </button>
  );
}

function kindOf(lane: LaneSlug): string {
  if (lane === "approve" || lane === "verify") return "gate";
  if (lane === "needs-input") return "ask";
  if (lane === "archive") return "done";
  return "plain";
}

/** A card that still blocks a card in Implement, with the lane it is in now. */
export function BlockerChip({
  id,
  lane,
  unreadable = false,
  onJump,
}: {
  id: string;
  lane: LaneSlug | null;
  unreadable?: boolean;
  onJump: (id: string) => void;
}) {
  if (unreadable) {
    return (
      <span className="bk unreadable" title="This dependency cannot be read">
        <span className="ln k-plain">unreadable dependency</span>
      </span>
    );
  }
  const where = lane === null ? "unknown lane" : laneName(lane);
  return (
    <button
      type="button"
      className="bk"
      aria-label={`Blocked by ${id}, now in ${where}`}
      title={`Blocked by ${id}, now in ${where}`}
      data-blocker={id}
      onClick={() => {
        onJump(id);
      }}
    >
      <span className="mono">{idNumber(id)}</span>
      <span className={`ln k-${lane === null ? "plain" : kindOf(lane)}`}>{where}</span>
    </button>
  );
}
