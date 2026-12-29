"""Promotion in place by reference: `zikaron_memory_promote` with neither gist nor content.

Default tier, unmarked: a real store, as the verbs' own tests use, since every claim here is about
rows, versions, events, receipts and what the index holds. `design/architecture.md`'s
`zikaron_memory_promote` entry is normative.
"""

import asyncio
import dataclasses
import threading
from pathlib import Path
from uuid import uuid4

import aiosqlite
import pytest

from tests.consolidation_fixtures import Consolidator, consolidator, detail_of
from tests.contention_fixtures import WATCHDOG_SECONDS, call, error_of, until
from tests.fake_encoder import FakeEncoder
from tests.service_fixtures import open_context
from tests.test_consolidation_snapshot_planning import _WatchedLoad, consolidator_call
from zikaron.core.consolidation import serving, verbs
from zikaron.core.consolidation.payload import GroupConflict, NamedRow, Promoted, ServedGroup
from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.events import ClientKind
from zikaron.core.indexing import chunking, writes
from zikaron.core.indexing.encoder import Encoder
from zikaron.core.indexing.writes import IndexingContext
from zikaron.core.records.memory import Rewrite
from zikaron.service.context import ServiceContext

_A = ("proto codegen fails on staging", "the compiler version drifts from requirements.txt")
_B = ("proto codegen also fails locally", "the same drift shows up in the dev container")


def _named(record: object) -> NamedRow:
    return NamedRow(uuid=record.uuid, expected_version=record.expected_version)  # type: ignore[attr-defined]


async def _serve_one(c: Consolidator) -> ServedGroup:
    served = await serving.next_group(
        c.harness.store.connection, pool=c.harness.store.pool, call=c.call(op_id="serve")
    )
    assert isinstance(served, ServedGroup)
    return served


async def _index_state(db: aiosqlite.Connection, uuid: str) -> tuple[object, ...]:
    """The member's chunk rows and the whole full-text index, as stored."""
    chunks = await db.execute_fetchall(
        "SELECT chunk_id, part_index, token_count, truncated FROM memory_chunk"
        " WHERE memory_uuid = ? ORDER BY part_index",
        (uuid,),
    )
    fts = await db.execute_fetchall("SELECT id, block FROM memory_fts_data ORDER BY id")
    return tuple(chunks), tuple(fts)


async def test_by_reference_lifts_the_member_in_place_and_writes_no_prose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither gist nor content: the tier flips and the version bumps, one `flipped` event is
    logged, and nothing is prepared, embedded or re-indexed — the row's prose is not touched."""

    async def no_preflight(*_: object, **__: object) -> object:
        raise AssertionError("a promotion by reference prepared an index")

    async with consolidator(tmp_path) as c:
        member = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        before = await _index_state(c.harness.store.connection, member)
        await c.clear_events()
        monkeypatch.setattr(writes, "prepare", no_preflight)
        outcome = await verbs.promote(
            c.harness.store.connection,
            group_id=served.group_id,
            rewrite=None,
            absorb=[_named(served.journal_entries[0])],
            call=c.call(op_id="promote"),
        )
        assert isinstance(outcome, Promoted)
        assert outcome.uuid == member
        assert outcome.version == 2
        assert outcome.group_complete is True
        assert await c.row(member) == ("long_term", True, None, 2)
        details = detail_of(await c.events(), "promote")
        assert [(one["role"], one["form"], one["n_absorbed"]) for one in details] == [
            ("flipped", "in_place", 1)
        ]
        assert await _index_state(c.harness.store.connection, member) == before


async def test_by_reference_against_a_stale_version_answers_conflict_and_mutates_nothing(
    tmp_path: Path,
) -> None:
    """The version check is the ladder's, unchanged: an entry amended after it was served answers
    `conflict` with its current record, and stays in the journal."""
    async with consolidator(tmp_path) as c:
        member = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        await c.amend(member, gist=_A[0], content="a primary agent got here first")
        outcome = await verbs.promote(
            c.harness.store.connection,
            group_id=served.group_id,
            rewrite=None,
            absorb=[_named(served.journal_entries[0])],
            call=c.call(op_id="promote"),
        )
        assert isinstance(outcome, GroupConflict)
        assert [one.uuid for one in outcome.current] == [member]
        assert await c.row(member) == ("journal", True, None, 2)


async def test_by_reference_refuses_a_member_already_dispositioned(tmp_path: Path) -> None:
    """A member is named once: the same uuid a second time, after it was promoted, is outside
    what is left of the group, as it is for the byte-identical spelling."""
    async with consolidator(tmp_path) as c:
        await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        await c.write(gist=_B[0], content=_B[1], minute=2, degrees=5.0)
        served = await _serve_one(c)
        assert len(served.journal_entries) == 2
        first = _named(served.journal_entries[0])
        await verbs.promote(
            c.harness.store.connection,
            group_id=served.group_id,
            rewrite=None,
            absorb=[first],
            call=c.call(op_id="promote"),
        )
        with pytest.raises(ZikaronError) as raised:
            await verbs.promote(
                c.harness.store.connection,
                group_id=served.group_id,
                rewrite=None,
                absorb=[NamedRow(uuid=first.uuid, expected_version=2)],
                call=c.call(op_id="again"),
            )
        assert raised.value.code is ErrorCode.NOT_IN_GROUP


async def test_by_reference_refuses_a_uuid_outside_the_group(tmp_path: Path) -> None:
    """A uuid the group was never served is not one of its members, by reference as otherwise, and
    the member it was served stays where it is."""
    async with consolidator(tmp_path) as c:
        member = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        with pytest.raises(ZikaronError) as raised:
            await verbs.promote(
                c.harness.store.connection,
                group_id=served.group_id,
                rewrite=None,
                absorb=[NamedRow(uuid=str(uuid4()), expected_version=1)],
                call=c.call(op_id="promote"),
            )
        assert raised.value.code is ErrorCode.NOT_IN_GROUP
        assert await c.row(member) == ("journal", True, None, 1)


async def test_by_reference_with_two_rows_is_refused_by_the_verb_itself(tmp_path: Path) -> None:
    """Flipping one row would still disposition every member named, so the store refuses two rows
    by reference whoever calls it — and writes nothing."""
    async with consolidator(tmp_path) as c:
        first = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        second = await c.write(gist=_B[0], content=_B[1], minute=2, degrees=5.0)
        served = await _serve_one(c)
        assert len(served.journal_entries) == 2
        with pytest.raises(ZikaronError) as raised:
            await verbs.promote(
                c.harness.store.connection,
                group_id=served.group_id,
                rewrite=None,
                absorb=[_named(entry) for entry in served.journal_entries],
                call=c.call(op_id="promote"),
            )
        assert raised.value.code is ErrorCode.BOUNDS
        assert raised.value.data["field"] == "absorb"
        assert raised.value.data["actual"] == 2
        assert await c.row(first) == ("journal", True, None, 1)
        assert await c.row(second) == ("journal", True, None, 1)


async def test_a_stored_gist_over_a_lowered_bound_is_refused_in_both_spellings(
    tmp_path: Path,
) -> None:
    """Lowering `gist_max_tokens` below a stored gist refuses that entry in place, by reference as
    the byte-identical spelling always has — and the refusal leaves the receipt, so a new record
    with a shorter gist at the same `expected_version` then succeeds."""
    async with consolidator(tmp_path) as c:
        member = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        named = _named(served.journal_entries[0])
        lowered = c.call(op_id="promote")
        lowered = dataclasses.replace(
            lowered, index=dataclasses.replace(lowered.index, gist_max_tokens=2)
        )
        for rewrite in (None, Rewrite(gist=_A[0], content=_A[1])):
            with pytest.raises(ZikaronError) as raised:
                await verbs.promote(
                    c.harness.store.connection,
                    group_id=served.group_id,
                    rewrite=rewrite,
                    absorb=[named],
                    call=lowered,
                )
            assert raised.value.code is ErrorCode.BOUNDS
            assert raised.value.data["field"] == "gist"
            assert raised.value.data["limit"] == 2
            # Numbers, unlike an older service's refusal of a missing gist (`limit: 'a string'`):
            # the consolidator's prompt tells the two apart by this.
            assert isinstance(raised.value.data["actual"], int)
        assert await c.row(member) == ("journal", True, None, 1)
        outcome = await verbs.promote(
            c.harness.store.connection,
            group_id=served.group_id,
            rewrite=Rewrite(gist="proto drift", content=_A[1]),
            absorb=[named],
            call=lowered,
        )
        assert isinstance(outcome, Promoted)
        assert outcome.uuid != member


async def test_a_stored_gist_over_the_character_bound_is_refused_in_both_spellings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixed character bound holds by reference too, through the same check the byte-identical
    spelling's preflight makes — lowered here below the stored gist, since a gist over the shipped
    bound could never have been written."""
    async with consolidator(tmp_path) as c:
        member = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        named = _named(served.journal_entries[0])
        monkeypatch.setattr(chunking, "GIST_MAX_CHARACTERS", len(_A[0]) - 1)
        for rewrite in (None, Rewrite(gist=_A[0], content=_A[1])):
            with pytest.raises(ZikaronError) as raised:
                await verbs.promote(
                    c.harness.store.connection,
                    group_id=served.group_id,
                    rewrite=rewrite,
                    absorb=[named],
                    call=c.call(op_id="promote"),
                )
            assert raised.value.code is ErrorCode.BOUNDS
            assert raised.value.data["field"] == "gist.characters"
        assert await c.row(member) == ("journal", True, None, 1)


def test_a_gist_over_the_character_bound_is_refused_before_it_is_tokenized() -> None:
    """Both gist bounds are one check, characters first — the unit a writer can count."""
    with pytest.raises(ZikaronError) as raised:
        chunking.check_gist(
            "x" * (chunking.GIST_MAX_CHARACTERS + 1), encoder=FakeEncoder(), gist_max_tokens=64
        )
    assert raised.value.data["field"] == "gist.characters"


async def _served_entry(ctx: ServiceContext) -> tuple[str, str, int]:
    """Remember one entry, plan and serve it, and return its group id, uuid and served version."""
    await call(ctx, "memory_remember", {"gist": _A[0], "content": _A[1]})
    await consolidator_call(ctx, "memory_plan_groups")
    served = await consolidator_call(ctx, "memory_next_group")
    result = served["result"]
    assert isinstance(result, dict)
    entry = result["journal_entries"][0]
    return str(result["group_id"]), str(entry["uuid"]), int(entry["expected_version"])


async def _promote(ctx: ServiceContext, params: dict[str, object]) -> dict[str, object]:
    return await call(ctx, "memory_apply_promote", params, kind=ClientKind.CONSOLIDATOR.value)


@pytest.mark.parametrize(
    ("given", "field"),
    [
        ({"gist": _A[0]}, "content"),
        ({"content": _A[1]}, "gist"),
        ({"gist": _A[0], "content": None}, "content"),
    ],
)
async def test_gist_and_content_come_together_for_two_or_more_rows(
    tmp_path: Path, given: dict[str, object], field: str
) -> None:
    """With one row a missing half is the entry's own; with two there is no entry to take it from,
    so the half not given is `bounds`, before the store is consulted."""
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        answer = await _promote(
            ctx,
            {
                "group_id": group_id,
                "absorb": [
                    {"uuid": uuid, "expected_version": version},
                    {"uuid": str(uuid4()), "expected_version": 1},
                ],
                **given,
            },
        )
        refused = error_of(answer)
        assert refused is not None
        assert refused[0] == ErrorCode.BOUNDS
        assert refused[1]["field"] == field


async def test_by_reference_names_exactly_one_row(tmp_path: Path) -> None:
    """Two rows with no prose to give them is `bounds`, before the store is consulted, so the second
    can be any uuid; none is `not_in_group`, as an empty `absorb` has always been."""
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        rows = [
            {"uuid": uuid, "expected_version": version},
            {"uuid": str(uuid4()), "expected_version": 1},
        ]
        two = error_of(await _promote(ctx, {"group_id": group_id, "absorb": rows}))
        none = error_of(await _promote(ctx, {"group_id": group_id, "absorb": []}))
        assert two is not None
        assert two[0] == ErrorCode.BOUNDS
        assert two[1]["field"] == "absorb"
        assert two[1]["actual"] == 2
        assert none is not None
        assert none[0] == ErrorCode.NOT_IN_GROUP


async def test_null_gist_and_content_are_the_by_reference_spelling(tmp_path: Path) -> None:
    """A model commonly sends an optional argument as `null`; that is the same as leaving it out."""
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        answer = await _promote(
            ctx,
            {
                "group_id": group_id,
                "absorb": [{"uuid": uuid, "expected_version": version}],
                "gist": None,
                "content": None,
            },
        )
        assert error_of(answer) is None, answer
        result = answer["result"]
        assert isinstance(result, dict)
        assert result["uuid"] == uuid
        assert result["version"] == version + 1


async def test_promote_by_reference_takes_no_write_lock_while_the_model_loads(
    tmp_path: Path,
) -> None:
    """By reference, the stored gist's token count is the call's first encoder use, and it falls
    inside the write transaction — so the handler waits for the load first, as `next_group` does.
    Probed with `memory_fetch`, which writes without embedding; the load ends only once the probe
    has answered, so the probe always runs while the promotion waits."""
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        assert isinstance(ctx.encoder, FakeEncoder)
        loaded = ctx.encoder
        promote_waiting = threading.Event()
        probe_answered = threading.Event()

        def slow_load(_model_name: str) -> Encoder:
            probe_answered.wait(timeout=2 * WATCHDOG_SECONDS)
            return loaded

        loading = _WatchedLoad(model_name=loaded.model_name, load=slow_load, waited=promote_waiting)
        loading.declare_dim(loaded.dim)
        cold = dataclasses.replace(
            ctx,
            encoder=loading,
            encoder_load=loading,
            index=IndexingContext.for_store(ctx.store, ctx.config, loading),
        )
        promoting = asyncio.create_task(
            _promote(
                cold,
                {"group_id": group_id, "absorb": [{"uuid": uuid, "expected_version": version}]},
            )
        )
        try:
            await until(promote_waiting.is_set)
            fetched = await asyncio.wait_for(
                call(cold, "memory_fetch", {"uuids": [uuid]}), WATCHDOG_SECONDS
            )
        finally:
            probe_answered.set()
        assert error_of(fetched) is None, fetched
        promoted = await asyncio.wait_for(promoting, WATCHDOG_SECONDS)
        assert error_of(promoted) is None, promoted
