"""A memory read's waits under a held write lock, and its one bound.

`retrieval.md` §"One read is one transaction" and `architecture.md` §"The service's connections"
are normative. A `memory_search` or `memory_surface` reads in a transaction that writes nothing, so
no lock refuses it; its rows wait for the write lock in the event writer, holding no lease, and its
lease wait and that wait share one bound.
"""

import asyncio
import json
import time
from pathlib import Path
from typing import Final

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
from tests.service_fixtures import open_context
from zikaron.core.retrieval import reads
from zikaron.core.retrieval.retrieve import retrieve as real_retrieve
from zikaron.core.store.deadline import Deadline
from zikaron.core.store.pool import POOL_SIZE
from zikaron.service.context import ServiceContext

_STORE_BUSY: Final = -32020


async def _seeded(ctx: ServiceContext) -> None:
    await call(ctx, "memory_remember", {"gist": "the proto codegen drifts", "content": "pin it"})


async def _search_rows(ctx: ServiceContext) -> list[dict[str, object]]:
    """Every `search` row's detail, once everything queued so far has settled."""
    await ctx.events.flushed()
    rows = await ctx.store.connection.execute_fetchall(
        "SELECT detail FROM event WHERE kind = 'search' ORDER BY id"
    )
    return [json.loads(detail) for (detail,) in rows]


@pytest.mark.parametrize(
    ("method", "params", "kinds"),
    [
        ("memory_search", {"query": "proto"}, ["search"]),
        ("memory_surface", {"prompt": "proto"}, ["surface_call", "surface"]),
    ],
)
async def test_a_read_at_a_held_lock_answers_once_the_lock_is_released_with_its_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    params: dict[str, object],
    kinds: list[str],
) -> None:
    """Nothing refuses the read itself; its rows wait in the event writer for the lock, and it has
    not answered while their batch waits there."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        with event_batches(monkeypatch) as batches, external_writer(ctx.store.path) as writer:
            writer.hold()
            reading = asyncio.create_task(call(ctx, method, params))
            await until(lambda: len(batches) == 1)
            assert not reading.done()
            writer.release()
            answered = await asyncio.wait_for(reading, WATCHDOG_SECONDS)
        assert error_of(answered) is None, answered
        rows = await ctx.store.connection.execute_fetchall(
            "SELECT kind FROM event WHERE kind IN ('search', 'surface_call', 'surface') ORDER BY id"
        )
        assert [str(kind) for (kind,) in rows] == kinds


async def test_a_read_whose_hold_outlasts_its_bound_answers_store_busy_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its item is withdrawn at its own bound, before the batch holding it gives up, so it answers
    on time and its row is never written — not even once the lock is released.

    The lock is held until the read has answered, and the bound is short and real, since its
    expiry is the answer. That the bound is the read's own — one budget restarted after the embed —
    is the bracket on the deadline its rows were handed."""
    budget_ms = 400
    patch_budget(monkeypatch, budget_ms)
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        with external_writer(ctx.store.path) as writer, handed_deadlines(monkeypatch) as handed:
            writer.hold()
            started = time.monotonic()
            async with asyncio.timeout(WATCHDOG_SECONDS):
                refused = error_of(await call(ctx, "memory_search", {"query": "proto"}))
            elapsed = time.monotonic() - started
        assert refused == (_STORE_BUSY, {"verb": "search"}), refused
        assert elapsed >= 0.8 * budget_ms / 1000, elapsed
        (rows,) = [one for one in handed if one.wait == "write"]
        budget = budget_ms / 1000
        assert started + budget <= rows.deadline.at <= rows.seen_at + budget, (started, rows)
        assert await _search_rows(ctx) == []


async def test_no_lease_is_held_across_the_wait_for_the_write_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More memory reads than the pool has connections all complete their reads while the lock is
    held; a read that kept its lease until its rows committed would leave two waiting for one."""
    completed: list[None] = []

    async def counted(*args: object, **options: object) -> object:
        retrieved = await real_retrieve(*args, **options)  # type: ignore[arg-type]
        completed.append(None)
        return retrieved

    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        monkeypatch.setattr(reads, "retrieve", counted)
        with external_writer(ctx.store.path) as writer:
            writer.hold()
            searches = [
                asyncio.create_task(call(ctx, "memory_search", {"query": "proto"}))
                for _ in range(POOL_SIZE + 2)
            ]
            await until(lambda: len(completed) == POOL_SIZE + 2)
            assert not any(search.done() for search in searches), (
                "the lock was not what they waited on"
            )
            writer.release()
            answered = await asyncio.gather(*searches)
        assert [error_of(one) for one in answered] == [None] * (POOL_SIZE + 2)
        assert len(await _search_rows(ctx)) == POOL_SIZE + 2


async def test_a_reads_lease_wait_and_lock_wait_share_one_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read waits first for a lease, every one pinned, and then, with its rows, for another
    process's write lock. The two waits share one bound: the deadline the read's lease waited under
    is the one its rows are handed, where a wait at the lock with a budget of its own would let the
    read answer up to a budget late.

    Nothing has to expire, so the budget is long and the verdict is the deadline itself: the pins
    are released once the read is seen waiting for a lease, and the lock once its rows are seen
    waiting for the writer, where timers set before the read would race it."""
    patch_budget(monkeypatch, int(2 * WATCHDOG_SECONDS * 1000))
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        release = asyncio.Event()
        leased = 0

        async def pin() -> None:
            nonlocal leased
            async with ctx.store.pool.lease(Deadline.budget()):
                leased += 1
                await release.wait()

        pinned = [asyncio.create_task(pin()) for _ in range(POOL_SIZE)]
        await until(lambda: leased == POOL_SIZE)
        await ctx.events.flushed()
        with handed_deadlines(monkeypatch) as handed, external_writer(ctx.store.path) as writer:
            writer.hold()
            searching = asyncio.create_task(call(ctx, "memory_search", {"query": "proto"}))
            await until(lambda: any(one.wait == "lease" for one in handed))
            release.set()
            await until(lambda: any(one.wait == "write" for one in handed))
            writer.release()
            answered = await asyncio.wait_for(searching, WATCHDOG_SECONDS)
            await asyncio.gather(*pinned)
        assert error_of(answered) is None, answered
        (lease,) = [one for one in handed if one.wait == "lease" and one.task is searching]
        (rows,) = [one for one in handed if one.wait == "write" and one.task is searching]
        assert rows.deadline is lease.deadline, (lease, rows)


async def test_a_read_at_an_exhausted_pool_answers_store_busy_at_its_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every lease pinned until the read has answered: the read is refused at its budget, short and
    real since its expiry is the answer, rather than waiting for a lease to come free. Awaited
    under the watchdog, so a read that waited for the pins is a hang it ends; and the deadline the
    lease wait was handed is bracketed to one budget from the read."""
    budget_ms = 300
    patch_budget(monkeypatch, budget_ms)
    async with open_context(tmp_path) as ctx:
        release = asyncio.Event()
        leased = 0

        async def pin() -> None:
            nonlocal leased
            async with ctx.store.pool.lease(Deadline.budget()):
                leased += 1
                await release.wait()

        pinned = [asyncio.create_task(pin()) for _ in range(POOL_SIZE)]
        await until(lambda: leased == POOL_SIZE)
        with handed_deadlines(monkeypatch) as handed:
            started = time.monotonic()
            async with asyncio.timeout(WATCHDOG_SECONDS):
                refused = error_of(await call(ctx, "memory_search", {"query": "proto"}))
            elapsed = time.monotonic() - started
        release.set()
        await asyncio.gather(*pinned)
        assert refused == (_STORE_BUSY, {"verb": "memory_search"}), refused
        assert elapsed >= 0.8 * budget_ms / 1000, elapsed
        (lease,) = [one for one in handed if one.wait == "lease"]
        budget = budget_ms / 1000
        assert started + budget <= lease.deadline.at <= lease.seen_at + budget, (started, lease)
