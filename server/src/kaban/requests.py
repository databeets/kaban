"""Strict Pydantic models for request bodies. Strict mode refuses coercion."""

from typing import Annotated, Any, ClassVar, Self, cast

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic import StringConstraints as Str

from kaban.lanes import Lane
from kaban.models import BOARD_KEY_PATTERN, EDITABLE_FIELDS, CardChanges, NewCard
from kaban.text import check_body, check_line, check_single_line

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

    @model_validator(mode="before")
    @classmethod
    def _null_means_unset(cls, data: Any) -> Any:
        if not cls.null_means_unset or not isinstance(data, dict):
            return data
        return {
            key: value
            for key, value in data.items()
            if value is not None or not _is_optional_field(cls, key)
        }


def _is_optional_field(model: type[BaseModel], key: str) -> bool:
    """True for a documented field that may be left out (so null means unset).

    An unknown key is not optional: it stays, and `extra="forbid"` refuses it.
    """
    field = model.model_fields.get(key)
    return field is not None and not field.is_required()


class BoardCreate(StrictModel):
    key: BoardKey
    name: SingleLine
    actor: Actor


class CardCreate(StrictModel):
    title: SingleLine
    actor: Actor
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


class CardMove(StrictModel):
    null_means_unset: ClassVar[bool] = False

    lane: Lane
    actor: Actor
    revision: Revision | None = None

    @model_validator(mode="after")
    def _revision_is_not_null(self) -> Self:
        # A guard that is silently skipped is worse than one that is refused.
        if "revision" in self.model_fields_set and self.revision is None:
            raise ValueError("revision must be a positive integer")
        return self


class CardEdit(StrictModel):
    """Each named field is replaced whole; `null` clears it (title cannot be)."""

    null_means_unset: ClassVar[bool] = False

    revision: Revision
    actor: Actor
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
