"""A pytest plugin that runs the suite against one named mutation of the product, for M46's
per-row mutation checks (`design/build-plan.md` §M46, "Each converted test fails against the
behavior it rules out").

    PYTHONPATH=experiments .venv/bin/pytest --no-cov -p m46_mutations --m46-mutation NAME tests/...

A mutation is one textual change to one function's source, applied in memory when the session
starts: the edited source is compiled, and its body replaces the original function's `__code__`,
so every reference to the function — a method table's, a name another module imported — runs it.
No file on disk changes, so a run that is interrupted leaves nothing to undo. A mutation whose
text is not found is an error, so one the code has moved past cannot pass silently. The record of
each row's result is `research/m46-build-evidence.md`.
"""

import importlib
import inspect
import textwrap
import types
from typing import Final

import pytest

#: name: (module, qualified name, text to replace, replacement, the behavior it introduces)
MUTATIONS: Final[dict[str, tuple[str, str, str, str, str]]] = {
    "A15-call-waits-for-its-row": (
        "zikaron.service.server",
        "_compute_response_line",
        "    return dispatched.line",
        "    await ctx.events.flushed()\n    return dispatched.line",
        "a call waits for its access-log row to commit before answering",
    ),
    "A16-margin-ignored": (
        "zikaron.service.dispatch",
        "caller_deadline",
        "return Deadline.from_caller(value, margin_ms=DEADLINE_MARGIN_MS)",
        "return Deadline.from_caller(value, margin_ms=0)",
        "a caller's deadline is waited for whole, its margin ignored",
    ),
    "A17-no-fast-read": (
        "zikaron.core.knowledge.scan",
        "_begin",
        "lock.refuse_if_running(await database.read_meta(db), host=host)",
        "pass",
        "a build skips the fast read and waits for the winner's transaction",
    ),
    "C3-row-gives-up-at-once": (
        "zikaron.knowledge.indexer.build_log",
        "BuildLog._write",
        "await in_one_transaction(self._connection, _insert, failure=propagate)",
        "await in_one_transaction(self._connection, _insert, failure=propagate, deadline="
        '__import__("zikaron.core.store.deadline", fromlist=["Deadline"])'
        ".Deadline(at=0.0, set_by_caller=False))",
        "the build's row tries the write lock once and is dropped if it is held",
    ),
    "A19-connect-timeout-kept": (
        "zikaron.mcp.connection",
        "ServiceConnection.request",
        "sock.settimeout(timeout)",
        "sock.settimeout(1.0)",
        "a request runs under the connect phase's one-second socket timeout",
    ),
    "A2-late-closing-stamp": (
        "zikaron.service.event_writer",
        "EventWriter.close",
        "self._closing = Deadline.budget()",
        "self._closing = Deadline("
        "at=Deadline.budget().at + Deadline.budget().remaining(), set_by_caller=False)",
        "the closing budget ends a budget later than one from the call",
    ),
    "A2-fresh-deadline-behind": (
        "zikaron.service.event_writer",
        "EventWriter._commit",
        "self._closing or Deadline.budget()",
        "Deadline.budget()",
        "each batch after close is handed a budget of its own",
    ),
    "A3-check-on-the-loop": (
        "zikaron.core.knowledge.source_hash",
        "_on_a_daemon_thread",
        'threading.Thread(target=_run, name="zikaron-source-hash", daemon=True).start()',
        "_run()",
        "a source check runs on the event loop instead of a thread of its own",
    ),
    "A4-git-run-again": (
        "zikaron.core.knowledge.source_hash",
        "_through_git",
        "elif status == 0 and len(printed) < len(rest):",
        "elif False:",
        "git is run again over a batch it answered short with success",
    ),
    "A5-waits-on-itself": (
        "zikaron.core.store.holders",
        "ConnectionHolder.acquire",
        "if task is not None and self._owner is task:",
        "if False:",
        "a task asking again for the lock it holds waits for it",
    ),
    "A6-poll-ignores-deadline": (
        "zikaron.core.store.transactions",
        "_begin_immediate_by_polling",
        "if not is_contention(refused) or deadline.passed():",
        "if not is_contention(refused):",
        "the write-lock poll never consults its deadline",
    ),
    "A6-deadline-honoured-late": (
        "zikaron.core.store.transactions",
        "_begin_immediate_by_polling",
        "if not is_contention(refused) or deadline.passed():",
        "if not is_contention(refused) or (deadline.passed() and pause >= _LONGEST_POLL_SECONDS):",
        "the write-lock poll goes on past its deadline until its pause has reached the longest",
    ),
    "A7-longer-pause": (
        "zikaron.core.store.transactions",
        "_begin_immediate_by_polling",
        "pause = min(pause * 2, _LONGEST_POLL_SECONDS)",
        "pause = min(pause * 2, 2 * _LONGEST_POLL_SECONDS)",
        "the poll's longest pause doubles",
    ),
    "A8-stacked-budget": (
        "zikaron.core.store.deadline",
        "Deadline.budget",
        "at=time.monotonic() + ddl.BUSY_TIMEOUT_MS / _MS_PER_SECOND",
        "at=time.monotonic() + 2 * ddl.BUSY_TIMEOUT_MS / _MS_PER_SECOND",
        "every budget is two budgets",
    ),
    "A1-poll-ignores-deadline": (
        "zikaron.service.lifecycle",
        "_poll_until_reachable",
        "while time.monotonic() < deadline:",
        "while True:",
        "the start-if-absent poll never consults its deadline",
    ),
    "A9-health-armed-once": (
        "zikaron.hook.connect",
        "_health",
        "    while not buffer.endswith(b\"\\n\"):\n        rpc.time_out_at(sock, answer_by)\n",
        "    while not buffer.endswith(b\"\\n\"):\n",
        "health's timeout is set once, not re-armed before each read",
    ),
    "A18-exchange-armed-once": (
        "zikaron.hook.rpc",
        "_exchange",
        "    while not buffer.endswith(b\"\\n\"):\n        time_out_at(sock, deadline.by)\n",
        "    while not buffer.endswith(b\"\\n\"):\n",
        "the exchange's timeout is set once, not re-armed before each read",
    ),
    "A10-keeps-its-timeout": (
        "zikaron.core.knowledge.counters",
        "record_search",
        'await db.execute(f"PRAGMA busy_timeout = {_NO_WAIT_MS}")',
        "pass",
        "the counter write waits out the connection's busy timeout",
    ),
    "A11-read-takes-write-lock": (
        "zikaron.core.knowledge.registry",
        "lookup_all",
        "return await in_one_transaction(db, list_all, failure=propagate)",
        "return await in_one_transaction(db, list_all, failure=propagate, immediate=True)",
        "the registry read asks for the write lock",
    ),
    "A12-stacked-row-deadline": (
        "zikaron.service.dispatch",
        "search",
        'await ctx.events.write(recorded.events, deadline=recorded.bound, verb="search")',
        "await ctx.events.write(recorded.events, deadline=Deadline(at=recorded.bound.at"
        ' + recorded.bound.remaining(), set_by_caller=False), verb="search")',
        "a search's rows wait out about a budget more than its read",
    ),
    "A13-fresh-row-deadline": (
        "zikaron.service.dispatch",
        "search",
        'await ctx.events.write(recorded.events, deadline=recorded.bound, verb="search")',
        'await ctx.events.write(recorded.events, deadline=Deadline.budget(), verb="search")',
        "a search's rows are handed a budget of their own",
    ),
    "A14-lease-ignores-deadline": (
        "zikaron.core.store.pool",
        "ReadPool._take",
        "async with asyncio.timeout(remaining):",
        "async with asyncio.timeout(None):",
        "a lease waits for a connection however long it takes",
    ),
    "B8-budget-per-corpus": (
        "zikaron.core.knowledge.search",
        "_sources",
        "budget=links.budget",
        "budget=source_hash.HashBudget()",
        "each corpus a search reaches is handed a hashing budget of its own",
    ),
    "B3-cold-push-is-a-wedge": (
        "zikaron.hook.push",
        "run",
        "cold_start = connection.cold_start or connection.health.still_loading_within(",
        "cold_start = False and connection.health.still_loading_within(",
        "a push that found the service absent is treated as one to a running service",
    ),
    "B4-wedge-is-a-start": (
        "zikaron.hook.push",
        "run",
        'return _degrade(hook_log_path, "unanswered", cold_start=cold_start)',
        'return _degrade(hook_log_path, "unanswered", cold_start=True)',
        "an unanswered push to a running service is reported as a start",
    ),
    "B5-never-too-old-to-start": (
        "zikaron.hook.push",
        "run",
        "connection.health.still_loading_within(\n            _COLD_START_DEADLINE_SECONDS\n        )",
        'connection.health.still_loading_within(\n            float("inf")\n        )',
        "a service still loading its model counts as a start however long it has been loading",
    ),
    "B7-serve-embeds-cold": (
        "zikaron.service.dispatch_consolidation",
        "next_group",
        "await asyncio.to_thread(ctx.encoder_load.failure)",
        "pass",
        "the serve embeds inside its transaction without waiting for the load first",
    ),
    "B6-age-on-the-wall-clock": (
        "zikaron.service.context",
        "InFlightRequest.age",
        "return time.monotonic() - self.started",
        "return time.time() - self.started",
        "a request's age read off the wall clock against a monotonic start",
    ),
    "C5-stamp-not-renewed": (
        "zikaron.service.ownership",
        "StoreHold.still_here",
        "os.utime(",
        "(lambda *_args, **_kwargs: None)(",
        "a holder still here leaves its stamp as it was",
    ),
    "B1-fresh-deadline-at-poll": (
        "zikaron.core.store.transactions",
        "in_one_transaction",
        "await _begin_immediate_by_polling(db, wait)",
        "await _begin_immediate_by_polling(db, Deadline.budget())",
        "the write-lock poll is handed a budget of its own",
    ),
}

_restore: list[tuple[types.FunctionType, types.CodeType]] = []


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--m46-mutation", choices=sorted(MUTATIONS), required=True)


def pytest_configure(config: pytest.Config) -> None:
    module_name, qualname, old, new, _behavior = MUTATIONS[config.getoption("--m46-mutation")]
    module = importlib.import_module(module_name)
    owner: object = module
    *outer, name = qualname.split(".")
    for part in outer:
        owner = getattr(owner, part)
    function = _unwrapped(inspect.getattr_static(owner, name))
    source = textwrap.dedent(inspect.getsource(function))
    if old not in source:
        raise pytest.UsageError(f"{qualname} no longer contains {old!r}")
    defined: dict[str, object] = {}
    code = compile(source.replace(old, new), inspect.getfile(function), "exec")
    exec(code, vars(module), defined)  # noqa: S102
    # The original function object keeps its identity and takes the mutated body, so a caller that
    # imported it by name, or a table that holds it, runs the mutation too.
    _restore.append((function, function.__code__))
    function.__code__ = _unwrapped(defined[name]).__code__


def _unwrapped(attribute: object) -> types.FunctionType:
    function = (
        attribute.__func__ if isinstance(attribute, classmethod | staticmethod) else attribute
    )
    assert isinstance(function, types.FunctionType), attribute
    return function


def pytest_unconfigure(config: pytest.Config) -> None:
    for function, code in reversed(_restore):
        function.__code__ = code
    _restore.clear()
