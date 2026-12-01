"""`ServiceContext`: the one store handle's worth of assembled state, built once at startup.

`architecture.md` §"Read once, at service startup": both config layers are read when the service
starts and never re-read, because `surface_call.detail` records `fusion_depth` and D30's signals
are computed over those event rows, so a config change mid-run would let two events of one run
disagree about the parameters that produced them. This module is where that "once" actually
happens: every `*Settings`/`*Context` value the rest of `core` needs is built here, from the one
`EffectiveConfig` this process resolves, and handed to every RPC handler unchanged for the life of
the process.

**What this module is not.** It holds no socket and dispatches no method — `server.py` and
`dispatch.py` own those. This is purely "what does the service need open and resolved before it
can answer anything", plus the activity the dispatcher updates on every request: when the store was
last touched, and which requests are in flight — what idle self-stop and the wedge diagnostics read.
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

from zikaron.core.config.resolution import EffectiveConfig
from zikaron.core.consolidation.context import ConsolidationSettings
from zikaron.core.indexing.encoder import BackgroundLoadedEncoder, Encoder, FastEmbedEncoder
from zikaron.core.indexing.writes import IndexingContext
from zikaron.core.retrieval.retrieve import RetrievalSettings
from zikaron.core.store.store import Store
from zikaron.core.version import package_version
from zikaron.service.access_log import AccessLog
from zikaron.service.event_writer import EventWriter
from zikaron.service.reminders import ReminderTimes
from zikaron.service.spawned_builds import SpawnedBuilds


@dataclass(eq=False, slots=True)
class InFlightRequest:
    """One request the service is answering: what it is, whose it is, and since when.

    The session id is unknown until the envelope resolves, and a request wedged before that is
    reported as `unresolved`.
    """

    method: str
    started: float
    session_id: str | None = None

    def age(self) -> float:
        """Seconds since the request began."""
        return time.monotonic() - self.started

    def describe(self) -> str:
        """`method=… session=… age=…s`, the form `service.log` reports a request in."""
        session = "unresolved" if self.session_id is None else self.session_id
        return f"method={self.method} session={session} age={self.age():.1f}s"


@dataclass(slots=True)
class ActivityTracker:
    """When the store was last touched, and which requests are in flight right now.

    A separate small type rather than loose attributes on `ServiceContext`, so `lifecycle.py` can
    be handed exactly this and nothing else — it has no business seeing the store or the encoder,
    only whether it may stop and what it is waiting on.
    """

    last_activity: float
    _requests: set[InFlightRequest] = field(default_factory=set)

    @property
    def in_flight(self) -> int:
        """How many requests are being answered right now."""
        return len(self._requests)

    def requests(self) -> tuple[InFlightRequest, ...]:
        """Every request in flight, oldest first."""
        return tuple(sorted(self._requests, key=lambda request: request.started))

    def begin_request(self, method: str) -> InFlightRequest:
        """Register one request as started, and refresh the activity clock."""
        self.last_activity = time.monotonic()
        request = InFlightRequest(method=method, started=self.last_activity)
        self._requests.add(request)
        return request

    def end_request(self, request: InFlightRequest) -> None:
        """Remove one request from the registry, and refresh the activity clock.

        Refreshed on completion as well as on start — `architecture.md`: "`last_activity` is
        refreshed when each request completes" — so a long-running call keeps the deadline from
        the moment it actually finishes, not from the moment it began.
        """
        self._requests.discard(request)
        self.last_activity = time.monotonic()

    def idle_for(self) -> float:
        """Seconds since the store was last touched by a completed or in-flight request."""
        return time.monotonic() - self.last_activity

    def may_stop(self, *, idle_timeout: float) -> bool:
        """Whether idle self-stop may exit right now: idle past the timeout, and nothing in flight.

        Both conditions in one place, so `lifecycle.py`'s poll loop states the *rule* by calling
        this rather than restating the two-part test itself.
        """
        return self.in_flight == 0 and self.idle_for() > idle_timeout


@dataclass(frozen=True, slots=True)
class ServiceContext:
    """Everything the RPC handlers need, assembled once from one store and one effective config.

    Construct directly for a test that needs a `FakeEncoder`'s determinism and speed, or through
    `assemble` for the real process entry point — both build the identical shape, and `encoder` is
    typed as the `Encoder` protocol rather than `FastEmbedEncoder` specifically for exactly that
    reason: every handler in `dispatch.py`/`dispatch_consolidation.py` only ever calls it through
    `ReadCall`/`IndexingContext`, both of which already take the protocol.
    """

    store: Store
    config: EffectiveConfig
    encoder: Encoder
    index: IndexingContext
    retrieval: RetrievalSettings
    consolidation: ConsolidationSettings
    supersession_max_depth: int
    activity: ActivityTracker
    #: The writer of every row the service commits outside a mutation, on a connection of its own:
    #: the memory read verbs' events and the access log's. Required: no memory read verb can answer
    #: without it.
    events: EventWriter
    #: The `call` event's builder, posting to `events`. Required rather than defaulted: a default
    #: would let a context be built with the seam's instrumentation silently off. A stopped
    #: `AccessLog` is the explicit way to say so.
    access_log: AccessLog
    #: The deferred load behind `encoder`, when there is one, for a holder that must react to a
    #: load or identity failure rather than wait to trip over it. `None` whenever `encoder` is
    #: already a loaded artifact — a directly-constructed context, or a store this process created.
    encoder_load: BackgroundLoadedEncoder | None = None
    #: When this context was built, on the monotonic clock: the store is open from here, so
    #: `health()` reports how long this service has been serving it.
    assembled_at: float = field(default_factory=time.monotonic)
    #: The builds this service spawned that have not yet taken their corpus's lock. Mutable, and
    #: empty however the context is built, because it records what this process has done rather
    #: than any state of the store.
    spawned_builds: SpawnedBuilds = field(default_factory=SpawnedBuilds)
    #: When each agent was last reminded of the code knowledge its searches reached. Empty however
    #: the context is built, for the same reason.
    reminders: ReminderTimes = field(default_factory=ReminderTimes)
    #: The package version this process runs, read when the context is built and never again: an
    #: in-place upgrade replaces the metadata the lookup reads while this process keeps running the
    #: old code, which is the case `health()` reports it for (`distribution.md` §3).
    version: str = field(default_factory=package_version)

    @property
    def model_loaded(self) -> bool:
        """Whether the embedding model has finished loading — answered without waiting for it."""
        return self.encoder_load is None or self.encoder_load.settled

    @property
    def store_id(self) -> str:
        """This store's identity, for `health()`'s handshake."""
        return self.store.meta.store_id

    @property
    def store_path(self) -> Path:
        """This store's `memory.db` path, for `health()`'s handshake."""
        return self.store.path

    @property
    def store_directory(self) -> Path:
        """The `.zikaron` directory this store lives in.

        Where everything Zikaron owns besides `memory.db` sits — a knowledge base's own database
        among them. Derived from the store's path rather than re-resolved, so a handler cannot
        address a different directory from the one the open store is in.
        """
        return self.store.path.parent

    @classmethod
    async def assemble(cls, store_directory: Path, config: EffectiveConfig) -> Self:
        """Open the store — creating it first if this is the very first time — and build every
        downstream setting from it, in the required order.

        **The service creates the store on its own first startup, rather than requiring some
        separate bootstrap step to have run first.** Nothing else in the distribution creates
        `memory.db` (`Store.create` had no production caller before this): a fresh `.zikaron`
        directory with no store in it is the ordinary state of a project that has never run
        Zikaron, not a misconfiguration, and a design that required an operator or an installer to
        create the store before the service could ever start would mean the system can never reach
        its own working state from an empty directory unassisted. **What narrowed at M31 is who may
        trigger that first start, not this**: a typed command reaches it only through `zikaron
        init`, since a verb able to start a service is a verb able to build a second store in
        whichever directory it was typed in (`architecture.md` §"First run"). The harness's own
        clients are unaffected. `store_directory / "memory.db"`
        existing is the signal this function uses to decide which of `Store.open`/`Store.create`
        to call — checked directly rather than by attempting `open` and catching its "no such
        store" failure, since that failure's `bad_config` code is shared with several genuinely
        different causes (`Store.open`'s own docstring: a missing required `meta` key, a
        `schema_version` this build does not support) that must not be silently treated as "create
        one," only the specific absence of the database file itself.

        **The model load starts first and is waited for last**, because it is the expensive step by
        an order of magnitude — hundreds of milliseconds cold, against tens for everything else
        here — and a caller waiting on this function is usually waiting to bind a socket. Starting
        it before the store call overlaps it with the open; not waiting for it lets the open path
        return while the model is still loading. The create path cannot do that and does not try:
        see `_open_or_create`. Either way the load happens exactly once here rather than being
        re-derived per request.

        **What must not creep back in is a read of the encoder between here and the caller's own
        first use of it.** Every property of the *artifact* blocks until the load finishes, so one
        such read anywhere on this path puts the whole load back on the critical path and the
        deferral silently buys nothing — the failure mode is a latency measurement that does not
        move, with no error and nothing in a log. `IndexingContext` is the one construction here
        that inspects an encoder, and it reads only the declared identity, which answers without
        the artifact. A new caller that needs a token count or a width measured off the model
        belongs after this function returns, not inside it.

        Every step after the encoder loads runs inside a `try` that closes whichever of the store
        or the encoder already succeeded on any later failure: `coding-standards.md` §6's binding
        rule ("a `Store` is held with `async with`, or closed in a `finally`") is a rule about
        process exit, not tidiness — `aiosqlite`'s worker thread is non-daemon, so a store this
        function opened or created and then abandoned on a later failure would keep the whole
        interpreter alive after `main.run()` has already logged the failure and is trying to exit.
        The store call failing after the encoder has been constructed is not a hypothetical, and
        on the create path neither is the load itself failing; this function's own `Raises` section
        states which of those can still reach a caller from which path.

        Raises:
            ZikaronError: whatever `Store.open`/`Store.create` raise — `REINDEXING`, `BAD_CONFIG`,
                or `SCHEMA_INCOMPATIBLE` for an existing store — and, **on the create path only**,
                whatever `FastEmbedEncoder.load` raises: `BAD_CONFIG` naming
                `embedding.embed_dim`/`embedding.embed_model` for a first-time create whose
                configured embedder disagrees with itself, or `BAD_CONFIG` naming
                `embedding.embed_model` if the configured model exposes no usable tokenizer.
                **On the open path a load failure does not raise here at all**: it is latched, and
                surfaces at the first access that needs the artifact and through the watch on the
                deferred load, which stops the service. A reader diagnosing an open-path startup
                that never became reachable should therefore not be looking for a model failure
                here. Any store this function itself opened or created is closed before either
                propagates, and it is the **original** failure that propagates even if closing the
                store itself also fails — a caller diagnosing why startup failed is owed the
                construction error, not a close error that only exists because construction had
                already failed.
        """
        loading = BackgroundLoadedEncoder(
            model_name=config.get_str("embed_model"), load=FastEmbedEncoder.load
        )
        try:
            store, encoder, pending = await cls._open_or_create(store_directory, config, loading)
        except BaseException:
            loading.release()
            raise
        events: EventWriter | None = None
        try:
            # After the store, and after its migration: the one opener that may move the schema has
            # just run, so this connection never meets a `CHECK` that would refuse its rows.
            events = await EventWriter.open(store.path)
            index = IndexingContext.for_store(store, config, encoder)
            return cls(
                store=store,
                config=config,
                encoder=encoder,
                encoder_load=pending,
                index=index,
                retrieval=RetrievalSettings.from_config(config),
                consolidation=ConsolidationSettings.from_config(config),
                supersession_max_depth=config.get_int("supersession_max_depth"),
                activity=ActivityTracker(last_activity=time.monotonic()),
                events=events,
                access_log=AccessLog(events),
            )
        except BaseException:
            await _close_after_failed_startup(store, events)
            raise

    @staticmethod
    async def _open_or_create(
        store_directory: Path, config: EffectiveConfig, loading: BackgroundLoadedEncoder
    ) -> tuple[Store, Encoder, BackgroundLoadedEncoder | None]:
        """`Store.open` if `memory.db` already exists there, else `Store.create` it first — and
        the encoder each of those two cases can actually use.

        The existence check is the database file itself, not `store_directory` — a `.zikaron`
        directory can exist (created by an earlier, unrelated failure, or by nothing more than
        `mkdir -p` in a deploy script) with no `memory.db` inside it, and that is exactly the state
        this function's create branch exists to leave behind correctly rather than to special-case
        away.

        **Only the open path gets to defer the model load, and that asymmetry is forced rather than
        chosen.** Opening an existing store needs no model at all: the width to check the artifact
        against is already recorded in `meta`, so the check can be declared now and performed
        whenever the load finishes. Creating one needs the artifact itself, because the width the
        store is about to record *is* whatever the model turns out to produce and there is nothing
        yet to compare it to — `schema.md` §"Creating the dense index". So the create path blocks
        on the load here, exactly as it always has, and returns no deferred load for anyone to
        watch: by the time it returns, there is nothing left to fail.

        Returns:
            The store, the encoder to use with it, and the deferred load behind that encoder if
            there is one still to finish.
        """
        if (store_directory / "memory.db").exists():
            # The one opener that migrates. It holds the store at startup with write intent and
            # before the socket is bound, so no client can be mid-call while the schema moves.
            store = await Store.open(store_directory, config, migrate=True)
            loading.declare_dim(store.meta.embed_dim)
            return store, loading, loading
        artifact = await asyncio.to_thread(loading.artifact)
        return await Store.create(store_directory, config, artifact), artifact, None

    async def close(self) -> None:
        """Stop the event writer, then close the store. Safe to call once.

        The writer first, as `architecture.md` §"Idle self-stop" orders it: it commits what is still
        queued, then closes its own connection. The store's close is in a `finally`, so a failure
        stopping the writer cannot leave the store open: `aiosqlite`'s worker thread is non-daemon,
        and an abandoned store keeps the interpreter alive with nothing printed
        (`coding-standards.md` §6).
        """
        try:
            await self.events.close()
        finally:
            await self.store.close()


async def _close_after_failed_startup(store: Store, events: EventWriter | None) -> None:
    """Close whatever `assemble` had already opened, without displacing the failure that got here.

    The construction failure is what a caller needs to diagnose; a close failure on top of it is a
    second, secondary fact worth recording but not worth letting replace the first. So each close is
    attempted and each failure is logged, and the caller's bare `raise` re-raises the construction
    failure — Python's "currently handled exception" reverts to the outer one once an inner `except`
    finishes without itself re-raising.
    """
    logger = logging.getLogger("zikaron.service")
    if events is not None:
        try:
            await events.close()
        except BaseException:
            logger.exception(
                "failed to close the event writer while handling an earlier startup failure"
            )
    try:
        await store.close()
    except BaseException:
        logger.exception("failed to close the store while handling an earlier startup failure")
