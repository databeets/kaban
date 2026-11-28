"""Strict Pydantic models for request bodies. Strict mode refuses coercion."""

from typing import Annotated, Any, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic import StringConstraints as Str

from kaban.lanes import Lane
from kaban.models import BOARD_KEY_PATTERN, NewCard
from kaban.text import check_body, check_line, check_single_line

Line = Annotated[str, AfterValidator(check_line)]
Body = Annotated[str, AfterValidator(check_body)]
SingleLine = Annotated[str, AfterValidator(check_single_line)]
Actor = SingleLine
BoardKey = Annotated[str, Str(pattern=BOARD_KEY_PATTERN.pattern)]
CardType = Annotated[Line, Str(pattern=r"^(change|note|duty:[^\s]+)$")]
Score = Annotated[int, Field(ge=1, le=3)]
Budget = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class StrictModel(BaseModel):
    """Refuses unknown keys and coercion. An optional field sent as null is unset."""

    model_config = ConfigDict(strict=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _null_means_unset(cls, data: Any) -> Any:
        if not isinstance(data, dict):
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
    lane: Lane
    actor: Actor
