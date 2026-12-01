"""zikaron.service.main, with a push's phases timed: pool lease wait, embed, each transaction."""

import asyncio
import atexit
import contextlib
import json
import runpy
import sys
import time

from zikaron.core.retrieval import reads
from zikaron.core.store import pool, transactions

OUT = sys.argv.pop(1)
records: list[dict[str, object]] = []


def _dump() -> None:
    with open(OUT, "w") as stream:
        json.dump(records, stream)


atexit.register(_dump)

_original_lease = pool.ReadPool.lease


@contextlib.asynccontextmanager
async def _timed_lease(self, deadline):  # type: ignore[no-untyped-def]
    asked = time.perf_counter()
    async with _original_lease(self, deadline) as db:
        got = time.perf_counter()
        try:
            yield db
        finally:
            records.append(
                {"phase": "lease", "wait_ms": (got - asked) * 1000,
                 "held_ms": (time.perf_counter() - got) * 1000,
                 "task": id(asyncio.current_task())}
            )


pool.ReadPool.lease = _timed_lease  # type: ignore[method-assign]

_original_prepare = reads._prepare


async def _timed_prepare(text, *, call):  # type: ignore[no-untyped-def]
    started = time.perf_counter()
    try:
        return await _original_prepare(text, call=call)
    finally:
        records.append({"phase": "prepare", "ms": (time.perf_counter() - started) * 1000,
                        "task": id(asyncio.current_task())})


reads._prepare = _timed_prepare

_original_txn = transactions.in_one_transaction


async def _timed_txn(db, work, **kwargs):  # type: ignore[no-untyped-def]
    started = time.perf_counter()
    outcome = "ok"
    try:
        return await _original_txn(db, work, **kwargs)
    except BaseException as error:
        outcome = type(error).__name__
        raise
    finally:
        records.append({"phase": "txn", "ms": (time.perf_counter() - started) * 1000,
                        "immediate": bool(kwargs.get("immediate")), "outcome": outcome,
                        "work": getattr(work, "__qualname__", repr(work)),
                        "task": id(asyncio.current_task())})


transactions.in_one_transaction = _timed_txn

import os  # noqa: E402

if os.environ.get("ZK_PROFILE"):
    import cProfile
    import pstats

    _profile = cProfile.Profile()

    def _dump_profile() -> None:
        _profile.disable()
        with open(OUT + ".profile.txt", "w") as stream:
            pstats.Stats(_profile, stream=stream).sort_stats("tottime").print_stats(30)
            pstats.Stats(_profile, stream=stream).sort_stats("cumulative").print_stats(45)

    atexit.register(_dump_profile)
    _profile.enable()

if os.environ.get("ZK_SWITCH_INTERVAL"):
    sys.setswitchinterval(float(os.environ["ZK_SWITCH_INTERVAL"]))

if os.environ.get("ZK_ORT_THREADS"):
    import fastembed

    _TextEmbedding = fastembed.TextEmbedding
    _threads = int(os.environ["ZK_ORT_THREADS"])

    def _with_threads(*args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.setdefault("threads", _threads)
        return _TextEmbedding(*args, **kwargs)

    fastembed.TextEmbedding = _with_threads  # type: ignore[misc]

if os.environ.get("ZK_POOL_SIZE"):
    pool.POOL_SIZE = int(os.environ["ZK_POOL_SIZE"])  # type: ignore[misc]

if os.environ.get("ZK_PUSH_IMMEDIATE") and hasattr(reads, "_read_with_one_retry"):

    async def _immediate_only(db, work, *, verb, deadline):  # type: ignore[no-untyped-def]
        return await transactions.in_one_transaction(
            db, work, failure=reads._retry_failure_map(verb, deadline), immediate=True,
            deadline=deadline,
        )

    reads._read_with_one_retry = _immediate_only

runpy.run_module("zikaron.service.main", run_name="__main__", alter_sys=True)
