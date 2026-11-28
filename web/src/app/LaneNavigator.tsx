import { LANES } from "../lanes";
import type { LaneSlug } from "../lanes";

export interface NavigatorCounts {
  /** Count shown per lane: Archive reads `<recent>/<total>`, Implement is the total. */
  text: Record<LaneSlug, string>;
  /** The number of blocked cards in Implement. */
  blocked: number;
}

/** A compact jump list with counts, shown only while part of the board is off screen. */
export function LaneNavigator({
  counts,
  onGo,
}: {
  counts: NavigatorCounts;
  onGo: (lane: LaneSlug) => void;
}) {
  return (
    <nav className="overview" aria-label="Jump to lane">
      <span className="navl">Jump to</span>
      {LANES.map((lane) => {
        const text = counts.text[lane.slug];
        const empty = text === "0" || text === "0/0";
        const extra =
          lane.slug === "implement" && counts.blocked > 0
            ? `, ${String(counts.blocked)} blocked`
            : "";
        return (
          <button
            key={lane.slug}
            type="button"
            className={[
              "ov",
              lane.kind === "gate" || lane.kind === "ask" ? lane.kind : "",
              empty ? "zero" : "",
            ]
              .filter((name) => name !== "")
              .join(" ")}
            aria-label={`${lane.name} ${text}${extra}`}
            data-go={lane.slug}
            onClick={() => {
              onGo(lane.slug);
            }}
          >
            <span className="nm">{lane.short}</span>
            <span className="n">{text}</span>
          </button>
        );
      })}
    </nav>
  );
}
