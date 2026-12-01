# M44 build — reads that write nothing, and events committed in batches — review

Artifact: the M44 build in worktree `~/Zikaron-m44-build` (branch `m44-event-writer`, uncommitted over
`90d12ab`), against `design/build-plan.md` §"M44 — A hundred agents' pushes queued on one write lock:
reads that write nothing, and events committed in batches". The brief's own review is
`reviews/m44-event-writer-review.md`.

## Round 1 — 2026-12-01

**Summary judgment.** The mechanism is built as the brief specifies it and I found no defect in it:
the claim and the withdrawal are each one synchronous test-and-mark on the loop, the lease spans the
read transaction alone, the shutdown order matches `main.py`, the watch has the load watch's shape,
and the design sections on the brief's list agree with the code. Done-when 2 and 3 are met by the
figures in the two notes. What stops it shipping is one test that calls an API Python 3.14
deprecates, which the matrix and CI's 3.14 job run as an error, and the brief's verified list names
`check.sh` alone. Behind that, the weak part of the build is its tests' timing: one invariant test
passes with its invariant broken, and two more rest on windows of 0.2–0.3 s that
`coding-standards.md` §4 forbids.

Basis: the whole diff; `zikaron/service/event_writer.py` and `tests/test_event_writer.py` in full;
`server.py`, `main.py`, `lifecycle.py`, `ownership.py`, `transactions.py`, `holders.py`, `pool.py`,
`deadline.py`, `hook/push.py` and `tests/contention_fixtures.py` as they stand in the worktree; the
brief and its five review rounds; `research/hook-concurrency-2026-11-30.md` §5–§7 and
`research/m35-implementation-evidence.md` §"M44"; `coding-standards.md` §4–§5. **I ran nothing** —
this agent has no shell — so every statement below about what a test does under a mutation or a
stall is from reading, and each says which run would confirm it. The gate, the coverage figure and
the thirteen mutations are taken as reported.

### Findings

1. **[BLOCKER] `tests/test_access_log.py:539` calls `asyncio.iscoroutinefunction`, which Python 3.14
   deprecates, so the matrix's 3.14 arm and CI's linux-3.14 job fail on this tree.** 3.14 emits a
   `DeprecationWarning` from that call (removal slated for 3.16; `inspect.iscoroutinefunction` is
   the replacement), and both `check-matrix.sh:327` and `.github/workflows/check.yml:181,286` run
   pytest with `-W error::DeprecationWarning`. It is the only use in the tree, and `pyproject.toml`
   carries no filter that would spare it. `./check.sh` is green because `.venv` is 3.12. Edit:
   `import inspect` and `assert not inspect.iscoroutinefunction(AccessLog.record)`. **And run
   `./check-matrix.sh --parallel` before the pull request**: the build is code that leans on
   `asyncio.timeout`, `shield` and task cancellation, which is what `CLAUDE.md` says a matrix run is
   for, and a grep for deprecated calls would not have found the next one of another kind.

2. **[IMPROVEMENT] `test_no_lease_is_held_across_the_wait_for_the_write_lock`
   (`tests/test_service_read_contention.py:87–107`) stays green with a lease held across the wait
   for the write lock.** Its one probe is a `knowledge_list` sent right after the search tasks are
   created. On 3.12+ `asyncio.wait_for` awaits that coroutine in the current task, so it reaches
   `pool.lease` before any search task has run a step, and each search embeds in a thread before it
   leases anyway; the list takes the idle connection the earlier `knowledge_list` left, answers and
   returns it. Hold each read's lease until its `events.write` returns and the test still
   passes: four searches hold leases at the lock, two wait for one inside their 5 s budget, the
   release lets all six through, and every assertion holds. The invariant is in fact held only by
   the batching test, whose `len(ctx.events._queue) == 20` wait would hit its watchdog. Suggested,
   in the brief's own words ("all complete their reads before the lock is released"): count read
   passes as `test_service_surface_deadline._count_read_passes` does, and before the release
   `await _until(lambda: len(passes) == POOL_SIZE + 2)` under a watchdog; the `knowledge_list` can
   then go or stay. Run the mutation to confirm both halves.

3. **[IMPROVEMENT] Four new tests rest on a timing window, two of them in the direction a stall
   turns red, and the brief does not say `experiments/stall_plugin.py` was run over them**, which
   `coding-standards.md` §4 names as "how a new timing test is checked against both rules". If it
   was, say so and drop (b) and (c).
   - (a) `test_an_unclaimed_push_whose_requester_is_cancelled_leaves_no_row`
     (`tests/test_event_writer.py:386–401`): `_until(lambda: not ctx.events._queue)` is true on
     entry, since the queue is empty until the push queues anything, so it returns without yielding
     and `asyncio.sleep(0.05)` is the only thing between the task's creation and its cancellation.
     That 50 ms has to cover the embed, the pool's first connection being opened, the read and the
     queueing. When it does not, the push is cancelled before it has an item, and the test passes
     without exercising the withdrawal — the mutation it is there to kill survives that run.
     Suggested: enter `_batches(monkeypatch)` after the `flushed()`, replace both waits with
     `await _until(lambda: len(batches) == 1)`, then cancel.
   - (b) `test_a_claimed_push_whose_deadline_passes_during_its_commit_answers_its_block`
     (`:294–315`): the push must be claimed inside `_bound_in(0.3)`, with the pool's first
     connection opened inside that window. A stall of 0.3 s — the size §4 records as having failed
     CI — makes the claim refuse it, `reached` is never set, and the test fails at its watchdog.
     That is §4's "ceiling a stall of the process can cross".
   - (c) `test_without_a_caller_s_deadline_the_budget_starts_after_the_embed` (`:361–383`): after
     the 400 ms embed, the lease, the first pool connection's open, the read and the batch must fit
     the patched 200 ms budget, or the read answers `store_busy` and the test is red. Same class.
     For (b) and (c): warm the pool with one read before arming, and size the window by what the
     stall plugin passes rather than by what an idle run needs.
   - (d) `test_a_read_at_a_held_lock_answers_once_the_lock_is_released_with_its_rows`
     (`tests/test_service_read_contention.py:40–63`): `writer.release_after(0.2)` is set before the
     request it must still block, the arrangement §4 names. It cannot redden a correct build, but
     nothing asserts the read waited, so "answers once the lock is released" is the docstring's
     claim and not the test's. Suggested: start the call as a task, wait for its batch with
     `_batches`, assert the task is not done, then `writer.release()`.

4. **[IMPROVEMENT] Two pieces of provenance in code, which `coding-standards.md` §5 bars ("No …
   dates … Ever").** `zikaron/service/dispatch.py:167`: delete "(operator, 2026-11-30)" from the
   comment on `DEADLINE_MARGIN_MS`; the decision and its date are in
   `research/m35-implementation-evidence.md`, which the comment already cites.
   `tests/test_event_writer.py:234–235`: "the wedge that pushes survived before this milestone"
   becomes "the wedge `architecture.md` says looks healthy in `hook.log`", or is dropped.

5. **[NITPICK] `_settle_failed` and `_refuse_queued` call `set_exception` on a future that can
   already be cancelled, and `_consume`'s docstring says it cannot be.**
   `event_writer.py:78–79`: "its requester waits on it through `asyncio.shield`, and nothing else
   cancels it". Line 144, the claimed item's wait after its timer fired, is `await answered` with
   no shield, and so is `flushed()` at line 172; a requester cancelled there cancels the future.
   The success path guards for it (line 251, `not item.answered.done()`); the two failure paths do
   not (lines 260 and 275), so a batch that then fails raises `InvalidStateError` out of the
   `except` block, past `_refuse_queued` and past the `EventWriterStoppedError` exit. It needs a
   claimed push past its deadline, a shutdown and a failing batch at once, so the likelihood is
   low; the fix is the guard line 251 already has, on both lines, and the docstring's second
   sentence removed.

6. **[NITPICK] `close` can take two write-lock budgets, and four places say one.** A batch already
   polling when `close` is called runs out its own budget, and what queued behind it is then taken
   as a batch with a fresh one (`_run`, lines 208–216). The sentence "within one
   `ddl.BUSY_TIMEOUT_MS`" is in `architecture.md` §"Idle self-stop"'s new paragraph,
   `ownership.py:29–33`, `EventWriter.close`'s docstring and
   `test_the_wait_outlasts_a_predecessors_own_shutdown`, whose `closing` sum is 10 s where the
   worst case is 15 s, the constant's own value. It needs a write lock held past 5 s exactly as a
   service stops, and a successor arriving meanwhile. Either say "the batch in flight and one
   more", or have `close` stamp one `Deadline.budget()` that `_commit` uses while `_stopping`, which
   makes the sentence true as written.

7. **[NITPICK] A row's detail is serialized when its batch inserts it, not when it is built.**
   `records/memory.py:_event_values` runs `json.dumps` per row inside `insert_events`. Item 3's
   "one bad row fails its own request and no batch" therefore holds for `EVENT_SPECS` and not for
   serialization: a detail `json.dumps` refuses raises `TypeError` inside the batch, which no layer
   names, so it ends the event writer's task and stops the service, on every restart that meets the
   same payload. The types make that unlikely. The cheap form is a `payload: str` field on
   `EventRow`, filled in `build`; it also takes about six hundred encodings off the loop between a
   full batch's claim and its `executemany`, the path the margin covers.

8. **[NITPICK] Done-when 4, what the sweep left.**
   - `tests/test_service_writer.py:77–78`: "Which reads retry depends on timing, so outcomes are
     asserted, not retries." No read retries (item 1). Suggested: end the docstring at
     "answered `internal_error`."
   - `zikaron/core/store/holders.py:12–14`: "all three run at `busy_timeout = 0`, and the primitive
     polls for the write lock on them itself". A pool connection now opens only deferred
     transactions that write nothing, so it never asks for the write lock; `pool.py:90`'s
     `polls_for_lock=True` is likewise unused. Suggested: "…and a read-pool connection opens
     deferred ones that write nothing; the first two are polled for the write lock by the
     primitive, until the caller's deadline."
   - `zikaron/service/lifecycle.py`, `unlink_if_still_bound`'s docstring: "the paths that unlink
     before the close — the idle poll, a signal and a failed load". The event writer's watch is a
     fourth.
   - `zikaron/service/context.py:130–131` ("no read verb can answer without it") and
     `event_writer.py:9` ("a read verb's rows"): a knowledge read answers without it. "Memory read
     verb" in both, as the brief's round 1 settled for the pair.
   - `zikaron/core/retrieval/reads.py`, `_read_failure_map`'s docstring: "SQLite refuses it only in
     a case no wait could have resolved". Nothing shows that, and the brief's reason is the other
     clause. Suggested: "`store_busy` even under a caller's own deadline: the read's connection
     runs at `busy_timeout = 0`, so nothing waited for a deadline to cut."

9. **[NITPICK] The margin note answers done-when 3's checkpoint question for the sequential run
   only.** `research/m35-implementation-evidence.md` §"M44": "Every sequential maximum is a
   checkpointing batch's `COMMIT`." Done-when 3 asks whether the largest path either run measured
   was a batch that checkpointed, and that path is run 7's burst, 264.4 ms. The harness prints it
   ("the largest path's batch checkpointed"); one clause records it.

10. **[NITPICK] The rule the two raced helpers taught is in one fixture's docstring.** Since a
    `call` row now commits after its answer, a test that reads `event` or issues a bare statement
    on the store's writer straight after an RPC races that row, which it did not before. One
    sentence in `coding-standards.md` §4 — settle with `ctx.events.flushed()` first — puts it where
    the next test's author reads, instead of in `served_group_fixtures.set_long_term`.

Outside the findings, for the run on the VM: `research/hook-concurrency-2026-11-30.md` §7 gives the
mid-burst `memory_remember` 307–326 ms on the build against 25–54 ms shipped and attributes it to
the write's embed queueing behind the burst's. The phases harness times that request whole, so the
attribution is an inference from the embed's 186 ms p50 and is not separated from the write's wait
for the lock between the event writer's batches. It changes nothing that ships; the note could say
which it is, since the two scale differently with cores.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-01

**Summary judgment.** Round 1's blocker and the nine findings behind it are closed, each in the tree
and not only in the brief: the four timing tests now wait on the event they are about instead of on
a window, `close` is bounded as its four statements say, and a row's JSON is built with the row. I
read the event writer again from the top against items 3–5 and found no defect in it, the design
sections agree with the code, and done-when 2 and 3 are recorded with figures that meet them. What
is left is prose the sweep missed in a handful of places and three tests that assert slightly less
than their docstrings say; none of it changes what ships, so I would ship this as it stands.

Basis: the regenerated diff whole; `event_writer.py`, `tests/test_event_writer.py`,
`tests/test_service_read_contention.py`, `tests/contention_fixtures.py`, `server.py`, `main.py`,
`lifecycle.py`, `transactions.py`, `holders.py`, `pool.py`, `deadline.py`, `reads.py`,
`dispatch_reminder.py` and `experiments/hook_concurrency_timed_service.py` as they stand in the
worktree; the brief; `research/hook-concurrency-2026-11-30.md` §6–§7 and the margin note's §"M44".
**I ran nothing** — this agent has no shell — so the gate, the matrix, the stall runs and the six
mutations are taken as reported. I walked each of the six by reading, and each is killed by the
test the brief names for it.

Round 1, by finding. **1** closed: `inspect.iscoroutinefunction`, and no `asyncio.iscoroutinefunction`
is left under `zikaron/` or `tests/`. **2** closed: the test waits for `POOL_SIZE + 2` completed
read passes before the release, which a lease held to the commit cannot reach. **3** closed: (a)
cancels once `event_batches` lists the push's batch; (b) fires the requester's own `Timeout` by
`reschedule` after the claim, so no stall orders the two; (c) is a lower bound on `bound.at`; (d)
asserts the task is not done while its batch waits. **4** closed. **5** closed: both failure paths
skip a done future, and the closed-connection test fails without `_refuse_queued`'s guard since the
cancelled flush then raises out of the task under another type. **6** closed: one stamped budget,
and nothing queues after `close`, so at most one batch is taken under it. **7** closed: `payload`
is built in `EventRow.build`, and `AccessLog.record` catches both types. **8**, **9**, **10**
closed as written.

### Findings

1. **[NITPICK] Done-when 4, what the sweep left.** Each is a sentence items 2, 4 or 5 made
   incomplete or inexact; none misdescribes behaviour a caller sees.
   - `zikaron/service/main.py:214–216`, `run`'s docstring: "whichever finishes first of
     `idle_self_stop`'s poll loop, the watch on a deferred model load, or a `SIGTERM`/`SIGINT`
     handler". The event writer's watch is a fourth, and the only one always created beside the
     idle poll. Round 1's finding 8 had the same omission in `unlink_if_still_bound`, which is
     fixed; this is its other site. Suggested: "…the watch on a deferred model load, the watch on
     the event writer's task, or a `SIGTERM`/`SIGINT` handler".
   - `zikaron/core/store/deadline.py:3–5`: "Every wait a request makes — … for its event rows'
     commit — is cut at one instant". Item 4 says the opposite of the last one: once claimed, the
     wait for the `COMMIT` is not cut. Suggested: "for its event rows to be claimed".
   - `zikaron/core/retrieval/reads.py:75–76`, `ReadCall.deadline`: "The request's one wait budget,
     shared with whatever it already waited for". A recorded read has waited for nothing when it
     gets this, and the service's budget in it is replaced after the embed. Suggested: "The
     deadline the request was dispatched under: a push's own, less the margin, which stays its one
     bound; or the service's budget, which the read restarts after its embed."
   - `design/architecture.md:1100`: "A knowledge read's budget starts at its dispatch and covers
     its lease wait and its transactions", and `zikaron/service/server.py:189–190`, "is carried on
     it for the read's own transactions". No knowledge read passes the lease's deadline to a
     transaction: `lease_deadline` has one reader, `dispatch_reminder.py:66`, which checks it, and
     a corpus connection waits under its own `busy_timeout` (`knowledge-index.md` §3.2). `pool.py`'s
     own docstring has it right. Suggested: "…and covers its lease wait" in the design, and "is
     carried on it for a handler that checks it again (`knowledge_remind`)" in the docstring.

2. **[NITPICK] Three docstrings that say more than the code beside them.**
   - `zikaron/core/records/memory.py:332`, `log_event`: "ValueError: as `EventRow.build`".
     `build` now raises `TypeError` too. Suggested: "ValueError, TypeError: as `EventRow.build`."
   - `zikaron/service/event_writer.py:166–167`, `flushed`: "Whatever that answer is, the rows
     ahead of it are settled, so a failed batch is not this caller's failure", over
     `suppress(ZikaronError, aiosqlite.Error)`. A batch ended by an exception no layer named
     settles a flush with that exception, which is raised to the flusher. Either
     `suppress(Exception)` or "a batch refused or failed by the driver".
   - Ragged wraps left by successive edits, each a short line mid-sentence:
     `event_writer.py:11–13`, `deadline.py:9–11`, `lifecycle.py:242–244`,
     `mcp/connection.py:60–63`.

3. **[NITPICK] Three tests assert a little less than they say.** None can redden a correct
   build; each leaves one line of the build unheld.
   - `test_a_claimed_push_whose_requester_is_cancelled_is_still_committed`
     (`tests/test_event_writer.py:416–435`): "the answer nobody reads is consumed rather than
     reported", asserted by finding no "never retrieved" record. The batch commits, so the future
     holds a result and there is nothing to report with or without
     `answered.add_done_callback(_consume)`; with that line deleted I find no test that would fail,
     which a run of the mutation would confirm. Either drop
     the clause and the `caplog` assertion, or make it true: a second case whose gated insert
     raises `aiosqlite.OperationalError` after the cancel, then `gc.collect()`, then the same
     assertion.
   - `test_what_queues_behind_a_waiting_batch_commits_in_the_next_transaction` (`:152–175`): the
     brief's bullet ends "each call's `surface_call` present exactly once with its own `surface`
     rows", and "consecutive by `event.id`" is held only by the test above it, in a batch of one
     request, where it cannot fail. A batch that inserted its rows grouped by kind would pass both.
     Suggested, after the `gather`: read `(id, kind, op_id)` for the two kinds, group by `op_id`,
     and assert 21 groups, each `[surface_call, surface]` on consecutive ids.
   - `test_a_batch_that_fails_with_a_cancelled_flush_in_it_leaves_the_writer_running`
     (`:732–760`): the flush queues behind the gated batch, not in it, so the batch the test is
     named for is the next one, and it fails only because `_explode` is still patched when it
     reaches its insert. `await _until(lambda: not ctx.events._queue)` is true from the moment that
     batch is taken, so an `undo()` landing during its `BEGIN` lets it commit and the guard goes
     unexercised on that run. Suggested: count `_explode`'s entries and wait for two before the
     `undo()`.

VERDICT: APPROVED

## Round 3 — 2026-12-01

**Summary judgment.** Round 2's nitpicks are closed in the tree, one wrap's tail aside, and the three
tests now hold what their docstrings say. I read the event writer, the read path, the dispatcher, the
transaction primitive under it and `main`'s shutdown order again from the top against items 1–5 and
found no defect, and the design sections this round touched agree with the code. What is left is
four small things, none of which changes what ships, so I would ship this as it stands.

Basis: the regenerated diff outside `experiments/` and the brief's own hunk — every `zikaron/` file,
`architecture.md`, `retrieval.md`, `schema.md`, `write-policy.md`, `coding-standards.md`,
`README.md`, the margin note's §"M44" and every test and fixture hunk; `event_writer.py`,
`tests/test_event_writer.py`, `tests/test_service_read_contention.py`,
`tests/test_service_surface_deadline.py`, `tests/contention_fixtures.py`, `transactions.py`,
`holders.py`, `pool.py`, `deadline.py`, `ownership.py`, `server.py` and `main.py` as they stand in
the worktree; the brief; `research/hook-concurrency-2026-11-30.md` §6–§7. **I ran nothing** — this
agent has no shell — so the gate, the coverage figure, the stall runs and the three mutations are
taken as reported. I walked each of the three by reading, and each is killed by the test the brief
names for it.

Round 2, by finding. **1** closed: `run`'s docstring, `deadline.py`, `ReadCall.deadline`,
`architecture.md`'s "covers its lease wait" and `server._connection` read as suggested, and
`mcp/connection.py` says what the bound covers. **2** closed but for one wrap, finding 1 below.
**3** closed: the failed case leaves the claimed item's future holding an exception only `_consume`
reads; the batching test fails for any batch that does not insert a request's rows together and in
order; the cancelled flush is alone in the batch that fails, and a further `flushed()` settles that
batch before the `undo()`.

Sweeps I made for done-when 4, each clean outside the earlier briefs it excepts: a read's retry and
its `IMMEDIATE` second pass; `ACCESS_LOG_PRAGMAS`, `AccessLog.open` and the access log's own
connection or transaction; `wal_autocheckpoint`; the margin's old figure and its share; the
predecessor wait's old figure.

### Findings

1. **[NITPICK] Two short lines mid-sentence, one left from round 2 and one made by this round's
   edit.**
   - `zikaron/mcp/connection.py:63`: "journal, and its callers pass their own" stands alone above
     "timeout. A request timeout left at 1 s…"; the reflow stopped at the last line the hunk
     changed. Reflow through line 66.
   - `zikaron/service/main.py:216`: "`SIGTERM`/`SIGINT` handler, and" stands alone above
     "`server.shut_down()` is what actually closes…". Reflow lines 214–218.

2. **[NITPICK] `EventWriter.write`'s `Raises:` names two of the three things it raises.**
   `zikaron/service/event_writer.py:125–130` lists `ZikaronError` and `aiosqlite.Error`. A batch
   ended by an exception no layer named hands that exception itself to each item waiting in it
   (`_settle_failed` under `except BaseException`), and
   `test_an_exception_no_layer_named_ends_the_task_and_stops_the_service` asserts exactly that with
   `pytest.raises(RuntimeError)`. Suggested third entry: "Exception: whatever ended the writer's
   task, for a request whose rows were in that batch."

3. **[NITPICK] `reads.surface`'s docstring says a late push "answers nothing".**
   `zikaron/core/retrieval/reads.py:321`: "**Past its caller's own deadline it answers nothing**: a
   `surface` row means the session was shown the memory…". The design's sentence for the same fact
   is "answers `deadline_passed` and records nothing", the reason the docstring gives is the reason
   for the second half, and this function returns its block and rows whenever the deadline passes
   after its second check — which the next sentence then says. Suggested: "**A push past its
   caller's own deadline is recorded nowhere**: …", the rest unchanged. The `Returns:` block under
   it describes `Recorded.value` alone; "the text and the rows that record it" would match the
   signature.

4. **[NITPICK] The two "never retrieved" assertions read every asyncio error logged while they
   force a full collection, not this test's alone.** `tests/test_event_writer.py:451–457` and
   `:691–696` open `caplog.at_level(logging.ERROR)`, call `gc.collect()`, and assert that no record
   says "never retrieved". A full collection finalizes whatever unreachable future or task an
   earlier test in the process left with its exception unread; `Future.__del__` reports it through
   that future's own loop to the `asyncio` logger, which this window captures, and "Task exception
   was never retrieved" matches the same substring. I cannot name such a leftover, and the suite is
   green wherever it has run. What shows the mechanism in this suite is `FINDINGS.md`'s
   `ResourceWarning` entry: on 3.13 and 3.14 an earlier test's garbage is collected inside a later
   test and attributed to it. Scoping the assertion to this test's loop costs three lines: before
   the gate is set, `unread: list[dict[str, object]] = []` and
   `asyncio.get_running_loop().set_exception_handler(lambda _loop, context: unread.append(context))`;
   after the `gc.collect()`, assert no context's `message` says "never retrieved". A future
   finalized there reports to the loop it was made on, so only this test's futures reach the list,
   and the mutation that removes `_consume` still fails it.

Outside the findings: this round's three test edits are reported on 3.12 alone, under `check.sh`.
The pull request's CI is their first run on 3.13 and 3.14, which `CLAUDE.md` accepts as the matrix,
and it is where finding 4 would show if it shows at all.

VERDICT: APPROVED

## Round 4 — 2026-12-01

**Summary judgment.** Round 3's four nitpicks are closed in the tree, one wrap's tail aside. I read
the event writer, the read path, the dispatcher, the transaction primitive, the pool and `main`'s
shutdown order again from the top against items 1–5, and walked each order a requester's timer, its
cancellation and a batch's claim, commit and failure can take; I found no defect. Every bullet under
the brief's invariants has a test that fails without it, done-when 2 and 3 are recorded with figures
that meet them, and nothing crosses the scope fence. What is left is two sentences that say
something the code does not and one short line. None changes what ships, so I would ship this as it
stands, and none of the three needs another round.

Basis: the regenerated diff outside the brief's own hunk and the three `hook_concurrency` harnesses'
bodies — every `zikaron/` hunk, `architecture.md`, `retrieval.md`, `schema.md`, `write-policy.md`,
`coding-standards.md`, `README.md`, the margin harness and its site hook, the margin note's §"M44"
and every test and fixture hunk; `event_writer.py`, `tests/test_event_writer.py`, `transactions.py`,
`holders.py`, `pool.py`, `deadline.py`, `server.py`, `lifecycle.py`, `main.py`, `context.py`,
`reads.py`, `dispatch.py`, `signals/repair.py` and `hook_concurrency_timed_service.py` as they stand
in the worktree; the brief; `research/hook-concurrency-2026-11-30.md` §6–§7; `coding-standards.md`
§1–§5. **I ran nothing** — this agent has no shell — so the gate, the matrix, the coverage figure
and the two mutations are taken as reported. I walked both mutations by reading, and each is killed
by the test named for it.

Round 3, by finding. **1** closed for `mcp/connection.py`, and for `main.run` through line 219;
finding 3 below is what the reflow left. **2** closed: `write`'s `Raises:` has its third entry.
**3** closed: `reads.surface` says a late push "is recorded nowhere", and its `Returns:` names the
text and the rows. **4** closed: both assertions read `_unread_on_this_loop`'s list, which only a
future made on the test's own loop can reach, and the handler is restored on exit.

Sweeps I made for done-when 4, each clean outside the earlier briefs it excepts: a read's retry in
every phrasing, in `design/`, `zikaron/` and `tests/`; the check before `COMMIT` and a late push's
rollback; the access log's own connection, transaction, `open` and `close`; a `call` row dropped at
once or silently; a lease held for a handler's span or across an embed; the margin's figure and its
share; the predecessor wait; `call` rows and the access log in `knowledge-index.md`, `harness.md`,
`distribution.md`, `code-knowledge.md`, `write-policy.md` and `README.md`; and whether any D30
signal orders by `at` where it should by `id`, since a read's rows are now stamped before they
commit — `signals/repair.py` orders by `id` and uses `at` only against a horizon in days.

### Findings

1. **[NITPICK] `design/architecture.md:2423–2424` says the opposite of what it means.** "contention
   is `store_busy` (retryable, and it covers a held write lock its rows outwaited in the event
   writer)". Rows that outwait a lock are committed once it clears, and that read succeeds; the case
   `store_busy` covers is the lock that outlasts the rows' wait. Suggested: "(retryable, and it
   covers a write lock held past its rows' bound in the event writer)", reflowed with the line
   after it.

2. **[NITPICK] `ServiceContext.close`'s docstring gives its order a reason I cannot find in the
   code.** `zikaron/service/context.py:317–318`: "The writer first, because it commits what is still
   queued before its connection closes and the store's must still be open under it." The event
   writer commits on its own connection and reads nothing of the store's: `Store.close` closes the
   pool and the writer, and neither is used by `EventWriter.close` or by a batch. The order is the
   design's (`architecture.md` §"Idle self-stop": "closes its connection before the store closes"),
   and that is the reason to give. Suggested: "The writer first, as `architecture.md` §"Idle
   self-stop" orders it: it commits what is still queued, then closes its own connection." The
   sentence after it, on the `finally`, stands.

3. **[NITPICK] `zikaron/service/main.py:220–222`, one short line left by the reflow.**
   "`asyncio.start_unix_server` (inside" stands alone between a full line and "`serve()`) already
   accepts…". The reflow ran through line 219 and the paragraph ends at 230; three lines close it.

Considered and not raised, so that neither is taken for a gap. A queued item whose own timer fires
in the loop iteration in which `_refuse_queued` answers it raises by its own bound instead of
`store_busy`, since `_refuse_queued` leaves its state `QUEUED`: both are true answers for a request
nothing ran for, the shield's callback has already read the exception, and the service is stopping.
And `EventWriter.open` discards the inode `open_connection` returns, as `AccessLog.open` did, so a
store replaced between the store's open and the writer's, at startup, is caught by the idle poll's
`store_replaced` and not at the open; the window is milliseconds wide and a check there would be
code for a case nobody has seen.

VERDICT: APPROVED

## Round 5 — 2026-12-01

**Summary judgment.** Round 4's three nitpicks are closed in the tree, and the version bump moves
nothing it should not. I read the build this round without leaning on the earlier rounds'
conclusions — the event writer against asyncio's own `timeout` and `shield` semantics, the read
path, the dispatcher, the primitive, the pool, the shutdown order, each invariant bullet against the
test that holds it, and the two harnesses the VM run rests on — and found no defect. What is left
is four pieces of prose, three of them in files this round's own edits touched. None changes what
ships, so I would ship this as it stands.

Basis: the regenerated diff whole, the brief's own hunk included; `event_writer.py`,
`tests/test_event_writer.py`, `transactions.py`, `holders.py`, `pool.py`, `deadline.py`, `reads.py`,
`server.py`, `main.py`, `lifecycle.py`, `log.py`, `store.py`, `registry.py`,
`hook_concurrency_phases.py` and `hook_concurrency_timed_service.py` as they stand in the worktree;
`research/hook-concurrency-2026-11-30.md` §6–§7 and the margin note's §"M44"; `distribution.md` §3.
**I ran nothing** — this agent has no shell — so the gate, the coverage figure and the installed
version are taken as reported.

Round 4, by finding. **1** closed: `architecture.md:2423–2424` reads "covers a write lock held past
its rows' bound in the event writer". **2** closed: `ServiceContext.close` gives the order as the
design's. **3** closed: `run`'s docstring flows to the end of its paragraph.

The version. `pyproject.toml` says `0.4.5`, and no other file carries the old number outside the
archive. A patch is the right size by D36: `meta.schema_version` does not move, `ddl.py`'s `event`
statement carries no comment, so `schema.md`'s reworded DDL comment changes no stored schema text,
no installed artefact changes, and no wire shape changes, so a `0.4.4` hook or `zikaron-mcp` meets a
`0.4.5` service unchanged.

What I checked that the earlier rounds do not record, each without a finding:

- **`write`'s three exits against `asyncio`.** A timer firing in the loop iteration its answer was
  set in; a timer and an outside cancellation together, where `timeout` re-raises the cancellation;
  a requester cancelled at the unshielded `await answered`; and the claim's own `set_exception` on
  an item whose requester is still waiting. Each ends with the item withdrawn and unwritten, or
  claimed and answered by the `COMMIT`. `_consume` is load-bearing and not a second belt: `shield`
  removes its callback from the inner future once the outer is cancelled, so nothing else would
  read a failed batch's exception.
- **A request's bound always ends before its batch's budget.** The bound is stamped before the
  item queues and is never more than one budget; the batch's is stamped when the batch is taken. So
  item 5's "no committed item is normally still in it" holds by construction, and the test at the
  writer's seam is the only way to reach the other case.
- **The primitive's exits against `_commit`'s two handlers.** Contention at the budget leaves
  `_begin_immediate_by_polling` as an `aiosqlite.Error`, so the task goes on; a failed rollback sets
  the closed mark before the error is raised, so the task ends on that batch and never meets
  `WriterClosedError`; `LockWaitExpired` is unreachable on a handle with one user.
- **The phases harness times the event writer on both trees.** The timed service replaces
  `transactions.in_one_transaction` before `zikaron.service.event_writer` is imported, so the name
  that module binds is the timed one; and every figure done-when 2 is judged on is counted from the
  wire or from the store after the stop.
- **Tests that read `event` or write the store after a call.** Those that go through the seam settle
  the event writer first; those that call a handler directly post no `call` row, so nothing races
  them. `test_install_e2e.py`'s label check rests on semantic rows, which commit before the answer.

### Findings

1. **[NITPICK] Three sentences name `log_event` for a check a `call` row no longer passes
   through.** `AccessLog.record` now builds its row with `EventRow.build` and posts it, and a read's
   rows are built the same way; none of them reaches `log_event`. The check is the same code, so
   nothing a caller sees is misdescribed, but the pointer is to a function these rows skip.
   - `design/schema.md:710`, the `call` row of the per-kind table, which the brief's normative list
     names: "so `log_event`'s membership check holds as for every other closed-set field".
     Suggested: "so `EventRow.build`'s membership check holds…".
   - `design/schema.md:844`: "`log_event`'s promised runtime re-check holds here as everywhere
     else". Suggested: "`EventRow.build`'s runtime re-check holds…".
   - `zikaron/core/events.py:317`: "while `log_event`'s membership check stays as strong as every
     other field's". Same substitution.
   - `zikaron/core/records/memory.py:60–61`, optionally: "and `log_event` needs only the facts",
     about the access log, which no longer calls it. Suggested: "and an event row needs only the
     facts".

   `tests/test_event_kinds.py` parses that table, so run it after the `schema.md` edit.

2. **[NITPICK] `zikaron/service/main.py:228–230` names two of the tasks `run` waits on.** "Waiting
   only on `idle_task` and `signal_wait`, and calling `server.shut_down()` directly". The first
   sentence of the same paragraph, as round 2 restated it, lists four, and the event writer's watch
   is the one always created beside the idle poll. Suggested: "Waiting only on the self-stopping
   tasks and `signal_wait`".

3. **[NITPICK] `FINDINGS-archive.md`, two sentences this change adds.**
   - Line 4151, the References row for this file: "reviewed to APPROVED with every nit applied".
     That is true at the merge only if this round's are applied too. Either apply them or end the
     clause at "reviewed to APPROVED:"; the row describes what the file holds.
   - Line 7827, the preface to §"The Python 3.15 install fix as built": "the tree stays at
     `0.4.5.dev0`", landing in the commit that sets `0.4.5`. Suggested: "stayed", as the preface
     above it says "Released as".

4. **[NITPICK] `FINDINGS.md:80–83`, what is owed after the merge omits the `.dev` step.** Once
   `v0.4.5` is tagged the tree has to carry `0.4.6.dev0` (`CLAUDE.md`; `distribution.md` §3), nothing
   in the gate notices a release number left on `main`, and the five projects on this `.venv` would
   go on reporting `0.4.5` for every later edit. Suggested, appended to the owed sentence: "once
   `v0.4.5` is tagged, the next change moves the tree to `0.4.6.dev0`, and that install is repeated".

Outside the findings. `tests/test_access_log.py:549–552` says a `knowledge_list` runs before the
lock is taken "since `registry.ensure` creates it on the one call that finds it absent";
`registry.ensure_table`'s own docstring says only a write creates the table and no read reaches it.
The sentence predates this milestone and nothing in items 1–7 bears on it, so it is not this
build's to fix; the build re-wrapped the lines around it, which is why it is noted. And rounds 2–5's
edits to tests and to `pyproject.toml` have run on 3.12 alone; the pull request's CI is their first
run on 3.13 and 3.14, which `CLAUDE.md` accepts as the matrix.

VERDICT: APPROVED

## Round 6 — 2026-12-01

**Summary judgment.** Round 5's four nitpicks are closed in the tree, and the `knowledge_list`
docstring it noted outside them now agrees with `registry.ensure_table`'s own. I read the build
again from the code outward — the event writer, the read path, the dispatcher, the primitive, the
pool and its three kinds of lease, the shutdown order, each invariant bullet against its test, and
the design sections against all of it — and found no defect and no place where code and design
disagree. What is left is one word in a docstring, one pointer the last round's substitution missed,
and one run the VM list could carry. None changes what ships, so I would ship this as it stands, and
none of the three needs another round.

Basis: the regenerated diff whole; `event_writer.py`, `tests/test_event_writer.py`,
`transactions.py`, `holders.py`, `pool.py`, `deadline.py`, `server.py`, `main.py`, `lifecycle.py`,
`context.py`, `registry.py` and `planning.py` as they stand in the worktree; the brief;
`research/hook-concurrency-2026-11-30.md` §6–§7 and the margin note's §"M44"; the margin harness and
its site hook. **I ran nothing** — this agent has no shell — so the gate, the coverage figure and
the 139 passing tests are taken as reported.

Round 5, by finding. **1** closed: `schema.md`'s `call` row and its converter paragraph, and
`events.py:317`, name `EventRow.build`; `CallParams` says "an event row needs only the facts".
**2** closed: `run`'s docstring waits "on the self-stopping tasks and `signal_wait`". **3** closed:
the References row ends "reviewed to APPROVED:", and the 3.15 preface says "stayed". **4** closed:
the owed sentence carries the `0.4.6.dev0` step and the repeated install.

What I checked that the earlier rounds do not record, each without a finding:

- **The three users of a lease against the sentence that rules out a cycle.** `architecture.md` now
  says nothing waits for the writer or the event writer while holding a snapshot or a lease. A
  knowledge read holds its lease for its handler and writes only a corpus database; a memory read
  returns its lease before its rows queue; and planning, the third, leases for its snapshot with no
  writer transaction open — `plan_groups` before its one write, `next_group` between its two — and
  takes the writer only once the lease is back (`planning.py:237–244`, `serving.py:500–508`). Every
  `immediate=True` in the package is on a corpus connection, so no pool connection asks for the
  write lock at all.
- **The two committers against each other.** The event writer runs batches back to back while its
  queue is non-empty, and the store's writer polls for the same lock with pauses of at most 25 ms,
  so a write under a burst gets some two hundred attempts in its budget and needs one to land
  between two batches. The note's mid-burst `memory_remember` answered in 307–326 ms and never
  `store_busy`, which is consistent with that.
- **A batch with nothing to insert.** A flush alone, or a batch whose every item was withdrawn
  while it waited, still takes the lock and commits an empty `executemany`; nothing depends on it
  being skipped, and only a test queues the first.
- **The fired-by-hand timer.** The test replaces `asyncio.timeout` for the whole package and keeps
  only a timer armed more than half an hour ahead, so the holder's, the pool's and the watchdog's
  timers pass through it uncollected, and `wait_for` does not call that name at all.
- **The margin harness's site hook in the client.** The client interpreter inherits the environment
  and so imports the hook too, and its `atexit` writes an empty stamps file. The service's own dump
  overwrites it, because the service is signalled only after the client has exited.
- **The version.** Nothing outside `pyproject.toml`, `FINDINGS.md` and the archive carries the
  number.

### Findings

1. **[NITPICK] `zikaron/service/event_writer.py:16`, "claims every committed item still in time".**
   "Committed" is the brief's name for one of the writer's two entries, and neither this module nor
   the normative design defines it; the methods are `write` and `post`. Read without the brief, the
   sentence says the claim applies to items already committed, before anything has been. The code
   claims every item not withdrawn, a posted row and a flush included, and `architecture.md` §"A
   push the agent never saw is never recorded as shown" says it that way. Suggested: "its check
   claims every item still in time and withdraws the rest".

2. **[NITPICK] `zikaron/core/events.py:539`, the one site round 5's substitution left.** "none could
   be skipped, since `log_event` takes an `EventDetail` and there is no dict-shaped way in". The
   sentence is still true, but four kinds now reach the log without `log_event`, through
   `EventRow.build`, which is also what `log_event` calls. Suggested: "since `EventRow.build` takes
   an `EventDetail`".

3. **[NITPICK] `FINDINGS.md:83–84`, the VM's runs leave out the experiment the margin came from.**
   This is not a question about 300 ms. The constant was set from claim-to-`recv` paths on a 12-core
   host, where the largest, 264 ms, came from runs oversubscribed by other work, and it now takes
   300 ms from every push on a machine whose `hook.log` already says `unanswered` often. The VM is a
   host of another character, which is the condition `research/m35-implementation-evidence.md` gives
   for re-measuring, and either answer there has something to do after it: paths far under the
   brief's 100 ms line would return 200 ms to each push, and paths over 300 ms would mean pushes
   counted as shown that the hook gave up on. Suggested, appended to the owed sentence: "and
   `experiments/m35_commit_path_margin.py` against a `VACUUM INTO` copy of that store". It runs from
   a checkout as the other harnesses do.

Outside the findings. **Done-when 1 is a claim about the tree that ships**, and the last full
`./check.sh` predates round 5's edits to three files under `zikaron/` and one test. They are
docstrings and comments, so neither a test nor the coverage figure can have moved, but the gate is
run once more on the settled tree before the pull request, as `CLAUDE.md` puts it at the end of the
editing. **And one figure the VM run can read for nothing**: the size of `memory.db-wal` at its
busiest. SQLite restarts a WAL only at an instant when no reader is inside it, and under sustained
overlapping reads there may be none, so the file grows until there is. That exposure is not this
build's — the shipped service's reads overlap the same way — but the build raises the rate of both
reads and commits, and a WAL that stays near its checkpoint threshold there closes the question
without any code.

Considered and not raised: `EventWriter.close` suppresses `Exception` around its wait for the task,
so a task cancelled while `close` waits on it would raise `CancelledError` out of `close`. Nothing
in the service cancels that task, and the test that does cancels it first, so `close` finds it done
and skips the wait.

VERDICT: APPROVED

## Round 7 — 2026-12-01

**Summary judgment.** Round 6's three nitpicks are closed in the tree, and I found no defect in the
product code and no place where it disagrees with the design. What I would not ship as it stands is
one test this build did not edit and did change: it takes another process's write lock on the loop
thread straight after two dispatched calls, and since a `call` row now commits after its answer, the
event writer can hold that lock at that instant with its next statement waiting on the thread the
test has blocked. The fix is the line `coding-standards.md` §4 already prescribes, added by this
build. Behind it, one sentence of item 1 has no test.

Basis: the regenerated diff whole; `event_writer.py`, `tests/test_event_writer.py`, `server.py`,
`transactions.py`, `holders.py`, `pool.py`, `deadline.py`, `reads.py`, `main.py`, `hook/rpc.py`,
`tests/contention_fixtures.py`, `tests/test_service_write_contention.py`,
`tests/test_service_read_contention.py`, `tests/test_service_writer.py` and
`tests/test_service_surface_deadline.py` as they stand in the worktree; the brief;
`research/hook-concurrency-2026-11-30.md` §6–§7 and the margin note's §"M44";
`coding-standards.md` §4–§5. **I ran nothing** — this agent has no shell — so the gate and the
coverage figure are taken as reported, and finding 1 is from reading; it says which run would
confirm it.

Round 6, by finding. **1** closed: the module docstring reads "its check claims every item still in
time and withdraws the rest", and its paragraph is even. **2** closed: `events.py`'s comment names
`EventRow.build`. **3** closed: the owed VM runs carry the margin experiment with its reason, and
the WAL's size.

Sweeps I made for done-when 4, each clean outside the earlier briefs: a read's retry and its second
pass; the check before `COMMIT` and a rollback of a late push; the access log's own connection,
transaction and pragmas; a row dropped at once or silently; the margin's old figure; the
predecessor wait; `call` rows and the margin in `knowledge-index.md`, `harness.md`, `overview.md`,
`code-knowledge.md` and the hook package.

### Findings

1. **[IMPROVEMENT] `test_contention_on_fetch_and_retire_is_store_busy_not_internal_error`
   (`tests/test_service_write_contention.py:160–180`) can block the event loop for 30 s and fail,
   on a correct tree, and it could not before this build.** Its order is `_remembered`, then
   `call(ctx, "memory_fetch")`, then `writer.hold()`, with no `flushed()` between.
   - `_remembered` posts its `call` row and returns without a loop turn, so the fetch's
     `BEGIN IMMEDIATE` is issued on the store's writer before the event writer's task has run. The
     event writer's first `BEGIN` for that row is then usually refused, and it polls — 1, 2, 4 ms —
     while the fetch's transaction is open.
   - From the fetch's `COMMIT` resolving to `hold()`'s own `BEGIN IMMEDIATE` there is no `await`:
     the encode, `record`, `json.loads`, `sqlite3.connect` and the pragma all run in one task step.
   - A poll issued just before that step — its timer processed in the iteration ahead of the one
     that delivers the commit — executes on the event writer's thread once the lock is free and
     takes it. `ExternalWriter.hold()` then waits for it under `busy_timeout = 30000`
     (`contention_fixtures.py:77`) **on the loop thread**, and the batch's insert and its `COMMIT`
     are issued from that thread. Neither moves until the 30 s is up, and `hold()` raises
     `database is locked`.
   - Before this build the `call` row was written inline on the response path, in one attempt, so
     nothing in the process had a transaction open or pending when a call returned.

   I have no rate. The window is tenths of a millisecond wide, but it is not a stall's: the fetch's
   commit is a `FULL` sync, which lands one to a few milliseconds after dispatch on a disk that
   syncs, and the event writer's second and third polls fall in the same span. Read that way it is
   some runs per hundred on such a disk and far fewer on a fast one, which the green gates so far do
   not contradict, and CI runs the file four times a push. **The run that settles it**: in a scratch
   copy of the test, patch `transactions._FIRST_POLL_SECONDS` and `_LONGEST_POLL_SECONDS` to
   `0.0001`, so that a poll is nearly always in flight when the fetch commits. If the mechanism is
   as read, most runs hang 30 s and fail at `hold()`, and none do with the line below.

   Suggested: `await ctx.events.flushed()` after the `cases` list, before
   `with external_writer(...)` at line 175. The same line before
   `tests/test_service_read_contention.py:158`, where a loop of 10 ms sleeps separates `_seeded`
   from the hold: that batch is uncontended and done in under a millisecond, so it is exposed only
   to one thread stalled for ten, and the line removes the dependence. And in
   `coding-standards.md:228–231`, name the case, since "a bare statement on the store's writer,
   which waits for no lock" describes the failure that is immediate and not this one: "…or against
   `ExternalWriter.hold()`, which waits for it on the loop thread the batch needs."

   The four sites that hold straight after one `_seeded` call with no `await` between
   (`test_event_writer.py:251`, `test_service_read_contention.py:92` and `:119`,
   `test_service_surface_deadline.py:111`) are sound as written: the row's batch has not begun when
   `hold()` runs, so its `BEGIN` is refused and it waits. Nothing is asked of them.

2. **[NITPICK] No test holds what a memory read answers when SQLite refuses the read itself.**
   Item 1 says it "answers `store_busy`, a `surface` carrying a deadline included", and
   `retrieval.md` and `_read_failure_map` (`reads.py:169–180`) say the same. The tests that drove a
   read into contention were the retry's and went with it. What is left on `_read`'s failure map is
   `test_a_driver_failure_that_is_not_contention_has_no_zikaron_code`, which by my reading passes
   with `failure=transactions.propagate` at `reads.py:224`, and with `DEADLINE_PASSED` in the map
   for a caller's deadline; the new-line coverage does not show it, since the lambda's one line
   runs for that test. The branch is rare in production, a pool connection at `busy_timeout = 0`
   meeting a WAL recovery, so this is a sentence the design states and nothing checks, not a risk.
   Suggested, in `tests/test_service_surface_deadline.py`: patch `reads.retrieve` to raise an
   `aiosqlite.OperationalError` carrying `sqlite_errorcode = sqlite3.SQLITE_BUSY`, built as
   `tests/test_service_dispatch_knowledge.py:228–229` builds one; send a `memory_surface` with a
   deadline as ample as `test_an_ample_deadline_behaves_as_a_push_always_has` sets; assert
   `(_STORE_BUSY, {"verb": "surface"})`, one read pass, and no `surface_call` row.

Considered and not raised. The margin harness the VM run now rests on reports a refused or late
push as a client failure and does not look its claim up, so a burst that loses pushes there prints
its counts instead of ending in a `KeyError`. And `access_log.py:10`'s "dropped only when that batch
fails" leaves out a row posted to a writer that has stopped, which the class docstring under it
covers.

VERDICT: NEEDS_CHANGES

## Round 8 — 2026-12-01

**Summary judgment.** Round 7's two findings are closed in the tree, and the new test holds the
sentence it was asked to hold. I read the event writer, the read path, the dispatcher, the
primitive, the holder and the pool again from the code, and found no defect and no place where code
and design disagree. What is left is two small things in the tests, each beside one of this round's
own edits and neither changing what ships, so I would ship this as it stands and neither needs
another round.

Basis: the regenerated diff — every `zikaron/` hunk, `architecture.md`, `retrieval.md`, `schema.md`,
`write-policy.md`, `coding-standards.md`, `README.md`, `FINDINGS.md`, the archive's rows, the brief,
the margin note's §"M44" and the hunks of the test files this round touched;
`event_writer.py`, `reads.py`, `dispatch.py`, `server.py`, `transactions.py`, `holders.py`,
`pool.py`, `deadline.py`, `tests/test_event_writer.py`, `tests/test_service_write_contention.py`,
`tests/test_service_read_contention.py`, `tests/test_service_surface_deadline.py` and
`tests/contention_fixtures.py` as they stand in the worktree;
`research/hook-concurrency-2026-11-30.md` §6–§7; `coding-standards.md` §4. **I ran nothing** — this
agent has no shell — so the gate, the coverage figure and the thirty runs are taken as reported.

Round 7, by finding. **1** closed: both tests settle the event writer before the hold, and from each
`flushed()` to its `hold()` there is no `await`, so no batch can begin between them;
`coding-standards.md:228–232` names the case. The thirty passing runs do not show the window is
absent: by my reading of `selectors.EpollSelector.select`, which rounds its timeout up to a
millisecond, polls patched to 0.1 ms still came about a millisecond apart. With the line in, the
rate no longer matters. **2** closed: walked by reading, `failure=transactions.propagate` at `_read`
answers `internal_error`, and `deadline_passed` in the map under a caller's deadline answers −32026,
so either fails the test's first assertion; one attempt and no `surface_call` row hold the other two
clauses.

What I checked that the earlier rounds do not record, each without a finding beyond the two below:

- **Every `ExternalWriter.hold()` in `tests/`, each of which waits on the loop thread.** Each
  follows a `flushed()`, or an `open_context` with no dispatched call before it, or is one of the
  four in finding 1. The holds made through an `aiosqlite` connection (`_write_lock_held` and its
  like) wait in a worker thread, so a batch in flight costs them a millisecond and cannot stall the
  loop.
- **The names the build removed.** `ACCESS_LOG_PRAGMAS`, `AccessLog.open`, `access_log.close`,
  `_read_with_one_retry` and `_retry_failure_map` are gone from `zikaron/`, `tests/` and `design/`
  outside the earlier briefs.
- **A claimed item's exits once more**: answered by the `COMMIT`, answered by the batch's failure,
  or left unanswered because its requester was cancelled at the unshielded wait. None raises a
  refusal for a row that was written.
- **`FINDINGS.md` and the archive's References row** say the build is reviewed to APPROVED, which
  this round makes true.

### Findings

1. **[NITPICK] Four tests take the write lock straight after a dispatched call without settling the
   event writer, which `coding-standards.md:228–232` now says a test does.** The sites are
   `tests/test_event_writer.py:250–252`, `tests/test_service_read_contention.py:91–93` and
   `:117–120`, and `tests/test_service_surface_deadline.py:112–114`. They are sound, as round 7
   found: nothing awaits between `_seeded` returning and `hold()`, so the row's batch has not begun.
   But that soundness rests on a property the rule does not state and a later edit can remove by
   adding one `await` between the two lines, which is the shape the round-7 test had.
   - At the first site the unsettled row also changes which phase the test holds.
     `test_an_unclaimed_push_whose_deadline_passes_at_a_held_lock_records_nothing` has `_seeded`'s
     `call` row as the batch waiting for the lock, so the push's item is withdrawn in the queue
     behind that batch and never in a batch of its own. The brief's Deadlines bullet names "while
     its batch waits for the lock" first. Through a request that phase is reached for a
     cancellation and, since this round's `flushed()`, for the service's budget
     (`test_a_reads_lease_wait_and_lock_wait_share_one_bound`, which does not read the rows); for a
     caller's deadline, with the rows read afterwards, it is held at the writer's seam alone, by
     `test_a_requester_whose_timer_fires_early_withdraws_its_item`. That test kills the mutation
     that matters (the `WITHDRAWN` skip in `_commit`), so nothing is unheld.
   - Suggested: `await ctx.events.flushed()` after `_seeded(ctx)` at the four sites. I walked each:
     the answer, its `verb` and its timing bound are the same with the line, and at
     `test_service_read_contention.py:91` it makes the docstring's "before the batch holding it
     gives up" exact, since the item is then in a batch whose budget began after the item's own
     bound did.
     Or, if the four stand as written, give the rule its exception in a clause: "unless nothing
     awaits between the call's return and the hold, when the row's batch has not begun".

2. **[NITPICK] `tests/test_service_surface_deadline.py:211`, the new test's "ample" deadline is
   3 s, under the five seconds §4 sets.** `_bound_in(3.0)` is a ceiling the test inherits: a stall
   of the process longer than that between the call and the check after the embed answers
   `deadline_passed`, and the test fails on a correct tree. Three seconds is ten times the stall
   §4 records, so the exposure is small; §4's own line for a bound that should catch only a hang is
   "five seconds or more", and the budget's bounds check admits nothing past 4.7 s here. Suggested,
   as the sibling `test_an_ample_deadline_behaves_as_a_push_always_has` does and as round 7 asked:
   `monkeypatch.setattr(ddl, "BUSY_TIMEOUT_MS", 60_000)` ahead of `open_context`, and
   `"deadline_at_ms": _deadline_in(30)`. Nothing else in the test waits on the budget: the read is
   refused at once, and `_seeded`'s row meets a free lock.

Outside the findings. This round's three test edits have run on 3.12 alone, under `check.sh`; the
pull request's CI is their first run on 3.13 and 3.14, which `CLAUDE.md` accepts as the matrix.

Considered and not raised. `experiments/m33_access_log_cost.py` names `ddl.ACCESS_LOG_PRAGMAS` and
`ctx.access_log.close()`, which this build removes, so it no longer runs. It measured the access
log's own connection, which is the design this build replaces, it supports no decision here, and
`experiments/` is outside the sweep.

VERDICT: APPROVED

## Round 9 — 2026-12-01

**Summary judgment.** Round 8's two nitpicks are closed in the tree as suggested, and neither edit
changes what any of the five tests asserts. I read the build again from the code, without leaning on
the earlier rounds' conclusions, against the brief's items 1–8, each invariant bullet and done-when
1–4, and found no defect, no place where code and design disagree, and nothing left unmet. I have no
findings, so I would ship this as it stands.

Basis: the regenerated diff outside the brief's own hunk and the three `hook_concurrency` harnesses'
bodies — every `zikaron/` hunk, `architecture.md`, `retrieval.md`, `schema.md`, `write-policy.md`,
`coding-standards.md`, `README.md`, `FINDINGS.md`, the archive's rows, the margin harness and its
site hook, the margin note's §"M44" and the test and fixture hunks; `event_writer.py`,
`transactions.py`, `holders.py`, `pool.py`, `deadline.py`, `tests/test_event_writer.py`,
`tests/test_service_read_contention.py`, `tests/test_service_surface_deadline.py`,
`tests/test_service_write_contention.py` and `tests/contention_fixtures.py` whole, and `server.py`,
`dispatch.py`, `context.py`, `main.py` and `tests/test_access_log.py` in the parts the build
touches, as they stand in the worktree; the brief; `research/hook-concurrency-2026-11-30.md` §6–§7;
`coding-standards.md` §4. **I ran nothing** — this agent has no shell — so the gate, the coverage
figure and the three runs under the stall plugin are taken as reported.

Round 8, by finding. **1** closed: each of the four sites has `await ctx.events.flushed()` after
`_seeded`, and nothing awaits between it and `hold()` — at `test_service_read_contention.py:119–122`
the one statement between them is a `monkeypatch.setattr`. Every `ExternalWriter.hold()` under
`tests/` now follows a `flushed()`, or an `open_context` with no dispatched call before it, so the
rule at `coding-standards.md:228–232` holds with no exception to state. At
`test_event_writer.py:251` the push's item is now alone in the batch that waits for the lock, so the
brief's "while its batch waits for the lock" is held through a request, under a caller's deadline,
with the rows read afterwards. **2** closed: the budget is 60 s ahead of `open_context` and the
deadline `_deadline_in(30)`, inside the bounds check; the read is refused at once and `_seeded`'s
row meets a free lock, so nothing in the test waits on the raised budget; the docstring says why it
is raised.

What I checked that the earlier rounds do not record, each without a finding:

- **Who reads each exception set on an item's future.** For the claim's own withdrawal,
  `_settle_failed` and `_refuse_queued`, with the requester still waiting, timed out in the same
  loop iteration in either order of the shield's callback and the timer, or cancelled: by my reading
  of CPython's `asyncio`, each is read by the requester, by `shield`'s inner callback once the outer
  is cancelled, by the task's wake-up before a pending cancellation replaces it, or by `_consume`.
  None is left for the collector to report.
- **A recorded read's failures end to end, against §Errors.** A lease wait that expires leaves the
  handler as `LockWaitExpired` and is answered by `_refusal` under the wire method name; contention
  inside the read is `store_busy` under the bare verb; a batch that fails for a reason that is not
  contention reaches `_run_handler` as the driver's own exception, which logs it and answers
  `internal_error`. Each is what `architecture.md` says of it.
- **Tests that write the store or take its lock from the loop thread after a call through the
  seam.** The two `registry.delete` sites in `test_service_knowledge_management.py` follow handlers
  called directly, which post no row; the raw `sqlite3` connections elsewhere under `tests/` are in
  tests with no service in the process, or read a store another process serves.
- **Done-when 2 and 3, bar by bar.** The note's §7 has a figure for each bar of 2: no error and no
  late push, 300 of 300 `surface_call` and `memory_surface` `call` rows, 1.74× against 1.5×, a p50 at
  concurrency 1 below the shipped one, the mid-burst `memory_remember` answered on both arms with
  its latency on each, and the six-level run beside them. The margin note has both runs of 3, each
  with checkpointing batches, the largest path at 264.4 ms under the constant, whether that path's
  batch checkpointed, both shares, and the operator's decision past the 100 ms line.
- **Done-when 4, by meaning.** The retitled section's old title is cited nowhere in `design/`,
  `zikaron/` or `tests/`; a read's retry, a read that writes its own events, an own transaction or
  connection for the access log, and a late push's rollback are each gone outside the earlier
  briefs; and `ownership.PREDECESSOR_WAIT_SECONDS`' new value contradicts nothing, since the design
  gives the wait no figure.

### Findings

None.

Considered and not raised, so that neither is taken for a gap.

- `tests/test_event_writer.py:701–703`, in `test_a_connection_the_primitive_closed_ends_the_task`: a
  deadline 50 ms ahead is made and handed to `write`, which must find it not yet passed, or the item
  never queues and the wait for five queued items runs to its watchdog. That is a ceiling in §4's
  sense. Between the two there is no `await`, only a row's build, so it takes a stall of 50 ms that
  begins inside some tens of microseconds, and the result would be a red run and never a wrong
  green. The same deadline at `:560` answers `deadline_passed` whichever side of it the call starts.
  Weighed as the brief asks, likelihood against the fix's cost, nothing is asked.
- `README.md:1039–1041` says the event table is kept in the database "because those rows must
  commit alongside the change they describe". That is still the reason for a write's rows, and a
  read describes no change, so items 1–7 do not contradict it.

Outside the findings. This round's test edits have run on 3.12 alone, under `check.sh`; the pull
request's CI is their first run on 3.13 and 3.14, which `CLAUDE.md` accepts as the matrix.
`FINDINGS.md` and the archive's References row say the build is reviewed to APPROVED, which this
round leaves true, and done-when 5 is met for the build.

VERDICT: APPROVED
