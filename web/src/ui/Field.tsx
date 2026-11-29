import type { ReactNode } from "react";

/** One labelled form row: the label, the control and, when there is one, the message under it. */
export function Row({
  label,
  htmlFor,
  action,
  error,
  errorId,
  half = false,
  children,
}: {
  label: string;
  htmlFor: string;
  /** Optional compact control or link placed beside the label. */
  action?: ReactNode;
  /** Shares a row with the next field. */
  half?: boolean;
  error?: string | undefined;
  errorId: string;
  children: ReactNode;
}) {
  return (
    <div className={half ? "cf-field half" : "cf-field"}>
      {action === undefined ? (
        <label htmlFor={htmlFor}>{label}</label>
      ) : (
        <div className="cf-label-row">
          <label htmlFor={htmlFor}>{label}</label>
          {action}
        </div>
      )}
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
