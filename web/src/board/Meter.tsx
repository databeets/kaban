/** Impact or urgency as a meter of three steps. */
export function Meter({
  kind,
  value,
  showNumber,
}: {
  kind: "impact" | "urgency";
  value: number | null;
  showNumber: boolean;
}) {
  const filled = value ?? 0;
  const name = value === null ? `${kind} not set` : `${kind} ${String(value)} of 3`;
  return (
    <>
      <span
        className={`bars ${kind === "impact" ? "imp" : "urg"}`}
        role="meter"
        aria-label={name}
        aria-valuemin={0}
        aria-valuemax={3}
        aria-valuenow={filled}
        aria-valuetext={value === null ? "not set" : `${String(value)} of 3`}
      >
        {[1, 2, 3].map((step) => (
          <i key={step} className={step <= filled ? "on" : undefined} />
        ))}
      </span>
      {showNumber ? (
        <span className="lt" aria-hidden="true">
          {value ?? "–"}
        </span>
      ) : null}
    </>
  );
}
