import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { cardSelector } from "../board/format";

const STATUS_MS = 15_000;

interface Notice {
  id: number;
  text: string;
}

/** A notice remembers where the focus was, and which card it is about, for when it is closed. */
interface Shown extends Notice {
  element: HTMLElement | null;
  cardId: string | null;
}

interface Feedback {
  /** Shows a notice that stays until the user closes it. */
  /** `cardId` names the card the notice is about; closing it gives that card the focus back. */
  notify: (text: string, cardId?: string) => void;
  /** Says something to assistive technology through the polite live region. */
  announce: (text: string) => void;
}

const FeedbackContext = createContext<Feedback>({
  notify: () => undefined,
  announce: () => undefined,
});

export function FeedbackProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Shown[]>([]);
  const [status, setStatus] = useState<Notice[]>([]);
  const next = useRef(1);

  const notify = useCallback((text: string, cardId?: string) => {
    const active = document.activeElement;
    const element =
      active instanceof HTMLElement && active !== document.body && !active.closest(".notices")
        ? active
        : null;
    const id = next.current;
    next.current += 1;
    setNotices((list) => [
      ...list,
      {
        id,
        text,
        element,
        cardId: cardId ?? element?.closest("[data-card-id]")?.getAttribute("data-card-id") ?? null,
      },
    ]);
  }, []);
  const announce = useCallback((text: string) => {
    // Each message is its own element, added to the region: a later one never replaces an earlier
    // one before it is read, which a change of the region's text can (WebKit may skip it).
    const id = next.current;
    next.current += 1;
    setStatus((list) => [...list, { id, text }].slice(-10));
    setTimeout(() => {
      setStatus((list) => list.filter((message) => message.id !== id));
    }, STATUS_MS);
  }, []);
  const value = useMemo(() => ({ notify, announce }), [notify, announce]);

  return (
    <FeedbackContext.Provider value={value}>
      {children}
      <div className="notices" role="region" aria-label="Notices">
        {notices.map((notice) => (
          <div className="notice" role="alert" key={notice.id}>
            <span className="notice-text">{notice.text}</span>
            <button
              type="button"
              className="notice-close"
              aria-label="Close notice"
              title="Close"
              onClick={() => {
                // The close button is about to go: put the focus back where it was, on the open
                // panel's heading for the same card when its trigger unmounted, or on the card tile.
                const { element, cardId } = notice;
                const panelHeading =
                  cardId === null
                    ? null
                    : (document
                        .querySelector(`[data-card-panel="${cardId.replace(/["\\]/g, "\\$&")}"]`)
                        ?.querySelector<HTMLElement>("[data-panel-heading]") ?? null);
                const target =
                  element?.isConnected === true
                    ? element
                    : (panelHeading ??
                      (cardId === null
                        ? null
                        : document.querySelector<HTMLElement>(cardSelector(cardId))));
                // A card of the board may be inert while a modal is open: fall back to the panel's heading.
                const reachable = target !== null && target.closest("[inert]") === null;
                (reachable
                  ? target
                  : document.querySelector<HTMLElement>("[data-panel-heading]")
                )?.focus();
                setNotices((list) => list.filter((candidate) => candidate.id !== notice.id));
              }}
            >
              ×
            </button>
          </div>
        ))}
      </div>
      <div className="sr-only" role="status" aria-live="polite" aria-relevant="additions">
        {status.map((message) => (
          <p key={message.id}>{message.text}</p>
        ))}
      </div>
    </FeedbackContext.Provider>
  );
}

export function useFeedback(): Feedback {
  return useContext(FeedbackContext);
}
