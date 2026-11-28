import { useId, useState } from "react";
import type { KeyboardEvent } from "react";
import type { Card } from "../api/types";

const MAX_OPTIONS = 8;

/** Picks cards of the shown board by id or title, each at most once, shown as removable chips. */
export function DependencyPicker({
  cards,
  picked,
  onPick,
  onRemove,
  inputId,
  chipNote,
  readOnly = false,
  describedBy,
}: {
  cards: readonly Card[];
  picked: readonly string[];
  onPick: (id: string) => void;
  onRemove: (id: string) => void;
  inputId: string;
  /** A short text shown after each picked id, such as the name of its lane. */
  chipNote?: (id: string) => string | undefined;
  /** Nothing can be picked or removed (a save waits). */
  readOnly?: boolean;
  /** Ids of the elements that describe the field. */
  describedBy?: string | undefined;
}) {
  const listId = useId();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  const needle = query.trim().toLowerCase();
  const options = cards
    .filter((card) => !picked.includes(card.id))
    .filter(
      (card) =>
        needle === "" ||
        card.id.toLowerCase().includes(needle) ||
        card.title.toLowerCase().includes(needle),
    )
    .slice(0, MAX_OPTIONS);
  const current = Math.min(active, Math.max(0, options.length - 1));
  const optionId = (id: string) => `${listId}-${id}`;

  const choose = (id: string) => {
    if (readOnly) return;
    onPick(id);
    setQuery("");
    setActive(0);
    // The field keeps its focus, but the list is done: it opens again when the user types or
    // moves down the list.
    setOpen(false);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((current + 1) % Math.max(1, options.length));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((current - 1 + options.length) % Math.max(1, options.length));
    } else if (event.key === "Enter" && open && options.length > 0 && needle !== "") {
      event.preventDefault();
      const option = options[current];
      if (option !== undefined) choose(option.id);
    } else if (event.key === "Escape" && open) {
      // Closes the list only; the composer stays open.
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
    }
  };

  const activeOption = open ? options[current] : undefined;
  return (
    <div className="picker">
      {picked.length > 0 ? (
        <ul className="chips" aria-label="Picked dependencies">
          {picked.map((id) => (
            <li key={id} className="chip">
              <span className="mono">{id}</span>
              {chipNote?.(id) !== undefined ? (
                <span className="chip-note">{chipNote(id)}</span>
              ) : null}
              <button
                type="button"
                aria-label={`Remove ${id}`}
                disabled={readOnly}
                onClick={() => {
                  onRemove(id);
                }}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <input
        id={inputId}
        type="text"
        role="combobox"
        autoComplete="off"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        readOnly={readOnly}
        aria-describedby={describedBy}
        aria-activedescendant={activeOption === undefined ? undefined : optionId(activeOption.id)}
        placeholder="id or title"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => {
          setOpen(true);
        }}
        onBlur={() => {
          setOpen(false);
        }}
        onKeyDown={onKeyDown}
      />
      {open && !readOnly ? (
        <ul className="options" id={listId} role="listbox" aria-label="Matching cards">
          {options.map((card, index) => (
            <li
              key={card.id}
              id={optionId(card.id)}
              role="option"
              aria-selected={index === current}
              onMouseDown={(event) => {
                // Keep focus in the field so the list is not closed before the click lands.
                event.preventDefault();
              }}
              onClick={() => {
                choose(card.id);
              }}
            >
              <span className="mono">{card.id}</span> {card.title}
            </li>
          ))}
          {options.length === 0 ? <li className="none">No matching card</li> : null}
        </ul>
      ) : null}
    </div>
  );
}
