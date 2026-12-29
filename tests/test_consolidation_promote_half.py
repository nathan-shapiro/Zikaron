"""Promotion of one entry that passes one half: the record is the half passed and the entry's own.

Default tier, unmarked: a real store, as the verbs' own tests use. `design/architecture.md`'s
`zikaron_memory_promote` entry is normative; `design/build-plan.md` §M48 names the properties.
"""

import dataclasses
import sqlite3
from pathlib import Path
from uuid import uuid4

import aiosqlite
import pytest

from tests.consolidation_fixtures import Consolidator, consolidator, detail_of
from tests.contention_fixtures import call, error_of
from tests.service_fixtures import open_context
from tests.test_consolidation_snapshot_planning import consolidator_call
from zikaron.core.consolidation import serving, verbs
from zikaron.core.consolidation.context import ConsolidationCall
from zikaron.core.consolidation.payload import GroupConflict, NamedRow, Promoted, ServedGroup
from zikaron.core.consolidation.verbs import Composed, HalfUpdate
from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.events import ClientKind
from zikaron.core.indexing import chunking
from zikaron.core.records import memory as memory_records
from zikaron.service.context import ServiceContext

_A = ("proto codegen fails on staging", "the compiler version drifts from requirements.txt")
_GIST = "proto codegen fails on staging when the compiler pin drifts"
_CONTENT = "Observed: requirements.txt pins protoc 3.21 while the image ships 3.25."


async def _serve_one(c: Consolidator) -> ServedGroup:
    served = await serving.next_group(
        c.harness.store.connection, pool=c.harness.store.pool, call=c.call(op_id="serve")
    )
    assert isinstance(served, ServedGroup)
    return served


async def _promote_half(
    c: Consolidator,
    served: ServedGroup,
    update: HalfUpdate,
    named: NamedRow,
    *,
    call: ConsolidationCall | None = None,
) -> Promoted | GroupConflict:
    the_call = call if call is not None else c.call(op_id="promote")
    composed = await verbs.compose(
        c.harness.store.pool, update=update, absorbed=named, call=the_call
    )
    return await verbs.promote(
        c.harness.store.connection,
        group_id=served.group_id,
        rewrite=composed,
        absorb=[named],
        call=the_call,
    )


@pytest.mark.parametrize(
    ("update", "gist", "content"),
    [
        (HalfUpdate(gist=_GIST, content=None), _GIST, _A[1]),
        (HalfUpdate(gist=None, content=_CONTENT), _A[0], _CONTENT),
    ],
)
async def test_one_half_makes_a_record_of_it_and_the_entrys_other_half(
    tmp_path: Path, update: HalfUpdate, gist: str, content: str
) -> None:
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        outcome = await _promote_half(c, served, update, NamedRow(uuid=entry, expected_version=1))
        assert isinstance(outcome, Promoted)
        assert outcome.uuid != entry
        rows = await c.harness.store.connection.execute_fetchall(
            "SELECT gist, content, tier FROM memory WHERE uuid = ?", (outcome.uuid,)
        )
        assert list(rows) == [(gist, content, "long_term")]
        assert await c.row(entry) == ("journal", False, outcome.uuid, 2)
        roles = sorted(str(detail["role"]) for detail in detail_of(await c.events(), "promote"))
        assert roles == ["absorbed", "created"]


async def test_a_half_passed_unchanged_is_the_in_place_form(tmp_path: Path) -> None:
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        outcome = await _promote_half(
            c,
            served,
            HalfUpdate(gist=_A[0], content=None),
            NamedRow(uuid=entry, expected_version=1),
        )
        assert isinstance(outcome, Promoted)
        assert outcome.uuid == entry
        assert await c.row(entry) == ("long_term", True, None, 2)


async def test_an_entry_amended_after_the_read_answers_the_conflict_and_writes_nothing(
    tmp_path: Path,
) -> None:
    """The read saw the presented version; an amendment between it and the transaction moves the
    row on, and rung 4 refuses the call, so the record composed from the old prose is never
    written."""
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        named = NamedRow(uuid=entry, expected_version=1)
        the_call = c.call(op_id="promote")
        composed = await verbs.compose(
            c.harness.store.pool,
            update=HalfUpdate(gist=_GIST, content=None),
            absorbed=named,
            call=the_call,
        )
        assert composed.prepared is not None
        await c.amend(entry, gist=_A[0], content="amended under the consolidator")
        outcome = await verbs.promote(
            c.harness.store.connection,
            group_id=served.group_id,
            rewrite=composed,
            absorb=[named],
            call=the_call,
        )
        assert isinstance(outcome, GroupConflict)
        assert await c.row(entry) == ("journal", True, None, 2)
        rows = await c.harness.store.connection.execute_fetchall(
            "SELECT COUNT(*) FROM memory WHERE tier = 'long_term'"
        )
        assert list(rows) == [(0,)]


@pytest.mark.parametrize("names", ["another version", "no row"])
async def test_a_read_that_does_not_match_prepares_nothing(tmp_path: Path, names: str) -> None:
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        await _serve_one(c)
        named = (
            NamedRow(uuid=entry, expected_version=7)
            if names == "another version"
            else NamedRow(uuid=str(uuid4()), expected_version=1)
        )
        composed = await verbs.compose(
            c.harness.store.pool,
            update=HalfUpdate(gist=_GIST, content=None),
            absorbed=named,
            call=c.call(op_id="promote"),
        )
        assert composed == Composed(prepared=None, refusal=None)


@pytest.mark.parametrize("contention", [True, False])
async def test_a_refused_read_is_store_busy_and_any_other_failure_is_the_drivers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, contention: bool
) -> None:
    """The entry is read on a pool handle at `busy_timeout = 0`: a refused read is contention the
    caller may retry, and no code describes any other failure. Driven with a driver error carrying
    the result code, since `is_contention` reads that rather than the message."""
    failure = aiosqlite.OperationalError("database is locked" if contention else "disk I/O error")
    if contention:
        failure.sqlite_errorcode = sqlite3.SQLITE_BUSY

    async def refused(_connection: object, _uuid: str) -> None:
        raise failure

    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        monkeypatch.setattr(memory_records, "load", refused)
        with pytest.raises(ZikaronError if contention else aiosqlite.OperationalError) as caught:
            await verbs.compose(
                c.harness.store.pool,
                update=HalfUpdate(gist=None, content=_CONTENT),
                absorbed=NamedRow(uuid=entry, expected_version=1),
                call=c.call(op_id="promote"),
            )
        if contention:
            assert isinstance(caught.value, ZikaronError)
            assert caught.value.code is ErrorCode.STORE_BUSY
            assert caught.value.data["verb"] == "promote"


async def test_a_composed_call_authorized_with_nothing_prepared_raises(tmp_path: Path) -> None:
    """Fabricated: `compose`'s version gate makes this unreachable through the tools, so the state
    is built by hand to show the verb refuses to write from nothing rather than guessing."""
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        with pytest.raises(ValueError, match="nothing prepared"):
            await verbs.promote(
                c.harness.store.connection,
                group_id=served.group_id,
                rewrite=Composed(prepared=None, refusal=None),
                absorb=[NamedRow(uuid=entry, expected_version=1)],
                call=c.call(op_id="promote"),
            )
        assert await c.row(entry) == ("journal", True, None, 1)


async def test_a_kept_gist_over_a_lowered_bound_is_refused_at_rung_six_and_a_half(
    tmp_path: Path,
) -> None:
    """The refusal is held past the read and raised after the receipt: a caller without one for the
    version it presents learns nothing about the gist; one with it learns the count, and passing
    `updated_gist` is the remedy."""
    async with consolidator(tmp_path) as c:
        entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
        served = await _serve_one(c)
        await c.amend(entry, gist=_A[0], content="the drift was in the image, not the pin")
        current = NamedRow(uuid=entry, expected_version=2)
        lowered = c.call(op_id="promote")
        lowered = dataclasses.replace(
            lowered, index=dataclasses.replace(lowered.index, gist_max_tokens=2)
        )
        update = HalfUpdate(gist=None, content=_CONTENT)
        with pytest.raises(ZikaronError) as unreceipted:
            await _promote_half(c, served, update, current, call=lowered)
        assert unreceipted.value.code is ErrorCode.NO_READ_RECEIPT
        assert "actual" not in unreceipted.value.data

        stale = await _promote_half(
            c, served, update, NamedRow(uuid=entry, expected_version=1), call=lowered
        )
        assert isinstance(stale, GroupConflict)

        with pytest.raises(ZikaronError) as refused:
            await _promote_half(c, served, update, current, call=lowered)
        assert refused.value.code is ErrorCode.BOUNDS
        assert refused.value.data["field"] == "gist"
        assert refused.value.data["limit"] == 2
        assert isinstance(refused.value.data["actual"], int)
        assert await c.row(entry) == ("journal", True, None, 2)

        remedied = await _promote_half(
            c, served, HalfUpdate(gist="drift", content=_CONTENT), current, call=lowered
        )
        assert isinstance(remedied, Promoted)


async def _served_entry(ctx: ServiceContext) -> tuple[str, str, int]:
    await call(ctx, "memory_remember", {"gist": _A[0], "content": _A[1]})
    await consolidator_call(ctx, "memory_plan_groups")
    served = await consolidator_call(ctx, "memory_next_group")
    result = served["result"]
    assert isinstance(result, dict)
    entry = result["journal_entries"][0]
    return str(result["group_id"]), str(entry["uuid"]), int(entry["expected_version"])


async def _promote(ctx: ServiceContext, params: dict[str, object]) -> dict[str, object]:
    return await call(ctx, "memory_apply_promote", params, kind=ClientKind.CONSOLIDATOR.value)


async def test_a_passed_half_over_its_bound_is_refused_whatever_the_store_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rung 1 is independent of the store: the same over-long gist answers the same `bounds` for an
    entry that exists and for a uuid that names nothing."""
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        monkeypatch.setattr(chunking, "GIST_MAX_CHARACTERS", 10)
        answers = [
            error_of(
                await _promote(
                    ctx,
                    {
                        "group_id": group_id,
                        "gist": _GIST,
                        "content": None,
                        "absorb": [{"uuid": named, "expected_version": version}],
                    },
                )
            )
            for named in (uuid, str(uuid4()))
        ]
        assert answers[0] is not None
        assert answers[0][0] == ErrorCode.BOUNDS
        assert answers[0][1]["field"] == "gist.characters"
        assert answers[1] == answers[0]


@pytest.mark.parametrize("absorb", ["empty", "a uuid with no row"])
async def test_a_half_beside_no_member_of_the_group_is_not_in_group(
    tmp_path: Path, absorb: str
) -> None:
    async with open_context(tmp_path) as ctx:
        group_id, _, _ = await _served_entry(ctx)
        rows = [] if absorb == "empty" else [{"uuid": str(uuid4()), "expected_version": 1}]
        refused = error_of(
            await _promote(ctx, {"group_id": group_id, "content": _CONTENT, "absorb": rows})
        )
        assert refused is not None
        assert refused[0] == ErrorCode.NOT_IN_GROUP


async def test_one_half_through_the_service_composes_from_the_stored_entry(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        group_id, uuid, version = await _served_entry(ctx)
        answer = await _promote(
            ctx,
            {
                "group_id": group_id,
                "gist": None,
                "content": _CONTENT,
                "absorb": [{"uuid": uuid, "expected_version": version}],
            },
        )
        result = answer["result"]
        assert isinstance(result, dict)
        assert result["uuid"] != uuid
        fetched = await call(ctx, "memory_fetch", {"uuids": [result["uuid"]]})
        records = fetched["result"]
        assert isinstance(records, dict)
        assert [(r["gist"], r["content"]) for r in records["records"]] == [(_A[0], _CONTENT)]
