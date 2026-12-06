"""The operations on boards and cards. Every write runs under one lock."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from kaban.comments import (
    Comment,
    CommentsFull,
    CommentThread,
    QuestionAnswered,
    thread_json,
)
from kaban.events import (
    AnyEvent,
    BoardDeleted,
    BoardRenamedEvent,
    CardEtaUpdated,
    CommentedEvent,
    Event,
    EventHub,
    EventIdGenerator,
    RunChanged,
    StoredEvent,
    UpdatedEvent,
    WorkflowReplaced,
)
from kaban.identity import ActorClaim
from kaban.models import (
    EDITABLE_FIELDS,
    Board,
    BoardNotFoundError,
    Card,
    CardChanges,
    InvalidValue,
    NewCard,
    StoreError,
    card_json,
    check_board_name,
    check_eta,
    check_eta_note,
    check_eta_status,
    check_parent_id,
    format_timestamp,
    utc_now,
)
from kaban.overview import DEFAULT_LIMIT, HeldCard, compute_overview
from kaban.runs import (
    BLOCKED,
    LANE_REVISION,
    NOT_AGENT_LANE,
    RUN_ENDED,
    Claim,
    Run,
    RunHistory,
    RunRefusal,
    check_report,
    check_reporter,
    may_report,
    run_summary,
)
from kaban.store import Store
from kaban.workflow import DEFAULT_WORKFLOW, MoveCheck, Workflow

if TYPE_CHECKING:
    from kaban.workflows_sync import WorkflowSync


class ServiceError(Exception):
    """A request the service refuses. The message is shown to the client."""


class NotFoundError(ServiceError):
    """A board or card does not exist."""


class ConflictError(ServiceError):
    """The request clashes with what exists."""


class StaleRevisionError(ConflictError):
    """The request is based on a revision that is not the card's current one.

    It carries the card as it is now, so the client can show it and merge, and
    the run of the card's current visit, which the card object shows as `run`.
    """

    def __init__(self, card: Card, run: Run | None = None) -> None:
        super().__init__(
            f"the card is at revision {card.revision}, not the revision sent"
        )
        self.card = card
        self.run = run


class StaleLaneRevisionError(StaleRevisionError):
    """A move based on a visit to the lane that is not the card's current one.

    The same 409 as a stale revision, with the card as it is now.
    """

    def __init__(self, card: Card, run: Run | None = None) -> None:
        super().__init__(card, run)
        self.args = (
            f"the card is at lane_revision {card.lane_revision} (it entered its "
            "lane at that revision), not the lane_revision sent",
        )


class RunConflict(ConflictError):
    """A claim or report refused by the state of the card, its runs or its runs
    file: a 409 whose body names the rule (`reason`), and for `run-exists` the
    visit's run."""

    def __init__(self, reason: str, message: str, run: Run | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.run = run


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


class BoardBusyError(ConflictError):
    """A board delete refused because agents are working on its cards.

    It carries those cards' ids in ascending card number.
    """

    def __init__(self, board: str, cards: list[str]) -> None:
        noun = "card" if len(cards) == 1 else "cards"
        super().__init__(
            f"board {board} cannot be deleted while an agent is working on "
            f"{noun} {', '.join(cards)}; end those runs first"
        )
        self.cards = cards


class DeleteFailedError(ServiceError):
    """The board could not be deleted in storage; nothing changed. A 500."""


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
        workflow_sync: WorkflowSync | None = None,
    ) -> None:
        self._store = store
        self._hub = hub
        self._event_ids = event_ids
        self._now = now
        self._workflow_sync = workflow_sync
        self._lock = asyncio.Lock()
        latest = self._store.latest_event_id()
        if latest is not None:
            self._event_ids.advance_past(latest)

    @property
    def workflow_sync(self) -> WorkflowSync | None:
        return self._workflow_sync

    def close(self) -> None:
        self._store.close()

    def list_events_after(
        self, last_event_id: str, board: str | None = None
    ) -> list[StoredEvent]:
        """Persisted domain events after `last_event_id`, optionally for one board."""
        return self._store.list_events_after(last_event_id, board)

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

    def card_entry(self, card: Card, *, with_body: bool = False) -> dict[str, Any]:
        """A card as every route returns it: its fields, its two comment keys,
        `run` (the run of its current visit to its lane), and the body if asked.
        Without the body it is the card's entry in the card list."""
        data = card_json(card, with_body=False)
        data.update(thread_json(self.comment_thread(card)))
        visit = self.visit_run(card)
        data["run"] = None if visit is None else run_summary(visit)
        if with_body:
            data["body"] = card.body
        return data

    def overview(
        self, group: str | None = None, limit: int = DEFAULT_LIMIT
    ) -> dict[str, Any]:
        """The overview across all boards (the `overview` spec), now.

        Synchronous on purpose: it awaits nothing, so on the event loop it runs
        between two writes, and every write changes the store and publishes its
        events in one synchronous step after its save. The store and the hub's
        `last_id` are therefore read as one state: the answer reflects exactly
        the events up to `last_event`.
        """
        held = [
            HeldCard(
                board=board,
                workflow=workflow,
                card=card,
                # Built later, only for the entries the answer returns; nothing
                # can change in between, as nothing here awaits.
                entry=partial(self.card_entry, card),
                run=self.visit_run(card),
                has_open_questions=bool(self.comment_thread(card).open_questions),
            )
            for board in self._store.list_boards()
            for workflow in (self._store.get_workflow(board.key),)
            for card in self._store.list_cards(board.key)
        ]
        return compute_overview(held, self._now(), self._hub.last_id, group, limit)

    async def create_board(
        self,
        key: str,
        name: str,
        workflow: Workflow | None = None,
        *,
        actor: ActorClaim,
        write_back: bool = True,
    ) -> Board:
        """Create a board, with its own workflow or (without one) the default.

        When identity is on (`actor.proven is not None`), only an owner under
        the default workflow may create a board; agents and dispatchers are
        refused with 403 so a non-owner token cannot mint a board naming itself
        as owner.
        """
        async with self._lock:
            resolved = self._resolve(actor)
            if actor.proven is not None:
                kind = DEFAULT_WORKFLOW.actor_kind(resolved)
                if kind != "owner":
                    raise ForbiddenError(
                        f"only an owner may create a board, and {resolved} counts as "
                        f"{kind}"
                    )
            if self._store.get_board(key) is not None:
                raise ConflictError("a board with that key already exists")
            board = self._build(
                lambda: Board(key=key, name=name, created=format_timestamp(self._now()))
            )
            await self._save_board(board, workflow)
            if write_back and self._workflow_sync is not None:
                self._workflow_sync.write_board(
                    board, DEFAULT_WORKFLOW if workflow is None else workflow
                )
            return board

    async def delete_board(
        self, key: str, actor: ActorClaim, *, write_back: bool = True
    ) -> tuple[Board, int, str]:
        """Soft-delete a board in storage, keeping all its rows intact.

        In order: 404 for an unknown board, 400/403 for the actor, 403 unless
        the actor counts as `owner` under the board's workflow, 409 naming the
        cards with open runs, 500 if storage fails, then one `board.deleted`
        event with the same `at` written to `boards.deleted_at`.
        """
        async with self._lock:
            board = self.get_board(key)
            name = self._resolve(actor)
            workflow = self._store.get_workflow(key)
            if workflow.actor_kind(name) != "owner":
                raise ForbiddenError(
                    f"only an owner of board {key} may delete it, and {name} "
                    "does not count as one"
                )
            busy = [run.card for run in self.open_runs(key)]
            if busy:
                raise BoardBusyError(key, busy)
            cards = len(self._store.list_cards(key))
            at = format_timestamp(self._now())
            try:
                self._store.delete_board(key, at)
            except StoreError as error:
                raise DeleteFailedError(
                    f"could not delete board {key}: {error}"
                ) from None
            if write_back and self._workflow_sync is not None:
                self._workflow_sync.remove_board(key)
            self._emit(
                BoardDeleted(
                    id=self._event_ids.next_id(),
                    at=at,
                    board=key,
                    actor=name,
                )
            )
            return board, cards, at

    async def rename_board(
        self,
        board: str,
        name: str,
        actor: ActorClaim,
        *,
        write_back: bool = True,
    ) -> Board:
        """Rename a board's display name in place; only an owner may.

        In order: 404 for an unknown or deleted board, 400 for an invalid name,
        400/403 for the actor claim, 403 unless the actor counts as `owner`
        under the board's workflow, then the no-op, then the save and one
        `board.renamed` event.
        """
        async with self._lock:
            existing = self.get_board(board)
            self._build(lambda: check_board_name(name))
            resolved = self._resolve(actor)
            workflow = self._store.get_workflow(board)
            if workflow.actor_kind(resolved) != "owner":
                raise ForbiddenError(
                    f"only an owner of board {board} may rename it, and "
                    f"{resolved} does not count as one"
                )
            if existing.name == name:
                return existing
            try:
                updated = self._store.rename_board(board, name)
            except BoardNotFoundError:
                raise NotFoundError("board not found") from None
            if write_back and self._workflow_sync is not None:
                self._workflow_sync.write_board(updated, workflow)
            self._emit(
                BoardRenamedEvent(
                    id=self._event_ids.next_id(),
                    at=format_timestamp(self._now()),
                    board=board,
                    name=updated.name,
                    actor=resolved,
                )
            )
            return updated

    async def create_card(self, board: str, new: NewCard, actor: ActorClaim) -> Card:
        async with self._lock:
            self.get_board(board)
            self._check_dependencies(board, new.depends_on)
            self._check_parent(board, new.parent_id)
            name = self._resolve(actor)
            stamp = format_timestamp(self._now())
            card = self._new_card(board, new, stamp)
            await self._save_card(card)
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
                lane_entered=stamp,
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
                start_date=new.start_date,
                due_date=new.due_date,
                parent_id=new.parent_id,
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
            if "parent_id" in changes:
                self._check_parent(board, edited.parent_id, edited_card=card_id)
            name = self._resolve(actor)
            self._check_revision(card, revision)
            changed = sorted(
                name for name, value in changes.items() if getattr(card, name) != value
            )
            if not changed:
                return card
            await self._save_card(edited)
            self._emit(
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

    async def set_card_eta(
        self,
        board: str,
        card_id: str,
        *,
        actor: ActorClaim,
        eta: str | None = None,
        eta_status: str | None = None,
        eta_note: str | None = None,
    ) -> Card:
        """Set or clear a card's ETA fields without bumping its revision or updated."""
        async with self._lock:
            card = self.get_card(board, card_id)
            if eta is not None:
                self._build(lambda: check_eta(eta))
            if eta_status is not None:
                self._build(lambda: check_eta_status(eta_status))
            if eta_note is not None:
                raw_note = eta_note
                eta_note = self._build(lambda: check_eta_note(raw_note))
            name = self._resolve(actor)
            if (
                card.eta == eta
                and card.eta_status == eta_status
                and card.eta_note == eta_note
            ):
                return card
            at = format_timestamp(self._now())
            eta_updated = (
                None
                if (eta is None and eta_status is None and eta_note is None)
                else at
            )
            updated = self._store.save_card_eta(
                board,
                card_id,
                eta=eta,
                eta_status=eta_status,
                eta_note=eta_note,
                eta_updated=eta_updated,
            )
            self._emit(
                CardEtaUpdated(
                    id=self._event_ids.next_id(),
                    at=at,
                    board=board,
                    card=card_id,
                    lane=updated.lane,
                    eta=updated.eta,
                    eta_status=updated.eta_status,
                    eta_note=updated.eta_note,
                    eta_updated=updated.eta_updated,
                    actor=name,
                )
            )
            return updated

    async def move_card(
        self,
        board: str,
        card_id: str,
        lane: str,
        actor: ActorClaim,
        revision: int | None = None,
        lane_revision: int | None = None,
    ) -> Card:
        """Move a card, if the board's workflow allows it to this actor.

        The checks run in the order of the "Order of checks" spec: a malformed
        move (400), then the workflow's rules (409 for no transition, then 403
        for the wrong kind of actor), then the conflicts (a stale revision or
        lane revision).

        A move to another lane ends the card's open run, if it has one, in the
        same transaction, and `run.changed` is published before `card.moved`.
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
            if lane_revision is not None and lane_revision != card.lane_revision:
                raise StaleLaneRevisionError(card, self.visit_run(card))
            if card.lane == lane:
                return card
            stamp = format_timestamp(self._now())
            ending = self._store.get_runs(board, card_id).end_for_move(name, stamp)
            moved = self._build(
                lambda: replace(
                    card,
                    lane=lane,
                    revision=card.revision + 1,
                    lane_revision=card.revision + 1,
                    previous_lane=card.lane,
                    updated=stamp,
                    lane_entered=stamp,
                    eta=None,
                    eta_status=None,
                    eta_note=None,
                    eta_updated=None,
                )
            )
            if ending is None:
                await self._save_card(moved)
            else:
                await self._move_ending_run(moved, ending, name)
            self._publish(moved, from_lane=card.lane, actor=name)
            return moved

    async def _move_ending_run(
        self, moved: Card, ending: tuple[RunHistory, Run], actor: str
    ) -> None:
        """Persist the ended run and moved card atomically; publish only on success."""
        history, run = ending
        self._store.save_move_with_runs(moved, history)
        self._publish_run(run, at=moved.updated, actor=actor)

    async def replace_workflow(
        self,
        board: str,
        workflow: Workflow,
        actor: ActorClaim,
        *,
        write_back: bool = True,
    ) -> Workflow:
        """Make `workflow` the board's workflow; only an owner may.

        In order: 403 for an actor who is not an owner under the current
        workflow, 409 with the lanes that hold cards and would disappear, then
        the no-op, then the write.
        """
        async with self._lock:
            existing_board = self.get_board(board)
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
            if workflow == current:
                return current
            self._store.save_workflow(board, workflow)
            if write_back and self._workflow_sync is not None:
                self._workflow_sync.write_board(existing_board, workflow)
            self._emit(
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
                thread = self._store.add_comment(board, card_id, comment)
            except (QuestionAnswered, CommentsFull) as error:
                raise ConflictError(str(error)) from None
            self._emit(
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
            if self._should_auto_resume(board, card, comment, thread, name):
                updated_card = self._build(
                    lambda: replace(
                        card,
                        revision=card.revision + 1,
                        lane_revision=card.revision + 1,
                        updated=comment.created,
                    )
                )
                await self._save_card(updated_card)
                self._emit(
                    UpdatedEvent(
                        id=self._event_ids.next_id(),
                        at=updated_card.updated,
                        board=board,
                        card=card_id,
                        lane=updated_card.lane,
                        revision=updated_card.revision,
                        fields=("lane_revision",),
                        actor=name,
                    )
                )
            return comment

    def _should_auto_resume(
        self,
        board: str,
        card: Card,
        comment: Comment,
        thread: CommentThread,
        actor: str,
    ) -> bool:
        """True when an owner answer resolves a `needs-input` run in an agent lane."""
        if comment.kind != "answer" or comment.answers is None:
            return False
        workflow = self._store.get_workflow(board)
        if workflow.actor_kind(actor) != "owner":
            return False
        lane = workflow.lane(card.lane)
        if lane is None or lane.kind != "agent":
            return False
        visit = self.visit_run(card)
        if visit is None or visit.state != "needs-input":
            return False
        return visit.question == comment.answers or len(thread.open_questions) == 0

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
        self._store.save_board(board, workflow)

    async def _save_card(self, card: Card) -> None:
        self._store.save_card(card)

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

    def _check_revision(self, card: Card, revision: int) -> None:
        """A revision that is not the current one, older or newer, is stale."""
        if revision != card.revision:
            raise StaleRevisionError(card, self.visit_run(card))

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

    def _check_parent(
        self,
        board: str,
        parent_id: str | None,
        edited_card: str | None = None,
    ) -> None:
        """Parent card must exist on the same board, not be self, and form no cycle."""
        if parent_id is None:
            return
        self._build(lambda: check_parent_id(parent_id))
        if edited_card is not None and parent_id == edited_card:
            raise InvalidError("parent_id cannot refer to the card itself")
        if self._store.get_card(board, parent_id) is None:
            raise InvalidError("parent_id names a card that is not on this board")
        if edited_card is not None:
            seen: set[str] = set()
            current: str | None = parent_id
            while current is not None:
                if current == edited_card:
                    raise InvalidError("parent_id would make a cycle")
                if current in seen:
                    break
                seen.add(current)
                ancestor = self._store.get_card(board, current)
                current = None if ancestor is None else ancestor.parent_id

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

    def _emit(self, event: AnyEvent) -> None:
        self._store.record_event(event)
        self._hub.publish(event)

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
        self._emit(event)

    # Runs (the `card-runs` spec). Reads answer from memory; every write runs
    # under the writer lock, which is what makes two claims for one visit
    # impossible: the second finds the first's run in the history.

    def list_runs(self, board: str, card_id: str) -> list[Run]:
        """The card's runs, newest first."""
        self.get_card(board, card_id)
        return self._store.get_runs(board, card_id).newest_first()

    def get_run(self, board: str, card_id: str, run_id: str) -> Run:
        self.get_card(board, card_id)
        run = self._store.get_runs(board, card_id).get(run_id)
        if run is None:
            raise NotFoundError("run not found")
        return run

    def open_runs(self, board: str) -> list[Run]:
        """The board's open runs, in ascending card number (one per card at most)."""
        self.get_board(board)
        found = (
            self._store.get_runs(board, card.id).open_run
            for card in self._store.list_cards(board)
        )
        return [run for run in found if run is not None]

    def visit_run(self, card: Card) -> Run | None:
        """The run of the card's current visit to its lane, open or ended."""
        return self._store.get_runs(card.board, card.id).run_for(card.lane_revision)

    async def claim_run(
        self,
        board: str,
        card_id: str,
        lane_revision: int,
        actor: ActorClaim,
        reporter: str | None = None,
    ) -> Run:
        """Claim the card's current visit to its `agent` lane for one attempt.

        In order: 400 for the body, 403 unless the actor counts as dispatcher,
        then the conflicts `not-agent-lane`, `lane-revision`, `run-exists`,
        `blocked`, `runs-full` and `file-changed`.
        """
        async with self._lock:
            card = self.get_card(board, card_id)
            if (
                isinstance(lane_revision, bool)
                or not isinstance(lane_revision, int)
                or lane_revision < 1
            ):
                raise InvalidError("lane_revision must be a positive integer")
            if reporter is not None:
                self._build(lambda: check_reporter(reporter))
            name = self._resolve(actor)
            workflow = self._store.get_workflow(board)
            kind = workflow.actor_kind(name)
            if kind != "dispatcher":
                raise ForbiddenError(
                    f"only a dispatcher of board {board} may claim a run, and {name} "
                    f"counts as {kind}"
                )
            lane = workflow.lane(card.lane)
            if lane is None or lane.kind != "agent":
                raise RunConflict(
                    NOT_AGENT_LANE,
                    f"{card_id} is in {card.lane}, which is not a lane of kind agent",
                )
            if lane_revision != card.lane_revision:
                raise RunConflict(
                    LANE_REVISION,
                    f"{card_id} entered {card.lane} at lane_revision "
                    f"{card.lane_revision}, not {lane_revision}",
                )
            skill, runner = lane.resolve_skill_runner(card.type)
            history = self._store.get_runs(board, card_id)
            claim = Claim(
                board=board,
                card=card_id,
                lane=card.lane,
                lane_revision=card.lane_revision,
                skill=skill,
                runner=runner,
                claimed_by=name,
                reporter=reporter,
                claimed=format_timestamp(self._now()),
            )
            # `run-exists` comes before `blocked`: a visit with a run is decided.
            existing = history.run_for(card.lane_revision)
            if existing is not None:
                self._claim(history, claim)  # raises the `run-exists` refusal
            blocking = self._blocking(board, card, workflow)
            if blocking is not None:
                raise RunConflict(
                    BLOCKED,
                    f"{card_id} depends on {blocking}, which is not in a lane of "
                    "kind done",
                )
            if history.is_full:
                self._claim(history, claim)  # raises the `runs-full` refusal
            claimed, run = self._claim(history, claim)
            await self._save_runs(board, card_id, claimed)
            self._publish_run(run, at=run.claimed, actor=name)
            return run

    async def report_run(
        self,
        board: str,
        card_id: str,
        run_id: str,
        state: str,
        actor: ActorClaim,
        *,
        note: str | None = None,
        cost_usd: float | None = None,
        question: str | None = None,
    ) -> Run:
        """Mark a run running, or end it with an outcome. Never moves the card.

        In order: 404, 400 for the body (a question must name a question of the
        card), 403 by the reporter rule, `run-ended`, `file-changed`; then the
        no-op for `running` on a running run, or the write.
        """
        async with self._lock:
            run = self.get_run(board, card_id, run_id)
            self._build(lambda: check_report(state, note, cost_usd, question))
            if question is not None and not self._is_question(board, card_id, question):
                raise InvalidError(
                    f"question must name a question comment of {card_id}, and "
                    f"{question} does not"
                )
            name = self._resolve(actor)
            kind = self._store.get_workflow(board).actor_kind(name)
            if not may_report(run, name, state, kind):
                raise ForbiddenError(
                    f"{name} may not report {state} on run {run_id}: only its "
                    "claimer or its reporter may, and for failed also an owner or a "
                    "dispatcher"
                )
            if not run.is_open:
                raise RunConflict(
                    RUN_ENDED,
                    f"run {run_id} has ended ({run.state}) and is never reopened",
                )
            history = self._store.get_runs(board, card_id)
            stamp = format_timestamp(self._now())
            try:
                after, reported, changed = history.report(
                    run_id,
                    state,
                    actor=name,
                    at=stamp,
                    note=note,
                    cost_usd=cost_usd,
                    question=question,
                )
            except RunRefusal as refusal:
                raise RunConflict(refusal.reason, str(refusal), refusal.run) from None
            if not changed:
                return reported
            await self._save_runs(board, card_id, after)
            self._publish_run(reported, at=stamp, actor=name)
            return reported

    def _is_question(self, board: str, card_id: str, comment_id: str) -> bool:
        """Whether `comment_id` is a comment of the card whose kind is
        `question`, answered or not (the `card-comments` spec)."""
        return comment_id in self._store.comment_thread(board, card_id).questions

    def _claim(self, history: RunHistory, claim: Claim) -> tuple[RunHistory, Run]:
        try:
            return history.claim(claim)
        except RunRefusal as refusal:
            raise RunConflict(refusal.reason, str(refusal), refusal.run) from None

    def _blocking(self, board: str, card: Card, workflow: Workflow) -> str | None:
        """The first dependency not in a lane of kind `done`, if any."""
        for dependency in card.depends_on:
            other = self._store.get_card(board, dependency)
            lane = None if other is None else workflow.lane(other.lane)
            if lane is None or lane.kind != "done":
                return dependency
        return None

    async def _save_runs(self, board: str, card_id: str, history: RunHistory) -> None:
        self._store.save_runs(board, card_id, history)

    def _publish_run(self, run: Run, at: str, actor: str) -> None:
        self._emit(
            RunChanged(
                id=self._event_ids.next_id(),
                at=at,
                board=run.board,
                card=run.card,
                run=run.id,
                lane=run.lane,
                lane_revision=run.lane_revision,
                state=run.state,
                skill=run.skill,
                runner=run.runner,
                claimed_by=run.claimed_by,
                reporter=run.reporter,
                end_reason=run.end_reason,
                cost_usd=run.cost_usd,
                question=run.question,
                actor=actor,
            )
        )
