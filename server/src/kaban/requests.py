"""Strict Pydantic models for request bodies. Strict mode refuses coercion."""

from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal, Self, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SkipValidation,
    model_validator,
)
from pydantic import StringConstraints as Str
from pydantic.config import JsonDict

from kaban.models import BOARD_KEY_PATTERN, EDITABLE_FIELDS, CardChanges, NewCard
from kaban.text import check_body, check_line, check_single_line
from kaban.workflow import ActorKind, Display, LaneKind

Line = Annotated[str, AfterValidator(check_line)]
Body = Annotated[str, AfterValidator(check_body)]
SingleLine = Annotated[str, AfterValidator(check_single_line)]
Actor = SingleLine
BoardKey = Annotated[str, Str(pattern=BOARD_KEY_PATTERN.pattern)]
CardType = Annotated[Line, Str(pattern=r"^(change|note|duty:[^\s]+)$")]
Score = Annotated[int, Field(ge=1, le=3)]
Budget = Annotated[float, Field(ge=0, allow_inf_nan=False)]
# A positive JSON integer. Strict mode refuses `true`, `1.0` and `"1"` for an int.
Revision = Annotated[int, Field(ge=1)]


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
    name: SingleLine
    kind: LaneKind
    display: Display | None = None  # left out or null: column
    skill: SingleLine | None = None
    runner: SingleLine | None = None


class TransitionIn(StrictModel):
    # `from` is a Python keyword; the JSON key is still `from`.
    source: str = Field(alias="from")
    to: str
    by: list[ActorKind]


class ActorsIn(StrictModel):
    """Names that count as owner or dispatcher; every other name is an agent."""

    owner: list[Actor] | None = None
    dispatcher: list[Actor] | None = None


class WorkflowIn(StrictModel):
    start: str
    lanes: list[LaneIn]
    transitions: list[TransitionIn]
    actors: ActorsIn | None = None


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


class WorkflowReplaceWithToken(StrictModel):
    model_config = ConfigDict(title="WorkflowReplace")
    actor: Actor | None = None
    workflow: Definition


class WorkflowReplace(WorkflowReplaceWithToken):
    model_config = ConfigDict(title="WorkflowReplace")
    actor: Actor


# The full form the API answers with: every key present.


class LaneOut(BaseModel):
    slug: str
    name: str
    kind: LaneKind
    display: Display
    skill: str | None
    runner: str | None


class TransitionOut(BaseModel):
    source: str = Field(alias="from")
    to: str
    by: list[ActorKind]


class ActorsOut(BaseModel):
    owner: list[str]
    dispatcher: list[str]


class WorkflowOut(BaseModel):
    """A board's workflow as `GET` and a successful `PUT` answer it."""

    start: str
    lanes: list[LaneOut]
    transitions: list[TransitionOut]
    actors: ActorsOut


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

    # BoardService checks this again, because it can be called without this model.
    @model_validator(mode="after")
    def _no_repeated_dependency(self) -> Self:
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("depends_on must not repeat an id")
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

    @model_validator(mode="after")
    def _revision_is_not_null(self) -> Self:
        # A guard that is silently skipped is worse than one that is refused.
        if "revision" in self.model_fields_set and self.revision is None:
            raise ValueError("revision must be a positive integer")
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
