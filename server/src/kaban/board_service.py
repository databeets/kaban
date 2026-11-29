"""The operations on boards and cards. Every write runs under one lock."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from kaban.comments import (
    Comment,
    CommentsFileChanged,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
)
from kaban.events import (
    CommentedEvent,
    Event,
    EventHub,
    EventIdGenerator,
    UpdatedEvent,
    WorkflowReplaced,
)
from kaban.identity import ActorClaim
from kaban.models import (
    EDITABLE_FIELDS,
    Board,
    BoardFolderNotEmpty,
    Card,
    CardChanges,
    CardFileChanged,
    CardIdTaken,
    InvalidValue,
    NewCard,
    WorkflowFileChanged,
    format_timestamp,
    utc_now,
)
from kaban.store import Store
from kaban.workflow import MoveCheck, Workflow


class ServiceError(Exception):
    """A request the service refuses. The message is shown to the client."""


class NotFoundError(ServiceError):
    """A board or card does not exist."""


class ConflictError(ServiceError):
    """The request clashes with what exists."""


class StaleRevisionError(ConflictError):
    """The request is based on a revision that is not the card's current one.

    It carries the card as it is now, so the client can show it and merge.
    """

    def __init__(self, card: Card) -> None:
        super().__init__(
            f"the card is at revision {card.revision}, not the revision sent"
        )
        self.card = card


class MoveNotAllowedError(ConflictError):
    """No transition of the board's workflow leads from the card's lane there.

    A 409: the move clashes with where the card is now.
    """


class LanesInUseError(ConflictError):
    """A workflow replacement would remove lanes that still hold cards.

    It carries those lanes' slugs, in the current workflow's order.
    """

    def __init__(self, lanes: list[str]) -> None:
        super().__init__(
            f"the new workflow has no lane {', '.join(lanes)}, which still holds "
            "cards; move the cards out first"
        )
        self.lanes = lanes


class ForbiddenError(ServiceError):
    """The actor's kind may not do this under the board's workflow. A 403."""


class InvalidError(ServiceError):
    """The request names something that is not valid."""


class BoardService:
    """One writer: check, build the new value, save, then publish, all under a lock.

    Every write names its actor with an `ActorClaim`; `ActorClaim.unproven` is
    the only way to name one without proof (identity off, and tests). The claim
    is resolved after the write's own 400 checks and before the workflow's
    rules, and the resolved name is the one the workflow judges and the event
    carries.
    """

    def __init__(
        self,
        store: Store,
        hub: EventHub,
        event_ids: EventIdGenerator,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._hub = hub
        self._event_ids = event_ids
        self._now = now
        self._lock = asyncio.Lock()

    def list_boards(self) -> list[Board]:
        return self._store.list_boards()

    def get_board(self, key: str) -> Board:
        board = self._store.get_board(key)
        if board is None:
            raise NotFoundError("board not found")
        return board

    def get_card(self, board: str, card_id: str) -> Card:
        self.get_board(board)
        card = self._store.get_card(board, card_id)
        if card is None:
            raise NotFoundError("card not found")
        return card

    def list_cards(self, board: str, lane: str | None = None) -> list[Card]:
        self.get_board(board)
        if lane is not None:
            self._check_lane(board, lane)
        return self._store.list_cards(board, lane)

    def get_workflow(self, board: str) -> Workflow:
        self.get_board(board)
        return self._store.get_workflow(board)

    async def create_board(
        self,
        key: str,
        name: str,
        workflow: Workflow | None = None,
        *,
        actor: ActorClaim,
    ) -> Board:
        """Create a board, with its own workflow or (without one) the default."""
        async with self._lock:
            self._resolve(actor)
            if self._store.get_board(key) is not None:
                raise ConflictError("a board with that key already exists")
            board = self._build(
                lambda: Board(key=key, name=name, created=format_timestamp(self._now()))
            )
            await self._save_board(board, workflow)
            return board

    async def create_card(self, board: str, new: NewCard, actor: ActorClaim) -> Card:
        async with self._lock:
            self.get_board(board)
            self._check_dependencies(board, new.depends_on)
            name = self._resolve(actor)
            stamp = format_timestamp(self._now())
            while True:
                card = self._new_card(board, new, stamp)
                try:
                    await self._save_card(card)
                    break
                except CardIdTaken:
                    continue  # a file appeared for that id; the store skips it now
            self._publish(card, from_lane=None, actor=name)
            return card

    def _new_card(self, board: str, new: NewCard, stamp: str) -> Card:
        return self._build(
            lambda: Card(
                id=self._store.next_card_id(),
                board=board,
                title=new.title,
                lane=self._store.get_workflow(board).start,
                revision=1,
                created=stamp,
                updated=stamp,
                lane_revision=1,
                body=new.body,
                type=new.type,
                goal=new.goal,
                impact=new.impact,
                urgency=new.urgency,
                source=new.source,
                repo=new.repo,
                change=new.change,
                depends_on=new.depends_on,
                ai_budget_usd=new.ai_budget_usd,
                external_ref=new.external_ref,
            )
        )

    async def edit_card(
        self,
        board: str,
        card_id: str,
        changes: CardChanges,
        revision: int,
        actor: ActorClaim,
    ) -> Card:
        """Replace the named fields of a card, if `revision` is still current.

        The order of the checks is the order of the "Order of checks" spec: a
        malformed edit is a 400 before it can be a 409, so a client can fix it
        without first refreshing.
        """
        async with self._lock:
            card = self.get_card(board, card_id)
            self._check_changes(changes)
            # Building the edited card runs every field rule a create applies.
            edited = self._build(
                lambda: replace(
                    card,
                    **changes,
                    revision=card.revision + 1,
                    updated=format_timestamp(self._now()),
                )
            )
            if "depends_on" in changes:
                self._check_dependencies(board, edited.depends_on, edited_card=card_id)
            name = self._resolve(actor)
            self._check_revision(card, revision)
            self._check_card_file(board, card_id)
            changed = sorted(
                name for name, value in changes.items() if getattr(card, name) != value
            )
            if not changed:
                return card
            await self._save_card(edited)
            self._hub.publish(
                UpdatedEvent(
                    id=self._event_ids.next_id(),
                    at=edited.updated,
                    board=board,
                    card=card_id,
                    lane=edited.lane,
                    revision=edited.revision,
                    fields=tuple(changed),
                    actor=name,
                )
            )
            return edited

    async def move_card(
        self,
        board: str,
        card_id: str,
        lane: str,
        actor: ActorClaim,
        revision: int | None = None,
    ) -> Card:
        """Move a card, if the board's workflow allows it to this actor.

        The checks run in the order of the "Order of checks" spec: a malformed
        move (400), then the workflow's rules (409 for no transition, then 403
        for the wrong kind of actor), then the conflicts (a stale revision, a
        hand-edited file).
        """
        async with self._lock:
            card = self.get_card(board, card_id)
            self._check_lane(board, lane)
            name = self._resolve(actor)
            # A move to the current lane is not a transition: no rules apply.
            if card.lane != lane:
                self._check_transition(board, card, lane, name)
            if revision is not None:
                self._check_revision(card, revision)
            # Before the no-op: a hand-edited card blocks every move, even one
            # that would change nothing.
            self._check_card_file(board, card_id)
            if card.lane == lane:
                return card
            moved = self._build(
                lambda: replace(
                    card,
                    lane=lane,
                    revision=card.revision + 1,
                    lane_revision=card.revision + 1,
                    previous_lane=card.lane,
                    updated=format_timestamp(self._now()),
                )
            )
            await self._save_card(moved)
            self._publish(moved, from_lane=card.lane, actor=name)
            return moved

    async def replace_workflow(
        self, board: str, workflow: Workflow, actor: ActorClaim
    ) -> Workflow:
        """Make `workflow` the board's workflow; only an owner may.

        In order: 403 for an actor who is not an owner under the current
        workflow, 409 with the lanes that hold cards and would disappear, 409
        for a workflow file changed by hand, then the no-op, then the write.
        """
        async with self._lock:
            self.get_board(board)
            name = self._resolve(actor)
            current = self._store.get_workflow(board)
            if current.actor_kind(name) != "owner":
                raise ForbiddenError(
                    f"only an owner of board {board} may replace its workflow, and "
                    f"{name} does not count as one"
                )
            occupied = {card.lane for card in self._store.list_cards(board)}
            missing = [
                slug
                for slug in current.slugs
                if slug in occupied and not workflow.has_lane(slug)
            ]
            if missing:
                raise LanesInUseError(missing)
            # Checked here, before the no-op, so that sending the same workflow
            # after a hand edit is refused too; `save_workflow` checks again
            # because the store never overwrites, whoever calls it.
            try:
                self._store.check_workflow_file(board)
            except WorkflowFileChanged as error:
                raise ConflictError(str(error)) from None
            if workflow == current:
                return current
            try:
                self._store.save_workflow(board, workflow)
            except WorkflowFileChanged as error:
                raise ConflictError(str(error)) from None
            self._hub.publish(
                WorkflowReplaced(
                    id=self._event_ids.next_id(),
                    at=format_timestamp(self._now()),
                    board=board,
                    actor=name,
                )
            )
            return workflow

    # --- Comments -------------------------------------------------------------

    def list_comments(self, board: str, card_id: str) -> tuple[Comment, ...]:
        """A card's comments, oldest first. 404 for an unknown board or card."""
        self.get_card(board, card_id)
        return self._store.comment_thread(board, card_id).comments

    def comment_thread(self, card: Card) -> CommentThread:
        """The thread of a card the caller holds: for the two keys every card
        object carries (`comment_count`, `open_questions`)."""
        return self._store.comment_thread(card.board, card.id)

    async def add_comment(
        self,
        board: str,
        card_id: str,
        text: str,
        actor: ActorClaim,
        kind: str = "comment",
        answers: str | None = None,
    ) -> Comment:
        """Add a comment, a question or an answer; the card itself is unchanged.

        In order: 404, 400 for an answer naming no question of the card, the
        actor (400, or 403 with identity on), 409 for a question that has its
        answer or a card whose comments are full, 409 for a card file or a
        comments file changed by hand, then the write and one `card.commented`
        event.
        """
        async with self._lock:
            card = self.get_card(board, card_id)
            thread = self._store.comment_thread(board, card_id)
            self._build(lambda: thread.check_answers(answers))
            name = self._resolve(actor)
            comment = self._build(
                lambda: Comment(
                    id=thread.next_id,
                    kind=kind,
                    answers=answers,
                    author=name,
                    created=format_timestamp(self._now()),
                    text=text,
                )
            )
            try:
                thread.added(comment)
                # As for an edit or a move: a card file changed by hand blocks it.
                self._store.check_card_file(board, card_id)
                thread = self._store.add_comment(board, card_id, comment)
            except (
                QuestionAnswered,
                CommentsFull,
                CardFileChanged,
                CommentsFileChanged,
            ) as error:
                raise ConflictError(str(error)) from None
            self._hub.publish(
                CommentedEvent(
                    id=self._event_ids.next_id(),
                    at=comment.created,
                    board=board,
                    card=card_id,
                    lane=card.lane,
                    comment=comment.id,
                    comment_kind=comment.kind,
                    answers=comment.answers,
                    comment_count=thread.count,
                    open_questions=thread.open_questions,
                    actor=name,
                )
            )
            return comment

    def _resolve(self, actor: ActorClaim) -> str:
        """The name a write is made as: 400 when missing or invalid with identity
        off, `ActorMismatchError` (403) when it is not the token's actor.

        Only a claim is taken, never a plain name, so no entry point can name an
        actor without saying whether it was proven.
        """
        if not isinstance(actor, ActorClaim):
            raise TypeError("a write needs an ActorClaim, not a plain name")
        return self._build(actor.resolve)

    def _check_lane(self, board: str, lane: str) -> None:
        """A 400 for a lane the board's workflow does not have."""
        if not self._store.get_workflow(board).has_lane(lane):
            raise InvalidError(f'lane "{lane}" is not a lane of board {board}')

    def _check_transition(self, board: str, card: Card, lane: str, actor: str) -> None:
        """The workflow's rules for a move to another lane: 409, then 403."""
        workflow = self._store.get_workflow(board)
        kind = workflow.actor_kind(actor)
        check = workflow.check_move(card.lane, lane, card.previous_lane, kind)
        if check is MoveCheck.NO_TRANSITION:
            raise MoveNotAllowedError(
                f"the workflow of board {board} has no move from {card.lane} to {lane}"
            )
        if check is MoveCheck.WRONG_KIND:
            raise ForbiddenError(
                f"the move from {card.lane} to {lane} is not for {actor}, who counts "
                f"as {kind} on board {board}"
            )

    @staticmethod
    def _build[T](make: Callable[[], T]) -> T:
        """Build a value; the domain's refusal becomes a 400-class error."""
        try:
            return make()
        except InvalidValue as error:
            raise InvalidError(str(error)) from None

    # The two saves are async so that a store which waits (a database, or a file
    # write moved to a thread) can be used inside the writer lock, which is what
    # keeps the check, the id and the save together.
    async def _save_board(self, board: Board, workflow: Workflow | None) -> None:
        try:
            self._store.save_board(board, workflow)
        except (BoardFolderNotEmpty, WorkflowFileChanged) as error:
            raise ConflictError(str(error)) from None

    async def _save_card(self, card: Card) -> None:
        try:
            self._store.save_card(card)
        except CardFileChanged as error:
            raise ConflictError(str(error)) from None

    def _check_card_file(self, board: str, card_id: str) -> None:
        """Refuse before anything is decided if a person changed the card's file."""
        try:
            self._store.check_card_file(board, card_id)
        except CardFileChanged as error:
            raise ConflictError(str(error)) from None

    @staticmethod
    def _check_changes(changes: CardChanges) -> None:
        """Only the editable fields, and at least one: a TypedDict is not enforced.

        Without this, a caller that skips the request model could move a card by
        naming `lane`, or break `replace` with `revision`.
        """
        unknown = sorted(set(changes) - set(EDITABLE_FIELDS))
        if unknown:
            raise InvalidError(f"{', '.join(unknown)} cannot be edited")
        if not changes:
            raise InvalidError("an edit must name at least one field to change")

    @staticmethod
    def _check_revision(card: Card, revision: int) -> None:
        """A revision that is not the current one, older or newer, is stale."""
        if revision != card.revision:
            raise StaleRevisionError(card)

    def _check_dependencies(
        self,
        board: str,
        depends_on: tuple[str, ...],
        edited_card: str | None = None,
    ) -> None:
        """The dependency rules; `edited_card` adds the two only an edit can break."""
        # Also checked by the request model; kept here for callers that skip it.
        if len(set(depends_on)) != len(depends_on):
            raise InvalidError("depends_on must not repeat an id")
        for card_id in depends_on:
            if self._store.get_card(board, card_id) is None:
                raise InvalidError("depends_on names a card that is not on this board")
        if edited_card is not None:
            if edited_card in depends_on:
                raise InvalidError("a card cannot depend on itself")
            if self._leads_back_to(board, depends_on, edited_card):
                raise InvalidError("depends_on would make a cycle")

    def _leads_back_to(self, board: str, start: tuple[str, ...], target: str) -> bool:
        """True if following stored dependencies from `start` reaches `target`."""
        seen: set[str] = set()
        pending = list(start)
        while pending:
            card_id = pending.pop()
            if card_id == target:
                return True
            if card_id in seen:
                continue
            seen.add(card_id)
            card = self._store.get_card(board, card_id)
            if card is not None:
                pending.extend(card.depends_on)
        return False

    def _publish(self, card: Card, from_lane: str | None, actor: str) -> None:
        event = Event(
            id=self._event_ids.next_id(),
            at=card.updated,
            board=card.board,
            card=card.id,
            lane=card.lane,
            from_lane=from_lane,
            revision=card.revision,
            actor=actor,
        )
        self._hub.publish(event)
