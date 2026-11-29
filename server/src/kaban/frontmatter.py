"""Board and card files: YAML frontmatter between `---` lines, then a body."""

from typing import Any

import yaml

from kaban.models import Board, Card, InvalidValue, StoreError, check_timestamp

FrontmatterValue = str | int | float | list[str]

# Bounds on frontmatter parsing: big enough for any card creatable via the
# 1 MiB HTTP body limit, while stopping oversized files and deep nesting fast.
MAX_FRONTMATTER_BYTES = 2_097_152
MAX_FRONTMATTER_LINES = 100_000
MAX_FRONTMATTER_DEPTH = 8


class FileFormatError(StoreError):
    """A file does not have the format this server writes."""


def board_to_text(board: Board) -> str:
    data: dict[str, FrontmatterValue] = {
        "key": board.key,
        "name": board.name,
        "created": board.created,
    }
    return _join(data, "")


def card_to_text(card: Card) -> str:
    """Write a card: fixed key order, optional fields only when set."""
    data: dict[str, FrontmatterValue] = {
        "id": card.id,
        "board": card.board,
        "title": card.title,
        "lane": card.lane,
    }
    optional: dict[str, FrontmatterValue | None] = {
        "type": card.type,
        "goal": card.goal,
        "impact": card.impact,
        "urgency": card.urgency,
        "source": card.source,
        "repo": card.repo,
        "change": card.change,
        "depends_on": list(card.depends_on) or None,
        "ai_budget_usd": card.ai_budget_usd,
        "external_ref": card.external_ref,
    }
    for key, value in optional.items():
        if value is not None:
            data[key] = value
    data["revision"] = card.revision
    data["lane_revision"] = card.lane_revision
    if card.previous_lane is not None:
        data["previous_lane"] = card.previous_lane
    data["created"] = card.created
    data["updated"] = card.updated
    # Only when it differs: a created or moved card's file keeps its keys.
    if card.lane_entered != card.updated:
        data["lane_entered"] = card.lane_entered
    return _join(data, card.body)


def board_from_text(text: str) -> Board:
    data, _ = _split(text)
    try:
        board = Board(
            key=_required_str(data, "key"),
            name=_required_str(data, "name"),
            created=_required_str(data, "created"),
        )
    except InvalidValue as error:
        raise FileFormatError(str(error)) from None
    _refuse_leftovers(data)
    return board


def card_from_text(text: str) -> Card:
    data, body = _split(text)
    depends_on = data.pop("depends_on", [])
    if not isinstance(depends_on, list) or not all(
        isinstance(item, str) for item in depends_on
    ):
        raise FileFormatError("depends_on must be a list of strings")
    try:
        card = _card_from_data(data, depends_on, body)
    except InvalidValue as error:
        raise FileFormatError(str(error)) from None
    _refuse_leftovers(data)
    return card


def _card_from_data(data: dict[str, Any], depends_on: list[str], body: str) -> Card:
    revision = _required_int(data, "revision")
    # A file written before `lane_revision` existed: every write was then a create
    # or a move, so the two numbers were equal. The file is not rewritten.
    stored = _optional_int(data, "lane_revision")
    lane_revision = revision if stored is None else stored
    # Absent: the card entered its lane at its `updated` (every file written
    # before this key existed, and every created or moved card's file).
    lane_entered = _optional_str(data, "lane_entered")
    if lane_entered is not None:
        check_timestamp("lane_entered", lane_entered)
    return Card(
        id=_required_str(data, "id"),
        board=_required_str(data, "board"),
        title=_required_str(data, "title"),
        lane=_required_str(data, "lane"),
        type=_optional_str(data, "type"),
        goal=_optional_str(data, "goal"),
        impact=_optional_int(data, "impact"),
        urgency=_optional_int(data, "urgency"),
        source=_optional_str(data, "source"),
        repo=_optional_str(data, "repo"),
        change=_optional_str(data, "change"),
        depends_on=tuple(depends_on),
        ai_budget_usd=_optional_number(data, "ai_budget_usd"),
        external_ref=_optional_str(data, "external_ref"),
        revision=revision,
        lane_revision=lane_revision,
        # Absent in files written before this field existed, and for cards that
        # have not changed lane: both read as "no previous lane".
        previous_lane=_optional_str(data, "previous_lane"),
        created=_required_str(data, "created"),
        updated=_required_str(data, "updated"),
        lane_entered=lane_entered or "",
        body=body,
    )


def _join(data: dict[str, FrontmatterValue], body: str) -> str:
    frontmatter = yaml.safe_dump(
        data,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=10**9,
    )
    return f"---\n{frontmatter}---\n\n{body}\n"


def _split(text: str) -> tuple[dict[str, Any], str]:
    """Split a file into its frontmatter mapping and its body."""
    lines = text.split("\n", MAX_FRONTMATTER_LINES + 2)
    if lines[0] != "---":
        raise FileFormatError("the file does not start with ---")
    try:
        end = lines.index("---", 1)
    except ValueError:
        if len(lines) > MAX_FRONTMATTER_LINES + 2:
            raise FileFormatError(
                f"the frontmatter is longer than {MAX_FRONTMATTER_LINES} lines"
            ) from None
        raise FileFormatError("the frontmatter has no closing ---") from None
    if end - 1 > MAX_FRONTMATTER_LINES:
        raise FileFormatError(
            f"the frontmatter is longer than {MAX_FRONTMATTER_LINES} lines"
        )
    frontmatter = "\n".join(lines[1:end])
    if len(frontmatter.encode("utf-8", errors="surrogatepass")) > MAX_FRONTMATTER_BYTES:
        raise FileFormatError(
            f"the frontmatter is larger than {MAX_FRONTMATTER_BYTES} bytes"
        )
    _check_yaml_safety(frontmatter)
    try:
        data = yaml.safe_load(frontmatter)
    except (yaml.YAMLError, ValueError) as error:
        raise FileFormatError(f"the frontmatter is not valid YAML: {error}") from error
    if not isinstance(data, dict):
        raise FileFormatError("the frontmatter is not a mapping")
    body = "\n".join(lines[end + 1 :])
    body = body.removeprefix("\n").removesuffix("\n")
    return data, body


def _check_yaml_safety(frontmatter: str) -> None:
    """Reject YAML anchors, aliases, multiple documents, and excessive nesting."""
    depth = 0
    documents = 0
    try:
        for event in yaml.parse(frontmatter, Loader=yaml.SafeLoader):
            if isinstance(event, yaml.DocumentStartEvent):
                documents += 1
                if documents > 1:
                    raise FileFormatError("the frontmatter must hold one YAML document")
            elif isinstance(event, yaml.AliasEvent):
                raise FileFormatError("the frontmatter must not contain YAML aliases")
            elif isinstance(event, yaml.NodeEvent) and event.anchor is not None:
                raise FileFormatError("the frontmatter must not contain YAML anchors")
            elif isinstance(event, yaml.CollectionStartEvent):
                depth += 1
                if depth > MAX_FRONTMATTER_DEPTH:
                    raise FileFormatError(
                        "the frontmatter is nested more than "
                        f"{MAX_FRONTMATTER_DEPTH} levels deep"
                    )
            elif isinstance(event, yaml.CollectionEndEvent):
                depth -= 1
    except yaml.YAMLError as error:
        raise FileFormatError(f"the frontmatter is not valid YAML: {error}") from error


def _required_str(data: dict[str, Any], key: str) -> str:
    value = data.pop(key, None)
    if not isinstance(value, str):
        raise FileFormatError(f"{key} must be a string")
    return value


def _optional_str(data: dict[str, Any], key: str) -> str | None:
    if key not in data:
        return None
    return _required_str(data, key)


def _required_int(data: dict[str, Any], key: str) -> int:
    value = data.pop(key, None)
    if not isinstance(value, int) or isinstance(value, bool):
        raise FileFormatError(f"{key} must be an integer")
    return value


def _optional_int(data: dict[str, Any], key: str) -> int | None:
    if key not in data:
        return None
    return _required_int(data, key)


def _optional_number(data: dict[str, Any], key: str) -> float | None:
    if key not in data:
        return None
    value = data.pop(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise FileFormatError(f"{key} must be a number")
    try:
        return float(value)
    except OverflowError:
        raise FileFormatError(f"{key} is too large") from None


def _refuse_leftovers(data: dict[str, Any]) -> None:
    if data:
        raise FileFormatError(f"unknown keys: {', '.join(sorted(map(str, data)))}")
