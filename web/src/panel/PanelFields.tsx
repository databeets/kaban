import { useId, useState } from "react";
import type { ReactNode } from "react";
import { CARD_ID, compareCardIds } from "../api/ids";
import type { Card } from "../api/types";
import { descendantIdsOf } from "../board/schedule";
import { distinct } from "../compose/build";
import { DependencyPicker } from "../compose/DependencyPicker";
import { Row } from "../ui/Field";
import { FIELD_LABEL, openConflicts, valuesFromCard } from "./draft";
import type { FieldKey, PanelState, Problems, Values } from "./draft";
import { MarkdownView, safeHttpUrl } from "./MarkdownView";

/** The cards that would close a loop if the edited card depended on them. */
function dependentsOf(cards: readonly Card[], id: string): Set<string> {
  const found = new Set<string>();
  const queue = [id];
  while (queue.length > 0) {
    const next = queue.pop();
    for (const card of cards) {
      if (card.id !== id && !found.has(card.id) && next !== undefined) {
        if (card.depends_on.includes(next)) {
          found.add(card.id);
          queue.push(card.id);
        }
      }
    }
  }
  return found;
}

/** A value of the current card, in words, for the comparison beside a field. */
function describe(current: Values, key: FieldKey): string {
  switch (key) {
    case "title":
      return current.title;
    case "type":
      if (current.type === "") return "none";
      return current.type === "duty" ? `duty:${current.dutyName}` : current.type;
    case "goal":
      return current.goal === "" ? "empty" : current.goal;
    case "impact":
      return current.impact === "" ? "none" : current.impact;
    case "urgency":
      return current.urgency === "" ? "none" : current.urgency;
    case "source":
      return current.source === "" ? "empty" : current.source;
    case "repo":
      return current.repo === "" ? "empty" : current.repo;
    case "change":
      return current.change === "" ? "empty" : current.change;
    case "external_ref":
      return current.externalRef === "" ? "empty" : current.externalRef;
    case "ai_budget_usd":
      return current.budget === "" ? "empty" : `$${current.budget}`;
    case "start_date":
      return current.startDate === "" ? "empty" : current.startDate;
    case "due_date":
      return current.dueDate === "" ? "empty" : current.dueDate;
    case "parent_id":
      return current.parentId === "" ? "none" : current.parentId;
    case "depends_on":
      return current.dependsOn.length === 0 ? "none" : current.dependsOn.join(", ");
    case "body":
      return current.body;
  }
}

/** The editable fields of the card panel, in the order of the add-card form with the new ones. */
export function PanelFields({
  id,
  state,
  cards,
  laneNameOf,
  onEdit,
  onTakeCurrent,
}: {
  id: string;
  state: PanelState;
  cards: readonly Card[];
  /** The name of the lane a card of the board is in; `undefined` when the board does not show it. */
  laneNameOf: (id: string) => string | undefined;
  onEdit: (change: Partial<Values>) => void;
  onTakeCurrent: (key: FieldKey) => void;
}) {
  const ids = useId();
  const [previewBody, setPreviewBody] = useState(false);
  const { base, draft, saving, problems } = state;
  if (base === null || draft === null) return null;

  const name = (field: string) => `${ids}-${field}`;
  const errorFor = (key: keyof Problems) => problems[key];
  const open = openConflicts(base, draft, state.conflicts);
  /** The field's message and the current value beside it are part of its description. */
  const describedBy = (key: keyof Problems, conflict?: FieldKey): string | undefined => {
    const parts = [
      problems[key] === undefined ? "" : name(`${key}-error`),
      conflict !== undefined && open.includes(conflict) ? name(`${conflict}-current`) : "",
    ].filter((part) => part !== "");
    return parts.length === 0 ? undefined : parts.join(" ");
  };
  const invalid = (key: keyof Problems, conflict?: FieldKey) => ({
    ...(problems[key] === undefined ? {} : { "aria-invalid": true as const }),
    ...(describedBy(key, conflict) === undefined
      ? {}
      : { "aria-describedby": describedBy(key, conflict) }),
  });
  const current = valuesFromCard(base);

  const text = (
    field: string,
    value: string,
    onChange: (value: string) => void,
    extra: { list?: string; placeholder?: string; problem?: keyof Problems } = {},
  ) => (
    <input
      id={name(field)}
      type="text"
      autoComplete="off"
      readOnly={saving}
      value={value}
      list={extra.list}
      placeholder={extra.placeholder}
      onChange={(event) => {
        onChange(event.target.value);
      }}
      {...(extra.problem === undefined
        ? {}
        : invalid(extra.problem, extra.problem === "dutyName" ? undefined : extra.problem))}
    />
  );

  /** The current card's value and the control that takes it, under a field both sides changed. */
  const beside = (key: FieldKey): ReactNode =>
    open.includes(key) ? (
      <div className="pn-current" id={name(`${key}-current`)}>
        <span className="pn-current-label">Current:</span>{" "}
        <span className="pn-current-value">{describe(current, key)}</span>
        <button
          type="button"
          className="btn"
          disabled={saving}
          onClick={() => {
            onTakeCurrent(key);
          }}
        >
          {`Use current ${FIELD_LABEL[key]}`}
        </button>
      </div>
    ) : null;

  const select = (
    field: string,
    value: string,
    onChange: (value: string) => void,
    options: readonly string[],
  ) => (
    <select
      id={name(field)}
      value={value}
      disabled={saving}
      aria-describedby={describedBy(field as FieldKey, field as FieldKey)}
      onChange={(event) => {
        onChange(event.target.value);
      }}
    >
      <option value="">none</option>
      {/* A value the list does not have (an older or odd card) is shown as it is. */}
      {value !== "" && !options.includes(value) ? <option value={value}>{value}</option> : null}
      {options.map((option) => (
        <option key={option} value={option}>
          {option}
        </option>
      ))}
    </select>
  );

  const candidates = (() => {
    const dependents = dependentsOf(cards, id);
    return cards.filter((card) => card.id !== id && !dependents.has(card.id));
  })();
  const parentCandidates = (() => {
    const descendants = descendantIdsOf(cards, id);
    return cards
      .filter((card) => card.id !== id && !descendants.has(card.id))
      .sort((a, b) => compareCardIds(a.id, b.id));
  })();
  const note = (dependency: string): string => {
    if (!CARD_ID.test(dependency)) return "unreadable dependency";
    return laneNameOf(dependency) ?? "unknown lane";
  };

  const goals = distinct(cards.map((card) => card.goal));
  const repos = distinct(cards.map((card) => card.repo));
  const sources = distinct(cards.map((card) => card.source));
  const sourceHref = safeHttpUrl(draft.source);
  const showingPreview = previewBody && problems.body === undefined;

  const typeOptions =
    draft.type !== "" && !["change", "note", "duty"].includes(draft.type)
      ? ["change", "note", "duty", draft.type]
      : ["change", "note", "duty"];

  return (
    <div className="cf-grid pn-grid">
      <Row
        label={FIELD_LABEL.title}
        htmlFor={name("title")}
        error={errorFor("title")}
        errorId={name("title-error")}
      >
        {text(
          "title",
          draft.title,
          (title) => {
            onEdit({ title });
          },
          { problem: "title" },
        )}
        {beside("title")}
      </Row>
      <Row label={FIELD_LABEL.type} htmlFor={name("type")} errorId="" half={draft.type === "duty"}>
        {select(
          "type",
          draft.type,
          (type) => {
            onEdit({ type });
          },
          typeOptions,
        )}
        {beside("type")}
      </Row>
      {draft.type === "duty" ? (
        <Row
          label="Duty name"
          htmlFor={name("duty")}
          error={errorFor("dutyName")}
          errorId={name("dutyName-error")}
          half
        >
          {text(
            "duty",
            draft.dutyName,
            (dutyName) => {
              onEdit({ dutyName });
            },
            { problem: "dutyName" },
          )}
        </Row>
      ) : null}
      <Row
        label={FIELD_LABEL.goal}
        htmlFor={name("goal")}
        error={errorFor("goal")}
        errorId={name("goal-error")}
      >
        {text(
          "goal",
          draft.goal,
          (goal) => {
            onEdit({ goal });
          },
          { list: name("goals"), problem: "goal" },
        )}
        <datalist id={name("goals")}>
          {goals.map((goal) => (
            <option key={goal} value={goal} />
          ))}
        </datalist>
        {beside("goal")}
      </Row>
      <Row label={FIELD_LABEL.impact} htmlFor={name("impact")} errorId="" half>
        {select(
          "impact",
          draft.impact,
          (impact) => {
            onEdit({ impact });
          },
          ["1", "2", "3"],
        )}
        {beside("impact")}
      </Row>
      <Row label={FIELD_LABEL.urgency} htmlFor={name("urgency")} errorId="" half>
        {select(
          "urgency",
          draft.urgency,
          (urgency) => {
            onEdit({ urgency });
          },
          ["1", "2", "3"],
        )}
        {beside("urgency")}
      </Row>
      <Row
        label={FIELD_LABEL.source}
        htmlFor={name("source")}
        error={errorFor("source")}
        errorId={name("source-error")}
        half
        {...(sourceHref === null
          ? {}
          : {
              action: (
                <a
                  className="pn-source-link"
                  href={sourceHref}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Open source
                </a>
              ),
            })}
      >
        {text(
          "source",
          draft.source,
          (source) => {
            onEdit({ source });
          },
          { list: name("sources"), problem: "source" },
        )}
        <datalist id={name("sources")}>
          {sources.map((source) => (
            <option key={source} value={source} />
          ))}
        </datalist>
        {beside("source")}
      </Row>
      <Row
        label={FIELD_LABEL.repo}
        htmlFor={name("repo")}
        error={errorFor("repo")}
        errorId={name("repo-error")}
        half
      >
        {text(
          "repo",
          draft.repo,
          (repo) => {
            onEdit({ repo });
          },
          { list: name("repos"), placeholder: "owner/name", problem: "repo" },
        )}
        <datalist id={name("repos")}>
          {repos.map((repo) => (
            <option key={repo} value={repo} />
          ))}
        </datalist>
        {beside("repo")}
      </Row>
      <Row
        label={FIELD_LABEL.change}
        htmlFor={name("change")}
        error={errorFor("change")}
        errorId={name("change-error")}
      >
        {text(
          "change",
          draft.change,
          (change) => {
            onEdit({ change });
          },
          { problem: "change" },
        )}
        {beside("change")}
      </Row>
      <Row
        label={FIELD_LABEL.external_ref}
        htmlFor={name("external_ref")}
        error={errorFor("external_ref")}
        errorId={name("external_ref-error")}
        half
      >
        {text(
          "external_ref",
          draft.externalRef,
          (externalRef) => {
            onEdit({ externalRef });
          },
          { problem: "external_ref" },
        )}
        {beside("external_ref")}
      </Row>
      <Row
        label={FIELD_LABEL.ai_budget_usd}
        htmlFor={name("ai_budget_usd")}
        error={errorFor("ai_budget_usd")}
        errorId={name("ai_budget_usd-error")}
        half
      >
        <div className="pn-money">
          <span aria-hidden="true">$</span>
          <input
            id={name("ai_budget_usd")}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            readOnly={saving}
            value={draft.budget}
            onChange={(event) => {
              onEdit({ budget: event.target.value });
            }}
            {...invalid("ai_budget_usd", "ai_budget_usd")}
          />
        </div>
        {beside("ai_budget_usd")}
      </Row>
      <Row
        label={FIELD_LABEL.start_date}
        htmlFor={name("start_date")}
        error={errorFor("start_date")}
        errorId={name("start_date-error")}
        half
      >
        <input
          id={name("start_date")}
          type="date"
          autoComplete="off"
          readOnly={saving}
          value={draft.startDate}
          onChange={(event) => {
            onEdit({ startDate: event.target.value });
          }}
          {...invalid("start_date", "start_date")}
        />
        {beside("start_date")}
      </Row>
      <Row
        label={FIELD_LABEL.due_date}
        htmlFor={name("due_date")}
        error={errorFor("due_date")}
        errorId={name("due_date-error")}
        half
      >
        <input
          id={name("due_date")}
          type="date"
          autoComplete="off"
          readOnly={saving}
          value={draft.dueDate}
          onChange={(event) => {
            onEdit({ dueDate: event.target.value });
          }}
          {...invalid("due_date", "due_date")}
        />
        {beside("due_date")}
      </Row>
      <Row
        label={FIELD_LABEL.parent_id}
        htmlFor={name("parent_id")}
        error={errorFor("parent_id")}
        errorId={name("parent_id-error")}
      >
        <select
          id={name("parent_id")}
          value={draft.parentId}
          disabled={saving}
          {...invalid("parent_id", "parent_id")}
          onChange={(event) => {
            onEdit({ parentId: event.target.value });
          }}
        >
          <option value="">none</option>
          {draft.parentId !== "" && !parentCandidates.some((c) => c.id === draft.parentId) ? (
            <option value={draft.parentId}>{draft.parentId}</option>
          ) : null}
          {parentCandidates.map((candidate) => (
            <option key={candidate.id} value={candidate.id}>
              {`${candidate.id} — ${candidate.title}`}
            </option>
          ))}
        </select>
        {beside("parent_id")}
      </Row>
      <Row label={FIELD_LABEL.depends_on} htmlFor={name("deps")} errorId="">
        <DependencyPicker
          inputId={name("deps")}
          cards={candidates}
          picked={draft.dependsOn}
          chipNote={note}
          readOnly={saving}
          describedBy={describedBy("depends_on", "depends_on")}
          onPick={(picked) => {
            onEdit({ dependsOn: [...draft.dependsOn, picked] });
          }}
          onRemove={(removed) => {
            onEdit({ dependsOn: draft.dependsOn.filter((candidate) => candidate !== removed) });
          }}
        />
        {beside("depends_on")}
      </Row>
      <Row
        label={FIELD_LABEL.body}
        htmlFor={name("body")}
        error={errorFor("body")}
        errorId={name("body-error")}
        action={
          <button
            type="button"
            className="btn pn-mode-btn"
            aria-pressed={showingPreview}
            onClick={() => {
              setPreviewBody((value) => !value);
            }}
          >
            {showingPreview ? "Edit" : "Preview"}
          </button>
        }
      >
        {showingPreview ? (
          <div className="pn-preview" aria-label="Text preview">
            {draft.body.trim() === "" ? (
              <p className="pn-preview-empty">Nothing written yet.</p>
            ) : (
              <MarkdownView text={draft.body} />
            )}
          </div>
        ) : (
          <textarea
            id={name("body")}
            className="pn-text"
            rows={12}
            readOnly={saving}
            spellCheck
            value={draft.body}
            onChange={(event) => {
              onEdit({ body: event.target.value });
            }}
            {...invalid("body", "body")}
          />
        )}
        {open.includes("body") ? (
          <div
            className="pn-current body"
            id={name("body-current")}
            role="group"
            aria-labelledby={name("current-text")}
          >
            <span className="pn-current-label" id={name("current-text")}>
              Current text
            </span>
            <pre className="pn-current-text" tabIndex={0}>
              {current.body}
            </pre>
            <button
              type="button"
              className="btn"
              disabled={saving}
              onClick={() => {
                onTakeCurrent("body");
              }}
            >
              Use current Text
            </button>
          </div>
        ) : null}
      </Row>
    </div>
  );
}
