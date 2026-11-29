import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { failureText } from "../api/client";
import type { Board } from "../api/types";
import { useDeps } from "../app/deps";

/** What the dialog says goes with the board, by the number of cards the page holds for it. */
export function cardsWording(count: number): string {
  if (count === 0) return "It has no cards.";
  if (count === 1) return "Its 1 card goes with it.";
  return `Its ${String(count)} cards go with it.`;
}

export const DATA_KEPT = "Nothing is erased: its data is kept in the database.";

/** The focusable controls inside the dialog, in order, for keeping Tab within it. */
function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(
    root.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled])"),
  );
}

/** Gives the focus back to the `More` control, which opened the dialog. */
export function focusMore() {
  document.querySelector<HTMLElement>(".more-wrap > button")?.focus();
}

/**
 * After a delete: the focus goes to `More`, or, when no board is left and the page shows the
 * create-board form instead, to that form's field `Key`.
 */
export function focusAfterDelete() {
  const more = document.querySelector<HTMLElement>(".more-wrap > button");
  if (more !== null) {
    more.focus();
    return;
  }
  const label = [...document.querySelectorAll("main label")].find(
    (element) => element.textContent === "Key",
  );
  const field = label instanceof HTMLLabelElement ? document.getElementById(label.htmlFor) : null;
  field?.focus();
}

/**
 * The confirmation for deleting the shown board. `Delete board` stays disabled until the field
 * holds exactly the board's key (no trimming, letter case counts), while the request waits, and
 * while the connection is not live. The server's words for a refusal are shown in the dialog,
 * which then stays open with the typed key. Escape and `Cancel` close it without a request; the
 * focus stays inside while it is open and goes back to `More` when it is closed.
 */
export function DeleteBoardDialog({
  board,
  cards,
  live,
  onClose,
  onDeleted,
  onPending,
  onRefused,
}: {
  board: Board;
  /** The number of cards the page holds for the board. */
  cards: number;
  /** The live connection is up: writes may be sent. */
  live: boolean;
  onClose: () => void;
  onDeleted: (key: string) => void;
  /** Called with true when the request is sent and false when its answer has come. */
  onPending: (pending: boolean) => void;
  /**
   * The request was refused or got no answer. Returns true when the page takes over instead (the
   * board's `board.deleted` arrived meanwhile): the dialog then shows nothing more.
   */
  onRefused: () => boolean;
}) {
  const { client } = useDeps();
  const ids = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState("");
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const sent = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    field.current?.focus();
    return () => {
      mounted.current = false;
    };
  }, []);

  const matches = typed === board.key;
  const enabled = matches && live && !pending;

  // The caller gives the focus back to `More` once the dialog is gone: while it is open the page
  // behind it is inert, and an inert control cannot take the focus.
  const close = () => {
    if (sent.current) return;
    onClose();
  };

  // Escape pressed outside the dialog (on a notice's control, which stays usable above it)
  // closes it too, and nothing behind it.
  const closeRef = useRef(close);
  useEffect(() => {
    closeRef.current = close;
  });
  useEffect(() => {
    const onEscape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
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
      close();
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

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!enabled || sent.current) return;
    sent.current = true;
    setPending(true);
    setProblem(null);
    onPending(true);
    void client.deleteBoard(board.key).then((result) => {
      sent.current = false;
      onPending(false);
      if (result.ok) {
        onDeleted(board.key);
        return;
      }
      if (onRefused() || !mounted.current) return;
      setPending(false);
      setProblem(failureText(result));
      field.current?.focus();
    });
  };

  const errorId = `${ids}-error`;
  const waitId = `${ids}-wait`;
  return (
    <>
      <div className="token-wrap" onClick={close} />
      <dialog
        ref={dialog}
        open
        className="token-dialog delete-dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        onKeyDown={onKeyDown}
      >
        <h2 id={`${ids}-title`} className="token-title">
          Delete board <bdi>{board.name}</bdi>
        </h2>
        <p className="token-text">
          The board <bdi className="delete-key">{board.key}</bdi> leaves every list and every page.{" "}
          {cardsWording(cards)}
        </p>
        <p className="token-text">{DATA_KEPT}</p>
        <form noValidate onSubmit={onSubmit}>
          <label htmlFor={`${ids}-field`} className="token-label">
            Type <bdi>{board.key}</bdi> to confirm
          </label>
          <input
            id={`${ids}-field`}
            ref={field}
            type="text"
            autoComplete="off"
            spellCheck={false}
            autoCapitalize="off"
            value={typed}
            disabled={pending}
            aria-invalid={problem !== null ? true : undefined}
            aria-describedby={
              [problem !== null ? errorId : "", live ? "" : waitId].join(" ").trim() || undefined
            }
            onChange={(event) => {
              setTyped(event.target.value);
            }}
          />
          {live ? null : (
            <p id={waitId} className="token-note">
              Deleting waits until the connection is back.
            </p>
          )}
          {problem !== null ? (
            <p id={errorId} className="field-error" role="alert">
              {problem}
            </p>
          ) : null}
          <div className="token-acts">
            <button type="submit" className="btn danger" disabled={!enabled}>
              Delete board
            </button>
            <button type="button" className="btn" onClick={close} disabled={pending}>
              Cancel
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
