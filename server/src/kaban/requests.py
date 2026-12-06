"""Strict Pydantic models for request bodies. Strict mode refuses coercion."""

from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal, Self, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SkipValidation,
    WithJsonSchema,
    field_validator,
    model_validator,
)
from pydantic import StringConstraints as Str
from pydantic.config import JsonDict

from kaban.models import (
    BOARD_KEY_PATTERN,
    EDITABLE_FIELDS,
    CardChanges,
    EtaStatus,
    NewCard,
    check_card_type,
    check_date,
    check_eta,
    check_eta_note,
    check_parent_id,
    check_schedule,
)
from kaban.runs import (
    EndReason,
    ReportState,
    RunState,
    check_cost,
    check_note,
    check_question,
    check_reporter,
)
from kaban.text import check_body, check_line, check_single_line
from kaban.workflow import ActorKind, Display, LaneKind

Line = Annotated[str, AfterValidator(check_line)]
Body = Annotated[str, AfterValidator(check_body)]
SingleLine = Annotated[str, AfterValidator(check_single_line)]
Actor = SingleLine
BoardKey = Annotated[str, Str(pattern=BOARD_KEY_PATTERN.pattern)]
CardType = Annotated[str, AfterValidator(check_card_type)]
Score = Annotated[int, Field(ge=1, le=3)]
Budget = Annotated[float, Field(ge=0, allow_inf_nan=False)]
# A positive JSON integer. Strict mode refuses `true`, `1.0` and `"1"` for an int.
Revision = Annotated[int, Field(ge=1)]


def _validate_iso_date(value: str) -> str:
    try:
        check_date("date", value)
    except ValueError:
        raise ValueError("must be YYYY-MM-DD") from None
    return value


IsoDate = Annotated[str, AfterValidator(_validate_iso_date)]
ParentCardId = Annotated[str, AfterValidator(check_parent_id)]


class StrictModel(BaseModel):
    """Refuses unknown keys and coercion. An optional field sent as null is unset."""

    model_config = ConfigDict(strict=True, extra="forbid")

    # A model for which null means something else (an edit clears the field, a
    # move refuses it) turns this off and handles null itself.
    null_means_unset: ClassVar[bool] = True
    # Optional fields for which null is not "unset": it is kept, and the field's
    # own check refuses it.
    null_is_kept: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def _null_means_unset(cls, data: Any) -> Any:
        if not cls.null_means_unset or not isinstance(data, dict):
            return data
        return {
            key: value
            for key, value in data.items()
            if value is not None
            or key in cls.null_is_kept
            or not _is_optional_field(cls, key)
        }


def _is_optional_field(model: type[BaseModel], key: str) -> bool:
    """True for a documented field that may be left out (so null means unset).

    An unknown key is not optional: it stays, and `extra="forbid"` refuses it.
    """
    field = model.model_fields.get(key)
    return field is not None and not field.is_required()


# A workflow definition in the request form. These models describe it in the
# OpenAPI document only. The definition itself is not validated by them:
# `parse_workflow` judges all of it, as it does a file, so every refusal names
# its place the same way (`workflow.lanes[2].kind ...`), whichever rule it breaks.


class LaneIn(StrictModel):
    slug: str
    name: SingleLine | None = None
    kind: LaneKind
    display: Display | None = None  # left out or null: column
    skill: SingleLine | None = None
    runner: SingleLine | None = None
    skills_by_type: dict[str, str | dict[str, str | None]] | None = None


class TransitionIn(StrictModel):
    # `from` is a Python keyword; the JSON key is still `from`.
    source: str = Field(alias="from")
    to: str
    by: list[ActorKind]


class ActorsIn(StrictModel):
    """Names that count as owner or dispatcher; every other name is an agent."""

    owner: list[Actor] | None = None
    dispatcher: list[Actor] | None = None


class LaneOutcomesIn(StrictModel):
    """For one `agent` lane: the lane a card goes to after each outcome of a run."""

    model_config = ConfigDict(title="LaneOutcomes")
    done: str | None = None
    # `needs-input` is not a Python name; the JSON key is still `needs-input`.
    needs_input: str | None = Field(default=None, alias="needs-input")
    failed: str | None = None


# Keyed by the slug of an `agent` lane.
OutcomesIn = dict[str, LaneOutcomesIn]


class LaneAgingIn(StrictModel):
    """For one lane: how long a card may stay in it (`stuck_after`), and for an
    `agent` lane how long a run may stay open (`run_stuck_after`), before the
    overview counts it stuck. A duration is `<n>m`, `<n>h` or `<n>d`."""

    model_config = ConfigDict(title="LaneAging")
    stuck_after: str | None = None
    run_stuck_after: str | None = None


# Keyed by lane slug.
AgingIn = dict[str, LaneAgingIn]


class WorkflowIn(StrictModel):
    start: str
    lanes: list[LaneIn]
    transitions: list[TransitionIn] | None = None
    actors: ActorsIn | None = None
    outcomes: OutcomesIn | None = None
    aging: AgingIn | None = None


# A field holding a definition: Pydantic describes it as `WorkflowIn` and passes
# the JSON on exactly as sent, unchecked. Its value can be any JSON value, which
# is the type the type checker is given.
if TYPE_CHECKING:
    Definition = object
else:
    Definition = SkipValidation[WorkflowIn]


def _no_default(schema: JsonDict) -> None:
    """No `default` in the API description: `null` is refused, not the default."""
    schema.pop("default", None)


# Each write body comes in two forms. The `...WithToken` form, for a server with
# identity on, lets `actor` be left out or null: the token's actor stands in for
# it. The plain form, for a server with identity off, requires `actor` as it
# always has; it narrows only that field, which keeps its place, so its
# refusals and its API description are exactly as before.


class BoardCreateWithToken(StrictModel):
    model_config = ConfigDict(title="BoardCreate")
    # A missing `workflow` means the default workflow. `null` is not "missing":
    # it is kept and refused by `parse_workflow`, like any value that is not an
    # object.
    null_is_kept: ClassVar[frozenset[str]] = frozenset({"workflow"})

    key: BoardKey
    name: SingleLine
    actor: Actor | None = None
    workflow: Definition = Field(default=None, json_schema_extra=_no_default)

    @property
    def has_workflow(self) -> bool:
        """True when the body names `workflow` (even as null, which is refused)."""
        return "workflow" in self.model_fields_set


class BoardCreate(BoardCreateWithToken):
    model_config = ConfigDict(title="BoardCreate")
    actor: Actor


class BoardDeleteWithToken(StrictModel):
    model_config = ConfigDict(title="BoardDelete")
    actor: Actor | None = None
    confirm: str


class BoardDelete(BoardDeleteWithToken):
    model_config = ConfigDict(title="BoardDelete")
    actor: Actor


class BoardRenameWithToken(StrictModel):
    model_config = ConfigDict(title="BoardRename")
    actor: Actor | None = None
    name: SingleLine


class BoardRename(BoardRenameWithToken):
    model_config = ConfigDict(title="BoardRename")
    actor: Actor


class BoardOut(BaseModel):
    """A board object as the API returns it."""

    key: str
    name: str
    created: str


class BoardDeletedOut(BaseModel):
    """The 200 answer of a board delete."""

    board: BoardOut
    cards: int
    deleted_at: str


class BoardBusyBody(BaseModel):
    """The 409 answer of a board delete refused while agents are working."""

    error: str
    cards: list[str]


class WorkflowReplaceWithToken(StrictModel):
    model_config = ConfigDict(title="WorkflowReplace")
    actor: Actor | None = None
    workflow: Definition


class WorkflowReplace(WorkflowReplaceWithToken):
    model_config = ConfigDict(title="WorkflowReplace")
    actor: Actor


# The full form the API answers with: every key present.


class SkillRouteOut(BaseModel):
    skill: str
    runner: str | None


class LaneOut(BaseModel):
    slug: str
    name: str
    kind: LaneKind
    display: Display
    skill: str | None
    runner: str | None
    skills_by_type: dict[str, SkillRouteOut] | None


class TransitionOut(BaseModel):
    source: str = Field(alias="from")
    to: str
    by: list[ActorKind]


class ActorsOut(BaseModel):
    owner: list[str]
    dispatcher: list[str]


class LaneOutcomesOut(BaseModel):
    """Every outcome of one `agent` lane; `null` where the workflow names none."""

    done: str | None
    needs_input: str | None = Field(alias="needs-input")
    failed: str | None


class LaneAgingOut(BaseModel):
    """Both aging limits of one lane; `null` where the workflow names none."""

    stuck_after: str | None
    run_stuck_after: str | None


class WorkflowOut(BaseModel):
    """A board's workflow as `GET` and a successful `PUT` answer it."""

    start: str
    lanes: list[LaneOut]
    transitions: list[TransitionOut]
    actors: ActorsOut
    # Keyed by `agent` lane slug; `{}` when the workflow names no outcomes.
    outcomes: dict[str, LaneOutcomesOut]
    # Keyed by lane slug; `{}` when the workflow names no aging limits.
    aging: dict[str, LaneAgingOut]


class CardCreateWithToken(StrictModel):
    model_config = ConfigDict(title="CardCreate")
    title: SingleLine
    actor: Actor | None = None
    body: Body = ""
    type: CardType | None = None
    goal: Line | None = None
    impact: Score | None = None
    urgency: Score | None = None
    source: Line | None = None
    repo: Line | None = None
    change: Line | None = None
    depends_on: list[Line] = []
    ai_budget_usd: Budget | None = None
    external_ref: Line | None = None
    start_date: IsoDate | None = None
    due_date: IsoDate | None = None
    parent_id: ParentCardId | None = None

    @field_validator("start_date", "due_date", "parent_id", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

    # BoardService checks this again, because it can be called without this model.
    @model_validator(mode="after")
    def _no_repeated_dependency(self) -> Self:
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("depends_on must not repeat an id")
        check_schedule(self.start_date, self.due_date)
        return self

    def to_new_card(self) -> NewCard:
        return NewCard(
            title=self.title,
            body=self.body,
            type=self.type,
            goal=self.goal,
            impact=self.impact,
            urgency=self.urgency,
            source=self.source,
            repo=self.repo,
            change=self.change,
            depends_on=tuple(self.depends_on),
            ai_budget_usd=self.ai_budget_usd,
            external_ref=self.external_ref,
            start_date=self.start_date,
            due_date=self.due_date,
            parent_id=self.parent_id,
        )


class CardCreate(CardCreateWithToken):
    model_config = ConfigDict(title="CardCreate")
    actor: Actor


class CardMoveWithToken(StrictModel):
    model_config = ConfigDict(title="CardMove")
    null_means_unset: ClassVar[bool] = False

    # Any string: which lanes exist is the board's workflow's to say (a 400 from
    # the service), not this model's.
    lane: str
    actor: Actor | None = None
    revision: Revision | None = None
    # The visit to its current lane the move is based on (`add-runs`).
    lane_revision: Revision | None = None

    @model_validator(mode="after")
    def _revision_is_not_null(self) -> Self:
        # A guard that is silently skipped is worse than one that is refused.
        for name in ("revision", "lane_revision"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must be a positive integer")
        return self


class CardMove(CardMoveWithToken):
    model_config = ConfigDict(title="CardMove")
    actor: Actor


class CardEditWithToken(StrictModel):
    """Each named field is replaced whole; `null` clears it (title cannot be)."""

    model_config = ConfigDict(title="CardEdit")
    null_means_unset: ClassVar[bool] = False

    revision: Revision
    actor: Actor | None = None
    title: SingleLine | None = None
    body: Body | None = None
    type: CardType | None = None
    goal: Line | None = None
    impact: Score | None = None
    urgency: Score | None = None
    source: Line | None = None
    repo: Line | None = None
    change: Line | None = None
    depends_on: list[Line] | None = None
    ai_budget_usd: Budget | None = None
    external_ref: Line | None = None
    start_date: IsoDate | None = None
    due_date: IsoDate | None = None
    parent_id: ParentCardId | None = None

    @field_validator("start_date", "due_date", "parent_id", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def _named_fields_make_sense(self) -> Self:
        named = self.model_fields_set & set(EDITABLE_FIELDS)
        if not named:
            raise ValueError("an edit must name at least one field to change")
        if "title" in named and self.title is None:
            raise ValueError("title must not be null")
        if self.depends_on is not None and len(set(self.depends_on)) != len(
            self.depends_on
        ):
            raise ValueError("depends_on must not repeat an id")
        check_schedule(self.start_date, self.due_date)
        return self

    def to_changes(self) -> CardChanges:
        """The named fields only. A field that is present as null is cleared."""
        changes: dict[str, Any] = {}
        for name in EDITABLE_FIELDS:
            if name not in self.model_fields_set:
                continue
            value = getattr(self, name)
            if name == "body" and value is None:
                value = ""  # a body has no "unset": clearing it empties it
            elif name == "depends_on":
                value = tuple(value or ())
            changes[name] = value
        return cast(CardChanges, changes)


class CardEdit(CardEditWithToken):
    """Each named field is replaced whole; `null` clears it (title cannot be)."""

    model_config = ConfigDict(title="CardEdit")
    actor: Actor


EtaTimestamp = Annotated[str, AfterValidator(check_eta)]
EtaNote = Annotated[str, AfterValidator(check_eta_note)]


class CardEtaUpdateWithToken(StrictModel):
    """Set or clear a card's ETA fields without bumping its revision."""

    model_config = ConfigDict(title="CardEtaUpdate")
    actor: Actor | None = None
    eta: EtaTimestamp | None = None
    eta_status: EtaStatus | None = None
    eta_note: EtaNote | None = None


class CardEtaUpdate(CardEtaUpdateWithToken):
    """Set or clear a card's ETA fields without bumping its revision."""

    model_config = ConfigDict(title="CardEtaUpdate")
    actor: Actor


# Runs (`add-runs`). `null` for an optional key means not given. The rules for
# the values are the domain's (`runs.py`), so a request and a runs file agree.

Reporter = Annotated[str, AfterValidator(check_reporter)]
Note = Annotated[str, AfterValidator(check_note)]
# Any JSON value reaches `check_cost`, so its message is the only one; the API
# description says a number.
Cost = Annotated[
    SkipValidation[float],
    BeforeValidator(check_cost),
    WithJsonSchema({"type": "number"}),
]
QuestionId = Annotated[str, AfterValidator(check_question)]


class RunClaimWithToken(StrictModel):
    model_config = ConfigDict(title="RunClaim")
    actor: Actor | None = None
    lane_revision: Revision
    reporter: Reporter | None = None


class RunClaim(RunClaimWithToken):
    model_config = ConfigDict(title="RunClaim")
    actor: Actor


class RunReportWithToken(StrictModel):
    model_config = ConfigDict(title="RunReport")
    actor: Actor | None = None
    state: ReportState
    # The note may hold tabs and line breaks, as a card body may.
    note: Note | None = None
    cost_usd: Cost | None = None
    question: QuestionId | None = None


class RunReport(RunReportWithToken):
    model_config = ConfigDict(title="RunReport")
    actor: Actor


class RunOut(BaseModel):
    """A run, as every run route answers it and the runs file holds it."""

    id: str
    board: str
    card: str
    lane: str
    lane_revision: int
    state: RunState
    skill: str | None
    runner: str | None
    claimed_by: str
    reporter: str | None
    claimed: str
    started: str | None
    ended: str | None
    end_reason: EndReason | None
    ended_by: str | None
    cost_usd: float | None
    question: str | None
    note: str | None


class RunsOut(BaseModel):
    runs: list[RunOut]


class RunSummaryOut(BaseModel):
    """A card's `run`: the run of its current visit to its lane, open or ended."""

    id: str
    state: RunState
    runner: str | None
    claimed_by: str
    claimed: str
    started: str | None
    ended: str | None


class RunConflictBody(BaseModel):
    """A claim or report refused by the state of the card, its runs or its file."""

    error: str
    reason: Literal[
        "not-agent-lane",
        "lane-revision",
        "run-exists",
        "blocked",
        "runs-full",
        "file-changed",
        "run-ended",
    ]
    # Only for `run-exists`: the run the card's current visit already has.
    run: RunSummaryOut | None = None


class WhoAmIOut(BaseModel):
    identity: bool
    actor: str | None


# --- Comments ---------------------------------------------------------------


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


# A comment's text: the card body's character rules, and not blank.
CommentText = Annotated[Body, AfterValidator(_not_blank)]
CommentKind = Literal["comment", "question", "answer"]


class CommentAddWithToken(StrictModel):
    """A comment, a question (`kind` `question`) or an answer (`kind` `answer`
    with `answers`, the id of the question it answers). Null means not given."""

    model_config = ConfigDict(title="CommentAdd")
    actor: Actor | None = None
    text: CommentText
    kind: CommentKind | None = None
    answers: Line | None = None

    @model_validator(mode="after")
    def _kind_and_answers_agree(self) -> Self:
        if self.kind == "answer" and self.answers is None:
            raise ValueError("answers is required when kind is answer")
        if self.kind != "answer" and self.answers is not None:
            raise ValueError("answers is allowed only when kind is answer")
        return self

    @property
    def comment_kind(self) -> str:
        return self.kind or "comment"


class CommentAdd(CommentAddWithToken):
    model_config = ConfigDict(title="CommentAdd")
    actor: Actor


class CommentOut(BaseModel):
    """A comment as the API answers it, every key present."""

    id: str
    kind: CommentKind
    answers: str | None
    author: str
    created: str
    text: str


class CommentsOut(BaseModel):
    """A card's comments, oldest first."""

    comments: list[CommentOut]


# --- The overview -------------------------------------------------------------

GroupId = Literal[
    "waiting-on-me", "agents-working", "waiting-outside", "stuck", "recently-done"
]
StuckReason = Literal[
    "run-failed", "run-stalled", "run-aged", "outcome-not-moved", "lane-aged"
]


class EntryOut(BaseModel):
    """One card in a group of the overview."""

    # The card's entry in the board's card list: every card field, no body.
    card: dict[str, Any]
    board_name: str
    lane_name: str
    # When the card entered its lane.
    lane_entered: str
    # In the order run-failed, run-stalled, run-aged, outcome-not-moved,
    # lane-aged; `[]` when the card is not stuck.
    reasons: list[StuckReason]
    # Present as True on non-done entries when due_date is past or within 3 days.
    overdue: bool | None = None
    due_soon: bool | None = None


class GroupOut(BaseModel):
    group: GroupId
    # The number of cards in the group, however many entries are answered.
    count: int
    entries: list[EntryOut]


class OverviewOut(BaseModel):
    """The overview across all boards."""

    at: str
    # The id of the latest event the answer reflects; null when the server has
    # emitted none since it started.
    last_event: str | None
    groups: list[GroupOut]
    # Non-done overdue cards across all boards, sorted by due_date ascending.
    overdue: list[EntryOut] | None = None
