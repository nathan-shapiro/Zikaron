"""The rows the service commits outside any mutation, many requests' to a transaction.

`architecture.md` §"The service's connections" and §"A push the agent never saw is never recorded as
shown" are normative. Two kinds of row come here: the `surface_call`, `surface` and `search` rows of
the two memory read verbs, whose read writes nothing (`retrieval.md` §"One read is one
transaction"), and the access log's `call` rows. Every other event commits inside the mutation it
describes, on the store's writer (invariant 10).

**On a connection of its own**, not the store's writer: there a memory read verb's rows would queue
behind that connection's own lock, and so behind a write's whole transaction and behind a wedge that
holds the lock with no transaction open, which leaves pushes untouched only while their rows go
elsewhere. Here they wait for SQLite's write lock alone, which the transaction primitive polls for.

**A batch is what was queued when the writer took it**, before its `BEGIN`; whatever queues while
it waits for the lock or commits is the next one, so no timer sets its size. Once a batch holds the
lock, its check claims every item still in time and withdraws the rest, and only then are rows
inserted, so nothing is ever written for a withdrawn item. Until the claim a requester withdraws its
own item, at its deadline or on cancellation; after it, the requester answers what the `COMMIT`
returns. Claim and withdrawal each test and mark on the event loop with no `await` between, so no
item is both answered as refused and committed.
"""

import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Self

import aiosqlite

from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.records.memory import EventRow, insert_events
from zikaron.core.store import ddl
from zikaron.core.store.connection import open_connection
from zikaron.core.store.deadline import Deadline
from zikaron.core.store.holders import hold, holder_of
from zikaron.core.store.transactions import in_one_transaction, is_contention, propagate

_LOGGER = logging.getLogger("zikaron.service")


class EventWriterStoppedError(RuntimeError):
    """The event writer's task ended while the service was not shutting down."""


class _State(Enum):
    QUEUED = auto()
    CLAIMED = auto()
    WITHDRAWN = auto()


@dataclass(eq=False, slots=True)
class _Item:
    """One request's rows, queued. A posted item has no requester, so no deadline and no answer; a
    flush has an answer and no deadline, so nothing withdraws it."""

    rows: tuple[EventRow, ...]
    deadline: Deadline | None = None
    verb: str = ""
    answered: "asyncio.Future[None] | None" = None
    state: _State = _State.QUEUED


def _late(deadline: Deadline, verb: str) -> ZikaronError:
    """What a request whose bound passed before its rows were claimed answers.

    By which bound it was, never by reading the clock again: a caller's own deadline is lateness,
    the service's budget is contention.
    """
    code = ErrorCode.DEADLINE_PASSED if deadline.set_by_caller else ErrorCode.STORE_BUSY
    return ZikaronError(code, verb=verb)


def _consume(future: "asyncio.Future[None]") -> None:
    """Retrieve a settled future's outcome for a requester cancelled while it waited through
    `asyncio.shield`, which left the future itself uncancelled."""
    future.exception()


@dataclass(slots=True)
class EventWriter:
    """The queue, the task that drains it, and the private connection it commits on.

    Built inside a running loop, since construction starts the task: `open` in the service, or a
    test holding a connection of its own.
    """

    _connection: aiosqlite.Connection
    _queue: list[_Item] = field(default_factory=list)
    _wake: asyncio.Event = field(default_factory=asyncio.Event)
    _task: "asyncio.Task[None]" = field(init=False)
    _stopping: bool = False
    #: The one budget `close` gives what is still queued.
    _closing: Deadline | None = None
    #: Whether a run of dropped rows has already been logged. Cleared by the next batch that lands,
    #: so a recovery is visible and a full disk does not log a line per batch.
    _reported: bool = False

    def __post_init__(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._run())

    @classmethod
    async def open(cls, db_path: Path) -> Self:
        """Open the private connection and start the task that drains the queue.

        Opened after the store and its migration, so this connection never meets a `CHECK` that
        would refuse its rows: the service is the one opener that migrates.

        Raises:
            aiosqlite.Error: the connect, the extension load or a pragma failed.
            OSError: `db_path` could not be `stat`ed once the connection was established.
        """
        connection, _inode = await open_connection(
            db_path, pragmas=ddl.EVENT_WRITER_PRAGMAS, existing_only=True
        )
        hold(connection, immediate=True, polls_for_lock=True)
        return cls(_connection=connection)

    async def write(self, rows: Sequence[EventRow], *, deadline: Deadline, verb: str) -> None:
        """Queue one request's rows and return once their batch has committed them.

        Raises:
            ZikaronError: `deadline_passed` or `store_busy`, by `deadline`'s kind, when it passed
                before the rows were claimed; `store_busy` when the writer is stopping or its task
                has ended, or a batch was refused the lock with the rows still unclaimed.
            aiosqlite.Error: the batch failed for a reason that is not contention.
            Exception: whatever ended the writer's task, for a request whose rows were in that
                batch.
        """
        if self._stopping or self._task.done():
            raise ZikaronError(ErrorCode.STORE_BUSY, verb=verb)
        if deadline.passed():
            raise _late(deadline, verb)
        answered: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        item = _Item(rows=tuple(rows), deadline=deadline, verb=verb, answered=answered)
        self._queue.append(item)
        self._wake.set()
        try:
            async with asyncio.timeout(deadline.remaining()):
                await asyncio.shield(answered)
        except TimeoutError:
            if item.state is _State.QUEUED:
                item.state = _State.WITHDRAWN
                raise _late(deadline, verb) from None
            await answered
        except asyncio.CancelledError:
            if item.state is _State.QUEUED:
                item.state = _State.WITHDRAWN
            answered.add_done_callback(_consume)
            raise

    def post(self, row: EventRow) -> None:
        """Queue one row that nobody waits for, or drop it if the writer has stopped."""
        if self._stopping or self._task.done():
            return
        self._queue.append(_Item(rows=(row,)))
        self._wake.set()

    async def flushed(self) -> None:
        """Return once everything queued before this call has been committed or dropped.

        For a reader of the log that must see the rows posted ahead of it — a test, above all. An
        empty item is queued behind them with no deadline, so nothing withdraws it, and batches are
        taken in order, so its answer comes no sooner than theirs. Whatever that answer is, the rows
        ahead of it are settled, so a failed batch is not this caller's failure, however it failed.
        """
        if self._stopping or self._task.done():
            return
        answered: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._queue.append(_Item(rows=(), verb="flush", answered=answered))
        self._wake.set()
        with contextlib.suppress(Exception):
            await answered

    async def failed(self) -> BaseException:
        """Wait for the task to end, and return why, for a watch that stops the service.

        Waits forever when the task ends because `close` asked it to, since that is shutdown and
        not a failure; the watch is cancelled with the other self-stopping tasks before `close`.
        """
        task = self._task
        ended: asyncio.Future[None] = asyncio.get_running_loop().create_future()

        def _mark(_task: "asyncio.Task[None]") -> None:
            if not ended.done():
                ended.set_result(None)

        task.add_done_callback(_mark)
        await ended
        if self._stopping and not task.cancelled() and task.exception() is None:
            await asyncio.Event().wait()
        if task.cancelled():
            return EventWriterStoppedError("the event writer's task was cancelled")
        return task.exception() or EventWriterStoppedError("the event writer's task returned")

    async def close(self) -> None:
        """Take nothing more, commit what is queued within one budget, and close the connection.

        The budget is stamped here and shared by every batch taken after it, so a batch already
        waiting for the lock — whose own budget began earlier and so ends sooner — and the one
        behind it end within one budget of this call. Rows that cannot be committed then are dropped
        without a report: this is shutdown, and nobody waits for them. Safe to call more than once.
        """
        if self._closing is None:
            self._closing = Deadline.budget()
        self._stopping = True
        self._wake.set()
        if not self._task.done():
            with contextlib.suppress(Exception):
                await self._task
        await self._connection.close()

    async def _run(self) -> None:
        while True:
            while not self._queue:
                if self._stopping:
                    return
                self._wake.clear()
                await self._wake.wait()
            batch, self._queue = self._queue, []
            await self._commit(batch)

    async def _commit(self, batch: list[_Item]) -> None:
        claimed: list[_Item] = []

        async def work(db: aiosqlite.Connection) -> None:
            for item in batch:
                if item.state is _State.WITHDRAWN:
                    continue
                deadline, answered = item.deadline, item.answered
                if deadline is not None and answered is not None and deadline.passed():
                    item.state = _State.WITHDRAWN
                    answered.set_exception(_late(deadline, item.verb))
                    continue
                item.state = _State.CLAIMED
                claimed.append(item)
            await insert_events(db, [row for item in claimed for row in item.rows])

        try:
            await in_one_transaction(
                self._connection,
                work,
                failure=propagate,
                deadline=self._closing or Deadline.budget(),
            )
        except aiosqlite.Error as error:
            self._settle_failed(batch, error)
            if holder_of(self._connection).closed:
                self._refuse_queued()
                raise EventWriterStoppedError(
                    "the transaction primitive closed its connection"
                ) from error
            return
        except BaseException as error:
            self._settle_failed(batch, error)
            self._refuse_queued()
            raise
        for item in claimed:
            if item.answered is not None and not item.answered.done():
                item.answered.set_result(None)
        self._reported = False

    def _refuse_queued(self) -> None:
        """Answer every item still queued `store_busy`, for a task that will take no more batches:
        nothing ran for them, so the retryable answer is the true one."""
        for item in self._queue:
            if item.answered is None or item.answered.done() or item.state is _State.WITHDRAWN:
                continue
            item.answered.set_exception(ZikaronError(ErrorCode.STORE_BUSY, verb=item.verb))
        self._queue.clear()

    def _settle_failed(self, batch: list[_Item], error: BaseException) -> None:
        """Answer each waiting item in a failed batch, and log the rows nobody waits for once."""
        contended = isinstance(error, aiosqlite.Error) and is_contention(error)
        dropped = 0
        for item in batch:
            if item.answered is None:
                dropped += len(item.rows)
                continue
            if item.answered.done() or item.state is _State.WITHDRAWN:
                continue
            item.state = _State.WITHDRAWN
            outcome = ZikaronError(ErrorCode.STORE_BUSY, verb=item.verb) if contended else error
            item.answered.set_exception(outcome)
        if dropped and not self._stopping and not self._reported:
            self._reported = True
            _LOGGER.error(
                "the event writer dropped %d row(s) nobody waits for", dropped, exc_info=error
            )
