import type { Board } from "../api/types";
import { BoardSwitcher } from "../boards/BoardSwitcher";
import { MoreMenu } from "../boards/MoreMenu";
import { shownBoards } from "../boards/recent";
import { ConnectionStatus } from "../live/ConnectionStatus";
import type { ConnectionInfo } from "../live/stream";
import { Icon, Mark } from "../ui/Icon";
import type { IconName } from "../ui/Icon";
import { useSettings } from "../ui/settings";
import type { Density, Theme } from "../ui/settings";

function Segment<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; name: string; icon: IconName; wide: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          aria-label={option.name}
          title={option.name}
          onClick={() => {
            onChange(option.value);
          }}
        >
          <Icon name={option.icon} />
          {option.wide ? <span className="wide">{option.name}</span> : null}
        </button>
      ))}
    </div>
  );
}

const DENSITIES: { value: Density; name: string; icon: IconName; wide: boolean }[] = [
  { value: "compact", name: "Compact", icon: "compact", wide: true },
  { value: "comfortable", name: "Comfortable", icon: "comfortable", wide: true },
];
const THEMES: { value: Theme; name: string; icon: IconName; wide: boolean }[] = [
  { value: "auto", name: "Auto", icon: "auto", wide: true },
  { value: "light", name: "Light", icon: "light", wide: false },
  { value: "dark", name: "Dark", icon: "dark", wide: false },
];

export function TopBar({
  boards,
  recent,
  current,
  overviewCurrent,
  onOverview,
  waiting,
  connection,
  canAdd,
  addDisabled,
  onNewCard,
  canViewWorkflow = false,
  onWorkflowOpen,
  onSelectBoard,
  onMoreOpen,
  onBoardCreated,
  onDeleteBoard,
  showTokenControl,
  onTokenControl,
}: {
  boards: readonly Board[];
  recent: readonly string[];
  current: string | null;
  /** The overview is the page shown: its link is marked as the current page. */
  overviewCurrent: boolean;
  onOverview: () => void;
  waiting: (key: string) => number;
  connection: ConnectionInfo | null;
  /** A board is shown, so `New card` exists. */
  canAdd: boolean;
  /** The live connection is down: `New card` does nothing. */
  addDisabled: boolean;
  onNewCard: () => void;
  /** The shown board's workflow is loaded, so the read-only Workflow viewer can open. */
  canViewWorkflow?: boolean;
  onWorkflowOpen?: () => void;
  onSelectBoard: (key: string) => void;
  onMoreOpen: () => void;
  onBoardCreated: (board: Board) => void;
  /** Opens the delete dialog for the shown board; left out when no board is shown. */
  onDeleteBoard?: () => void;
  /** A token is held, or a write was refused for want of one: show `Access token`. */
  showTokenControl: boolean;
  onTokenControl: () => void;
}) {
  const settings = useSettings();
  const keys = boards.map((board) => board.key);
  const shown = shownBoards(keys, recent, current);
  return (
    <header className="top">
      <div className="brand">
        <Mark />
        Kaban
      </div>
      <div className="top-mid">
        <a
          className={overviewCurrent ? "ov-link cur" : "ov-link"}
          href="/overview"
          aria-current={overviewCurrent ? "page" : undefined}
          onClick={(event) => {
            // A plain activation stays in the page; a new tab or window is the browser's to open.
            if (
              event.button !== 0 ||
              event.metaKey ||
              event.ctrlKey ||
              event.shiftKey ||
              event.altKey
            ) {
              return;
            }
            event.preventDefault();
            onOverview();
          }}
        >
          Overview
        </a>
        <nav className="boards" aria-label="Boards">
          {boards.length > 0 ? (
            <>
              <BoardSwitcher
                boards={boards}
                shown={shown}
                current={current}
                waiting={waiting}
                onSelect={onSelectBoard}
              />
              <MoreMenu
                boards={boards}
                current={current}
                waiting={waiting}
                onOpen={onMoreOpen}
                onSelect={onSelectBoard}
                onCreated={onBoardCreated}
                {...(onDeleteBoard === undefined ? {} : { onDelete: onDeleteBoard })}
              />
            </>
          ) : null}
        </nav>
      </div>
      <div className="tools">
        {canAdd ? (
          <button
            type="button"
            className="btn primary"
            data-new-card=""
            aria-disabled={addDisabled ? "true" : undefined}
            title="New card (N)"
            onClick={() => {
              if (!addDisabled) onNewCard();
            }}
          >
            <Icon name="plus" />
            <span className="wide">New card</span>
            <span className="kbd wide" aria-hidden="true">
              N
            </span>
          </button>
        ) : null}
        {canViewWorkflow && onWorkflowOpen !== undefined ? (
          <button
            type="button"
            className="btn"
            aria-label="View workflow"
            title="View workflow"
            onClick={onWorkflowOpen}
          >
            <Icon name="workflow" />
            <span className="wide">Workflow</span>
          </button>
        ) : null}
        {showTokenControl ? (
          <button type="button" className="btn" onClick={onTokenControl}>
            Access token
          </button>
        ) : null}
        <Segment
          label="Density"
          options={DENSITIES}
          value={settings.density}
          onChange={settings.setDensity}
        />
        <Segment
          label="Theme"
          options={THEMES}
          value={settings.theme}
          onChange={settings.setTheme}
        />
        {connection !== null ? <ConnectionStatus info={connection} /> : null}
      </div>
    </header>
  );
}
