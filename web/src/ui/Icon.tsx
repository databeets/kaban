const PATHS = {
  chat: "M3 3.5h10v7H7l-3 2.5v-2.5H3z",
  pr: "M4.5 5v6M11.5 11V6.5a2 2 0 0 0-2-2H7.5M9 3l-1.5 1.5L9 6M3 3.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M3 12.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0M10 12.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0",
  alert: "M8 2.5l6 10.5H2zM8 6.5v3M8 11.3v.2",
  link: "M7 9a3 3 0 0 0 4.2 0l2-2a3 3 0 0 0-4.2-4.2l-.8.8M9 7a3 3 0 0 0-4.2 0l-2 2a3 3 0 0 0 4.2 4.2l.8-.8",
  repo: "M4 2.5h8v11H5.5A1.5 1.5 0 0 1 4 12zM4 11.5h8",
  dep: "M5 3v5a3 3 0 0 0 3 3h4M10 8.5l2.5 2.5L10 13.5",
  loop: "M12.5 6.5A4.5 4.5 0 0 0 4 5.5M3.5 9.5A4.5 4.5 0 0 0 12 10.5M3.5 2.5v3h3M12.5 13.5v-3h-3",
  note: "M3.5 2.5h9v11h-9zM5.5 5.5h5M5.5 8h5M5.5 10.5h3",
  lock: "M3.5 8.5a1.2 1.2 0 0 1 1.2-1.2h6.6a1.2 1.2 0 0 1 1.2 1.2v4a1.2 1.2 0 0 1-1.2 1.2H4.7a1.2 1.2 0 0 1-1.2-1.2zM5.5 7V5a2.5 2.5 0 0 1 5 0v2",
  check: "M3.5 8.5l3 3 6-7",
  plus: "M8 3v10M3 8h10",
  chevron: "M4 6l4 4 4-4",
  chevronLeft: "M10 4l-4 4 4 4",
  chevronRight: "M6 4l4 4-4 4",
  chevronUp: "M4 10l4-4 4 4",
  arrow: "M3 8h10M9 4l4 4-4 4",
  compact: "M3 4h10M3 7h10M3 10h10M3 13h10",
  comfortable:
    "M4 3h8a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM4 9h8a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z",
  auto: "M8 3v10M8 3a5 5 0 1 0 0 10",
  light:
    "M8 5a3 3 0 1 0 0 6 3 3 0 1 0 0-6M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1 1M11.6 11.6l1 1M3.4 12.6l1-1M11.6 4.4l1-1",
  dark: "M13 9.5A5.5 5.5 0 0 1 6.5 3 5.5 5.5 0 1 0 13 9.5z",
  more: "M3 8h.01M8 8h.01M13 8h.01",
  move: "M8 2v12M2 8h12M8 2l-2 2M8 2l2 2M8 14l-2-2M8 14l2-2M2 8l2-2M2 8l2 2M14 8l-2-2M14 8l-2 2",
  search: "M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 1 0 0-9M10.5 10.5L14 14",
  workflow: "M2.5 3.5h3v3h-3zM10.5 3.5h3v3h-3zM6.5 10h3v3h-3zM5.5 5h5M8 5v5",
  board: "M2.5 3h3v10h-3zM6.5 3h3v7h-3zM10.5 3h3v9h-3z",
  timeline: "M2.5 4h6v2h-6zM5.5 7.5h7v2h-7zM3.5 11h5v2h-5z",
  calendar: "M3 4.5h10v9H3zM3 7h10M5.5 2.5v2M10.5 2.5v2",
} as const;

export type IconName = keyof typeof PATHS;

/** A decorative icon: its meaning is always given by text next to it or by a label on its button. */
export function Icon({ name, className }: { name: IconName; className?: string }) {
  return (
    <svg
      className={className === undefined ? "i" : `i ${className}`}
      viewBox="0 0 16 16"
      aria-hidden="true"
      focusable="false"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

/** The product's mark, the logo from design/logo/mark.svg. */
export function Mark() {
  return (
    <svg className="brand-mark" viewBox="0 0 1024 1024" aria-hidden="true" focusable="false">
      <g transform="rotate(-5 512 512)">
        <path fill="#CF9E14" d="M122 122 L902 122 L902 742 L742 902 L122 902 Z" />
        <path fill="#F7CD3E" d="M142 142 L142 882 L733.7 882 L882 733.7 L882 142 Z" />
        <path fill="#D9A617" d="M902 742 L742 742 L742 902 Z" />
        <path
          fill="#1B1E24"
          d="M460.7 550.7 L549.6 728 L685.6 728 L534 425.7 L693 256.6 L693 248 L534.2 248 L411 379.1 L411 248 L283 248 L283 728 L411 728 L411 556.7 L460.7 503.8 Z"
        />
      </g>
    </svg>
  );
}
