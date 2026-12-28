"""The event writer: the memory read verbs' rows and the access log's, many requests' to a batch.

`architecture.md` §"The service's connections" and §"A push the agent never saw is never recorded
as shown" are normative. Each test holds one property of the writer through the requests that use
it — a push answers only once its rows have committed, a batch is what queued before its `BEGIN`, an
item has one owner at a time, and the writer's own end stops the service — except where a property
is reachable only at the writer's seam, which the test says.
"""

import asyncio
import gc
import json
import logging
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Final

import aiosqlite
import pytest

from tests.contention_fixtures import (
    WATCHDOG_SECONDS,
    call,
    error_of,
    event_batches,
    external_writer,
    handed_deadlines,
    patch_budget,
    until,
)
from tests.fake_encoder import FakeEncoder
from tests.service_fixtures import open_context
from zikaron.core.clock import timestamp
from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.events import (
    EVENT_SPECS,
    CallDetail,
    DetailField,
    EventKind,
    EventOrigin,
    EventSpec,
)
from zikaron.core.records import memory as memory_records
from zikaron.core.records.memory import EventRow
from zikaron.core.store import ddl, transactions
from zikaron.core.store.deadline import Deadline
from zikaron.core.store.holders import holder_of
from zikaron.core.store.pool import POOL_SIZE
from zikaron.service import dispatch, event_writer, lifecycle, server
from zikaron.service.context import ServiceContext
from zikaron.service.event_writer import EventWriter, EventWriterStoppedError

_DEADLINE_PASSED: Final = -32026
_STORE_BUSY: Final = -32020
_INTERNAL_ERROR: Final = -32603
_WATCHDOG_SECONDS: Final = WATCHDOG_SECONDS
_until = until
_batches = event_batches


def _bound_in(seconds: float) -> int:
    """A caller's deadline whose bound — the deadline less the margin — falls `seconds` from now."""
    return int((time.time() + seconds) * 1000) + dispatch.DEADLINE_MARGIN_MS


async def _seeded(ctx: ServiceContext) -> str:
    answered = await call(
        ctx, "memory_remember", {"gist": "the proto codegen drifts", "content": "pin it"}
    )
    result = answered["result"]
    assert isinstance(result, dict)
    return str(result["uuid"])


async def _rows(ctx: ServiceContext, *kinds: EventKind) -> list[tuple[int, str, str]]:
    """`(id, kind, op_id)` of every row of `kinds`, once everything queued so far has settled."""
    await ctx.events.flushed()
    marks = ", ".join("?" for _ in kinds)
    rows = await ctx.store.connection.execute_fetchall(
        f"SELECT id, kind, op_id FROM event WHERE kind IN ({marks}) ORDER BY id",  # noqa: S608
        tuple(kind.value for kind in kinds),
    )
    return [(int(row_id), str(kind), str(op_id)) for row_id, kind, op_id in rows]


def _gated_insert(
    monkeypatch: pytest.MonkeyPatch, gate: asyncio.Event, *, when: Callable[[EventRow], bool]
) -> asyncio.Event:
    """Hold the first batch inserting a row `when` accepts until `gate` is set — after its claim,
    before its `COMMIT`; return an event set once that batch has reached it."""
    reached = asyncio.Event()
    real_insert = memory_records.insert_events

    async def gated(db: aiosqlite.Connection, rows: Sequence[EventRow]) -> None:
        if not reached.is_set() and any(when(row) for row in rows):
            reached.set()
            await gate.wait()
        await real_insert(db, rows)

    monkeypatch.setattr(event_writer, "insert_events", gated)
    return reached


def _call_row(op_id: str = "probe") -> EventRow:
    return EventRow.build(
        ctx=EventOrigin(session_id="s1", client_kind="mcp", op_id=op_id),
        detail=CallDetail(method="knowledge_list", ok=True, error_code=None, duration_ms=1.0),
        memory_uuid=None,
    )


# ---------------------------------------------------------------------------
# Answered means committed, and what a batch is
# ---------------------------------------------------------------------------


async def test_a_surface_s_rows_are_committed_before_it_answers_in_one_run_of_ids(
    tmp_path: Path,
) -> None:
    """Read from another connection the moment the answer is back, without waiting on the writer:
    the rows are there, consecutive, under the request's own `op_id`, and an `amend` the block
    prompted lands after every one of them, which D30's repair signal orders by."""
    async with open_context(tmp_path) as ctx:
        uuid = await _seeded(ctx)
        answered = await call(ctx, "memory_surface", {"prompt": "proto codegen"})
        assert error_of(answered) is None, answered
        async with aiosqlite.connect(ctx.store.path) as other:
            rows = await other.execute_fetchall(
                "SELECT id, op_id FROM event WHERE kind IN ('surface_call', 'surface') ORDER BY id"
            )
        ids = [int(row_id) for row_id, _ in rows]
        assert len(ids) == 2
        assert ids == list(range(ids[0], ids[0] + len(ids)))
        assert len({op_id for _, op_id in rows}) == 1
        fetched = await call(ctx, "memory_fetch", {"uuids": [uuid]})
        result = fetched["result"]
        assert isinstance(result, dict)
        records = result["records"]
        assert isinstance(records, list)
        version = records[0]["version"]
        await call(
            ctx,
            "memory_amend",
            {"uuid": uuid, "version": version, "gist": "the codegen drifts", "content": "pin it"},
        )
        (amend,) = await _rows(ctx, EventKind.AMEND)
        assert amend[0] > max(ids)


async def test_what_queues_behind_a_waiting_batch_commits_in_the_next_transaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A batch is what was queued when the writer took it. With one batch already waiting for a held
    lock, twenty pushes that queue behind it are committed together, in the one transaction after
    that batch's."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        with _batches(monkeypatch) as batches, external_writer(ctx.store.path) as writer:
            writer.hold()
            first = asyncio.create_task(call(ctx, "memory_surface", {"prompt": "proto"}))
            await _until(lambda: len(batches) == 1)
            queued = [
                asyncio.create_task(call(ctx, "memory_surface", {"prompt": f"proto {index}"}))
                for index in range(20)
            ]
            await _until(lambda: len(ctx.events._queue) == 20)
            writer.release()
            answered = await asyncio.gather(first, *queued)
            await ctx.events.flushed()
        assert [error_of(one) for one in answered] == [None] * 21
        pushes = [batch.count(EventKind.SURFACE_CALL.value) for batch in batches]
        assert pushes[:2] == [1, 20], batches
        by_request: dict[str, list[tuple[int, str]]] = {}
        for row_id, kind, op_id in await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SURFACE):
            by_request.setdefault(op_id, []).append((row_id, kind))
        assert len(by_request) == 21
        for rows in by_request.values():
            ids = [row_id for row_id, _ in rows]
            assert ids == list(range(ids[0], ids[0] + len(ids))), rows
            assert [kind for _, kind in rows] == ["surface_call"] + ["surface"] * (len(rows) - 1)


# ---------------------------------------------------------------------------
# What a memory read holds while it waits
# ---------------------------------------------------------------------------


async def test_no_lease_is_held_across_the_embed(tmp_path: Path) -> None:
    """More memory reads than the pool has connections all wait on a held encoder, and a
    `knowledge_list`, which needs a lease, still gets one and answers meanwhile."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await call(ctx, "knowledge_list", {})
        assert isinstance(ctx.encoder, FakeEncoder)
        released = threading.Event()
        entered: list[int] = []
        real = ctx.encoder.embed

        def held(texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
            entered.append(1)
            released.wait(timeout=_WATCHDOG_SECONDS)
            return real(texts)

        ctx.encoder.embed = held  # type: ignore[method-assign]
        reads = [
            asyncio.create_task(call(ctx, "memory_surface", {"prompt": f"proto {index}"}))
            for index in range(POOL_SIZE + 2)
        ]
        try:
            await _until(lambda: len(entered) == POOL_SIZE + 2)
            listed = await asyncio.wait_for(call(ctx, "knowledge_list", {}), _WATCHDOG_SECONDS)
            assert error_of(listed) is None, listed
        finally:
            released.set()
        answered = await asyncio.gather(*reads)
        assert [error_of(one) for one in answered] == [None] * (POOL_SIZE + 2)


async def test_a_wedged_store_writer_leaves_pushes_alone(tmp_path: Path) -> None:
    """The store writer's own lock held with no transaction open — the wedge `architecture.md` says
    looks healthy in `hook.log` — leaves pushes answering, since their rows go elsewhere."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        holder = holder_of(await ctx.store.writer())
        await holder.acquire(Deadline.budget())
        try:
            surfaced = await call(ctx, "memory_surface", {"prompt": "proto"})
            searched = await call(ctx, "memory_search", {"query": "proto"})
        finally:
            holder.release()
        assert error_of(surfaced) is None, surfaced
        assert error_of(searched) is None, searched
        kinds = {kind for _, kind, _ in await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SEARCH)}
        assert kinds == {EventKind.SURFACE_CALL.value, EventKind.SEARCH.value}


# ---------------------------------------------------------------------------
# Deadlines: one owner at a time
# ---------------------------------------------------------------------------


async def test_an_unclaimed_push_whose_deadline_passes_at_a_held_lock_records_nothing(
    tmp_path: Path,
) -> None:
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        with external_writer(ctx.store.path) as writer:
            writer.hold()
            answered = await call(
                ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.3)}
            )
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SURFACE) == []


async def test_a_push_queued_behind_a_committing_batch_is_withdrawn_at_its_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The phase a deadline on the lock wait alone would miss: the lock is free, but the batch ahead
    is still committing when the push's deadline passes."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        gate = asyncio.Event()
        reached = _gated_insert(
            monkeypatch, gate, when=lambda row: row.detail.kind is EventKind.CALL
        )
        ctx.events.post(_call_row())
        await asyncio.wait_for(reached.wait(), _WATCHDOG_SECONDS)
        try:
            answered = await call(
                ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.3)}
            )
        finally:
            gate.set()
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SURFACE) == []


#: A requester's deadline this far ahead is the one a test fires by hand, told apart from every
#: budget by its size.
_FIRED_BY_HAND_SECONDS: Final = 3600.0


async def test_a_claimed_item_whose_requester_times_out_answers_what_the_commit_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once its batch has claimed it, a requester's deadline no longer cuts its wait: it answers
    what the `COMMIT` returns, so it is never both refused and recorded. The requester's timer is
    fired by hand once the claim has happened, so no stall can put the two in the other order."""
    timers: list[asyncio.Timeout] = []
    real_timeout = asyncio.timeout

    def captured(delay: float | None) -> asyncio.Timeout:
        timer = real_timeout(delay)
        if delay is not None and delay > _FIRED_BY_HAND_SECONDS / 2:
            timers.append(timer)
        return timer

    async with open_context(tmp_path) as ctx:
        await ctx.events.flushed()
        gate = asyncio.Event()
        reached = _gated_insert(monkeypatch, gate, when=lambda row: row.origin.op_id == "claimed")
        monkeypatch.setattr(asyncio, "timeout", captured)
        deadline = Deadline(at=time.monotonic() + _FIRED_BY_HAND_SECONDS, set_by_caller=True)
        writing = asyncio.create_task(
            ctx.events.write((_call_row("claimed"),), deadline=deadline, verb="probe")
        )
        await asyncio.wait_for(reached.wait(), _WATCHDOG_SECONDS)
        (timer,) = timers
        timer.reschedule(asyncio.get_running_loop().time())
        await _until(timer.expired)
        gate.set()
        await asyncio.wait_for(writing, _WATCHDOG_SECONDS)
        assert [op_id for _, _, op_id in await _rows(ctx, EventKind.CALL)] == ["claimed"]


class _EarlyTimer(Deadline):
    """A deadline whose timer fires before it reads as passed: the event loop's timer firing up to
    a tick early, made certain."""

    def remaining(self) -> float:
        return 0.0


async def test_a_requester_whose_timer_fires_early_withdraws_its_item(tmp_path: Path) -> None:
    """The withdrawal mark, not the claim's own check, keeps this item out: when the batch claims,
    the deadline still reads as in time. Without the mark the request would answer `deadline_passed`
    and its rows be committed."""
    async with open_context(tmp_path) as ctx:
        early = _EarlyTimer(at=time.monotonic() + _WATCHDOG_SECONDS, set_by_caller=True)
        with external_writer(ctx.store.path) as writer:
            writer.hold()
            with pytest.raises(ZikaronError) as refused:
                await ctx.events.write((_call_row("early"),), deadline=early, verb="probe")
        assert refused.value.code is ErrorCode.DEADLINE_PASSED
        assert await _rows(ctx, EventKind.CALL) == []


async def test_the_claim_withdraws_an_item_already_late_when_its_batch_holds_the_lock(
    tmp_path: Path,
) -> None:
    """At the writer's own seam, since a requester's timer withdraws its item first whenever it
    fires on time: the claim is the check that holds when it fires late."""
    async with open_context(tmp_path) as ctx:
        await ctx.events.flushed()
        answered: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        late = Deadline(at=time.monotonic() - 1, set_by_caller=True)
        ctx.events._queue.append(
            event_writer._Item(
                rows=(_call_row("late"),), deadline=late, verb="probe", answered=answered
            )
        )
        ctx.events._wake.set()
        with pytest.raises(ZikaronError) as refused:
            await asyncio.wait_for(answered, _WATCHDOG_SECONDS)
        assert refused.value.code is ErrorCode.DEADLINE_PASSED
        assert await _rows(ctx, EventKind.CALL) == []


@pytest.mark.parametrize(
    ("method", "params"),
    [("memory_search", {"query": "proto"}), ("memory_surface", {"prompt": "proto"})],
)
async def test_without_a_caller_s_deadline_the_budget_starts_after_the_embed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, params: dict[str, object]
) -> None:
    """An embed as long as a cold load must leave the read a whole budget for its lease and its
    batch, so the bound its rows wait under is a budget begun after the embed returned — a lower
    bound on the bound's own instant, which a stall only raises."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        assert isinstance(ctx.encoder, FakeEncoder)
        real_embed = ctx.encoder.embed
        embedded_at: list[float] = []

        def timed(texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
            vectors = real_embed(texts)
            time.sleep(0.05)
            embedded_at.append(time.monotonic())
            return vectors

        ctx.encoder.embed = timed  # type: ignore[method-assign]
        bounds: list[Deadline] = []
        real_write = EventWriter.write

        async def recorded(
            self: EventWriter, rows: Sequence[EventRow], *, deadline: Deadline, verb: str
        ) -> None:
            bounds.append(deadline)
            await real_write(self, rows, deadline=deadline, verb=verb)

        monkeypatch.setattr(EventWriter, "write", recorded)
        answered = await call(ctx, method, params)
        assert error_of(answered) is None, answered
        (bound,) = bounds
        assert not bound.set_by_caller
        assert bound.at >= embedded_at[-1] + ddl.BUSY_TIMEOUT_MS / 1000


async def test_an_unclaimed_push_whose_requester_is_cancelled_leaves_no_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shutdown cancels handler tasks rather than draining them, and a push nobody will see the
    answer to is withdrawn as a late one is. Cancelled once its batch is waiting for the lock, so
    the item exists and is unclaimed."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        with _batches(monkeypatch) as batches, external_writer(ctx.store.path) as writer:
            writer.hold()
            push = asyncio.create_task(call(ctx, "memory_surface", {"prompt": "proto"}))
            await _until(lambda: len(batches) == 1)
            push.cancel()
            with pytest.raises(asyncio.CancelledError):
                await push
            writer.release()
        assert await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SURFACE) == []


@contextmanager
def _unread_on_this_loop() -> Iterator[list[str]]:
    """The messages this test's own loop reports, as a future finalized with its outcome unread
    reports there. A future an earlier test left behind reports to its own loop, not this one."""
    loop = asyncio.get_running_loop()
    previous = loop.get_exception_handler()
    messages: list[str] = []
    loop.set_exception_handler(
        lambda _loop, context: messages.append(str(context.get("message", "")))
    )
    try:
        yield messages
    finally:
        loop.set_exception_handler(previous)


@pytest.mark.parametrize("outcome", ["committed", "failed"])
async def test_a_claimed_push_whose_requester_is_cancelled_keeps_its_batch_s_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    """The shutdown counterpart of the margin race: once its batch has claimed it, cancelling the
    requester takes nothing back — its rows commit with the batch, or fail with it — and the answer
    nobody reads, a failure included, is consumed rather than reported."""
    reached = asyncio.Event()
    gate = asyncio.Event()
    real_insert = memory_records.insert_events

    async def gated(db: aiosqlite.Connection, rows: Sequence[EventRow]) -> None:
        if not reached.is_set() and any(row.detail.kind is EventKind.SURFACE_CALL for row in rows):
            reached.set()
            await gate.wait()
            if outcome == "failed":
                raise aiosqlite.OperationalError("disk I/O error")
        await real_insert(db, rows)

    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        monkeypatch.setattr(event_writer, "insert_events", gated)
        push = asyncio.create_task(call(ctx, "memory_surface", {"prompt": "proto"}))
        await asyncio.wait_for(reached.wait(), _WATCHDOG_SECONDS)
        push.cancel()
        with pytest.raises(asyncio.CancelledError):
            await push
        with _unread_on_this_loop() as unread:
            gate.set()
            rows = await _rows(ctx, EventKind.SURFACE_CALL, EventKind.SURFACE)
            gc.collect()
            await asyncio.sleep(0)
        assert len(rows) == (2 if outcome == "committed" else 0)
        assert not [message for message in unread if "never retrieved" in message]


# ---------------------------------------------------------------------------
# Payloads, stamps, failures
# ---------------------------------------------------------------------------


def _spec_demanding_an_absent_field(kind: EventKind) -> dict[EventKind, EventSpec]:
    shipped = EVENT_SPECS[kind]
    broken = EventSpec(
        names_memory=shipped.names_memory,
        detail_fields=(*shipped.detail_fields, DetailField("invented")),
    )
    return {**EVENT_SPECS, kind: broken}


class _JsonRefusingSearch:
    """`json` for the records module, refusing a `search` row's detail as `json.dumps` refuses a
    value it has no form for."""

    @staticmethod
    def dumps(value: dict[str, object]) -> str:
        if "query_chars" in value:
            raise TypeError("Object of type bytes is not JSON serializable")
        return json.dumps(value)


@pytest.mark.parametrize("refusal", ["the contract", "the encoding"])
async def test_a_read_whose_payload_is_refused_fails_its_own_request_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: str
) -> None:
    """Validated and serialized when the row is built, before it is queued, so the refusal is that
    request's and no batch's: a push beside it commits."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        if refusal == "the contract":
            monkeypatch.setattr(
                memory_records, "EVENT_SPECS", _spec_demanding_an_absent_field(EventKind.SEARCH)
            )
        else:
            monkeypatch.setattr(memory_records, "json", _JsonRefusingSearch)
        searched, surfaced = await asyncio.gather(
            call(ctx, "memory_search", {"query": "proto"}),
            call(ctx, "memory_surface", {"prompt": "proto"}),
        )
        monkeypatch.undo()
        refused = error_of(searched)
        assert refused is not None, searched
        assert refused[0] == _INTERNAL_ERROR, searched
        assert error_of(surfaced) is None, surfaced
        assert len(await _rows(ctx, EventKind.SURFACE_CALL)) == 1
        assert await _rows(ctx, EventKind.SEARCH) == []


async def test_a_row_committed_after_a_held_lock_carries_the_instant_it_was_built(
    tmp_path: Path,
) -> None:
    async with open_context(tmp_path) as ctx:
        await call(ctx, "knowledge_list", {})
        await ctx.events.flushed()
        with external_writer(ctx.store.path) as writer:
            writer.hold()
            before = timestamp()
            await call(ctx, "knowledge_list", {})
            await asyncio.sleep(0.2)
            released_at = timestamp()
            writer.release()
        await ctx.events.flushed()
        rows = await ctx.store.connection.execute_fetchall(
            "SELECT at FROM event WHERE kind = 'call' ORDER BY id"
        )
        built = str(list(rows)[-1][0])
        assert before <= built < released_at


async def test_a_queued_item_whose_bound_outlasts_a_refused_batch_answers_store_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the writer's own seam, since no request carries a bound longer than a batch's: each one's
    began before its batch's `BEGIN`, so its requester withdraws it first — as the short one beside
    it does, which the batch's failure then leaves alone."""
    patch_budget(monkeypatch, 200)
    async with open_context(tmp_path) as ctx:
        lasting = Deadline(at=time.monotonic() + _WATCHDOG_SECONDS, set_by_caller=False)
        short = Deadline(at=time.monotonic() + 0.05, set_by_caller=True)
        with external_writer(ctx.store.path) as writer:
            writer.hold()
            withdrawn, refused = await asyncio.gather(
                ctx.events.write((_call_row(),), deadline=short, verb="short"),
                ctx.events.write((_call_row(),), deadline=lasting, verb="probe"),
                return_exceptions=True,
            )
        assert isinstance(withdrawn, ZikaronError), withdrawn
        assert withdrawn.code is ErrorCode.DEADLINE_PASSED
        assert isinstance(refused, ZikaronError), refused
        assert refused.code is ErrorCode.STORE_BUSY
        await ctx.events.write((_call_row("next"),), deadline=Deadline.budget(), verb="probe")
        assert [op_id for _, _, op_id in await _rows(ctx, EventKind.CALL)] == ["next"]


@pytest.mark.parametrize("where", ["begin", "insert"])
async def test_a_batch_that_fails_otherwise_gives_each_item_in_it_its_own_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """A failure that is not contention keeps its own type whether the batch had claimed its items
    — an insert — or not yet — its `BEGIN` — so a defect is never masked as lateness or as a busy
    store; and the writer goes on to the next batch."""

    async def _explode(*_args: object, **_keywords: object) -> None:
        raise aiosqlite.OperationalError("disk I/O error")

    async with open_context(tmp_path) as ctx:
        if where == "begin":
            monkeypatch.setattr(transactions, "_begin_immediate_by_polling", _explode)
        else:
            monkeypatch.setattr(event_writer, "insert_events", _explode)
        with pytest.raises(aiosqlite.OperationalError, match="disk I/O"):
            await ctx.events.write((_call_row(),), deadline=Deadline.budget(), verb="probe")
        monkeypatch.undo()
        await ctx.events.write((_call_row("next"),), deadline=Deadline.budget(), verb="probe")
        assert [op_id for _, _, op_id in await _rows(ctx, EventKind.CALL)] == ["next"]


# ---------------------------------------------------------------------------
# The writer's own end, and shutdown
# ---------------------------------------------------------------------------


async def test_an_exception_no_layer_named_ends_the_task_and_stops_the_service(
    tmp_path: Path,
    socket_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Raised inside the batch's transaction, which the primitive rolls back and re-raises; the
    request whose rows were in it answers that failure, not a busy store."""

    async def _explode(*_args: object, **_keywords: object) -> None:
        raise RuntimeError("a failure no layer below named")

    async with open_context(tmp_path) as ctx:
        sock_path = socket_dir / "server.sock"
        running = await server.serve(ctx, str(sock_path))
        monkeypatch.setattr(event_writer, "insert_events", _explode)
        writing = asyncio.create_task(
            ctx.events.write((_call_row(),), deadline=Deadline.budget(), verb="probe")
        )
        with caplog.at_level(logging.INFO, logger="zikaron.service"):
            await asyncio.wait_for(
                lifecycle.stop_on_event_writer_failure(ctx, running, sock_path), _WATCHDOG_SECONDS
            )
        monkeypatch.undo()
        with pytest.raises(RuntimeError, match="no layer below named"):
            await writing
        assert not sock_path.exists()
    assert "reason=event_writer_failed" in caplog.text
    assert "a failure no layer below named" in caplog.text


async def test_a_cancelled_task_stops_the_service_too(tmp_path: Path) -> None:
    """Nothing in the service cancels it; were anything to, the watch must still see an end."""
    async with open_context(tmp_path) as ctx:
        ctx.events._task.cancel()
        failure = await asyncio.wait_for(ctx.events.failed(), _WATCHDOG_SECONDS)
        assert isinstance(failure, EventWriterStoppedError)


async def test_a_clean_close_is_not_a_failure(tmp_path: Path) -> None:
    """The watch on the task waits through shutdown rather than reporting the end `close` asked
    for; `main` cancels it with the other self-stopping tasks."""
    async with open_context(tmp_path) as ctx:
        writer = await EventWriter.open(ctx.store.path)
        watching = asyncio.create_task(writer.failed())
        await writer.close()
        for _ in range(10):
            await asyncio.sleep(0)
        assert not watching.done()
        watching.cancel()
        with pytest.raises(asyncio.CancelledError):
            await watching


async def test_a_watch_cancelled_before_the_close_leaves_nothing_behind(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """`main`'s own order: the watch is cancelled with the other self-stopping tasks, and the task
    it watched ends afterwards, at `close`, without an error from the callback it left."""
    async with open_context(tmp_path) as ctx:
        writer = await EventWriter.open(ctx.store.path)
        watching = asyncio.create_task(writer.failed())
        await asyncio.sleep(0)
        watching.cancel()
        with pytest.raises(asyncio.CancelledError):
            await watching
        with caplog.at_level(logging.ERROR):
            await writer.close()
            await asyncio.sleep(0)
        assert caplog.records == []


async def test_a_connection_the_primitive_closed_ends_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What `transactions.finalize` leaves after a rollback it could not complete: the handle marked
    closed, which no later batch could use. What queued behind that batch answers `store_busy`
    rather than waiting on a task that has gone, and so does what comes after. An item already
    withdrawn there, and a flush whose caller was cancelled, are left unanswered, since nobody would
    read an answer set on either."""
    reached = asyncio.Event()
    gate = asyncio.Event()

    async def _explode(db: aiosqlite.Connection, _rows: Sequence[EventRow]) -> None:
        reached.set()
        await gate.wait()
        holder_of(db).closed = True
        raise aiosqlite.OperationalError("disk I/O error")

    async with open_context(tmp_path) as ctx:
        monkeypatch.setattr(event_writer, "insert_events", _explode)
        ctx.events.post(_call_row())
        await asyncio.wait_for(reached.wait(), _WATCHDOG_SECONDS)
        lasting = Deadline(at=time.monotonic() + _WATCHDOG_SECONDS, set_by_caller=False)
        queued = asyncio.create_task(ctx.events.write((_call_row(),), deadline=lasting, verb="q"))
        flushed = asyncio.create_task(ctx.events.flushed())
        ctx.events.post(_call_row("posted"))
        short = Deadline(at=time.monotonic() + 0.05, set_by_caller=True)
        with pytest.raises(ZikaronError):
            await ctx.events.write((_call_row(),), deadline=short, verb="withdrawn")
        abandoned = asyncio.create_task(ctx.events.flushed())
        await _until(lambda: len(ctx.events._queue) == 5)
        abandoned.cancel()
        with pytest.raises(asyncio.CancelledError):
            await abandoned
        with _unread_on_this_loop() as unread:
            gate.set()
            failure = await asyncio.wait_for(ctx.events.failed(), _WATCHDOG_SECONDS)
            gc.collect()
            await asyncio.sleep(0)
        assert not [message for message in unread if "never retrieved" in message]
        monkeypatch.undo()
        assert isinstance(failure, EventWriterStoppedError)
        with pytest.raises(ZikaronError) as refused:
            await asyncio.wait_for(queued, _WATCHDOG_SECONDS)
        assert refused.value.code is ErrorCode.STORE_BUSY
        await asyncio.wait_for(flushed, _WATCHDOG_SECONDS)
        await asyncio.wait_for(ctx.events.flushed(), _WATCHDOG_SECONDS)
        with pytest.raises(ZikaronError) as later:
            await asyncio.wait_for(
                ctx.events.write((_call_row(),), deadline=lasting, verb="later"),
                _WATCHDOG_SECONDS,
            )
        assert later.value.code is ErrorCode.STORE_BUSY
        ctx.events.post(_call_row())
        assert ctx.events._queue == []


async def test_close_commits_what_was_posted_and_drops_a_later_row_silently(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async with open_context(tmp_path) as ctx:
        writer = await EventWriter.open(ctx.store.path)
        for index in range(3):
            writer.post(_call_row(op_id=f"probe{index}"))
        await writer.close()
        with caplog.at_level(logging.ERROR, logger="zikaron.service"):
            writer.post(_call_row(op_id="after"))
            await writer.close()
        rows = await ctx.store.connection.execute_fetchall(
            "SELECT op_id FROM event WHERE kind = 'call' ORDER BY id"
        )
        assert [str(op_id) for (op_id,) in rows] == ["probe0", "probe1", "probe2"]
    assert caplog.records == []


async def test_close_gives_what_is_queued_one_budget_however_many_batches_it_takes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A batch already waiting for a held lock when `close` is called, and one queued behind it,
    end within one budget of the call rather than one each: the budget a successor waits out
    (`ownership.PREDECESSOR_WAIT_SECONDS`) is sized on that.

    The batch behind is handed the closing budget `close` stamps, and that stamp is bracketed: one
    budget after a reading taken before the call, and one budget after a reading taken once `close`
    has run to its first `await`. The budget is long and the lock is released only then, so the
    in-flight batch cannot end before the stamp, the batch behind is always taken after it, and
    nothing has to expire."""
    budget_ms = int(2 * _WATCHDOG_SECONDS * 1000)
    patch_budget(monkeypatch, budget_ms)
    async with open_context(tmp_path) as ctx:
        writer = await EventWriter.open(ctx.store.path)
        with (
            _batches(monkeypatch) as batches,
            handed_deadlines(monkeypatch) as handed,
            external_writer(ctx.store.path) as holder,
        ):
            holder.hold()
            writer.post(_call_row("in-flight"))
            await _until(lambda: len(batches) == 1)
            writer.post(_call_row("behind"))
            started = time.monotonic()
            closing = asyncio.create_task(writer.close())
            await asyncio.sleep(0)
            stamped_by = time.monotonic()
            holder.release()
            await asyncio.wait_for(closing, _WATCHDOG_SECONDS)
        assert len(batches) == 2
        stamp = writer._closing
        assert stamp is not None
        budget = budget_ms / 1000
        assert started + budget <= stamp.at <= stamped_by + budget, (started, stamp, stamped_by)
        (in_flight, behind) = [one for one in handed if one.wait == "acquire"]
        assert behind.deadline is stamp, (behind, stamp)
        assert in_flight.deadline.at <= stamp.at, (in_flight, stamp)


async def test_a_batch_that_fails_with_a_cancelled_flush_in_it_leaves_the_writer_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `flushed()` cancelled while it waits cancels its own future, which has no deadline to be
    withdrawn by; the failure that settles its batch must pass it by rather than raise out of the
    task. The flush queues behind a held batch, alone, so the batch that takes it next is the one
    that fails with it in it."""
    gate = asyncio.Event()
    entries: list[None] = []

    async def _explode(*_args: object, **_keywords: object) -> None:
        entries.append(None)
        if len(entries) == 1:
            await gate.wait()
        raise aiosqlite.OperationalError("disk I/O error")

    async with open_context(tmp_path) as ctx:
        await ctx.events.flushed()
        monkeypatch.setattr(event_writer, "insert_events", _explode)
        ctx.events.post(_call_row())
        await _until(lambda: len(entries) == 1)
        flushing = asyncio.create_task(ctx.events.flushed())
        await _until(lambda: len(ctx.events._queue) == 1)
        flushing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await flushing
        gate.set()
        await _until(lambda: len(entries) == 2)
        await asyncio.wait_for(ctx.events.flushed(), _WATCHDOG_SECONDS)
        monkeypatch.undo()
        await ctx.events.write((_call_row("next"),), deadline=Deadline.budget(), verb="probe")
        assert not ctx.events._task.done()
        assert [op_id for _, _, op_id in await _rows(ctx, EventKind.CALL)] == ["next"]


async def test_the_event_writer_keeps_sqlite_s_automatic_checkpoint(tmp_path: Path) -> None:
    """It is the store's busiest committer, so a store taking pushes and no writes is checkpointed
    by it; with the checkpoint off, the WAL would grow until the store closed."""
    async with open_context(tmp_path) as ctx:
        connection = ctx.events._connection
        rows = await connection.execute_fetchall("PRAGMA wal_autocheckpoint")
        assert int(next(iter(rows))[0]) > 0


async def test_a_store_taking_pushes_and_no_writes_is_checkpointed_by_the_event_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The threshold is lowered so a few dozen pushes cross it many times over; the shipped value is
    the test above's. Nothing else commits here, so a WAL that stays near the threshold was
    checkpointed at the event writer's own commits."""
    threshold_pages = 16
    monkeypatch.setattr(
        ddl,
        "EVENT_WRITER_PRAGMAS",
        (*ddl.EVENT_WRITER_PRAGMAS, f"PRAGMA wal_autocheckpoint = {threshold_pages}"),
    )
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        wal = Path(f"{ctx.store.path}-wal")
        rows = await ctx.store.connection.execute_fetchall("PRAGMA page_size")
        frame_bytes = int(next(iter(rows))[0]) + 24
        start = wal.stat().st_size
        for index in range(80):
            answered = await call(ctx, "memory_surface", {"prompt": f"proto {index}"})
            assert error_of(answered) is None, answered
        assert wal.stat().st_size - start < 4 * threshold_pages * frame_bytes
