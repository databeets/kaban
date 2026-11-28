import { useEffect, useRef } from "react";
import type { KeyboardEvent } from "react";
import type { LaneSlug } from "../workflow/types";

/**
 * The list of the lanes the workflow lets the card be moved to, by name and in the workflow's
 * order, operated with the keyboard. When the list becomes empty (the workflow changed under an
 * open menu), the menu closes.
 */
export function MoveMenu({
  cardId,
  lanes,
  onChoose,
  onClose,
}: {
  cardId: string;
  lanes: readonly { slug: LaneSlug; name: string }[];
  onChoose: (lane: LaneSlug) => void;
  onClose: () => void;
}) {
  const menu = useRef<HTMLUListElement>(null);
  const empty = lanes.length === 0;

  useEffect(() => {
    menu.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
  }, []);
  useEffect(() => {
    if (empty) onClose();
  }, [empty, onClose]);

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

  if (empty) return null;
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
