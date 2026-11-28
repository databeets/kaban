import type { LaneSlug } from "../workflow/types";

export interface NavigatorEntry {
  slug: LaneSlug;
  /** The lane's full name: the accessible name starts with it. */
  name: string;
  /** The shorter name shown (visual only). */
  short: string;
  /** `gate` and `ask` lanes are marked. */
  tone: "plain" | "gate" | "ask" | "done";
  /** The lane's count text: `<recent>/<total>` for a lane of kind `done`. */
  count: string;
  /** The number of blocked cards, for a lane that shows a Blocked section. */
  blocked: number;
}

/** A compact jump list with counts, shown only while part of the board is off screen. */
export function LaneNavigator({
  entries,
  onGo,
}: {
  entries: readonly NavigatorEntry[];
  onGo: (lane: LaneSlug) => void;
}) {
  return (
    <nav className="overview" aria-label="Jump to lane">
      <span className="navl">Jump to</span>
      {entries.map((entry) => {
        const empty = entry.count === "0" || entry.count === "0/0";
        const extra = entry.blocked > 0 ? `, ${String(entry.blocked)} blocked` : "";
        return (
          <button
            key={entry.slug}
            type="button"
            className={[
              "ov",
              entry.tone === "gate" || entry.tone === "ask" ? entry.tone : "",
              empty ? "zero" : "",
            ]
              .filter((name) => name !== "")
              .join(" ")}
            aria-label={`${entry.name} ${entry.count}${extra}`}
            data-go={entry.slug}
            onClick={() => {
              onGo(entry.slug);
            }}
          >
            <span className="nm">
              <bdi>{entry.short}</bdi>
            </span>
            <span className="n">{entry.count}</span>
          </button>
        );
      })}
    </nav>
  );
}
