import { useEffect, useId, useRef } from "react";
import type { Dispatch, MutableRefObject } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { failureText } from "../api/client";
import type { Card } from "../api/types";
import { addressAdvice, useDeps } from "../app/deps";
import { Row } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { isolate } from "../ui/isolate";
import { useFeedback } from "../ui/notices";
import { buildCreateRequest, distinct } from "./build";
import type { ComposerValues, FieldName } from "./build";
import { DependencyPicker } from "./DependencyPicker";
import type { DraftAction, DraftState } from "./draft";

/**
 * The add-card composer at the top of the board's start lane: a view of the draft `Board` holds,
 * which stays when the view is drawn again.
 */
export function Composer({
  boardKey,
  draft,
  dispatch,
  cards,
  locked,
  focusSeq,
  focusRef,
  epochRef,
  onClose,
  onCreated,
}: {
  boardKey: string;
  draft: DraftState;
  dispatch: Dispatch<DraftAction>;
  cards: readonly Card[];
  /** Writes are disabled: typing is kept but nothing is sent. */
  locked: boolean;
  /** Changes whenever `New card` is activated again, to refocus the title. */
  focusSeq: number;
  /**
   * Which control of the composer holds the focus, by position, or `null` when none does: kept by
   * `Board` so that a composer drawn again in another lane puts the focus back in the same field.
   */
  focusRef: MutableRefObject<number | null>;
  /**
   * Current `draft.epoch`, owned by `Board` so that an in-flight create can tell whether the draft
   * was cancelled and reopened even if this `Composer` instance unmounted meanwhile.
   */
  epochRef: MutableRefObject<number>;
  onClose: () => void;
  onCreated: (card: Card, focusNewCard: boolean) => void;
}) {
  const { client } = useDeps();
  const { notify } = useFeedback();
  const ids = useId();
  const { values, errors, busy, moreOpen } = draft;
  const optionalCount =
    (values.repo.trim() !== "" ? 1 : 0) +
    (values.source.trim() !== "" ? 1 : 0) +
    (values.dependsOn.length > 0 ? 1 : 0);
  const title = useRef<HTMLInputElement>(null);
  const bodyInput = useRef<HTMLTextAreaElement>(null);

  const form = useRef<HTMLFormElement>(null);
  const controls = () =>
    Array.from(
      form.current?.querySelectorAll<HTMLElement>("input, select, textarea, button") ?? [],
    );
  // Drawn, the composer puts the focus back in the field that held it. `Board` sets the first
  // field (`Title`) when the composer is closed, so a real open starts there; a composer drawn
  // again while the focus was elsewhere takes none.
  useEffect(() => {
    const index = focusRef.current;
    const all = form.current?.querySelectorAll<HTMLElement>("input, select, textarea, button");
    if (index !== null) all?.[index]?.focus();
  }, [focusRef]);
  const seen = useRef(focusSeq);
  useEffect(() => {
    if (seen.current === focusSeq) return;
    seen.current = focusSeq;
    title.current?.focus();
  }, [focusSeq]);

  const set = <K extends keyof ComposerValues>(key: K, value: ComposerValues[K]) => {
    dispatch({ type: "set", values: { [key]: value } });
  };
  const close = () => {
    focusRef.current = null;
    epochRef.current = draft.epoch + 1;
    dispatch({ type: "reset" });
    onClose();
  };
  const id = (name: string) => `${ids}-${name}`;
  const errorProps = (name: FieldName) =>
    errors[name] === undefined
      ? {}
      : { "aria-invalid": true as const, "aria-describedby": id(`${name}-error`) };

  const submit = () => {
    if (busy || locked) return;
    const built = buildCreateRequest(values);
    if (!built.ok) {
      dispatch({
        type: "invalid",
        errors: built.errors,
        openMore: built.errors.repo !== undefined || built.errors.source !== undefined,
      });
      const first = (["title", "body", "dutyName", "goal", "repo", "source"] as const).find(
        (name) => built.errors[name] !== undefined,
      );
      if (first === "title") title.current?.focus();
      else if (first === "body") bodyInput.current?.focus();
      return;
    }
    // Typed values stay visible while the create waits so a failure keeps them in place;
    // on 201 the composer closes and resets unless this draft was already cancelled/reopened.
    const { epoch } = draft;
    dispatch({ type: "sent" });
    void client.createCard(boardKey, built.body).then((result) => {
      if (result.ok) {
        const sameDraft = epochRef.current === epoch;
        const active = document.activeElement;
        const hadFocus =
          sameDraft &&
          ((form.current?.contains(active) ?? false) ||
            (active instanceof Element && active.closest(".composer") !== null) ||
            (focusRef.current !== null && (active === null || active === document.body)));
        onCreated(result.value, hadFocus);
        if (sameDraft) {
          focusRef.current = null;
          epochRef.current = epoch + 1;
          dispatch({ type: "created", epoch });
          onClose();
        }
        return;
      }
      dispatch({ type: "failed", epoch });
      const advice = result.kind === "address" ? ` ${addressAdvice()}` : "";
      notify(`Could not add "${isolate(built.body.title)}": ${failureText(result)}${advice}`);
    });
  };

  const onSubmit = (event: FormEvent) => {
    // Never a native submission: the policy forbids it, and the page must not navigate.
    event.preventDefault();
    submit();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLFormElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
  };

  const goals = distinct(cards.map((card) => card.goal));
  const repos = distinct(cards.map((card) => card.repo));
  const sources = distinct(cards.map((card) => card.source));

  return (
    <form
      ref={form}
      onFocus={(event) => {
        const at = controls().indexOf(event.target);
        if (at >= 0) focusRef.current = at;
      }}
      onBlur={(event) => {
        const next = event.relatedTarget;
        if (next instanceof Node && !event.currentTarget.contains(next)) focusRef.current = null;
      }}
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
        <Row
          label="Description"
          htmlFor={id("body")}
          error={errors.body}
          errorId={id("body-error")}
        >
          <textarea
            id={id("body")}
            ref={bodyInput}
            rows={3}
            spellCheck
            placeholder="Optional description (Markdown)"
            value={values.body}
            onChange={(event) => {
              set("body", event.target.value);
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                submit();
              }
            }}
            {...errorProps("body")}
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
              dispatch({ type: "toggleMore" });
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
        <button type="button" className="btn" onClick={close}>
          Cancel
        </button>
      </div>
    </form>
  );
}
