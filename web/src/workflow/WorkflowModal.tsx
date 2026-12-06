import { useEffect, useId, useRef } from "react";
import type { KeyboardEvent } from "react";
import type { LaneAging, LaneOutcomes, LaneSlug, Workflow } from "./types";

const OUTCOME_KEYS: readonly (keyof LaneOutcomes)[] = ["done", "needs-input", "failed"];

/** The focusable controls inside the dialog, in order, for keeping Tab within it. */
function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(
    root.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  );
}

function formatEndpoint(value: string, laneNames: ReadonlyMap<LaneSlug, string>): string {
  if (value === "*") return "Any lane (*)";
  if (value === "@previous") return "Previous lane (@previous)";
  const name = laneNames.get(value);
  return name !== undefined && name !== value ? `${name} (${value})` : value;
}

function formatAging(aging: LaneAging | undefined): string {
  if (aging === undefined) return "—";
  const parts: string[] = [];
  if (aging.stuck_after !== null) parts.push(`lane ${aging.stuck_after}`);
  if (aging.run_stuck_after !== null) parts.push(`run ${aging.run_stuck_after}`);
  return parts.length > 0 ? parts.join(", ") : "—";
}

/**
 * Read-only modal dialog showing a board's workflow: lanes (order, slug, kind, display, skill,
 * runner, aging), allowed transitions, and configured agent outcomes.
 */
export function WorkflowModal({
  boardName,
  workflow,
  onClose,
}: {
  boardName: string;
  workflow: Workflow;
  onClose: () => void;
}) {
  const ids = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const before = document.activeElement;
    closeButton.current?.focus();
    return () => {
      if (before instanceof HTMLElement && before.isConnected) before.focus();
    };
  }, []);

  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
  });
  useEffect(() => {
    const onEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("dialog.token-dialog") !== null) return;
      event.preventDefault();
      closeRef.current();
    };
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("keydown", onEscape);
    };
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLDialogElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== "Tab" || dialog.current === null) return;
    const controls = focusables(dialog.current);
    const first = controls[0];
    const last = controls.at(-1);
    if (first === undefined || last === undefined) return;
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const laneNames = new Map<LaneSlug, string>(workflow.lanes.map((lane) => [lane.slug, lane.name]));
  const hasAging = workflow.aging !== undefined && Object.keys(workflow.aging).length > 0;
  const skillRouteEntries = workflow.lanes.flatMap((lane) => {
    const routes = lane.skills_by_type;
    if (routes === undefined || routes === null) return [];
    const entries = Object.entries(routes);
    return entries.length > 0 ? [[lane.slug, entries] as const] : [];
  });
  const outcomeEntries: [LaneSlug, LaneOutcomes][] = [];
  if (workflow.outcomes !== undefined) {
    const seen = new Set<string>();
    for (const lane of workflow.lanes) {
      const entry = workflow.outcomes[lane.slug];
      if (entry !== undefined) {
        outcomeEntries.push([lane.slug, entry]);
        seen.add(lane.slug);
      }
    }
    for (const [slug, entry] of Object.entries(workflow.outcomes)) {
      if (!seen.has(slug)) outcomeEntries.push([slug, entry]);
    }
  }

  const titleId = `${ids}-title`;
  return (
    <>
      <div className="wf-wrap" onClick={onClose} />
      <dialog
        ref={dialog}
        open
        className="workflow-dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={onKeyDown}
      >
        <header className="wf-head">
          <div className="wf-head-text">
            <h2 id={titleId} className="wf-title">
              Workflow · <bdi>{boardName}</bdi>
            </h2>
            <p className="wf-sub">
              Start lane: <span className="mono">{workflow.start}</span>
            </p>
          </div>
          <button ref={closeButton} type="button" className="btn" onClick={onClose}>
            Close
          </button>
        </header>
        <div className="wf-body">
          <section className="wf-sec" aria-labelledby={`${ids}-lanes`}>
            <h3 id={`${ids}-lanes`}>Lanes</h3>
            <div className="wf-table-wrap">
              <table className="wf-table">
                <thead>
                  <tr>
                    <th scope="col">Lane</th>
                    <th scope="col">Slug</th>
                    <th scope="col">Kind</th>
                    <th scope="col">Display</th>
                    <th scope="col">Skill</th>
                    <th scope="col">Runner</th>
                    {hasAging ? <th scope="col">Aging</th> : null}
                  </tr>
                </thead>
                <tbody>
                  {workflow.lanes.map((lane) => (
                    <tr key={lane.slug}>
                      <td className="wf-lane-name">
                        <bdi>{lane.name}</bdi>
                        {lane.slug === workflow.start ? (
                          <span className="wf-start">start</span>
                        ) : null}
                      </td>
                      <td className="mono">{lane.slug}</td>
                      <td>
                        <span className={`wf-kind wf-kind-${lane.kind}`}>{lane.kind}</span>
                      </td>
                      <td>{lane.display}</td>
                      <td className="mono">
                        {lane.skill !== undefined && lane.skill !== null ? (
                          <bdi>{lane.skill}</bdi>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="mono">
                        {lane.runner !== undefined && lane.runner !== null ? (
                          <bdi>{lane.runner}</bdi>
                        ) : (
                          "—"
                        )}
                      </td>
                      {hasAging ? (
                        <td className="mono">{formatAging(workflow.aging?.[lane.slug])}</td>
                      ) : null}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="wf-sec" aria-labelledby={`${ids}-transitions`}>
            <h3 id={`${ids}-transitions`}>Allowed transitions</h3>
            {workflow.transitions.length === 0 ? (
              <p className="wf-empty">No transitions configured.</p>
            ) : (
              <ul className="wf-list">
                {workflow.transitions.map((transition, index) => (
                  <li
                    key={`${transition.from}-${transition.to}-${String(index)}`}
                    className="wf-tr"
                  >
                    <span className="wf-route">
                      <span className="mono">{formatEndpoint(transition.from, laneNames)}</span>
                      <span className="wf-arrow" aria-hidden="true">
                        →
                      </span>
                      <span className="mono">{formatEndpoint(transition.to, laneNames)}</span>
                    </span>
                    <span className="wf-by">
                      {transition.by.map((actor) => (
                        <span key={actor} className="wf-actor">
                          {actor}
                        </span>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {outcomeEntries.length > 0 ? (
            <section className="wf-sec" aria-labelledby={`${ids}-outcomes`}>
              <h3 id={`${ids}-outcomes`}>Agent outcomes</h3>
              <ul className="wf-list">
                {outcomeEntries.map(([slug, outcome]) => {
                  const pairs = OUTCOME_KEYS.flatMap((key) => {
                    const target = outcome[key];
                    return target !== null ? [[key, target] as const] : [];
                  });
                  return (
                    <li key={slug} className="wf-outcome">
                      <span className="mono wf-outcome-lane">{slug}</span>
                      <span className="wf-outcome-map">
                        {pairs.map(([key, target], at) => (
                          <span key={key} className="wf-outcome-pair">
                            {at > 0 ? ", " : ""}
                            <span className="wf-outcome-key">{key}</span>
                            {" → "}
                            <span className="mono">{target}</span>
                          </span>
                        ))}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {skillRouteEntries.length > 0 ? (
            <section className="wf-sec" aria-labelledby={`${ids}-skill-routes`}>
              <h3 id={`${ids}-skill-routes`}>Skill routing</h3>
              <ul className="wf-list">
                {skillRouteEntries.map(([slug, routes]) => (
                  <li key={slug} className="wf-outcome">
                    <span className="mono wf-outcome-lane">
                      <bdi>{slug}</bdi>
                    </span>
                    <span className="wf-outcome-map">
                      {routes.map(([pattern, route], at) => (
                        <span key={pattern} className="wf-outcome-pair">
                          {at > 0 ? ", " : ""}
                          <span className="mono wf-outcome-key">
                            <bdi>{pattern}</bdi>
                          </span>
                          {" → "}
                          <span className="mono">
                            <bdi>{route.skill}</bdi>
                          </span>
                          {route.runner !== null ? (
                            <>
                              {" ("}
                              <span className="mono">
                                <bdi>{route.runner}</bdi>
                              </span>
                              {")"}
                            </>
                          ) : null}
                        </span>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </div>
      </dialog>
    </>
  );
}
