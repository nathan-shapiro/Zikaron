"""Method dispatch for the five memory verbs, `health`, and their typed result shapes.

One function per RPC method, each translating a resolved envelope plus raw JSON params into a
call into `core`, and returning a typed `RpcResult` — never a bare `dict[str, object]` — that
`server.py` serializes at the one seam `serialize.RpcResult.as_json` owns. No method here opens a
transaction itself: every `core` entry point already owns its own, per `coding-standards.md` and
every module docstring in `zikaron/core/write`, `retrieval` and `records`.

`health()` is the one method with no envelope at all, dispatched separately by `server.py` before
any of this module's envelope-carrying handlers run.

The knowledge index's methods live in `dispatch_knowledge.py`, split on the **subsystem**
line rather than on the primary/consolidator line the split below follows. They are the primary
agent's too, which is why this docstring says *memory verbs* rather than *primary-agent verbs* —
the primary agent's surface is larger than this module, and `mcp/tool_names.py` declares it as
data so no count is written here.

The five consolidator RPC methods (`memory_plan_groups`, `memory_next_group`,
`memory_apply_merge`, `memory_apply_promote`, `memory_apply_discard`) live in
`dispatch_consolidation.py`: this module would otherwise cross
`coding-standards.md` §1's ~400-line guideline, and the split falls exactly on `architecture.md`'s
own primary-agent-versus-consolidator line. Five RPC methods, not D32's "four consolidator
tools" — `memory_plan_groups` is deliberately excluded from that count (`architecture.md`, naming
the operation rather than the wire method: "`plan_groups` is a service RPC and not one of D32's
four consolidator tools"), since the
*tool* surface the consolidator model is given and the *RPC* surface behind it are two different
things one figure must not be quoted for both.

**Every method here carries a `memory_` prefix, and it is the same prefix its tool carries** — a
wire method is its tool's name without the leading `zikaron_`. The subsystem segment is what keeps
`memory_search` and `knowledge_search` from being one name that two dispatch tables both claim.
A method with no tool is one an agent must not call itself — the hook, the consolidator's own
client or `zikaron knowledge` does — and here that is `memory_surface`, which the hook calls;
`health` is the one method with no subsystem, since it speaks for the service rather than for
either store, and it carries no tool either.
"""

import os
import time
from dataclasses import dataclass
from typing import Final

import aiosqlite

from zikaron.core.errors import ErrorCode, ZikaronError
from zikaron.core.events import Occasion
from zikaron.core.records import memory as records
from zikaron.core.records.memory import Rewrite
from zikaron.core.retrieval.reads import ReadCall
from zikaron.core.retrieval.reads import search as core_search
from zikaron.core.retrieval.reads import surface as core_surface
from zikaron.core.store import ddl
from zikaron.core.store.deadline import Deadline, now_ms
from zikaron.core.write import tools as write_tools
from zikaron.core.write.tools import Conflict, WriteCall
from zikaron.service.context import ServiceContext
from zikaron.service.envelope import ResolvedEnvelope
from zikaron.service.methods import Access, Method, RecordedRead
from zikaron.service.params import (
    call_params,
    optional_str,
    require_bool,
    require_int,
    require_str,
    require_uuid_list,
)
from zikaron.service.serialize import (
    ConflictRecordJson,
    FetchedMemoryJson,
    NearDuplicateJson,
    RpcResult,
    SearchHitJson,
)


@dataclass(frozen=True, slots=True)
class HealthStatus(RpcResult):
    """`health()`'s result: readiness plus this store's identity, exactly as `architecture.md`
    states it — no `client` envelope in or out, and so no `session_id` field either."""

    ready: bool
    store_path: str
    store_id: str
    embed_model: str
    embed_dim: int
    schema_version: int
    pid: int
    model_loaded: bool
    uptime_seconds: float
    version: str

    def as_json(self) -> dict[str, object]:
        return {
            "ready": self.ready,
            "store_path": self.store_path,
            "store_id": self.store_id,
            "embed_model": self.embed_model,
            "embed_dim": self.embed_dim,
            "schema_version": self.schema_version,
            "pid": self.pid,
            "model_loaded": self.model_loaded,
            "uptime_seconds": self.uptime_seconds,
            "version": self.version,
        }


def health(ctx: ServiceContext) -> HealthStatus:
    """`health()`: readiness and store identity, resolving no session label.

    `pid` is **this process's own** `os.getpid()`, per `architecture.md` §"Store identity is
    verified, not assumed" — never a value a caller supplies, which is what makes it useful for a
    client to log alongside `holder_pid`-style diagnostics without trusting anything the caller
    said about itself. Never fails: a service that
    can answer at all has, by construction, already opened its store (`ServiceContext.assemble`
    raises before the socket is ever opened otherwise), so `ready` is always `True` here — the
    *unreachable* case a client's start-if-absent is polling for is a connection failure this
    function is never called to answer.

    **`ready` speaks for the store, not for the encoder.** The model may still be loading behind a
    service that answers here, and a load that fails does so after the socket is already bound. So
    this is not the place a broken embedder is reported: the request that needs the model is, and
    the service stops itself rather than going on answering `ready` it cannot honour.
    `model_loaded` and `uptime_seconds` say whether that load is still running and how long the
    store has been open, so a client can tell a service still starting from one that has stalled.
    `version` is the package version the context recorded when it was built, not the installed
    one now.
    """
    return HealthStatus(
        ready=True,
        store_path=str(ctx.store_path),
        store_id=ctx.store_id,
        embed_model=ctx.store.meta.embed_model,
        embed_dim=ctx.store.meta.embed_dim,
        schema_version=ctx.store.meta.schema_version,
        pid=os.getpid(),
        model_loaded=ctx.model_loaded,
        uptime_seconds=time.monotonic() - ctx.assembled_at,
        version=ctx.version,
    )


def _write_call(ctx: ServiceContext, envelope: ResolvedEnvelope) -> WriteCall:
    return WriteCall(
        ctx=call_params(envelope, max_depth=ctx.supersession_max_depth),
        index=ctx.index,
        retrieval=ctx.retrieval,
        dedup_threshold=ctx.config.get_float("dedup_threshold"),
        dedup_max=ctx.config.get_int("dedup_max"),
    )


def _read_call(ctx: ServiceContext, envelope: ResolvedEnvelope, deadline: Deadline) -> ReadCall:
    return ReadCall(
        ctx=call_params(envelope, max_depth=ctx.supersession_max_depth),
        settings=ctx.retrieval,
        encoder=ctx.encoder,
        deadline=deadline,
    )


#: How far ahead of a hook's own deadline the service stops trying to answer it. It covers the path
#: from the event writer's claiming check to the hook's `recv` returning — the batch's inserts, its
#: `COMMIT` with any checkpoint inside it, waking every requester the batch committed, encoding, the
#: socket and the hook's wake — because an answer recorded inside the deadline and arriving after it
#: is a push or a reminder recorded as shown that nobody saw; a reminder's path has no commit and is
#: shorter. Set above the largest such path `experiments/m35_commit_path_margin.py` measured under
#: bursts of a hundred concurrent pushes, an oversubscribed host included, rather than at a
#: percentile of it; `research/m35-implementation-evidence.md` has the distribution and the
#: decision.
DEADLINE_MARGIN_MS: Final = 300


def caller_deadline(params: dict[str, object]) -> Deadline:
    """A hook-called method's wait budget: its caller's `deadline_at_ms` less the margin, if sent.

    `deadline_at_ms` is the caller's own deadline as an absolute wall-clock instant in milliseconds
    since the epoch, so a request read late by a busy loop is not given a fresh budget. Validated
    whole here, before any connection is obtained, because it bounds that wait. A deadline already
    past is not malformed; the request answers `deadline_passed`.

    Raises:
        ZikaronError: `BOUNDS` if `deadline_at_ms` is not an integer, or is more than
            `ddl.BUSY_TIMEOUT_MS` ahead.
    """
    value = params.get("deadline_at_ms")
    if value is None:
        return Deadline.budget()
    if not isinstance(value, int) or isinstance(value, bool):
        raise ZikaronError(
            ErrorCode.BOUNDS, field="deadline_at_ms", limit="an integer or absent", actual=value
        )
    if value - now_ms() > ddl.BUSY_TIMEOUT_MS:
        raise ZikaronError(
            ErrorCode.BOUNDS,
            field="deadline_at_ms",
            limit=f"no more than {ddl.BUSY_TIMEOUT_MS} ms from now",
            actual=value,
        )
    return Deadline.from_caller(value, margin_ms=DEADLINE_MARGIN_MS)


@dataclass(frozen=True, slots=True)
class RememberResult(RpcResult):
    """`memory_remember`'s success shape: `{uuid, version, near_duplicates}` — always a success;
    a row that did not exist a moment ago cannot lose a race to overwrite itself."""

    uuid: str
    version: int
    near_duplicates: tuple[NearDuplicateJson, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "uuid": self.uuid,
            "version": self.version,
            "near_duplicates": [one.as_json() for one in self.near_duplicates],
        }


async def remember(
    db: aiosqlite.Connection,
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
) -> RememberResult:
    """`memory_remember(gist, content) -> {uuid, version, near_duplicates}`."""
    rewrite = Rewrite(gist=require_str(params, "gist"), content=require_str(params, "content"))
    written = await write_tools.remember(db, rewrite=rewrite, call=_write_call(ctx, envelope))
    return RememberResult(
        uuid=written.uuid,
        version=written.version,
        near_duplicates=tuple(NearDuplicateJson(one) for one in written.near_duplicates),
    )


@dataclass(frozen=True, slots=True)
class VersionResult(RpcResult):
    """`{uuid, version}` — `memory_amend`/`memory_retire`'s shared success shape."""

    uuid: str
    version: int

    def as_json(self) -> dict[str, object]:
        return {"uuid": self.uuid, "version": self.version}


@dataclass(frozen=True, slots=True)
class ConflictResult(RpcResult):
    """`{conflict: true, current: CONFLICT_RECORD}` — `memory_amend`/`memory_retire`'s shared
    rejection shape: one object, never a list, unlike the four consolidator verbs' own conflict
    shape below."""

    current: ConflictRecordJson

    def as_json(self) -> dict[str, object]:
        return {"conflict": True, "current": self.current.as_json()}


async def amend(
    db: aiosqlite.Connection,
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
) -> VersionResult | ConflictResult:
    """`memory_amend(uuid, version, gist, content) -> {uuid, version} | {conflict, current}`."""
    rewrite = Rewrite(gist=require_str(params, "gist"), content=require_str(params, "content"))
    outcome = await write_tools.amend(
        db,
        uuid=require_str(params, "uuid"),
        version=require_int(params, "version"),
        rewrite=rewrite,
        call=_write_call(ctx, envelope),
    )
    if isinstance(outcome, Conflict):
        return ConflictResult(current=ConflictRecordJson(outcome.current))
    return VersionResult(uuid=outcome.uuid, version=outcome.version)


async def retire(
    db: aiosqlite.Connection,
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
) -> VersionResult | ConflictResult:
    """`memory_retire(uuid, version, superseded_by?) -> {uuid, version} | {conflict, current}`."""
    outcome = await write_tools.retire(
        db,
        uuid=require_str(params, "uuid"),
        version=require_int(params, "version"),
        superseded_by=optional_str(params, "superseded_by"),
        call=_write_call(ctx, envelope),
    )
    if isinstance(outcome, Conflict):
        return ConflictResult(current=ConflictRecordJson(outcome.current))
    return VersionResult(uuid=outcome.uuid, version=outcome.version)


@dataclass(frozen=True, slots=True)
class SearchResult(RpcResult):
    """`memory_search`'s success shape: a **bare list** of hits, per `architecture.md`'s
    `-> [{uuid, gist, tier, state, created_at, updated_at, superseded_by}]` — no wrapping key."""

    hits: tuple[SearchHitJson, ...]

    def as_json(self) -> list[object]:
        return [one.as_json() for one in self.hits]


async def search(
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
    deadline: Deadline,
) -> SearchResult:
    """`memory_search(query, limit?, include_retired?) -> [SearchHit, ...]` — a bare list.

    Answered once its `search` row has committed, so a hit the agent sees is a search the log has.
    """
    recorded = await core_search(
        ctx.store.pool,
        text=require_str(params, "query"),
        call=_read_call(ctx, envelope, deadline),
        limit=require_int(params, "limit", default=5),
        include_retired=require_bool(params, "include_retired", default=False),
    )
    await ctx.events.write(recorded.events, deadline=recorded.bound, verb="search")
    return SearchResult(hits=tuple(SearchHitJson(hit) for hit in recorded.value))


@dataclass(frozen=True, slots=True)
class SurfaceResult(RpcResult):
    """`memory_surface`'s success shape: `{text}` — the push path's ready-to-print block."""

    text: str

    def as_json(self) -> dict[str, object]:
        return {"text": self.text}


async def surface(
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
    deadline: Deadline,
) -> SurfaceResult:
    """`memory_surface(prompt, limit?, deadline_at_ms?, occasion?) -> {text}` — the push path's
    block. `occasion` absent is a prompt's, so a hook older than it pushes as it always did.

    `deadline_at_ms` is read by the dispatcher, through `caller_deadline`, before this runs. The
    block is answered once its rows have committed, so a block the agent sees is a push the log
    counts as shown (`architecture.md` §"A push the agent never saw is never recorded as shown").
    """
    recorded = await core_surface(
        ctx.store.pool,
        prompt=require_str(params, "prompt"),
        call=_read_call(ctx, envelope, deadline),
        limit=require_int(params, "limit", default=5),
        occasion=_occasion(params),
    )
    await ctx.events.write(recorded.events, deadline=recorded.bound, verb="surface")
    return SurfaceResult(text=recorded.value)


def _occasion(params: dict[str, object]) -> Occasion:
    named = optional_str(params, "occasion")
    if named is None:
        return Occasion.PROMPT
    try:
        return Occasion(named)
    except ValueError:
        limit = " or ".join(occasion.value for occasion in Occasion)
        raise ZikaronError(ErrorCode.BOUNDS, field="occasion", limit=limit, actual=named) from None


def _open_the_turn(
    ctx: ServiceContext, envelope: ResolvedEnvelope, params: dict[str, object]
) -> None:
    """A prompt's push is one per user prompt, so its arrival opens the session's turn, and the
    turn's first search of a documented module reminds (`design/code-knowledge.md` §6) — whatever
    the push then answers, since a refused push opened the turn all the same. An instruction's push
    carries the label of the session holding its agent, and opens no turn of that session's."""
    if params.get("occasion", Occasion.PROMPT.value) == Occasion.PROMPT.value:
        ctx.reminders.clear(envelope.session_id)


@dataclass(frozen=True, slots=True)
class FetchResult(RpcResult):
    """`memory_fetch`'s success shape: `{records, missing}`."""

    records: tuple[FetchedMemoryJson, ...]
    missing: tuple[str, ...]

    def as_json(self) -> dict[str, object]:
        return {
            "records": [one.as_json() for one in self.records],
            "missing": list(self.missing),
        }


async def fetch(
    db: aiosqlite.Connection,
    ctx: ServiceContext,
    envelope: ResolvedEnvelope,
    params: dict[str, object],
) -> FetchResult:
    """`memory_fetch(uuids) -> {records, missing}`."""
    records_found, missing = await records.fetch(
        db,
        uuids=require_uuid_list(params, "uuids"),
        ctx=call_params(envelope, max_depth=ctx.supersession_max_depth),
    )
    return FetchResult(
        records=tuple(FetchedMemoryJson(one) for one in records_found),
        missing=tuple(missing),
    )


#: Every primary-agent method this module handles, by its wire name. `dispatch_consolidation.py`
#: contributes the other five and `dispatch_knowledge.py` the knowledge ones; `server.py`
#: merges all **three** tables and adds `health` separately, since
#: `health` takes no envelope and so does not fit this table's own shape.
PRIMARY_METHODS: dict[str, Method | RecordedRead] = {
    "memory_remember": Method(remember, Access.WRITE),
    "memory_amend": Method(amend, Access.WRITE),
    "memory_retire": Method(retire, Access.WRITE),
    "memory_search": RecordedRead(search),
    "memory_surface": RecordedRead(surface, deadline=caller_deadline, on_receipt=_open_the_turn),
    "memory_fetch": Method(fetch, Access.WRITE),
}
