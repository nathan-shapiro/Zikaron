"""Another process's hold on a store, the wait budget a test sets, and the deadlines its waits are
handed.

Shared by the tests of `architecture.md` §Lifecycle's transaction rules. The other writer is a raw
`sqlite3` connection, because what those rules defend against is a writer outside this process —
the indexer, a second service, an operator's shell — which no in-process lock can see.
"""

import asyncio
import contextlib
import dataclasses
import json
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Final

import aiosqlite
import pytest

from zikaron.core.records import memory as memory_records
from zikaron.core.records.memory import EventRow
from zikaron.core.store import ddl, holders, pool, transactions
from zikaron.core.store.deadline import Deadline
from zikaron.service import event_writer, server
from zikaron.service.context import ServiceContext


def patch_budget(monkeypatch: pytest.MonkeyPatch, milliseconds: int) -> None:
    """Make every wait budget `milliseconds`. A serving connection runs at `busy_timeout = 0`
    whatever it opened with, so the constant is the whole of it."""
    monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", milliseconds)


class ExternalWriter:
    """Raw connections onto a store, standing in for a writer in another process.

    The held lock is one connection, used only on the thread that made it — `sqlite3` refuses any
    other. Each `commit_a_write` opens a connection of its own, because it runs on a worker thread
    and a verb with two transactions starts a second while the first still waits for the lock: two
    in flight at once, measured. Sharing one connection between them failed CI's macOS job with
    SQLite's *API misuse* and crashed its 3.14 job in a native thread.
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._connection = _connect(db_path)
        self._holding = False

    def hold(self) -> None:
        """Take the write lock and keep it until `release`."""
        self._connection.execute("BEGIN IMMEDIATE")
        self._holding = True

    def release(self) -> None:
        if self._holding:
            self._connection.execute("ROLLBACK")
            self._holding = False

    def commit_a_write(self) -> int:
        """Commit one row to a table of its own, waiting for the lock if another connection holds
        it, and return the instant it committed at, in `time.monotonic_ns()`."""
        with contextlib.closing(_connect(self._db_path)) as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS external_probe (at INTEGER)")
            connection.execute("INSERT INTO external_probe (at) VALUES (?)", (0,))
            return time.monotonic_ns()

    def close(self) -> None:
        self.release()
        self._connection.close()


def _connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path, isolation_level=None)
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextlib.contextmanager
def external_writer(db_path: Path) -> Iterator[ExternalWriter]:
    writer = ExternalWriter(db_path)
    try:
        yield writer
    finally:
        writer.close()


def line(method: str, params: dict[str, object], request_id: int = 1) -> bytes:
    request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    return (json.dumps(request) + "\n").encode("utf-8")


def client(session_id: str = "s1", *, kind: str = "mcp", pid: int = 100) -> dict[str, object]:
    return {"session_id": session_id, "kind": kind, "pid": pid}


async def call(
    ctx: ServiceContext, method: str, params: dict[str, object], *, kind: str = "mcp"
) -> dict[str, object]:
    """One request through the dispatcher, as its parsed response."""
    response = await server._handle_line(ctx, line(method, {**params, "client": client(kind=kind)}))
    assert response is not None
    parsed = json.loads(response)
    assert isinstance(parsed, dict)
    return parsed


def error_of(response: dict[str, object]) -> tuple[int, dict[str, object]] | None:
    """The response's error code and data, or `None` for a result."""
    error = response.get("error")
    if error is None:
        return None
    assert isinstance(error, dict)
    data = error.get("data", {})
    assert isinstance(data, dict)
    return int(error["code"]), data


#: How long a test waits for an event it is driving before calling it a hang: far above any stall
#: of the process (`coding-standards.md` §4).
WATCHDOG_SECONDS: Final = 10.0


async def until(predicate: Callable[[], bool]) -> None:
    """Wait for `predicate`, polled on the loop, under the watchdog."""
    async with asyncio.timeout(WATCHDOG_SECONDS):
        while not predicate():
            await asyncio.sleep(0.005)


@dataclasses.dataclass(frozen=True, slots=True)
class Handed:
    """One wait, the deadline it was handed, the task that waited, and when the spy saw it."""

    wait: str
    task: "asyncio.Task[object] | None"
    deadline: Deadline
    seen_at: float


@contextlib.contextmanager
def handed_deadlines(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Handed]]:
    """Record the deadline each wait is handed: the connection's lock (`acquire`), the write
    lock's poll (`poll`), a read-pool lease (`lease`) and the event writer (`write`).

    The deadline is what decides when a wait ends, so a test asserts on it — that two waits share
    one, or that its instant lies between two of the test's own readings — rather than on how long
    the wait took, which a stall of the process lengthens."""
    handed: list[Handed] = []

    def note(wait: str, deadline: Deadline) -> None:
        handed.append(Handed(wait, asyncio.current_task(), deadline, time.monotonic()))

    real_acquire = holders.ConnectionHolder.acquire
    real_poll = transactions._begin_immediate_by_polling
    real_take = pool.ReadPool._take
    real_write = event_writer.EventWriter.write

    async def acquire(holder: holders.ConnectionHolder, deadline: Deadline) -> None:
        note("acquire", deadline)
        await real_acquire(holder, deadline)

    async def poll(db: aiosqlite.Connection, deadline: Deadline) -> None:
        note("poll", deadline)
        await real_poll(db, deadline)

    async def take(reads: pool.ReadPool, deadline: Deadline) -> aiosqlite.Connection:
        note("lease", deadline)
        return await real_take(reads, deadline)

    async def write(
        writer: event_writer.EventWriter, rows: Sequence[EventRow], *, deadline: Deadline, verb: str
    ) -> None:
        note("write", deadline)
        await real_write(writer, rows, deadline=deadline, verb=verb)

    monkeypatch.setattr(holders.ConnectionHolder, "acquire", acquire)
    monkeypatch.setattr(transactions, "_begin_immediate_by_polling", poll)
    monkeypatch.setattr(pool.ReadPool, "_take", take)
    monkeypatch.setattr(event_writer.EventWriter, "write", write)
    yield handed


@contextlib.contextmanager
def event_batches(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[list[str]]]:
    """Record, per transaction the event writer begins, the kinds of the rows it inserted: a batch
    is listed once it has asked for the write lock, before it holds it."""
    batches: list[list[str]] = []
    real_transaction = transactions.in_one_transaction
    real_insert = memory_records.insert_events

    async def counted(db: aiosqlite.Connection, work: object, **options: object) -> object:
        batches.append([])
        return await real_transaction(db, work, **options)  # type: ignore[arg-type]

    async def recorded(db: aiosqlite.Connection, rows: Sequence[EventRow]) -> None:
        batches[-1].extend(row.detail.kind.value for row in rows)
        await real_insert(db, rows)

    monkeypatch.setattr(event_writer, "in_one_transaction", counted)
    monkeypatch.setattr(event_writer, "insert_events", recorded)
    yield batches
