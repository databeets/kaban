#!/usr/bin/env python3
"""Standalone morning briefing generator for a Kaban server and Markdown vault.

Stdlib-only (Python 3.14). Reads `/api/v1/overview` and `/api/v1/boards` from a
running Kaban server, optionally scans a Markdown vault for open `- [ ]` TODOs,
and prints a concise 1-page Markdown (or JSON) briefing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc

DEFAULT_URL = "http://127.0.0.1:4180"
DEFAULT_LIMIT = 10
DEFAULT_TIMEOUT_S = 5.0
IGNORED_VAULT_DIRS = frozenset({"attachments"})

_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_TODO_RE = re.compile(r"^\s*[-*+]\s+\[\s\]\s+(.+?)\s*$")


@dataclass(frozen=True)
class VaultTodo:
    """One unchecked Markdown task found in a vault file."""

    file: str
    line: int
    text: str


@dataclass(frozen=True)
class VaultSummary:
    """Aggregated open TODOs across a Markdown vault."""

    vault_dir: str
    total: int
    by_file: list[dict[str, Any]]
    items: list[VaultTodo]


@dataclass(frozen=True)
class PriorityItem:
    """One ranked action item for the top-3 priorities section."""

    board: str
    card_id: str
    title: str
    lane: str
    reason: str
    tier: int


def parse_timestamp(value: str | None) -> datetime | None:
    """Parse an ISO-8601 UTC timestamp such as `2026-11-29T07:50:00Z`."""
    if not value:
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def format_age(timestamp: str | None, now: datetime) -> str:
    """Format elapsed time from `timestamp` to `now` as a compact human duration."""
    dt = parse_timestamp(timestamp)
    if dt is None:
        return "unknown"
    delta_s = max(0, int((now - dt).total_seconds()))
    if delta_s < 60:
        return f"{delta_s}s"
    minutes = delta_s // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    rem_minutes = minutes % 60
    if hours < 24:
        return f"{hours}h {rem_minutes}m" if rem_minutes else f"{hours}h"
    days = hours // 24
    rem_hours = hours % 24
    return f"{days}d {rem_hours}h" if rem_hours else f"{days}d"


def read_token_file(path: Path) -> str:
    """Read a Bearer token from `path`, stripping surrounding whitespace."""
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise ValueError(f"token file is empty: {path}")
    return token


def fetch_json(
    url: str,
    *,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    """Fetch a JSON object from `url`, optionally authenticating with Bearer token."""
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise TypeError(f"expected JSON object from {url}")
    return data


def fetch_kaban_state(
    base_url: str,
    *,
    limit: int = DEFAULT_LIMIT,
    token: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], str | None]:
    """Fetch overview and boards list; return `(overview, boards, error)`."""
    clean_base = base_url.rstrip("/")
    overview_url = (
        f"{clean_base}/api/v1/overview?{urllib.parse.urlencode({'limit': limit})}"
    )
    boards_url = f"{clean_base}/api/v1/boards"
    try:
        overview = fetch_json(overview_url, token=token, timeout=timeout)
        boards_payload = fetch_json(boards_url, token=token, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
            parsed = json.loads(body) if body else None
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
                detail = f" ({parsed['error']})"
        except (OSError, ValueError):
            detail = ""
        return None, [], f"HTTP {exc.code} {exc.reason}{detail}"
    except urllib.error.URLError as exc:
        return None, [], f"connection failed: {exc.reason}"
    except (TimeoutError, OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        return None, [], str(exc)

    raw_boards = boards_payload.get("boards", [])
    boards = (
        [b for b in raw_boards if isinstance(b, dict)]
        if isinstance(raw_boards, list)
        else []
    )
    return overview, boards, None


def scan_vault_todos(vault_dir: Path, *, limit: int = DEFAULT_LIMIT) -> VaultSummary:
    """Scan Markdown files under `vault_dir` for open `- [ ]` TODO checkboxes.

    Skips hidden directories (starting with `.`) and `attachments/` directories,
    as well as fenced code blocks inside Markdown files.
    """
    if not vault_dir.exists() or not vault_dir.is_dir():
        raise FileNotFoundError(f"vault directory not found: {vault_dir}")

    all_todos: list[VaultTodo] = []
    counts: dict[str, int] = {}

    for root, dirs, files in os.walk(vault_dir):
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and d not in IGNORED_VAULT_DIRS
        )
        root_path = Path(root)
        for filename in sorted(files):
            if not filename.endswith(".md") or filename.startswith("."):
                continue
            file_path = root_path / filename
            rel_path = file_path.relative_to(vault_dir).as_posix()
            in_fence = False
            try:
                lines = file_path.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, start=1):
                if _FENCE_RE.match(line):
                    in_fence = not in_fence
                    continue
                if in_fence:
                    continue
                match = _TODO_RE.match(line)
                if match is None:
                    continue
                text = match.group(1).strip()
                if not text:
                    continue
                all_todos.append(VaultTodo(file=rel_path, line=lineno, text=text))
                counts[rel_path] = counts.get(rel_path, 0) + 1

    by_file = [
        {"file": path, "count": count}
        for path, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    ]
    return VaultSummary(
        vault_dir=str(vault_dir),
        total=len(all_todos),
        by_file=by_file,
        items=all_todos[: max(0, limit)],
    )


def _group_map(overview: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    if overview is None:
        return {}
    raw_groups = overview.get("groups", [])
    if not isinstance(raw_groups, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for item in raw_groups:
        if isinstance(item, dict) and isinstance(item.get("group"), str):
            result[item["group"]] = item
    return result


def _entry_score(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def rank_top_priorities(
    overview: Mapping[str, Any] | None, *, max_items: int = 3
) -> list[PriorityItem]:
    """Deterministically pick the top priorities across overview groups.

    Ordering:
    0. Stuck with `run-failed`
    1. Stuck for any other reason (`run-stalled`, `run-aged`,
       `outcome-not-moved`, `lane-aged`)
    2. Waiting on me with open questions
    3. Waiting on me (gate cards)
    4. Active agent runs
    """
    groups = _group_map(overview)
    best: dict[tuple[str, str], tuple[tuple[Any, ...], PriorityItem]] = {}

    def consider(
        entry: Mapping[str, Any],
        *,
        tier: int,
        reason: str,
    ) -> None:
        card = entry.get("card")
        if not isinstance(card, Mapping):
            return
        board = str(card.get("board", ""))
        card_id = str(card.get("id", ""))
        if not board or not card_id:
            return
        title = str(card.get("title", "")).strip() or card_id
        lane = str(entry.get("lane_name") or card.get("lane") or "")
        entered = str(entry.get("lane_entered") or card.get("lane_entered") or "")
        urgency = _entry_score(card.get("urgency"))
        impact = _entry_score(card.get("impact"))
        sort_key = (tier, -urgency, -impact, entered, board, card_id)
        item = PriorityItem(
            board=board,
            card_id=card_id,
            title=title,
            lane=lane,
            reason=reason,
            tier=tier,
        )
        key = (board, card_id)
        existing = best.get(key)
        if existing is None or sort_key < existing[0]:
            best[key] = (sort_key, item)

    for entry in groups.get("stuck", {}).get("entries", []):
        if not isinstance(entry, Mapping):
            continue
        card = entry.get("card")
        reasons = [str(r) for r in entry.get("reasons", [])]
        tier = 0 if "run-failed" in reasons else 1
        reason_label = ", ".join(reasons) if reasons else "stuck"
        raw_note = card.get("eta_note") if isinstance(card, Mapping) else None
        eta_note = raw_note.strip() if isinstance(raw_note, str) else ""
        detail = f"stuck: {reason_label}"
        if eta_note:
            detail = f"{detail} ({eta_note})"
        consider(entry, tier=tier, reason=detail)

    for entry in groups.get("waiting-on-me", {}).get("entries", []):
        if not isinstance(entry, Mapping):
            continue
        card = entry.get("card")
        open_q = card.get("open_questions", []) if isinstance(card, Mapping) else []
        q_count = len(open_q) if isinstance(open_q, list) else 0
        lane_name = str(entry.get("lane_name") or "gate")
        if q_count > 0:
            suffix = "question" if q_count == 1 else "questions"
            consider(
                entry,
                tier=2,
                reason=f"waiting on me ({q_count} open {suffix}, {lane_name})",
            )
        else:
            consider(entry, tier=3, reason=f"waiting on me ({lane_name})")

    for entry in groups.get("agents-working", {}).get("entries", []):
        if not isinstance(entry, Mapping):
            continue
        card = entry.get("card")
        run = card.get("run") if isinstance(card, Mapping) else None
        runner = ""
        if isinstance(run, Mapping):
            runner = str(run.get("runner") or run.get("claimed_by") or "")
        detail = f"agent active ({runner})" if runner else "agent active"
        consider(entry, tier=4, reason=detail)

    ranked = sorted(best.values(), key=lambda pair: pair[0])
    return [item for _, item in ranked[: max(0, max_items)]]


def build_brief_data(
    *,
    url: str,
    overview: dict[str, Any] | None,
    boards: Sequence[dict[str, Any]],
    server_error: str | None,
    vault_summary: VaultSummary | None,
    now: datetime,
) -> dict[str, Any]:
    """Assemble the structured briefing payload used for both Markdown and JSON output."""
    priorities = rank_top_priorities(overview)
    return {
        "generated_at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "url": url,
        "server_ok": server_error is None,
        "server_error": server_error,
        "boards": list(boards),
        "overview": overview,
        "priorities": [asdict(item) for item in priorities],
        "vault_todos": (
            {
                "vault_dir": vault_summary.vault_dir,
                "total": vault_summary.total,
                "by_file": vault_summary.by_file,
                "items": [asdict(todo) for todo in vault_summary.items],
            }
            if vault_summary is not None
            else None
        ),
    }


def _group_count_and_entries(
    groups: Mapping[str, Mapping[str, Any]], name: str
) -> tuple[int, list[dict[str, Any]]]:
    group = groups.get(name)
    if not isinstance(group, Mapping):
        return 0, []
    count = group.get("count", 0)
    raw_entries = group.get("entries", [])
    entries = (
        [e for e in raw_entries if isinstance(e, dict)]
        if isinstance(raw_entries, list)
        else []
    )
    return int(count) if isinstance(count, int) else len(entries), entries


def format_markdown(
    *,
    url: str,
    overview: Mapping[str, Any] | None,
    boards: Sequence[Mapping[str, Any]],
    server_error: str | None,
    vault_summary: VaultSummary | None,
    now: datetime,
    limit: int = DEFAULT_LIMIT,
) -> str:
    """Render a concise 1-page Markdown morning briefing."""
    stamp = now.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [f"# Morning Brief — {stamp}", ""]

    if server_error is not None:
        lines.append(f"> **Kaban server unreachable** (`{url}`): {server_error}")
        lines.append("")
    else:
        groups = _group_map(overview)
        waiting_n, waiting = _group_count_and_entries(groups, "waiting-on-me")
        working_n, working = _group_count_and_entries(groups, "agents-working")
        stuck_n, stuck = _group_count_and_entries(groups, "stuck")
        done_n, done = _group_count_and_entries(groups, "recently-done")

        board_keys = (
            ", ".join(str(b.get("key", "")) for b in boards if b.get("key")) or "none"
        )
        summary_bits = [
            f"Boards ({len(boards)}): `{board_keys}`",
            f"Waiting on me: **{waiting_n}**",
            f"Agents working: **{working_n}**",
            f"Stuck: **{stuck_n}**",
            f"Done (7d): **{done_n}**",
        ]
        if vault_summary is not None:
            summary_bits.append(f"Vault TODOs: **{vault_summary.total}**")
        lines.append(" · ".join(summary_bits))
        lines.append("")

        lines.append(f"## Waiting on me ({waiting_n})")
        if not waiting:
            lines.append("- _None — no gate cards waiting._")
        else:
            for entry in waiting[:limit]:
                card = entry.get("card", {})
                ref = f"`{card.get('board', '?')}/{card.get('id', '?')}`"
                title = card.get("title", "")
                lane = entry.get("lane_name") or card.get("lane") or "?"
                age = format_age(entry.get("lane_entered"), now)
                open_q = card.get("open_questions") or []
                q_note = (
                    f" — {len(open_q)} open question{'s' if len(open_q) != 1 else ''}"
                    if open_q
                    else ""
                )
                lines.append(f"- {ref} **{title}** ({lane}, {age}{q_note})")
        lines.append("")

        lines.append(f"## Agents working ({working_n})")
        if not working:
            lines.append("- _None — no active agent runs._")
        else:
            for entry in working[:limit]:
                card = entry.get("card", {})
                run = card.get("run") or {}
                ref = f"`{card.get('board', '?')}/{card.get('id', '?')}`"
                title = card.get("title", "")
                lane = entry.get("lane_name") or card.get("lane") or "?"
                runner = run.get("runner") or run.get("claimed_by") or "agent"
                state = run.get("state") or "running"
                started_at = run.get("started") or run.get("claimed")
                age = format_age(started_at, now)
                lines.append(f"- {ref} **{title}** ({lane} · {runner} · {state} {age})")
        lines.append("")

        lines.append(f"## Stuck / needs attention ({stuck_n})")
        if not stuck:
            lines.append("- _None — all clear._")
        else:
            for entry in stuck[:limit]:
                card = entry.get("card", {})
                ref = f"`{card.get('board', '?')}/{card.get('id', '?')}`"
                title = card.get("title", "")
                lane = entry.get("lane_name") or card.get("lane") or "?"
                reasons = ", ".join(entry.get("reasons") or ["stuck"])
                age = format_age(entry.get("lane_entered"), now)
                raw_note = card.get("eta_note") if isinstance(card, Mapping) else None
                eta_note = raw_note.strip() if isinstance(raw_note, str) else ""
                note_suffix = f" ({eta_note})" if eta_note else ""
                lines.append(
                    f"- {ref} **{title}** ({lane}, {age}) — `{reasons}`{note_suffix}"
                )
        lines.append("")

        lines.append(f"## Recently done ({done_n})")
        if not done:
            lines.append("- _None in the last 7 days._")
        else:
            for entry in done[:limit]:
                card = entry.get("card", {})
                ref = f"`{card.get('board', '?')}/{card.get('id', '?')}`"
                title = card.get("title", "")
                age = format_age(entry.get("lane_entered"), now)
                lines.append(f"- {ref} {title} ({age} ago)")
        lines.append("")

    if vault_summary is not None:
        lines.append(f"## Open vault TODOs ({vault_summary.total})")
        if vault_summary.total == 0:
            lines.append("- _None — no unchecked `- [ ]` items._")
        else:
            counts_summary = ", ".join(
                f"`{row['file']}` ({row['count']})" for row in vault_summary.by_file[:8]
            )
            lines.append(f"- **By file:** {counts_summary}")
            for todo in vault_summary.items[:limit]:
                lines.append(f"- `{todo.file}:{todo.line}` — {todo.text}")
        lines.append("")

    priorities = rank_top_priorities(overview)
    lines.append("## Top 3 suggested priorities")
    if not priorities:
        if server_error is not None:
            lines.append("1. Restore connectivity to Kaban server and re-run briefing.")
        else:
            lines.append("- _No urgent cards — pull next item from Backlog/Inbox._")
    else:
        for idx, item in enumerate(priorities, start=1):
            lines.append(
                f"{idx}. `{item.board}/{item.card_id}` **{item.title}** — {item.reason}"
            )

    return "\n".join(lines).rstrip() + "\n"


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Generate a 1-page morning briefing from Kaban and an optional Markdown vault."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("KABAN_URL", DEFAULT_URL),
        help=f"Kaban server base URL (default: $KABAN_URL or {DEFAULT_URL}).",
    )
    parser.add_argument(
        "--token-file",
        type=Path,
        default=None,
        help="Optional path to a file containing a Kaban Bearer token.",
    )
    parser.add_argument(
        "--vault-dir",
        type=Path,
        default=None,
        help="Optional Markdown vault directory to scan for open `- [ ]` TODOs.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Max items per section (default: {DEFAULT_LIMIT}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON instead of Markdown.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.limit < 1:
        print("error: --limit must be at least 1", file=sys.stderr)
        return 2

    token: str | None = None
    if args.token_file is not None:
        try:
            token = read_token_file(args.token_file)
        except (OSError, ValueError) as exc:
            print(f"error: failed to read token file: {exc}", file=sys.stderr)
            return 2

    vault_summary: VaultSummary | None = None
    if args.vault_dir is not None:
        try:
            vault_summary = scan_vault_todos(args.vault_dir, limit=args.limit)
        except OSError as exc:
            print(f"error: failed to scan vault directory: {exc}", file=sys.stderr)
            return 2

    overview, boards, server_error = fetch_kaban_state(
        args.url, limit=args.limit, token=token
    )
    now = parse_timestamp(overview.get("at")) if isinstance(overview, dict) else None
    effective_now = now or datetime.now(UTC)

    if args.as_json:
        payload = build_brief_data(
            url=args.url,
            overview=overview,
            boards=boards,
            server_error=server_error,
            vault_summary=vault_summary,
            now=effective_now,
        )
        print(json.dumps(payload, indent=2))
    else:
        print(
            format_markdown(
                url=args.url,
                overview=overview,
                boards=boards,
                server_error=server_error,
                vault_summary=vault_summary,
                now=effective_now,
                limit=args.limit,
            ),
            end="",
        )

    return 1 if server_error is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
