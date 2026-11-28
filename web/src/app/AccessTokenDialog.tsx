import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, RefObject } from "react";
import { isToken, storageWorks, tokenAddress, tokenAllowedHere } from "../api/token";

const FORM_PROBLEM =
  "An access token is kaban_ followed by 64 characters, each a digit or a letter from a to f.";

/** The focusable controls inside the dialog, in order, for keeping Tab within it. */
function focusables(root: HTMLElement): HTMLElement[] {
  return Array.from(
    root.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), input:not([disabled])"),
  );
}

/**
 * The in-page dialog for the access token. The field is never filled from a saved token, and is
 * not a controlled input, so what is typed never reaches an attribute. On a page that may not hold
 * a token (plain HTTP away from 127.0.0.1) it offers no field, only a link to this page there. Escape and `Cancel` close
 * it; focus stays inside while it is open and goes back to where it was when it closes.
 */
export function AccessTokenDialog({
  hasSaved,
  onSave,
  onForget,
  onClose,
}: {
  /** A token is held now: say so and offer `Forget token`. */
  hasSaved: boolean;
  onSave: (token: string) => void;
  onForget: () => void;
  onClose: () => void;
}) {
  const ids = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const link = useRef<HTMLAnchorElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // Decided once, when the dialog opens: by writing to storage, and by the page's address.
  const [remembers] = useState(storageWorks);
  const [allowed] = useState(tokenAllowedHere);
  const [elsewhere] = useState(tokenAddress);

  useEffect(() => {
    // Whatever had the focus gets it back when the dialog goes: the control that opened it, or
    // the card whose change was refused.
    const before = document.activeElement;
    (field.current ?? link.current)?.focus();
    return () => {
      if (before instanceof HTMLElement && before.isConnected) before.focus();
    };
  }, []);

  // Escape pressed outside the dialog (on a notice's control, which stays usable above it)
  // closes the dialog too, and nothing behind it.
  const closeRef = useRef(onClose);
  useEffect(() => {
    closeRef.current = onClose;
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

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = (field.current?.value ?? "").trim();
    if (!isToken(text)) {
      setProblem(FORM_PROBLEM);
      field.current?.focus();
      return;
    }
    if (field.current !== null) field.current.value = "";
    onSave(text);
  };

  return (
    <>
      <div className="token-wrap" onClick={onClose} />
      <dialog
        ref={dialog}
        open
        className="token-dialog"
        aria-modal="true"
        aria-labelledby={`${ids}-title`}
        onKeyDown={onKeyDown}
      >
        <h2 id={`${ids}-title`} className="token-title">
          Access token
        </h2>
        <p className="token-text">
          Changes on this server need an access token, made with kaban-server token add.
        </p>
        {allowed ? (
          <TokenForm
            ids={ids}
            field={field}
            problem={problem}
            hasSaved={hasSaved}
            remembers={remembers}
            onInput={() => {
              setProblem(null);
            }}
            onSubmit={onSubmit}
            onClose={onClose}
            onForget={onForget}
          />
        ) : (
          <>
            <p className="token-text">
              Over plain HTTP the board takes a token only at the address 127.0.0.1. To use a token,
              open the board at{" "}
              <a ref={link} href={elsewhere}>
                {elsewhere}
              </a>
              .
            </p>
            <div className="token-acts">
              <button type="button" className="btn" onClick={onClose}>
                Cancel
              </button>
            </div>
          </>
        )}
      </dialog>
    </>
  );
}

/** The token field and its controls, offered only where the page may hold a token. */
function TokenForm({
  ids,
  field,
  problem,
  hasSaved,
  remembers,
  onInput,
  onSubmit,
  onClose,
  onForget,
}: {
  ids: string;
  field: RefObject<HTMLInputElement | null>;
  problem: string | null;
  hasSaved: boolean;
  remembers: boolean;
  onInput: () => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onClose: () => void;
  onForget: () => void;
}) {
  const errorId = `${ids}-error`;
  return (
    <>
      {hasSaved ? (
        <p className="token-text">
          {remembers ? "A token is saved in this browser." : "A token is saved for this page."}
        </p>
      ) : null}
      {remembers ? null : (
        <p className="token-note">This browser will not remember the token after a reload.</p>
      )}
      <form noValidate onSubmit={onSubmit}>
        <label htmlFor={`${ids}-field`} className="token-label">
          Token
        </label>
        <input
          id={`${ids}-field`}
          ref={field}
          type="password"
          autoComplete="off"
          spellCheck={false}
          autoCapitalize="off"
          aria-invalid={problem !== null ? true : undefined}
          aria-describedby={problem !== null ? errorId : undefined}
          onInput={onInput}
        />
        {problem !== null ? (
          <p id={errorId} className="field-error" role="alert">
            {problem}
          </p>
        ) : null}
        <div className="token-acts">
          <button type="submit" className="btn primary">
            Save token
          </button>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          {hasSaved ? (
            <button type="button" className="btn" onClick={onForget}>
              Forget token
            </button>
          ) : null}
        </div>
      </form>
    </>
  );
}
