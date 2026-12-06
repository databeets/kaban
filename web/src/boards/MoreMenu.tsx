import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { Board } from "../api/types";
import { Icon } from "../ui/Icon";
import { WaitingBadge, boardLabel } from "./BoardSwitcher";
import { CreateBoardForm } from "./CreateBoardForm";

/**
 * Every board in key order, then `New board`, and while a board is shown, set apart at the end,
 * `Delete this board`. Opening it re-reads the board list.
 */
export function MoreMenu({
  boards,
  current,
  waiting,
  onOpen,
  onSelect,
  onCreated,
  onDelete,
}: {
  boards: readonly Board[];
  current: string | null;
  waiting: (key: string) => number;
  /** Called when the menu opens, to re-read the board list. */
  onOpen: () => void;
  onSelect: (key: string) => void;
  onCreated: (board: Board) => void;
  /** Opens the delete dialog for the shown board; left out when no board is shown. */
  onDelete?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open) return;
    const position = () => {
      const wrapEl = wrap.current;
      const menuEl = menu.current;
      if (wrapEl === null || menuEl === null) return;
      const wrapBox = wrapEl.getBoundingClientRect();
      const menuWidth = menuEl.getBoundingClientRect().width;
      if (menuWidth <= 0) return;
      const margin = 12;
      const maxLeft = Math.max(margin, window.innerWidth - menuWidth - margin);
      // Align left with `More` by default; when pushed near the right edge, right-align to `More`,
      // clamped inside the viewport so wide and narrow screens never clip it.
      const targetLeft =
        wrapBox.left <= maxLeft
          ? wrapBox.left
          : Math.max(margin, Math.min(maxLeft, wrapBox.right - menuWidth));
      menuEl.style.setProperty("--menu-left", `${String(targetLeft - wrapBox.left)}px`);
    };
    position();
    window.addEventListener("resize", position);
    const observer = typeof ResizeObserver === "function" ? new ResizeObserver(position) : null;
    const parent = wrap.current?.parentElement ?? null;
    if (observer !== null && parent !== null) observer.observe(parent);
    return () => {
      window.removeEventListener("resize", position);
      observer?.disconnect();
    };
  }, [open]);

  const close = (returnFocus: boolean) => {
    setOpen(false);
    setCreating(false);
    if (returnFocus) button.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (wrap.current !== null && !wrap.current.contains(event.target as Node)) {
        setOpen(false);
        setCreating(false);
      }
    };
    document.addEventListener("mousedown", onPointer);
    return () => {
      document.removeEventListener("mousedown", onPointer);
    };
  }, [open]);

  useEffect(() => {
    if (open && !creating) {
      wrap.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    }
  }, [open, creating]);

  const sorted = [...boards].sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close(true);
      return;
    }
    if (creating) return;
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>("[role=menuitem]"));
    const at = items.indexOf(document.activeElement as HTMLElement);
    let target: HTMLElement | undefined;
    if (event.key === "ArrowDown") target = items[(at + 1) % items.length];
    else if (event.key === "ArrowUp") target = items[(at - 1 + items.length) % items.length];
    if (target !== undefined) {
      event.preventDefault();
      target.focus();
    }
  };

  return (
    <div className="more-wrap" ref={wrap}>
      <button
        type="button"
        ref={button}
        className="btn quiet"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="More"
        title="All boards"
        onClick={() => {
          if (!open) onOpen();
          setOpen(!open);
          setCreating(false);
        }}
      >
        <span className="wide">More</span>
        <Icon name="chevron" />
      </button>
      {open ? (
        <div
          ref={menu}
          className="menu open"
          role={creating ? undefined : "menu"}
          aria-label="Boards"
          onKeyDown={onKeyDown}
        >
          {creating ? (
            <CreateBoardForm
              onCreated={(board) => {
                close(false);
                onCreated(board);
              }}
              onCancel={() => {
                setCreating(false);
              }}
            />
          ) : (
            <>
              <div className="mh">
                <span>All boards</span>
              </div>
              {sorted.map((board) => {
                const isCurrent = board.key === current;
                const count = isCurrent ? 0 : waiting(board.key);
                return (
                  <button
                    key={board.key}
                    type="button"
                    role="menuitem"
                    tabIndex={-1}
                    className={isCurrent ? "item cur" : "item"}
                    aria-current={isCurrent ? "page" : undefined}
                    aria-label={boardLabel(board, count)}
                    onClick={() => {
                      close(false);
                      if (!isCurrent) onSelect(board.key);
                    }}
                  >
                    <span className="tick">{isCurrent ? <Icon name="check" /> : null}</span>
                    <span className="k">{board.key}</span>
                    <span className="nm">{board.name}</span>
                    <WaitingBadge count={count} />
                  </button>
                );
              })}
              <div className="sep" />
              <button
                type="button"
                role="menuitem"
                tabIndex={-1}
                className="newb"
                onClick={() => {
                  setCreating(true);
                }}
              >
                <Icon name="plus" />
                New board
              </button>
              {onDelete !== undefined && current !== null ? (
                <>
                  <div className="sep" />
                  <button
                    type="button"
                    role="menuitem"
                    tabIndex={-1}
                    className="delb"
                    onClick={() => {
                      // The focus goes into the dialog, which gives it back to `More`.
                      setOpen(false);
                      setCreating(false);
                      onDelete();
                    }}
                  >
                    Delete this board
                  </button>
                </>
              ) : null}
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
