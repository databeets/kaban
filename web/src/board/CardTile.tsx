import { useState } from "react";
import type { KeyboardEvent, MouseEvent, ReactNode } from "react";
import type { Card, EtaStatus } from "../api/types";
import { neighbourTarget } from "../workflow/rules";
import type { LaneSlug } from "../workflow/types";
import { Icon } from "../ui/Icon";
import { BlockerChip, DependencyRef } from "./DependencyRef";
import { Meter } from "./Meter";
import { MoveMenu } from "./MoveMenu";
import { useBoardApi } from "./context";
import { scheduleMarker } from "./schedule";
import type { ScheduleMarker } from "./schedule";
import {
  cardSelector,
  formatBudget,
  formatEtaRemaining,
  formatStamp,
  goalClass,
  idNumber,
  isEtaOverdue,
  relativeTime,
  repoName,
  sourceKind,
} from "./format";

function TypeTag({ type, className }: { type: string; className: string }) {
  if (type.startsWith("duty:")) {
    const name = type.slice(5);
    return (
      <span className={`ttag ${className}`} title={`type: ${type}`}>
        <Icon name="loop" />
        <span className="sr-only">duty </span>
        <span>{name}</span>
      </span>
    );
  }
  return (
    <span className={`ttag note ${className}`} title={`type: ${type}`}>
      {type === "note" ? <Icon name="note" /> : null}
      <span>{type}</span>
    </span>
  );
}

function SourceMark({ source }: { source: string }) {
  const kind = sourceKind(source);
  const icon =
    kind === "chat" ? "chat" : kind === "pr" ? "pr" : kind === "alert" ? "alert" : "link";
  return (
    <span className="src" role="img" aria-label={`source: ${source}`} title={`source: ${source}`}>
      <Icon name={icon} />
    </span>
  );
}

/** What a card's run shows on its face: an agent at work, or an ended run waiting for its move. */
export function runMarker(run: Card["run"]): {
  text: string;
  tone: "working" | "failed" | "outcome";
  runner: string | null;
  time: string;
  description: string;
} | null {
  if (run === undefined || run === null) return null;
  if (run.state === "claimed" || run.state === "running") {
    return {
      text: run.state === "claimed" ? "Claimed" : "Running",
      tone: "working",
      runner: run.runner,
      time: run.started ?? run.claimed,
      description: `agent working (${run.state})`,
    };
  }
  // An ended run without its end time is drawn with its claim time: there is always a time.
  const time = run.ended ?? run.started ?? run.claimed;
  if (run.state === "failed") {
    return { text: "Run failed", tone: "failed", runner: null, time, description: "run failed" };
  }
  return {
    text: "Waiting to be moved",
    tone: "outcome",
    runner: null,
    time,
    description: "waiting to be moved",
  };
}

function RunMark({ run, now }: { run: Card["run"]; now: number }) {
  const marker = runMarker(run);
  if (marker === null) return null;
  return (
    <div className={`c-run run-${marker.tone}`}>
      <span className="run-state">{marker.text}</span>
      {marker.runner !== null ? (
        <span className="run-runner">
          <bdi>{marker.runner}</bdi>
        </span>
      ) : null}
      <time dateTime={marker.time} title={formatStamp(marker.time)}>
        {relativeTime(marker.time, now)}
      </time>
    </div>
  );
}

export type EtaTone = "on-track" | "delayed" | "stuck" | "queued";

/** Human label for an `EtaStatus` value. */
export function etaStatusLabel(status: EtaStatus): string {
  switch (status) {
    case "on-track":
      return "On track";
    case "delayed":
      return "Delayed";
    case "stuck":
      return "Stuck";
    case "queued":
      return "Queued";
  }
}

/** What a card's ETA shows on its tile face, or `null` when no ETA or status is present. */
export function etaMarker(
  card: Pick<Card, "eta" | "eta_status" | "eta_note">,
  now: number,
): {
  tone: EtaTone;
  prefix: string;
  remaining: string | null;
  eta: string | null;
  title: string | undefined;
  description: string;
} | null {
  const eta = card.eta ?? null;
  const status = card.eta_status ?? null;
  const note = card.eta_note ?? null;
  const remaining = eta !== null ? formatEtaRemaining(eta, now) : null;
  if (remaining === null && status === null) return null;

  const overdue = eta !== null && isEtaOverdue(eta, now);
  const tooltipParts = [
    eta !== null ? `ETA ${formatStamp(eta)}` : "",
    note !== null && note.trim() !== "" ? note : "",
  ].filter((part) => part !== "");
  const title = tooltipParts.length > 0 ? tooltipParts.join(" — ") : undefined;

  if (status === "stuck") {
    return {
      tone: "stuck",
      prefix: "Stuck",
      remaining: null,
      eta,
      title,
      description:
        note !== null && note.trim() !== "" ? `ETA status: stuck (${note})` : "ETA status: stuck",
    };
  }
  if (status === "delayed") {
    return {
      tone: "delayed",
      prefix: remaining !== null ? "ETA" : "Delayed",
      remaining,
      eta,
      title,
      description: remaining !== null ? `ETA ${remaining} (delayed)` : "ETA status: delayed",
    };
  }
  if (status === "queued") {
    return {
      tone: "queued",
      prefix: remaining !== null ? "Queued · ETA" : "Queued",
      remaining,
      eta,
      title,
      description: remaining !== null ? `Queued, ETA ${remaining}` : "ETA status: queued",
    };
  }
  if (remaining !== null) {
    const tone: EtaTone = overdue ? "delayed" : "on-track";
    return {
      tone,
      prefix: "ETA",
      remaining,
      eta,
      title,
      description: overdue ? `ETA ${remaining}` : `ETA ${remaining} (on track)`,
    };
  }
  return {
    tone: "on-track",
    prefix: "On track",
    remaining: null,
    eta: null,
    title,
    description: "ETA status: on track",
  };
}

function EtaMark({ card, now }: { card: Card; now: number }) {
  const marker = etaMarker(card, now);
  if (marker === null) return null;
  return (
    <div className="c-eta-row">
      <span
        className={`c-eta eta-${marker.tone}`}
        data-eta-status={marker.tone}
        title={marker.title}
      >
        <span className="eta-label">{marker.prefix}</span>
        {marker.remaining !== null && marker.eta !== null ? (
          <>
            {" "}
            <time dateTime={marker.eta} className="eta-time">
              {marker.remaining}
            </time>
          </>
        ) : null}
      </span>
    </div>
  );
}

function DateMark({ marker }: { marker: ScheduleMarker | null }) {
  if (marker === null) return null;
  return (
    <div className="c-date-row">
      <span
        className={`c-date date-${marker.tone}`}
        data-date-tone={marker.tone}
        title={marker.title}
      >
        <Icon name="calendar" />
        <span>{marker.label}</span>
      </span>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  );
}

export function CardTile({ card, inBlocked }: { card: Card; inBlocked: boolean }) {
  const api = useBoardApi();
  const { view, density, now, locked } = api;
  const [menuOpen, setMenuOpen] = useState(false);
  const comfortable = density === "comfortable";
  const lane = view.laneOf(card.id) ?? card.lane;
  const moving = api.pending[card.id] !== undefined;
  const marker = view.markerOf(card.id);
  const blockers = view.blockersOf(card);
  const showBlockers = inBlocked && blockers.length > 0;
  const deps = view.dependenciesOf(card);
  // A card that waits on an answer says so, from the list's `open_questions` (absent: none).
  const openQuestions = card.open_questions?.length ?? 0;
  const sideways = card.goal === "sideways";
  const isOpen = api.openCardId === card.id;
  const classes = [
    "card",
    sideways ? "sideways" : "",
    card.type === "note" ? "t-note" : "",
    card.impact === 3 && card.urgency === 3 ? "hot" : "",
    showBlockers ? "blocked" : "",
    moving ? "is-moving" : "",
    marker !== undefined ? "is-fresh" : "",
    isOpen ? "is-open" : "",
    api.dnd.draggingId === card.id || api.confirmingId === card.id ? "is-source" : "",
    api.flashId === card.id ? "is-live" : "",
    card.goal !== null && !sideways ? goalClass(card.goal) : "",
  ]
    .filter((name) => name !== "")
    .join(" ");

  const allowed = view.allowedOf(card.id);
  const noMoves = !moving && allowed.length === 0;
  const neighbour = (step: 1 | -1): LaneSlug | undefined =>
    neighbourTarget(view.workflow, allowed, lane, step);

  const onKeyDown = (event: KeyboardEvent<HTMLLIElement>) => {
    if (event.target !== event.currentTarget) return;
    if (event.shiftKey && (event.key === "ArrowRight" || event.key === "ArrowLeft")) {
      event.preventDefault();
      const target = neighbour(event.key === "ArrowRight" ? 1 : -1);
      if (target !== undefined && !locked && !moving) api.requestMove(card.id, target, true);
    } else if (event.key === "Enter") {
      event.preventDefault();
      api.openCard(card.id);
    }
  };

  // A click on the card, away from its own controls and not the end of a text selection, opens it.
  const onClick = (event: MouseEvent<HTMLLIElement>) => {
    if (!(event.target instanceof Element)) return;
    if (event.target.closest("button, a, [role=menu]") !== null) return;
    const selection = window.getSelection();
    if (
      selection !== null &&
      !selection.isCollapsed &&
      event.currentTarget.contains(selection.anchorNode)
    ) {
      return;
    }
    api.openCard(card.id);
  };

  const meta: ReactNode[] = [];
  if (!comfortable) {
    if (card.type !== null && card.type !== "change") {
      meta.push(<TypeTag key="type" type={card.type} className="in-meta" />);
    }
    if (card.repo !== null) {
      meta.push(
        <span className="m repo" key="repo" title={card.repo}>
          <Icon name="repo" />
          <span>{repoName(card.repo)}</span>
        </span>,
      );
    }
    if (!showBlockers) {
      for (const dep of deps) {
        meta.push(
          <DependencyRef
            key={dep.id}
            id={dep.id}
            done={dep.done}
            laneName={dep.lane === null ? null : view.nameOf(dep.lane)}
            unreadable={dep.unreadable === true}
            full={false}
            onJump={api.jumpTo}
          />,
        );
      }
    }
    if (card.ai_budget_usd !== null) {
      meta.push(
        <span className="m money" key="budget" title="AI budget">
          {formatBudget(card.ai_budget_usd)}
        </span>,
      );
    }
    if (card.source !== null && card.source !== "") {
      meta.push(<SourceMark key="source" source={card.source} />);
    }
  }

  // What the name leaves out: state, blockers and the keys that move the card, as a description.
  const run = runMarker(card.run);
  const eta = etaMarker(card, now);
  const laneKind = view.workflow.lanes.find((candidate) => candidate.slug === lane)?.kind;
  const dateBadge = scheduleMarker(card, laneKind, now);
  const description = [
    moving ? "This card is moving." : "",
    run !== null ? `Run: ${run.description}.` : "",
    eta !== null ? `${eta.description}.` : "",
    dateBadge !== null ? `${dateBadge.description}.` : "",
    marker !== undefined ? `Marked ${marker.kind}.` : "",
    openQuestions === 1 ? "Has an open question." : "",
    openQuestions > 1 ? `Has ${String(openQuestions)} open questions.` : "",
    showBlockers
      ? `blocked by ${blockers
          .map((blocker) =>
            blocker.unreadable === true
              ? "an unreadable dependency"
              : `${blocker.id} in ${blocker.lane === null ? "an unknown lane" : view.nameOf(blocker.lane)}`,
          )
          .join(", ")}.`
      : "",
    isOpen ? "Panel open. Enter closes the card." : "Enter opens the card.",
    noMoves ? `No moves allowed from ${view.nameOf(lane)}.` : "",
    !locked && !moving && !noMoves
      ? "Shift with the left or right arrow moves it to the neighbouring lane, or use its move control."
      : "",
  ]
    .filter((part) => part !== "")
    .join(" ");
  return (
    <li
      className={classes}
      aria-describedby={`desc-${card.id}`}
      tabIndex={0}
      aria-label={`${card.id} ${card.title}`}
      data-card-id={card.id}
      data-open={isOpen ? "true" : undefined}
      data-moving={moving ? "true" : undefined}
      data-marker={marker?.kind}
      onKeyDown={onKeyDown}
      onClick={onClick}
      {...api.dnd.cardProps(card.id, !locked && !moving)}
    >
      <div className="c-top">
        <span className="c-id" title={card.id}>
          {comfortable ? card.id : idNumber(card.id)}
        </span>
        {!comfortable && card.goal !== null ? <span className="goal">{card.goal}</span> : null}
        {marker !== undefined ? <span className="fresh">{marker.kind}</span> : null}
        {openQuestions > 0 ? <span className="question-tag">Question</span> : null}
        {moving ? <span className="moving-tag">moving</span> : null}
        <span className="sp" />
        <span className="pri">
          <Meter kind="impact" value={card.impact} showNumber={comfortable} />
          <Meter kind="urgency" value={card.urgency} showNumber={comfortable} />
        </span>
      </div>
      <span className="sr-only" id={`desc-${card.id}`}>
        {description}
      </span>
      <div className="c-title" title={card.title}>
        {card.title}
      </div>
      <RunMark run={card.run} now={now} />
      <EtaMark card={card} now={now} />
      <DateMark marker={dateBadge} />
      {showBlockers ? (
        <div className="c-wait" role="group" aria-label="Blocked by">
          <Icon name="lock" />
          {blockers.map((blocker) => (
            <BlockerChip
              key={blocker.id}
              id={blocker.id}
              laneName={blocker.lane === null ? null : view.nameOf(blocker.lane)}
              tone={blocker.lane === null ? "plain" : view.toneOf(blocker.lane)}
              unreadable={blocker.unreadable === true}
              onJump={api.jumpTo}
            />
          ))}
        </div>
      ) : null}
      {!comfortable && meta.length > 0 ? <div className="c-meta">{meta}</div> : null}
      {comfortable ? (
        <>
          <dl className="c-fields">
            {card.goal !== null ? (
              <Field label="goal">
                <span className="goal">{card.goal}</span>
              </Field>
            ) : null}
            {card.type !== null ? <Field label="type">{card.type}</Field> : null}
            {card.repo !== null ? <Field label="repo">{card.repo}</Field> : null}
            {card.change !== null ? <Field label="change">{card.change}</Field> : null}
            {deps.length > 0 && !showBlockers ? (
              <Field label="depends_on">
                {deps.map((dep) => (
                  <DependencyRef
                    key={dep.id}
                    id={dep.id}
                    done={dep.done}
                    laneName={dep.lane === null ? null : view.nameOf(dep.lane)}
                    unreadable={dep.unreadable === true}
                    full
                    onJump={api.jumpTo}
                  />
                ))}
              </Field>
            ) : null}
            {card.source !== null && card.source !== "" ? (
              <Field label="source">{card.source}</Field>
            ) : null}
            {card.ai_budget_usd !== null ? (
              <Field label="ai_budget_usd">{formatBudget(card.ai_budget_usd)}</Field>
            ) : null}
            {card.external_ref !== null ? (
              <Field label="external_ref">{card.external_ref}</Field>
            ) : null}
          </dl>
          <div className="c-foot">
            <span className="rev">{`rev ${String(card.revision)}`}</span>
            <span>
              updated{" "}
              <time dateTime={card.updated} title={card.updated}>
                {relativeTime(card.updated, now)}
              </time>
            </span>
            <span className="sp" />
            <span>
              created{" "}
              <time dateTime={card.created} title={card.created}>
                {relativeTime(card.created, now)}
              </time>
            </span>
          </div>
        </>
      ) : null}
      {!moving ? (
        <button
          type="button"
          className="move-btn"
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          aria-label={`Move ${card.id}`}
          title={noMoves ? `No moves allowed from ${view.nameOf(lane)}` : "Move to another lane"}
          disabled={locked || noMoves}
          onClick={() => {
            setMenuOpen((open) => !open);
          }}
        >
          <Icon name="move" />
        </button>
      ) : null}
      {menuOpen && !moving ? (
        <MoveMenu
          cardId={card.id}
          lanes={allowed.map((slug) => ({ slug, name: view.nameOf(slug) }))}
          onChoose={(target) => {
            setMenuOpen(false);
            api.requestMove(card.id, target, true);
          }}
          onClose={() => {
            setMenuOpen(false);
            document.querySelector<HTMLElement>(cardSelector(card.id))?.focus();
          }}
        />
      ) : null}
    </li>
  );
}
