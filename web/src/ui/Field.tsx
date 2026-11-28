import type { ReactNode } from "react";

/** One labelled form row: the label, the control and, when there is one, the message under it. */
export function Row({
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
