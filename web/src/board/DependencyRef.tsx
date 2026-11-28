import type { Tone } from "../workflow/wording";
import { Icon } from "../ui/Icon";
import { idNumber } from "./format";

/** A dependency of a card outside the Blocked section: open (with its lane) or done. */
export function DependencyRef({
  id,
  done,
  laneName,
  unreadable = false,
  full,
  onJump,
}: {
  id: string;
  done: boolean;
  /** The name of the lane the dependency is in; `null` when the board does not show it. */
  laneName: string | null;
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
  const where = laneName === null ? "not on this board" : `in ${laneName}`;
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

/** A card that still blocks a card in an agent lane, with the lane it is in now. */
export function BlockerChip({
  id,
  laneName,
  tone,
  unreadable = false,
  onJump,
}: {
  id: string;
  /** The name of the lane the blocker is in; `null` when the board does not show it. */
  laneName: string | null;
  tone: Tone;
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
  const where = laneName ?? "unknown lane";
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
      <span className={`ln k-${tone}`}>
        <bdi>{where}</bdi>
      </span>
    </button>
  );
}
