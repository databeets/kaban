import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, ReactNode } from "react";
import { failureText } from "../api/client";
import type { Card } from "../api/types";
import { addressAdvice, useDeps } from "../app/deps";
import { Icon } from "../ui/Icon";
import { useFeedback } from "../ui/notices";
import { buildCreateRequest, emptyValues } from "./build";
import type { ComposerValues, Errors, FieldName } from "./build";
import { DependencyPicker } from "./DependencyPicker";

function isEmpty(values: ComposerValues): boolean {
  return JSON.stringify(values) === JSON.stringify(emptyValues);
}

function distinct(values: (string | null)[]): string[] {
  return [
    ...new Set(values.filter((value): value is string => value !== null && value !== "")),
  ].sort();
}

function Row({
  label,
  htmlFor,
  error,
  errorId,
  half = false,
  children,
}: {
  label: string;
  htmlFor: string;
  /** Shares a row with the next field. */
  half?: boolean;
  error?: string | undefined;
  errorId: string;
  children: ReactNode;
}) {
  return (
    <div className={half ? "cf-field half" : "cf-field"}>
      <label htmlFor={htmlFor}>{label}</label>
      <div className="cf-cell">
        {children}
        {error !== undefined ? (
          <span className="field-error" id={errorId}>
            {error}
          </span>
        ) : null}
      </div>
    </div>
  );
}

/** The add-card composer at the top of Inbox. */
export function Composer({
  boardKey,
  cards,
  locked,
  focusSeq,
  onClose,
  onCreated,
}: {
  boardKey: string;
  cards: readonly Card[];
  /** Writes are disabled: typing is kept but nothing is sent. */
  locked: boolean;
  /** Changes whenever `New card` is activated again, to refocus the title. */
  focusSeq: number;
  onClose: () => void;
  onCreated: (card: Card) => void;
}) {
  const { client } = useDeps();
  const { notify } = useFeedback();
  const ids = useId();
  const [values, setValues] = useState<ComposerValues>(emptyValues);
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);
  // `More fields` holds Repo, Source and Depends on; it is closed whenever the composer opens.
  const [moreOpen, setMoreOpen] = useState(false);
  const optionalCount =
    (values.repo.trim() !== "" ? 1 : 0) +
    (values.source.trim() !== "" ? 1 : 0) +
    (values.dependsOn.length > 0 ? 1 : 0);
  const title = useRef<HTMLInputElement>(null);

  useEffect(() => {
    title.current?.focus();
  }, [focusSeq]);

  const set = <K extends keyof ComposerValues>(key: K, value: ComposerValues[K]) => {
    setValues((current) => ({ ...current, [key]: value }));
  };
  const id = (name: string) => `${ids}-${name}`;
  const errorProps = (name: FieldName) =>
    errors[name] === undefined
      ? {}
      : { "aria-invalid": true as const, "aria-describedby": id(`${name}-error`) };

  const onSubmit = (event: FormEvent) => {
    // Never a native submission: the policy forbids it, and the page must not navigate.
    event.preventDefault();
    if (busy || locked) return;
    const built = buildCreateRequest(values);
    if (!built.ok) {
      setErrors(built.errors);
      // A flagged field must be seen: open the disclosure when it holds the flagged one.
      if (built.errors.repo !== undefined || built.errors.source !== undefined) setMoreOpen(true);
      const first = (["title", "dutyName", "goal", "repo", "source"] as const).find(
        (name) => built.errors[name] !== undefined,
      );
      if (first === "title") title.current?.focus();
      return;
    }
    setErrors({});
    setBusy(true);
    // The fields are cleared at once, so what is typed while the answer is awaited is the next
    // card; on a failure the sent values come back unless something else was typed meanwhile.
    const sent = values;
    setValues(emptyValues);
    void client.createCard(boardKey, built.body).then((result) => {
      setBusy(false);
      if (result.ok) {
        onCreated(result.value);
        setMoreOpen(false);
        title.current?.focus();
        return;
      }
      setValues((current) => (isEmpty(current) ? sent : current));
      // A value put back into a hidden field must be seen.
      if (sent.repo !== "" || sent.source !== "" || sent.dependsOn.length > 0) setMoreOpen(true);
      const advice = result.kind === "address" ? ` ${addressAdvice()}` : "";
      // Named by its title: the form may already hold the next card by now.
      notify(`Could not add "${built.body.title}": ${failureText(result)}${advice}`);
    });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    }
  };

  const goals = distinct(cards.map((card) => card.goal));
  const repos = distinct(cards.map((card) => card.repo));
  const sources = distinct(cards.map((card) => card.source));

  return (
    <form
      className="composer"
      aria-label="New card"
      noValidate
      onSubmit={onSubmit}
      onKeyDown={onKeyDown}
    >
      <div className="cf-grid">
        <Row label="Title" htmlFor={id("title")} error={errors.title} errorId={id("title-error")}>
          <input
            id={id("title")}
            ref={title}
            type="text"
            autoComplete="off"
            placeholder="Card title (Enter adds, Esc closes)"
            value={values.title}
            onChange={(event) => {
              set("title", event.target.value);
            }}
            {...errorProps("title")}
          />
        </Row>
        <Row label="Type" htmlFor={id("type")} errorId="" half>
          <select
            id={id("type")}
            value={values.type}
            onChange={(event) => {
              set("type", event.target.value);
            }}
          >
            <option value="">none</option>
            <option value="change">change</option>
            <option value="note">note</option>
            <option value="duty">duty</option>
          </select>
        </Row>
        {values.type === "duty" ? (
          <Row
            label="Duty name"
            htmlFor={id("duty")}
            error={errors.dutyName}
            errorId={id("dutyName-error")}
          >
            <input
              id={id("duty")}
              type="text"
              autoComplete="off"
              value={values.dutyName}
              onChange={(event) => {
                set("dutyName", event.target.value);
              }}
              {...errorProps("dutyName")}
            />
          </Row>
        ) : null}
        <Row label="Goal" htmlFor={id("goal")} error={errors.goal} errorId={id("goal-error")} half>
          <input
            id={id("goal")}
            type="text"
            autoComplete="off"
            list={id("goals")}
            value={values.goal}
            onChange={(event) => {
              set("goal", event.target.value);
            }}
            {...errorProps("goal")}
          />
          <datalist id={id("goals")}>
            {goals.map((goal) => (
              <option key={goal} value={goal} />
            ))}
          </datalist>
        </Row>
        <Row label="Impact" htmlFor={id("impact")} errorId="" half>
          <select
            id={id("impact")}
            value={values.impact}
            onChange={(event) => {
              set("impact", event.target.value);
            }}
          >
            <option value="">none</option>
            <option value="1">1</option>
            <option value="2">2</option>
            <option value="3">3</option>
          </select>
        </Row>
        <Row label="Urgency" htmlFor={id("urgency")} errorId="" half>
          <select
            id={id("urgency")}
            value={values.urgency}
            onChange={(event) => {
              set("urgency", event.target.value);
            }}
          >
            <option value="">none</option>
            <option value="1">1</option>
            <option value="2">2</option>
            <option value="3">3</option>
          </select>
        </Row>
        <div className="cf-field">
          <button
            type="button"
            className="more-toggle"
            aria-expanded={moreOpen}
            aria-controls={id("more")}
            onClick={() => {
              setMoreOpen((open) => !open);
            }}
          >
            <Icon name={moreOpen ? "chevron" : "chevronRight"} />
            {!moreOpen && optionalCount > 0
              ? `More fields (${String(optionalCount)})`
              : "More fields"}
          </button>
        </div>
        {moreOpen ? (
          <div className="cf-more" id={id("more")}>
            <Row label="Repo" htmlFor={id("repo")} error={errors.repo} errorId={id("repo-error")}>
              <input
                id={id("repo")}
                type="text"
                autoComplete="off"
                list={id("repos")}
                placeholder="owner/name"
                value={values.repo}
                onChange={(event) => {
                  set("repo", event.target.value);
                }}
                {...errorProps("repo")}
              />
              <datalist id={id("repos")}>
                {repos.map((repo) => (
                  <option key={repo} value={repo} />
                ))}
              </datalist>
            </Row>
            <Row
              label="Source"
              htmlFor={id("source")}
              error={errors.source}
              errorId={id("source-error")}
            >
              <input
                id={id("source")}
                type="text"
                autoComplete="off"
                list={id("sources")}
                value={values.source}
                onChange={(event) => {
                  set("source", event.target.value);
                }}
                {...errorProps("source")}
              />
              <datalist id={id("sources")}>
                {sources.map((source) => (
                  <option key={source} value={source} />
                ))}
              </datalist>
            </Row>
            <Row label="Depends on" htmlFor={id("deps")} errorId="">
              <DependencyPicker
                inputId={id("deps")}
                cards={cards}
                picked={values.dependsOn}
                onPick={(picked) => {
                  set("dependsOn", [...values.dependsOn, picked]);
                }}
                onRemove={(removed) => {
                  set(
                    "dependsOn",
                    values.dependsOn.filter((candidate) => candidate !== removed),
                  );
                }}
              />
            </Row>
          </div>
        ) : null}
      </div>
      <div className="c-actions">
        <button type="submit" className="btn primary" disabled={locked || busy}>
          Add card
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}
