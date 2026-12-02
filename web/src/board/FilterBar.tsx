import { useEffect, useRef } from "react";
import type { KeyboardEvent } from "react";
import type { Card } from "../api/types";
import type { BoardViewMode } from "../app/storage";
import { Icon } from "../ui/Icon";
import type { LaneSlug } from "../workflow/types";
import type { BoardView } from "./derive";

export interface BoardFilter {
  query: string;
  running: boolean;
  blocked: boolean;
  attention: boolean;
  repo: string;
}

export const EMPTY_FILTER: BoardFilter = {
  query: "",
  running: false,
  blocked: false,
  attention: false,
  repo: "",
};

/** True when any text query, toggle chip, or repo filter is active. */
export function isFilterActive(filter: BoardFilter): boolean {
  return (
    filter.query.trim() !== "" ||
    filter.running ||
    filter.blocked ||
    filter.attention ||
    filter.repo !== ""
  );
}

/** Whether a card satisfies the current search query and filter chips. */
export function matchesBoardFilter(
  card: Card,
  filter: BoardFilter,
  isBlocked: (card: Card) => boolean,
): boolean {
  const query = filter.query.trim().toLowerCase();
  if (query !== "") {
    const fields = [card.id, card.title, card.repo, card.goal, card.change, card.external_ref];
    const matched = fields.some((value) => value !== null && value.toLowerCase().includes(query));
    if (!matched) return false;
  }
  if (filter.running) {
    const state = card.run?.state;
    if (state !== "claimed" && state !== "running") return false;
  }
  if (filter.blocked && !isBlocked(card)) {
    return false;
  }
  if (filter.attention) {
    const hasQuestion = (card.open_questions?.length ?? 0) > 0;
    const state = card.run?.state;
    const stuck = card.eta_status === "stuck";
    if (!hasQuestion && state !== "failed" && state !== "needs-input" && !stuck) return false;
  }
  if (filter.repo !== "" && card.repo !== filter.repo) {
    return false;
  }
  return true;
}

/**
 * Returns a view whose visible card lists are filtered while lookups (`cardOf`, `laneOf`,
 * `blockersOf`, `allowedOf`, etc.) keep seeing the full board. Returns `view` unchanged when no
 * filter is active.
 */
export function filterBoardView(view: BoardView, filter: BoardFilter): BoardView {
  if (!isFilterActive(filter)) return view;
  const isBlocked = (card: Card) => view.blockersOf(card).length > 0;
  const match = (card: Card) => matchesBoardFilter(card, filter, isBlocked);

  const filterRecord = (record: Record<LaneSlug, Card[]>): Record<LaneSlug, Card[]> => {
    const next: Record<LaneSlug, Card[]> = {};
    for (const [slug, list] of Object.entries(record)) {
      next[slug] = list.filter(match);
    }
    return next;
  };

  return {
    ...view,
    lanes: filterRecord(view.lanes),
    work: filterRecord(view.work),
    blocked: filterRecord(view.blocked),
    recent: filterRecord(view.recent),
    older: filterRecord(view.older),
  };
}

function isTextField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLSelectElement ||
    target instanceof HTMLTextAreaElement ||
    target.isContentEditable
  );
}

/** Instant client-side search and quick filter bar shown above the board's lanes. */
export function FilterBar({
  filter,
  repos,
  shownCount,
  totalCount,
  onChange,
  onClear,
  viewMode,
  onViewModeChange,
}: {
  filter: BoardFilter;
  repos: readonly string[];
  shownCount: number;
  totalCount: number;
  onChange: (next: BoardFilter) => void;
  onClear: () => void;
  viewMode?: BoardViewMode;
  onViewModeChange?: (mode: BoardViewMode) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const active = isFilterActive(filter);

  // `/` focuses the search input unless typing in a field or a dialog/menu is open.
  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "/") return;
      if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
      if (isTextField(event.target)) return;
      if (document.querySelector('dialog[open], [role="dialog"], .move-menu') !== null) return;
      const input = inputRef.current;
      if (input === null || input.closest("[inert]") !== null) return;
      event.preventDefault();
      input.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const onSearchKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    if (filter.query !== "") {
      onChange({ ...filter, query: "" });
    } else {
      inputRef.current?.blur();
    }
  };

  const repoOptions =
    filter.repo !== "" && !repos.includes(filter.repo) ? [filter.repo, ...repos] : repos;

  return (
    <div className="filter-bar" role="search" aria-label="Filter cards">
      <div className="fb-search">
        <Icon name="search" className="fb-icon" />
        <input
          ref={inputRef}
          type="search"
          className="fb-input"
          value={filter.query}
          aria-label="Search cards"
          placeholder="Search cards…"
          onChange={(event) => {
            onChange({ ...filter, query: event.target.value });
          }}
          onKeyDown={onSearchKeyDown}
        />
        {filter.query === "" ? (
          <span className="kbd fb-kbd" aria-hidden="true">
            /
          </span>
        ) : null}
      </div>
      <div className="fb-chips">
        <button
          type="button"
          className="fb-chip"
          aria-pressed={filter.running}
          onClick={() => {
            onChange({ ...filter, running: !filter.running });
          }}
        >
          Running
        </button>
        <button
          type="button"
          className="fb-chip"
          aria-pressed={filter.blocked}
          onClick={() => {
            onChange({ ...filter, blocked: !filter.blocked });
          }}
        >
          Blocked
        </button>
        <button
          type="button"
          className="fb-chip"
          aria-pressed={filter.attention}
          onClick={() => {
            onChange({ ...filter, attention: !filter.attention });
          }}
        >
          Needs attention
        </button>
        {repoOptions.length > 0 ? (
          <select
            className={filter.repo !== "" ? "fb-select active" : "fb-select"}
            aria-label="Filter by repo"
            value={filter.repo}
            onChange={(event) => {
              onChange({ ...filter, repo: event.target.value });
            }}
          >
            <option value="">All repos</option>
            {repoOptions.map((repo) => (
              <option key={repo} value={repo}>
                {repo}
              </option>
            ))}
          </select>
        ) : null}
      </div>
      {active || (viewMode !== undefined && onViewModeChange !== undefined) ? (
        <div className="fb-meta">
          {active ? (
            <>
              <span className="fb-count">{`Showing ${String(shownCount)} of ${String(totalCount)}`}</span>
              <button type="button" className="btn fb-clear" onClick={onClear}>
                Clear filters
              </button>
            </>
          ) : null}
          {viewMode !== undefined && onViewModeChange !== undefined ? (
            <div className="seg view-seg" role="group" aria-label="View mode">
              <button
                type="button"
                aria-pressed={viewMode === "board"}
                onClick={() => {
                  onViewModeChange("board");
                }}
              >
                <Icon name="board" />
                <span>Board</span>
              </button>
              <button
                type="button"
                aria-pressed={viewMode === "timeline"}
                onClick={() => {
                  onViewModeChange("timeline");
                }}
              >
                <Icon name="timeline" />
                <span>Timeline</span>
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
