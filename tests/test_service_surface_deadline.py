"""A push the agent never saw is never recorded as shown.

`architecture.md` §"Degraded modes" and §Errors are normative. A `surface` row means *this session
was shown this memory* — the denominator of D30's repair signal — and the push hook abandons its
request at its own deadline. So `memory_surface` carries that deadline as `deadline_at_ms`, and
past it, less the margin, the service answers `deadline_passed` and records nothing: no
`surface_call`, no `surface`.

Each scenario asserts what the store gained, because the property is about the rows, and reads it
once the event writer has settled everything queued so far. Where the access log's `call` row is
asserted, it is the case in which the write lock comes free inside a batch's budget and the row
lands.
"""

import asyncio
import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

import aiosqlite
import pytest

from tests.contention_fixtures import WATCHDOG_SECONDS, call, error_of
from tests.fake_encoder import FakeEncoder
from tests.service_fixtures import open_context
from zikaron.core.retrieval import reads
from zikaron.core.retrieval.retrieve import retrieve as real_retrieve
from zikaron.core.store import ddl
from zikaron.core.store.deadline import Deadline
from zikaron.core.store.pool import POOL_SIZE
from zikaron.hook import instruction_push, push, reminder
from zikaron.service import dispatch
from zikaron.service.context import ServiceContext

_DEADLINE_PASSED: Final = -32026
_STORE_BUSY: Final = -32020
_BOUNDS: Final = -32005


def _deadline_in(seconds: float) -> int:
    return int((time.time() + seconds) * 1000)


def _bound_in(seconds: float) -> int:
    """A caller's deadline whose bound — the deadline less the margin — falls `seconds` from now."""
    return _deadline_in(seconds) + dispatch.DEADLINE_MARGIN_MS


async def _kinds(ctx: ServiceContext) -> list[str]:
    await ctx.events.flushed()
    rows = await (await ctx.store.writer()).execute_fetchall("SELECT kind FROM event ORDER BY id")
    return [str(kind) for (kind,) in rows]


async def _surface_rows(ctx: ServiceContext) -> list[str]:
    return [kind for kind in await _kinds(ctx) if kind in ("surface_call", "surface")]


async def _call_rows(ctx: ServiceContext, method: str) -> list[dict[str, object]]:
    await ctx.events.flushed()
    rows = await (await ctx.store.writer()).execute_fetchall(
        "SELECT detail FROM event WHERE kind = 'call' ORDER BY id"
    )
    details = [json.loads(detail) for (detail,) in rows]
    return [detail for detail in details if detail["method"] == method]


async def _seeded(ctx: ServiceContext) -> None:
    await call(ctx, "memory_remember", {"gist": "proto codegen drifts", "content": "pin it"})


def _slow_embed(encoder: FakeEncoder, seconds: float) -> None:
    real = encoder.embed

    def slow(texts: Sequence[str]) -> tuple[tuple[float, ...], ...]:
        time.sleep(seconds)
        return real(texts)

    encoder.embed = slow  # type: ignore[method-assign]


async def test_an_ample_deadline_behaves_as_a_push_always_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Thirty seconds, so no stall of the process makes "ample" a deadline that passes; the
    budget is raised only so the bounds check admits a deadline that far ahead."""
    monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", 60_000)
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        answered = await call(
            ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _deadline_in(30)}
        )
        assert error_of(answered) is None, answered
        assert await _surface_rows(ctx) == ["surface_call", "surface"]


async def test_a_deadline_inside_the_margin_answers_deadline_passed_before_the_model_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service waits for a caller only until its deadline less the margin, and a request whose
    deadline is already that close answers `deadline_passed` without waiting for anything — before
    the model is asked.

    The margin and the deadline are both made long, a minute and thirty seconds, so the verdict is
    the answer rather than its time: a version that ignored the margin would be thirty seconds
    inside its deadline and answer a result. The budget is raised only so the bounds check admits a
    deadline that far ahead. Withdrawing rows held at a writer's lock at that bound is the event
    writer's own, `tests/test_event_writer.py`'s."""
    monkeypatch.setattr(dispatch, "DEADLINE_MARGIN_MS", 60_000)
    monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", 60_000)
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        await ctx.events.flushed()
        assert isinstance(ctx.encoder, FakeEncoder)
        embedded_before = len(ctx.encoder.embedded)
        answered = await asyncio.wait_for(
            call(ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _deadline_in(30)}),
            WATCHDOG_SECONDS,
        )
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert len(ctx.encoder.embedded) == embedded_before
        assert await _surface_rows(ctx) == []


async def test_an_embed_that_outlasts_the_deadline_commits_nothing_and_its_call_row_lands(
    tmp_path: Path,
) -> None:
    """The older cause: a cold model load or a slow embed, with no writer anywhere. The write lock
    is free, so the access log's row lands and names the refusal."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        assert isinstance(ctx.encoder, FakeEncoder)
        _slow_embed(ctx.encoder, 0.6)
        answered = await call(
            ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.4)}
        )
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert await _surface_rows(ctx) == []
        (row,) = await _call_rows(ctx, "memory_surface")
        assert row["error_code"] == "deadline_passed"


async def test_an_embed_that_outlasts_the_deadline_spends_no_read_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check after the embed: a push already late there never leases or reads, since a later
    check would only withdraw its rows."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        assert isinstance(ctx.encoder, FakeEncoder)
        _slow_embed(ctx.encoder, 0.6)
        passes = _count_read_passes(monkeypatch)
        answered = await call(
            ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.4)}
        )
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert passes == []


async def test_a_deadline_that_passes_during_the_read_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check after the read, before its rows are queued: the embed is on time and the read
    pass is not, so its `surface_call` and `surface` rows, built by then, are never written."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)

        async def slow_retrieve(*args: object, **options: object) -> object:
            retrieved = await real_retrieve(*args, **options)  # type: ignore[arg-type]
            await asyncio.sleep(0.6)
            return retrieved

        monkeypatch.setattr(reads, "retrieve", slow_retrieve)
        answered = await call(
            ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.4)}
        )
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert await _surface_rows(ctx) == []


def _count_read_passes(monkeypatch: pytest.MonkeyPatch) -> list[None]:
    passes: list[None] = []

    async def counted(*args: object, **options: object) -> object:
        passes.append(None)
        return await real_retrieve(*args, **options)  # type: ignore[arg-type]

    monkeypatch.setattr(reads, "retrieve", counted)
    return passes


async def test_a_read_sqlite_refuses_as_contention_answers_store_busy_even_with_a_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read writes nothing, so SQLite refuses it only rarely — a pool connection at
    `busy_timeout = 0` meeting a WAL recovery — and nothing waited for the caller's deadline to cut,
    so the answer is contention's rather than lateness's. It is not retried, and records nothing.
    The budget is raised only so the bounds check admits a deadline far past any stall."""
    attempts: list[None] = []

    async def locked(*_args: object, **_options: object) -> object:
        attempts.append(None)
        refused = aiosqlite.OperationalError("database is locked")
        refused.sqlite_errorcode = sqlite3.SQLITE_BUSY
        raise refused

    monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", 60_000)
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        monkeypatch.setattr(reads, "retrieve", locked)
        answered = await call(
            ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _deadline_in(30)}
        )
        assert error_of(answered) == (_STORE_BUSY, {"verb": "surface"}), answered
        assert len(attempts) == 1
        assert await _surface_rows(ctx) == []


async def _pin_the_pool(ctx: ServiceContext) -> tuple[asyncio.Event, list[asyncio.Task[None]]]:
    """Every pool connection leased and held — the shape of a wedge that has pinned every lease.

    Held directly rather than by memory reads blocked in their embed, since a memory read embeds
    before it leases and pins nothing that way; a knowledge read, which embeds inside its lease, is
    the one request that pins one now.
    """
    released = asyncio.Event()
    leased: list[int] = []

    async def pin() -> None:
        async with ctx.store.pool.lease(Deadline.budget()):
            leased.append(1)
            await released.wait()

    pins = [asyncio.create_task(pin()) for _ in range(POOL_SIZE)]
    while len(leased) < POOL_SIZE:
        await asyncio.sleep(0.01)
    return released, pins


async def test_an_exhausted_pool_answers_deadline_passed_at_the_lease_wait_and_its_row_lands(
    tmp_path: Path,
) -> None:
    """With a deadline, the lease wait is bounded by that deadline alone, and its expiry answers
    `deadline_passed`. Its `call` row lands as it is posted, since the write lock is free."""
    async with open_context(tmp_path) as ctx:
        released, pins = await _pin_the_pool(ctx)
        try:
            answered = await call(
                ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": _bound_in(0.5)}
            )
        finally:
            released.set()
            await asyncio.gather(*pins)
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "memory_surface"}), answered
        (row,) = await _call_rows(ctx, "memory_surface")
        assert row["error_code"] == "deadline_passed"


async def test_without_a_deadline_an_exhausted_pool_answers_store_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The flag the refusal records is set by the deadline's presence, not by the method."""
    monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", 400)
    async with open_context(tmp_path) as ctx:
        released, pins = await _pin_the_pool(ctx)
        try:
            answered = await call(ctx, "memory_surface", {"prompt": "proto"})
        finally:
            released.set()
            await asyncio.gather(*pins)
        assert error_of(answered) == (_STORE_BUSY, {"verb": "memory_surface"}), answered


@pytest.mark.parametrize(
    "value",
    [lambda: _deadline_in(-1), lambda: -(10**400)],
    ids=["a second ago", "beyond a float's range"],
)
async def test_a_deadline_already_past_answers_before_any_work(
    tmp_path: Path, value: Callable[[], object]
) -> None:
    """Not malformed — late. Refused at check point 1, so the model is never asked."""
    async with open_context(tmp_path) as ctx:
        await _seeded(ctx)
        assert isinstance(ctx.encoder, FakeEncoder)
        embedded_before = len(ctx.encoder.embedded)
        answered = await call(ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": value()})
        assert error_of(answered) == (_DEADLINE_PASSED, {"verb": "surface"}), answered
        assert len(ctx.encoder.embedded) == embedded_before
        assert await _surface_rows(ctx) == []


@pytest.mark.parametrize(
    "value",
    [lambda: _deadline_in(60), lambda: 10**400, lambda: "soon", lambda: True, lambda: 1.5],
    ids=["a minute ahead", "beyond a float's range", "a string", "a boolean", "a float"],
)
async def test_a_deadline_further_ahead_than_the_budget_or_not_an_integer_is_bounds(
    tmp_path: Path, value: Callable[[], object]
) -> None:
    """Validated whole by the dispatcher, before the handler, inside the access log's accounting —
    so the refusal has its `call` row like any handler's. Each value is made when the test runs,
    since a deadline made at collection would have passed by then."""
    async with open_context(tmp_path) as ctx:
        answered = await call(ctx, "memory_surface", {"prompt": "proto", "deadline_at_ms": value()})
        refused = error_of(answered)
        assert refused is not None, answered
        assert refused[0] == _BOUNDS, answered
        assert refused[1]["field"] == "deadline_at_ms"
        (row,) = await _call_rows(ctx, "memory_surface")
        assert row["error_code"] == "bounds"


async def test_bounds_is_decided_before_lateness(tmp_path: Path) -> None:
    """A request both malformed and late answers `bounds`: a malformed parameter is checked before
    any deadline is."""
    async with open_context(tmp_path) as ctx:
        answered = await call(
            ctx, "memory_surface", {"prompt": 7, "deadline_at_ms": _deadline_in(-1)}
        )
        refused = error_of(answered)
        assert refused is not None, answered
        assert refused[0] == _BOUNDS, answered


async def test_a_malformed_and_late_push_answers_bounds_even_at_an_exhausted_pool(
    tmp_path: Path,
) -> None:
    """`prompt` is validated before any lease, so `bounds` comes first with no exception: a push
    that would have waited for a lease its deadline cut is refused for its parameter instead."""
    async with open_context(tmp_path) as ctx:
        released, pins = await _pin_the_pool(ctx)
        try:
            answered = await call(
                ctx, "memory_surface", {"prompt": 7, "deadline_at_ms": _deadline_in(0.3)}
            )
        finally:
            released.set()
            await asyncio.gather(*pins)
        refused = error_of(answered)
        assert refused is not None, answered
        assert refused[0] == _BOUNDS, answered
        assert refused[1]["field"] == "prompt"


def test_the_margin_is_inside_every_hook_s_own_deadline() -> None:
    """A margin as large as a hook's deadline would refuse each of its calls before it began; the
    reminder's, at 1 s, is the shortest of the three."""
    shortest = min(
        push._DEADLINE_SECONDS, instruction_push.DEADLINE_SECONDS, reminder.DEADLINE_SECONDS
    )
    assert 0 < dispatch.DEADLINE_MARGIN_MS < shortest * 1000
