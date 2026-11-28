import type { Board } from "../api/types";

export function WaitingBadge({ count }: { count: number }) {
  if (count === 0) return null;
  return (
    <span className="onyou" title={`${String(count)} waiting on you`}>
      {count}
    </span>
  );
}

/** The accessible name of a board button, with its waiting count when there is one. */
export function boardLabel(board: Board, waiting: number): string {
  const base = `${board.name} (${board.key})`;
  return waiting > 0 ? `${base}, ${String(waiting)} waiting` : base;
}

/** Up to three boards, one activation away, in key order, with the current one marked. */
export function BoardSwitcher({
  boards,
  shown,
  current,
  waiting,
  onSelect,
}: {
  boards: readonly Board[];
  shown: readonly string[];
  current: string | null;
  waiting: (key: string) => number;
  onSelect: (key: string) => void;
}) {
  return (
    <div className="btabs">
      {shown.map((key) => {
        const board = boards.find((candidate) => candidate.key === key);
        if (board === undefined) return null;
        const isCurrent = key === current;
        const count = isCurrent ? 0 : waiting(key);
        return (
          <button
            key={key}
            type="button"
            className={isCurrent ? "btab cur" : "btab"}
            aria-current={isCurrent ? "page" : undefined}
            aria-label={boardLabel(board, count)}
            title={`${board.name} (${board.key})`}
            onClick={() => {
              if (!isCurrent) onSelect(key);
            }}
          >
            <span className="btab-name">
              <bdi>{board.name}</bdi>
            </span>
            <WaitingBadge count={count} />
          </button>
        );
      })}
    </div>
  );
}
