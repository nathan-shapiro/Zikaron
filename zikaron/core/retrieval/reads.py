"""The two external read verbs: `search` (pull) and `surface` (push), each one read transaction.

`retrieval.md`'s two paths differ in three ways and share everything else. `surface` spends D12's
five-gist budget on a user prompt and returns **ready-to-print text**, so the hook stays dumb;
`search` is a deliberate act by the agent, returns structured rows, and is the only path allowed to
widen eligibility to outright-retired rows. Neither reranks: D23's measured latency curve leaves
exactly one affordable point on the push path, and reranking five candidates is operationally
pointless.

**Each read is one transaction that writes nothing**: both arms, the `chunk_count` the dense arm's
coverage is compared against, and the pool load. Its `event` rows are built from its results and
returned with its answer, for the caller to commit after the read's connection is back in the pool
(`retrieval.md` §"One read is one transaction"). A read that wrote would be a WAL snapshot upgrade,
refused at once whenever another connection held the write lock or had committed since its
snapshot, which under many concurrent clients is nearly always. The query is embedded before the
connection is leased, so no lease waits on the model. A read SQLite still refuses as contention is
`store_busy`; any *other* driver failure has no Zikaron code and propagates: `index_failed` speaks
of index maintenance and a rolled-back write, and a read performs neither.

`search` mints **no receipt** and returns **no version**, which is the same fact twice. A row the
agent has only seen as a gist is a row it may not write, and holding a version would imply a licence
it has not earned — `architecture.md`: "`fetch` is the only way to license a write to a pre-existing
row, absent an own-write or conflict response for that exact row in this session."
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

import aiosqlite

from zikaron.core.errors import ErrorCode, RowState, ZikaronError
from zikaron.core.events import (
    ArmTermination,
    Occasion,
    QueryShape,
    SearchDetail,
    SurfaceCallDetail,
    SurfaceDetail,
)
from zikaron.core.indexing.encoder import Encoder
from zikaron.core.records import memory
from zikaron.core.records.memory import CallParams, Tier
from zikaron.core.retrieval import block, query
from zikaron.core.retrieval.arms import ArmOutcome
from zikaron.core.retrieval.eligibility import Consumer, Scope
from zikaron.core.retrieval.query import ExternalQuery
from zikaron.core.retrieval.ranking import RankedMemory
from zikaron.core.retrieval.retrieve import RetrievalSettings, Retrieved, retrieve
from zikaron.core.store import transactions
from zikaron.core.store.deadline import Deadline
from zikaron.core.store.pool import ReadPool

#: `schema.md` §Bounds: the **output** budget, not retrieval depth. Per-arm depth is `fusion_depth`
#: and lives in configuration precisely so that asking for a different number of results cannot
#: change the ranking algorithm.
LIMIT_MIN: Final = 1
LIMIT_MAX: Final = 50
LIMIT_DEFAULT: Final = 5


@dataclass(frozen=True, slots=True)
class ReadCall:
    """What both read verbs hold constant: who is calling, the parameters, and the artifact.

    The same bundling `IndexedCall` uses and for the same reason — every entry point needs all
    three, none changes partway through a call, and keeping them apart invites a call site that
    pairs one store's encoder with another's context.
    """

    ctx: CallParams
    settings: RetrievalSettings
    encoder: Encoder
    #: The deadline the request was dispatched under: a push's own, less the margin, which stays its
    #: one bound; or the service's budget, which the read restarts after its embed.
    deadline: Deadline = field(default_factory=Deadline.budget)


@dataclass(frozen=True, slots=True)
class SearchHit:
    """`zikaron_memory_search`'s per-row payload: exactly the seven fields the tool surface states.

    `state` is here so triage can see a demoted row for what it is. `version` is not, and that is
    the tool surface's own decision rather than an omission — see this module's docstring.
    """

    uuid: str
    gist: str
    tier: Tier
    state: RowState
    created_at: str
    updated_at: str
    superseded_by: str | None


def _hit(ranked: RankedMemory) -> SearchHit:
    row = ranked.row
    return SearchHit(
        uuid=row.uuid,
        gist=row.gist,
        tier=row.tier,
        state=row.state,
        created_at=row.created_at,
        updated_at=row.updated_at,
        superseded_by=row.superseded_by,
    )


def _reject_limit(limit: int) -> ZikaronError:
    return ZikaronError(
        ErrorCode.BOUNDS, field="limit", limit=f"{LIMIT_MIN}-{LIMIT_MAX}", actual=limit
    )


def _checked_limit(limit: int) -> int:
    """`limit` if it is within `schema.md` §Bounds, else `bounds` — rung 1 of the ladder.

    Checked here as well as at whatever boundary deserializes the request, for the reason
    `EffectiveConfig` validates itself: "the only caller checks first" is a fact about today's call
    sites rather than a property of this function, and an unchecked `limit` silently changes how
    much of the pool a caller sees.
    """
    if not LIMIT_MIN <= limit <= LIMIT_MAX:
        raise _reject_limit(limit)
    return limit


def _termination(dense: ArmOutcome, lexical: ArmOutcome) -> ArmTermination:
    """Both arms' depth-and-reason pairs, as the one value the two read events share.

    One function because the two kinds report the identical four fields in the identical way, and a
    second transcription is how one kind's `dense_stop_reason` comes to mean something the other's
    does not.
    """
    return ArmTermination(
        dense_depth_reached=dense.depth_reached,
        dense_stop_reason=dense.stop_reason,
        lexical_depth_reached=lexical.depth_reached,
        lexical_stop_reason=lexical.stop_reason,
    )


def _query_shape(external: ExternalQuery) -> QueryShape:
    """What the query cost and whether either arm had to give something up to run it."""
    return QueryShape(
        query_tokens=external.query_tokens,
        query_truncated=external.query_truncated,
        lexical_skipped=external.prepared.lexical.skipped,
    )


async def _prepare(text: str, *, call: ReadCall) -> ExternalQuery:
    """Build both arms of an external query, keeping the embedding off the event loop.

    Outside any transaction, like the write path's own preflight and for the same reason: a cold
    model load costs hundreds of milliseconds, and holding a transaction open across it would make
    every concurrent writer's wait for the lock a function of model-load time.
    """
    return await asyncio.to_thread(
        query.external_query,
        text,
        encoder=call.encoder,
        prefix=call.settings.embed_prefix_query,
        max_terms=call.settings.fts_query_max_terms,
    )


def _read_failure_map(verb: str) -> transactions.FailureMap:
    """Name a read's contention `store_busy`, and propagate everything else, per §Errors.

    `store_busy` even under a caller's own deadline: the read's connection runs at
    `busy_timeout = 0`, so nothing waited for a deadline to cut. A read has no `index_failed`
    either: that code's contract names index maintenance and a rolled-back write, so reusing it
    here would be a lie in both halves, and inventing a `read_failed` would add a code no client can
    act on differently.
    """
    return lambda error: (
        ZikaronError(ErrorCode.STORE_BUSY, verb=verb) if transactions.is_contention(error) else None
    )


def _refuse_if_late(deadline: Deadline, *, verb: str) -> None:
    """`deadline_passed` if the caller's own deadline has been reached.

    A no-op for the service's budget, which is contention's bound rather than lateness's.
    """
    if deadline.set_by_caller and deadline.passed():
        raise ZikaronError(ErrorCode.DEADLINE_PASSED, verb=verb)


def _after_the_embed(deadline: Deadline) -> Deadline:
    """The bound the lease and the batch wait under: a caller's own deadline, or a fresh budget.

    A caller's deadline is an instant and stays one. The service's budget is restarted, because it
    bounds contention, and an embed — a cold load above all — is not contention: started at
    dispatch, it would leave a read that waited on the model no budget for the lock, as a write's
    budget starts at its own `BEGIN` for the same reason.
    """
    return deadline if deadline.set_by_caller else Deadline.budget()


@dataclass(frozen=True, slots=True)
class Recorded[T]:
    """A read's answer and the `event` rows that record it, which the caller commits.

    The read writes nothing (`retrieval.md` §"One read is one transaction"), so the rows travel with
    the answer: built from the read's own results, they describe its snapshot whenever they commit.
    `bound` is what the read's lease waited under, which their commit's wait shares: a caller's own
    deadline, or the service's budget as it was restarted after the embed.
    """

    value: T
    events: tuple[memory.EventRow, ...]
    bound: Deadline


async def _read[T](
    pool: ReadPool, work: transactions.Work[T], *, verb: str, deadline: Deadline
) -> T:
    """Run `work` in one deferred transaction on a connection leased for that transaction alone."""
    async with pool.lease(deadline) as db:
        return await transactions.in_one_transaction(
            db, work, failure=_read_failure_map(verb), deadline=deadline
        )


async def search(
    pool: ReadPool,
    *,
    text: str,
    call: ReadCall,
    limit: int = LIMIT_DEFAULT,
    include_retired: bool = False,
) -> Recorded[tuple[SearchHit, ...]]:
    """The pull path: fuse both arms over `text` and return the best `limit` memories.

    `include_retired` widens eligibility to rows nobody replaced — the deliberate-archaeology case —
    and they arrive demoted rather than ranked normally, because it widens *what may appear*, not
    *what is currently true*. An empty store returns an empty tuple, which is an answer rather than
    an error.

    Returns its one `search` row with the hits, for the caller to commit.

    Raises:
        ZikaronError: `BOUNDS` if `limit` is outside 1-50; `STORE_BUSY` if the read was refused for
            contention, which the caller may retry; `BAD_SUPERSESSION` if the candidate pool's
            supersession edges are cyclic.
        LockWaitExpired: no pool connection came free within the read's bound.
    """
    budget = _checked_limit(limit)
    external = await _prepare(text, call=call)
    bound = _after_the_embed(call.deadline)

    async def work(connection: aiosqlite.Connection) -> Retrieved:
        return await retrieve(
            connection,
            query=external.prepared,
            scope=Scope(Consumer.SEARCH, include_retired=include_retired),
            settings=call.settings,
        )

    retrieved = await _read(pool, work, verb="search", deadline=bound)
    returned = retrieved.pool[:budget]
    row = memory.EventRow.build(
        ctx=call.ctx,
        detail=SearchDetail(
            query_chars=len(text),
            limit=budget,
            fusion_depth=call.settings.fusion_depth,
            arms=_termination(retrieved.dense, retrieved.lexical),
            query=_query_shape(external),
            include_retired=include_retired,
            n_returned=len(returned),
            uuids=tuple(ranked.row.uuid for ranked in returned),
        ),
        memory_uuid=None,
    )
    return Recorded(value=tuple(_hit(ranked) for ranked in returned), events=(row,), bound=bound)


def _surface_rows(rows: Sequence[RankedMemory], *, call: ReadCall) -> list[memory.EventRow]:
    """One `surface` row per returned memory, in rank order, to follow the call's `surface_call`.

    Zero rows when nothing was eligible, which is why `surface_call` exists at all: without a
    per-call row a quiet push and a push that never happened would be the same absence of evidence.
    """
    return [
        memory.EventRow.build(
            ctx=call.ctx,
            detail=SurfaceDetail(
                rank=position,
                fused_score=ranked.fused_score,
                demoted=ranked.demoted,
                demotion=ranked.row.demotion,
            ),
            memory_uuid=ranked.row.uuid,
        )
        for position, ranked in enumerate(rows, start=1)
    ]


async def surface(
    pool: ReadPool,
    *,
    prompt: str,
    call: ReadCall,
    limit: int = LIMIT_DEFAULT,
    occasion: Occasion = Occasion.PROMPT,
) -> Recorded[str]:
    """The push path: the block to inject for one user message or one agent's instruction, or the
    empty string; `occasion` says which, and is recorded on the `surface_call`.

    Takes no `include_retired`: `schema.md` gives it to `search` alone, so push's predicate is the
    base one — under which superseded rows are eligible and demoted, which is what D25's measurement
    requires and what the block's label then explains.

    Returns one `surface_call` row whenever it answers, including when nothing was returned,
    followed by one `surface` row per returned memory, for the caller to commit.

    **A push past its caller's own deadline is recorded nowhere**: a `surface` row means the
    session was shown the memory, and a push its caller has abandoned was shown to nobody.
    `call.deadline` is checked before any work and after the embed, ahead of the lease; the caller
    checks it again before its rows are queued, and the event writer as its batch claims them
    (`architecture.md` §"A push the agent never saw is never recorded as shown").

    Returns:
        The text and the rows that record it: ready-to-print text, or `""` when nothing was
        eligible — no header, no empty block.

    Raises:
        ZikaronError: as `search`, minus `include_retired`'s widening; and `DEADLINE_PASSED` when
            `call.deadline` is its caller's own and has passed at a check.
        LockWaitExpired: no pool connection came free within the read's bound.
    """
    budget = _checked_limit(limit)
    _refuse_if_late(call.deadline, verb="surface")
    external = await _prepare(prompt, call=call)
    # A push whose embed outlasted its deadline — a cold load — spends no lease and no read pass.
    _refuse_if_late(call.deadline, verb="surface")
    bound = _after_the_embed(call.deadline)

    async def work(connection: aiosqlite.Connection) -> Retrieved:
        return await retrieve(
            connection,
            query=external.prepared,
            scope=Scope(Consumer.SURFACE),
            settings=call.settings,
        )

    retrieved = await _read(pool, work, verb="surface", deadline=bound)
    returned = retrieved.pool[:budget]
    call_row = memory.EventRow.build(
        ctx=call.ctx,
        detail=SurfaceCallDetail(
            prompt_chars=len(prompt),
            limit=budget,
            fusion_depth=call.settings.fusion_depth,
            arms=_termination(retrieved.dense, retrieved.lexical),
            query=_query_shape(external),
            n_returned=len(returned),
            n_demoted=sum(1 for ranked in returned if ranked.demoted),
            preamble_digest=block.PREAMBLE_DIGEST,
            occasion=occasion,
        ),
        memory_uuid=None,
    )
    return Recorded(
        value=block.render(returned),
        events=(call_row, *_surface_rows(returned, call=call)),
        bound=bound,
    )
