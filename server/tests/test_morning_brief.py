"""Unit tests for the standalone `scripts/morning_brief.py` briefing tool."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "morning_brief.py"


def _load_module() -> Any:
    spec = importlib.util.spec_from_file_location("morning_brief", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["morning_brief"] = module
    spec.loader.exec_module(module)
    return module


mb = _load_module()


def _sample_overview() -> dict[str, Any]:
    return {
        "at": "2026-11-29T10:00:00Z",
        "last_event": "42",
        "groups": [
            {
                "group": "waiting-on-me",
                "count": 2,
                "entries": [
                    {
                        "card": {
                            "id": "task-0002",
                            "board": "alpha",
                            "title": "Approve deployment plan",
                            "lane": "approve",
                            "urgency": 2,
                            "impact": 3,
                            "open_questions": [],
                            "run": None,
                        },
                        "board_name": "Alpha",
                        "lane_name": "Approve",
                        "lane_entered": "2026-11-29T07:00:00Z",
                        "reasons": [],
                    },
                    {
                        "card": {
                            "id": "task-0003",
                            "board": "alpha",
                            "title": "Clarify API pagination",
                            "lane": "needs-input",
                            "urgency": 1,
                            "impact": 2,
                            "open_questions": ["c1", "c2"],
                            "run": None,
                        },
                        "board_name": "Alpha",
                        "lane_name": "Needs input",
                        "lane_entered": "2026-11-29T08:30:00Z",
                        "reasons": [],
                    },
                ],
            },
            {
                "group": "agents-working",
                "count": 1,
                "entries": [
                    {
                        "card": {
                            "id": "task-0004",
                            "board": "beta",
                            "title": "Implement search bar",
                            "lane": "implement",
                            "urgency": 2,
                            "impact": 2,
                            "open_questions": [],
                            "run": {
                                "id": "r1",
                                "state": "running",
                                "runner": "sandboxed-builder",
                                "claimed_by": "dispatcher",
                                "claimed": "2026-11-29T09:10:00Z",
                                "started": "2026-11-29T09:15:00Z",
                                "ended": None,
                            },
                        },
                        "board_name": "Beta",
                        "lane_name": "Implement",
                        "lane_entered": "2026-11-29T09:00:00Z",
                        "reasons": [],
                    }
                ],
            },
            {
                "group": "stuck",
                "count": 2,
                "entries": [
                    {
                        "card": {
                            "id": "task-0005",
                            "board": "beta",
                            "title": "Fix flaky build",
                            "lane": "implement",
                            "urgency": 2,
                            "impact": 2,
                            "open_questions": [],
                            "run": {"id": "r2", "state": "failed"},
                        },
                        "board_name": "Beta",
                        "lane_name": "Implement",
                        "lane_entered": "2026-11-28T10:00:00Z",
                        "reasons": ["run-failed"],
                    },
                    {
                        "card": {
                            "id": "task-0004",
                            "board": "beta",
                            "title": "Implement search bar",
                            "lane": "implement",
                            "urgency": 2,
                            "impact": 2,
                            "open_questions": [],
                            "run": {"id": "r1", "state": "running"},
                        },
                        "board_name": "Beta",
                        "lane_name": "Implement",
                        "lane_entered": "2026-11-29T09:00:00Z",
                        "reasons": ["run-aged"],
                    },
                ],
            },
            {
                "group": "recently-done",
                "count": 1,
                "entries": [
                    {
                        "card": {
                            "id": "task-0001",
                            "board": "alpha",
                            "title": "Initial schema migration",
                            "lane": "archive",
                        },
                        "board_name": "Alpha",
                        "lane_name": "Archive",
                        "lane_entered": "2026-11-28T10:00:00Z",
                        "reasons": [],
                    }
                ],
            },
        ],
    }


def _sample_boards() -> list[dict[str, Any]]:
    return [
        {"key": "alpha", "name": "Alpha"},
        {"key": "beta", "name": "Beta"},
    ]


def test_rank_top_priorities_deterministic_order_and_dedup() -> None:
    overview = _sample_overview()
    ranked = mb.rank_top_priorities(overview)
    assert len(ranked) == 3
    # 1. run-failed stuck item first
    assert (ranked[0].board, ranked[0].card_id) == ("beta", "task-0005")
    assert "run-failed" in ranked[0].reason
    # 2. run-aged stuck item second (deduped from agents-working)
    assert (ranked[1].board, ranked[1].card_id) == ("beta", "task-0004")
    assert "run-aged" in ranked[1].reason
    # 3. waiting-on-me with open questions beats plain gate card
    assert (ranked[2].board, ranked[2].card_id) == ("alpha", "task-0003")
    assert "2 open questions" in ranked[2].reason


def test_format_markdown_sections_and_vault_todos(tmp_path: Path) -> None:
    (tmp_path / "roadmap.md").write_text(
        "# Roadmap\n- [ ] Ship morning brief\n- [x] Already done\n",
        encoding="utf-8",
    )
    vault = mb.scan_vault_todos(tmp_path, limit=10)
    now = datetime(2026, 11, 29, 10, 0, 0, tzinfo=UTC)

    md = mb.format_markdown(
        url="http://127.0.0.1:4180",
        overview=_sample_overview(),
        boards=_sample_boards(),
        server_error=None,
        vault_summary=vault,
        now=now,
    )

    assert "# Morning Brief — 2026-11-29 10:00 UTC" in md
    assert "## Waiting on me (2)" in md
    assert "Clarify API pagination" in md
    assert "2 open questions" in md
    assert "## Agents working (1)" in md
    assert "sandboxed-builder · running 45m" in md
    assert "## Stuck / needs attention (2)" in md
    assert "`run-failed`" in md
    assert "## Recently done (1)" in md
    assert "Initial schema migration (1d ago)" in md
    assert "## Open vault TODOs (1)" in md
    assert "`roadmap.md:2` — Ship morning brief" in md
    assert "## Top 3 suggested priorities" in md
    assert "1. `beta/task-0005` **Fix flaky build**" in md


def test_format_markdown_and_priorities_include_run_stalled_and_eta_note() -> None:
    overview = _sample_overview()
    stuck_entries = overview["groups"][2]["entries"]
    stuck_entries.append(
        {
            "card": {
                "id": "task-0006",
                "board": "beta",
                "title": "Land refactor PR",
                "lane": "land",
                "urgency": 3,
                "impact": 3,
                "open_questions": [],
                "run": {"id": "r3", "state": "running"},
                "eta_status": "stuck",
                "eta_note": "No activity for 6m",
            },
            "board_name": "Beta",
            "lane_name": "Land",
            "lane_entered": "2026-11-29T09:30:00Z",
            "reasons": ["run-stalled"],
        }
    )
    stuck_entries.append(
        {
            "card": {
                "id": "task-0007",
                "board": "beta",
                "title": "Silent stall",
                "lane": "implement",
                "urgency": 1,
                "impact": 1,
                "open_questions": [],
                "run": {"id": "r4", "state": "running"},
                "eta_status": "stuck",
                "eta_note": None,
            },
            "board_name": "Beta",
            "lane_name": "Implement",
            "lane_entered": "2026-11-29T09:40:00Z",
            "reasons": ["run-stalled"],
        }
    )
    overview["groups"][2]["count"] = len(stuck_entries)

    ranked = mb.rank_top_priorities(overview)
    assert (ranked[0].board, ranked[0].card_id) == ("beta", "task-0005")
    assert (ranked[1].board, ranked[1].card_id) == ("beta", "task-0006")
    assert ranked[1].reason == "stuck: run-stalled (No activity for 6m)"

    now = datetime(2026, 11, 29, 10, 0, 0, tzinfo=UTC)
    md = mb.format_markdown(
        url="http://127.0.0.1:4180",
        overview=overview,
        boards=_sample_boards(),
        server_error=None,
        vault_summary=None,
        now=now,
    )
    expected_stuck = (
        "- `beta/task-0006` **Land refactor PR** (Land, 30m)"
        " — `run-stalled` (No activity for 6m)"
    )
    assert expected_stuck in md
    assert (
        "- `beta/task-0007` **Silent stall** (Implement, 20m) — `run-stalled`\n" in md
    )
    expected_prio = (
        "2. `beta/task-0006` **Land refactor PR**"
        " — stuck: run-stalled (No activity for 6m)"
    )
    assert expected_prio in md


def test_scan_vault_todos_ignores_hidden_attachments_and_code_fences(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.md").write_text(
        "Intro\n"
        "- [ ] First open item\n"
        "  * [ ] Nested bullet todo\n"
        "- [x] Completed item\n"
        "```markdown\n"
        "- [ ] Inside fenced block should be ignored\n"
        "```\n",
        encoding="utf-8",
    )
    nested = tmp_path / "notes"
    nested.mkdir()
    (nested / "b.md").write_text("- [ ] Nested note item\n", encoding="utf-8")

    hidden = tmp_path / ".obsidian"
    hidden.mkdir()
    (hidden / "config.md").write_text("- [ ] Hidden dir item\n", encoding="utf-8")

    attachments = tmp_path / "attachments"
    attachments.mkdir()
    (attachments / "diagram.md").write_text("- [ ] Attachment item\n", encoding="utf-8")

    summary = mb.scan_vault_todos(tmp_path, limit=2)
    assert summary.total == 3
    assert summary.by_file == [
        {"file": "a.md", "count": 2},
        {"file": "notes/b.md", "count": 1},
    ]
    assert len(summary.items) == 2
    assert summary.items[0].file == "a.md"
    assert summary.items[0].text == "First open item"
    assert summary.items[1].text == "Nested bullet todo"


def test_main_json_output_and_token_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    token_file = tmp_path / "token"
    token_file.write_text("secret-token-value\n", encoding="utf-8")
    (tmp_path / "todo.md").write_text("- [ ] Check metrics\n", encoding="utf-8")

    seen_auth: list[str | None] = []

    class FakeResponse:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def fake_urlopen(req: Any, timeout: float = 5.0) -> FakeResponse:
        seen_auth.append(req.get_header("Authorization"))
        if "/api/v1/overview" in req.full_url:
            return FakeResponse(_sample_overview())
        if "/api/v1/boards" in req.full_url:
            return FakeResponse({"boards": _sample_boards()})
        raise AssertionError(f"unexpected URL: {req.full_url}")

    monkeypatch.setattr(mb.urllib.request, "urlopen", fake_urlopen)

    exit_code = mb.main(
        [
            "--url",
            "http://127.0.0.1:4180",
            "--token-file",
            str(token_file),
            "--vault-dir",
            str(tmp_path),
            "--limit",
            "5",
            "--json",
        ]
    )
    assert exit_code == 0
    assert seen_auth == ["Bearer secret-token-value", "Bearer secret-token-value"]

    data = json.loads(capsys.readouterr().out)
    assert data["server_ok"] is True
    assert data["server_error"] is None
    assert len(data["boards"]) == 2
    assert len(data["priorities"]) == 3
    assert data["vault_todos"]["total"] == 1
    assert data["vault_todos"]["items"][0]["text"] == "Check metrics"


def test_main_unreachable_server_graceful_markdown_and_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "notes.md").write_text("- [ ] Offline task\n", encoding="utf-8")

    def fail_urlopen(req: Any, timeout: float = 5.0) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr(mb.urllib.request, "urlopen", fail_urlopen)

    rc_md = mb.main(["--url", "http://127.0.0.1:49999", "--vault-dir", str(tmp_path)])
    out_md = capsys.readouterr().out
    assert rc_md == 1
    assert "Kaban server unreachable" in out_md
    assert "Connection refused" in out_md
    assert "Offline task" in out_md

    rc_json = mb.main(
        ["--url", "http://127.0.0.1:49999", "--vault-dir", str(tmp_path), "--json"]
    )
    data = json.loads(capsys.readouterr().out)
    assert rc_json == 1
    assert data["server_ok"] is False
    assert "Connection refused" in data["server_error"]
    assert data["vault_todos"]["total"] == 1


def test_fetch_kaban_state_http_error_extracts_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_http(req: Any, timeout: float = 5.0) -> Any:
        raise urllib.error.HTTPError(
            req.full_url,
            401,
            "Unauthorized",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"error":"missing token"}'),
        )

    monkeypatch.setattr(mb.urllib.request, "urlopen", fail_http)
    overview, boards, err = mb.fetch_kaban_state("http://127.0.0.1:4180")
    assert overview is None
    assert boards == []
    assert err == "HTTP 401 Unauthorized (missing token)"
