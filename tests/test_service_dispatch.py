"""`zikaron.service.dispatch` — the five primary-agent verbs plus `health`, against a real store."""

import dataclasses
import os
import threading
import time
from pathlib import Path

import pytest

from tests.fake_encoder import FakeEncoder, unit_at
from tests.service_fixtures import envelope, open_context
from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.indexing.chunking import PREFIX_SEPARATOR
from zikaron.core.indexing.encoder import BackgroundLoadedEncoder, Encoder
from zikaron.core.store.deadline import Deadline
from zikaron.service import dispatch
from zikaron.service.dispatch import ConflictResult, VersionResult


async def test_health_reports_store_identity(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        status = dispatch.health(ctx)
        assert status.ready is True
        assert status.store_path == str(ctx.store.path)
        assert status.store_id == ctx.store.meta.store_id
        assert status.embed_model == ctx.store.meta.embed_model
        assert status.embed_dim == ctx.store.meta.embed_dim
        assert status.schema_version == ctx.store.meta.schema_version
        assert status.pid == os.getpid()


async def test_health_json_shape_matches_architecture_mds_field_set(tmp_path: Path) -> None:
    """The exact key set `health()` returns — `architecture.md` §"Store identity is verified, not
    assumed" — with no `session_id`, since `health` resolves no label."""
    async with open_context(tmp_path) as ctx:
        status = dispatch.health(ctx)
        assert set(status.as_json()) == {
            "ready",
            "store_path",
            "store_id",
            "embed_model",
            "embed_dim",
            "schema_version",
            "pid",
            "model_loaded",
            "uptime_seconds",
            "version",
        }


async def test_health_says_whether_the_model_is_still_loading_and_how_long_the_store_is_open(
    tmp_path: Path,
) -> None:
    """What lets a client tell a service still starting from one that has stalled: the push hook
    gives the first kind a start's deadline and alarms on the second."""
    release = threading.Event()

    def _load_when_released(_model_name: str) -> Encoder:
        release.wait(timeout=10.0)
        return FakeEncoder()

    async with open_context(tmp_path) as ctx:
        assert dispatch.health(ctx).model_loaded is True
        loading = BackgroundLoadedEncoder(model_name="a-model", load=_load_when_released)
        starting = dataclasses.replace(
            ctx, encoder_load=loading, assembled_at=time.monotonic() - 3.0
        )
        try:
            status = dispatch.health(starting)
            assert status.model_loaded is False
            assert 3.0 <= status.uptime_seconds < 60.0
        finally:
            release.set()
        loading.artifact()
        assert dispatch.health(starting).model_loaded is True


async def test_remember_returns_uuid_and_version_one(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        result = await dispatch.remember(
            ctx.store.connection,
            ctx,
            envelope(),
            {"gist": "a gist", "content": "some content"},
        )
        assert result.version == 1
        assert isinstance(result.uuid, str)
        assert result.near_duplicates == ()


async def test_remember_rejects_a_missing_gist(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError) as excinfo:
            await dispatch.remember(ctx.store.connection, ctx, envelope(), {"content": "c"})
        assert excinfo.value.code is ErrorCode.BOUNDS
        assert excinfo.value.data["field"] == "gist"


async def test_remember_offers_near_duplicates_above_the_threshold(tmp_path: Path) -> None:
    """The dedup search runs inside `remember`'s own transaction, exactly the shape
    `write.tools.remember` composes — this asserts the dispatch layer wires it through rather
    than re-testing the algorithm the write-path tests already cover.

    Vectors are planted at a 1-degree angle (cosine ~0.9998) rather than left to the encoder's
    ordinary text hash, so the pair clears `dedup_threshold` deterministically regardless of what
    two independent random hashes happen to score."""
    async with open_context(tmp_path, overrides="[dedup]\ndedup_threshold = 0.5\n") as ctx:
        assert isinstance(ctx.encoder, FakeEncoder)
        ctx.encoder.planned[f"first{PREFIX_SEPARATOR}first content"] = unit_at(0.0, ctx.encoder.dim)
        ctx.encoder.planned[f"second{PREFIX_SEPARATOR}second content"] = unit_at(
            1.0, ctx.encoder.dim
        )
        await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "first", "content": "first content"}
        )
        second = await dispatch.remember(
            ctx.store.connection,
            ctx,
            envelope(),
            {"gist": "second", "content": "second content"},
        )
        assert len(second.near_duplicates) >= 1
        near_duplicate_json = second.near_duplicates[0].as_json()
        assert set(near_duplicate_json) == {"uuid", "gist", "cosine", "rank"}


async def test_amend_returns_the_new_version(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g", "content": "c"}
        )
        result = await dispatch.amend(
            ctx.store.connection,
            ctx,
            envelope(),
            {"uuid": written.uuid, "version": 1, "gist": "g2", "content": "c2"},
        )
        assert isinstance(result, VersionResult)
        assert result.uuid == written.uuid
        assert result.version == 2


async def test_amend_on_a_stale_version_returns_a_conflict_shape(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g", "content": "c"}
        )
        result = await dispatch.amend(
            ctx.store.connection,
            ctx,
            envelope(),
            {"uuid": written.uuid, "version": 99, "gist": "g2", "content": "c2"},
        )
        assert isinstance(result, ConflictResult)
        assert result.current.record.uuid == written.uuid
        assert result.current.record.version == 1


async def test_amend_on_an_unknown_uuid_raises_not_found(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError) as excinfo:
            await dispatch.amend(
                ctx.store.connection,
                ctx,
                envelope(),
                {"uuid": "no-such-uuid", "version": 1, "gist": "g", "content": "c"},
            )
        assert excinfo.value.code is ErrorCode.NOT_FOUND


async def test_retire_without_superseded_by_retires_outright(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g", "content": "c"}
        )
        result = await dispatch.retire(
            ctx.store.connection, ctx, envelope(), {"uuid": written.uuid, "version": 1}
        )
        assert isinstance(result, VersionResult)
        assert result.uuid == written.uuid
        assert result.version == 2


async def test_retire_with_superseded_by_supersedes(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        replacement = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g1", "content": "c1"}
        )
        original = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g2", "content": "c2"}
        )
        result = await dispatch.retire(
            ctx.store.connection,
            ctx,
            envelope(),
            {
                "uuid": original.uuid,
                "version": 1,
                "superseded_by": replacement.uuid,
            },
        )
        assert isinstance(result, VersionResult)
        assert result.uuid == original.uuid
        assert result.version == 2


async def test_retire_on_a_stale_version_returns_a_conflict_shape(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g", "content": "c"}
        )
        result = await dispatch.retire(
            ctx.store.connection, ctx, envelope(), {"uuid": written.uuid, "version": 99}
        )
        assert isinstance(result, ConflictResult)


async def test_search_on_an_empty_store_returns_an_empty_list(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        result = await dispatch.search(ctx, envelope(), {"query": "nothing"}, Deadline.budget())
        assert result.hits == ()


async def test_search_finds_a_written_memory(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection,
            ctx,
            envelope(),
            {"gist": "protobuf codegen fails", "content": "the staging cluster silently drops it"},
        )
        result = await dispatch.search(
            ctx, envelope(), {"query": "protobuf codegen"}, Deadline.budget()
        )
        assert any(hit.hit.uuid == written.uuid for hit in result.hits)


async def test_search_json_shape_matches_the_tool_surfaces_seven_fields(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        await dispatch.remember(
            ctx.store.connection,
            ctx,
            envelope(),
            {"gist": "protobuf codegen fails", "content": "the staging cluster silently drops it"},
        )
        result = await dispatch.search(
            ctx, envelope(), {"query": "protobuf codegen"}, Deadline.budget()
        )
        assert result.hits
        assert set(result.hits[0].as_json()) == {
            "uuid",
            "gist",
            "tier",
            "state",
            "created_at",
            "updated_at",
            "superseded_by",
        }


async def test_search_rejects_a_limit_outside_bounds(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError) as excinfo:
            await dispatch.search(ctx, envelope(), {"query": "x", "limit": 0}, Deadline.budget())
        assert excinfo.value.code is ErrorCode.BOUNDS


async def test_surface_on_an_empty_store_returns_empty_text(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        result = await dispatch.surface(ctx, envelope(), {"prompt": "hi"}, Deadline.budget())
        assert result.text == ""


@pytest.mark.parametrize(
    ("params", "recorded"),
    [
        ({}, "prompt"),
        ({"occasion": "prompt"}, "prompt"),
        ({"occasion": "instruction"}, "instruction"),
    ],
)
async def test_surface_records_its_occasion(
    tmp_path: Path, params: dict[str, object], recorded: str
) -> None:
    """A hook older than the parameter sends none, and is read as a prompt's push."""
    async with open_context(tmp_path) as ctx:
        await dispatch.surface(ctx, envelope(), {"prompt": "hi", **params}, Deadline.budget())
        cursor = await ctx.store.connection.execute(
            "SELECT json_extract(detail, '$.occasion') FROM event WHERE kind = 'surface_call'"
        )
        assert [tuple(row) for row in await cursor.fetchall()] == [(recorded,)]


@pytest.mark.parametrize("occasion", ["tool", 7, ""])
async def test_surface_refuses_an_occasion_it_does_not_know(
    tmp_path: Path, occasion: object
) -> None:
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError) as excinfo:
            await dispatch.surface(
                ctx, envelope(), {"prompt": "hi", "occasion": occasion}, Deadline.budget()
            )
        assert excinfo.value.code is ErrorCode.BOUNDS


async def test_surface_returns_a_rendered_block_for_a_matching_prompt(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection,
            ctx,
            envelope(),
            {"gist": "protobuf codegen fails", "content": "the staging cluster silently drops it"},
        )
        result = await dispatch.surface(
            ctx, envelope(), {"prompt": "protobuf codegen"}, Deadline.budget()
        )
        assert written.uuid in result.text


async def test_fetch_returns_the_record_and_mints_a_receipt(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        written = await dispatch.remember(
            ctx.store.connection, ctx, envelope(), {"gist": "g", "content": "c"}
        )
        result = await dispatch.fetch(
            ctx.store.connection, ctx, envelope(), {"uuids": [written.uuid]}
        )
        assert len(result.records) == 1
        assert result.records[0].record.uuid == written.uuid
        assert result.records[0].record.content == "c"
        assert result.missing == ()


async def test_fetch_reports_an_unknown_uuid_as_missing_rather_than_failing(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        result = await dispatch.fetch(
            ctx.store.connection, ctx, envelope(), {"uuids": ["no-such-uuid"]}
        )
        assert result.records == ()
        assert result.missing == ("no-such-uuid",)


async def test_fetch_rejects_a_non_list_uuids_field(tmp_path: Path) -> None:
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError):
            await dispatch.fetch(ctx.store.connection, ctx, envelope(), {"uuids": "not-a-list"})


@pytest.mark.parametrize(
    ("count", "why"),
    [(0, "names nothing"), (51, "names more than the bound")],
)
async def test_fetch_rejects_a_uuid_list_outside_the_stated_bound(
    tmp_path: Path, count: int, why: str
) -> None:
    """`schema.md` §Bounds says 1-50 per call, all-or-nothing. Nothing enforced it.

    **Three sites promised this bound and none checked it**: the normative §Bounds row, an inline
    comment in `architecture.md`, and `zikaron_memory_fetch`'s own tool description — which is
    shipped verbatim to a model as "1-50 per call". `require_uuid_list` verified list-ness and
    string-ness and returned, so an empty list answered `{records: [], missing: []}` and a
    500-uuid call ran 500 loads, 500 receipt mints and 500 `fetch` event rows in one transaction.

    §Bounds' own preamble is what makes that a defect rather than a documented choice: bounds are
    "enforced at the tool/RPC boundary, so a rejection is an immediate, actionable error rather
    than silent truncation".
    """
    async with open_context(tmp_path) as ctx:
        with pytest.raises(ZikaronError) as raised:
            await dispatch.fetch(ctx.store.connection, ctx, envelope(), {"uuids": ["u"] * count})
    assert raised.value.code is ErrorCode.BOUNDS, why
