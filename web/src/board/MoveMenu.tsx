import { useEffect, useRef } from "react";
import type { KeyboardEvent } from "react";
import { LANES } from "../lanes";
import type { LaneSlug } from "../lanes";

/** The list of the six other lanes a card can be moved to, operated with the keyboard. */
export function MoveMenu({
  cardId,
  current,
  onChoose,
  onClose,
}: {
  cardId: string;
  current: LaneSlug;
  onChoose: (lane: LaneSlug) => void;
  onClose: () => void;
}) {
  const menu = useRef<HTMLUListElement>(null);
  const lanes = LANES.filter((lane) => lane.slug !== current);

  useEffect(() => {
    menu.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLUListElement>) => {
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>("[role=menuitem]"));
    const at = items.indexOf(document.activeElement as HTMLElement);
    let target: HTMLElement | undefined;
    if (event.key === "ArrowDown") target = items[(at + 1) % items.length];
    else if (event.key === "ArrowUp") target = items[(at - 1 + items.length) % items.length];
    else if (event.key === "Home") target = items[0];
    else if (event.key === "End") target = items[items.length - 1];
    else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose();
      return;
    } else if (event.key === "Tab") {
      onClose();
      return;
    }
    if (target !== undefined) {
      event.preventDefault();
      target.focus();
    }
  };

  return (
    <ul
      ref={menu}
      className="move-menu"
      role="menu"
      aria-label={`Move ${cardId} to`}
      onKeyDown={onKeyDown}
    >
      {lanes.map((lane) => (
        <li key={lane.slug} role="none">
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            onClick={() => {
              onChoose(lane.slug);
            }}
          >
            {lane.name}
          </button>
        </li>
      ))}
    </ul>
  );
}
