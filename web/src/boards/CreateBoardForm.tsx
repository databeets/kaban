import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import { failureText } from "../api/client";
import { textProblem } from "../api/text";
import type { Board } from "../api/types";
import { addressAdvice, useDeps } from "../app/deps";

export const KEY_PATTERN = /^[a-z][a-z0-9]{1,19}$/;

/** The create-board form: shown on an empty server and by `New board` in `More`. */
export function CreateBoardForm({
  onCreated,
  onCancel,
}: {
  onCreated: (board: Board) => void;
  onCancel?: () => void;
}) {
  const { client } = useDeps();
  const ids = useId();
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [keyError, setKeyError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const keyInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    keyInput.current?.focus();
  }, []);

  const onSubmit = (event: FormEvent) => {
    // Never a native submission: the policy forbids it, and the page must not navigate.
    event.preventDefault();
    if (busy) return;
    const trimmed = name.trim();
    const keyProblem = KEY_PATTERN.test(key)
      ? null
      : "Use 2 to 20 lowercase letters and digits, starting with a letter.";
    const nameProblem = trimmed === "" ? "A name is required." : (textProblem(name) ?? null);
    setKeyError(keyProblem);
    setNameError(nameProblem);
    setRefusal(null);
    if (keyProblem !== null || nameProblem !== null) return;
    setBusy(true);
    void client.createBoard(key, trimmed).then((result) => {
      setBusy(false);
      if (result.ok) {
        onCreated(result.value);
        return;
      }
      const advice = result.kind === "address" ? ` ${addressAdvice()}` : "";
      setRefusal(`${failureText(result)}${advice}`);
    });
  };

  return (
    <form className="nb-form" aria-label="New board" noValidate onSubmit={onSubmit}>
      <label htmlFor={`${ids}-key`}>Key</label>
      <input
        id={`${ids}-key`}
        ref={keyInput}
        type="text"
        autoComplete="off"
        spellCheck={false}
        value={key}
        aria-invalid={keyError !== null ? true : undefined}
        aria-describedby={keyError !== null ? `${ids}-key-error` : undefined}
        onChange={(event) => {
          setKey(event.target.value);
        }}
      />
      {keyError !== null ? (
        <span className="msg err" id={`${ids}-key-error`}>
          {keyError}
        </span>
      ) : null}
      <label htmlFor={`${ids}-name`}>Name</label>
      <input
        id={`${ids}-name`}
        type="text"
        autoComplete="off"
        value={name}
        aria-invalid={nameError !== null ? true : undefined}
        aria-describedby={nameError !== null ? `${ids}-name-error` : undefined}
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      {nameError !== null ? (
        <span className="msg err" id={`${ids}-name-error`}>
          {nameError}
        </span>
      ) : null}
      {refusal !== null ? (
        <span className="msg err" role="alert">
          {refusal}
        </span>
      ) : null}
      <div className="row">
        <button type="submit" className="btn primary" disabled={busy}>
          Create board
        </button>
        {onCancel !== undefined ? (
          <button type="button" className="btn" onClick={onCancel}>
            Cancel
          </button>
        ) : null}
      </div>
    </form>
  );
}
