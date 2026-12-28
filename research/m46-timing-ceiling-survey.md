# The suite's wall-clock ceilings, classified for M46 (2026-12-27)

A read-only survey of the tree at `ea5cf4a` (PR #52's branch), made by an `Explore` agent and
checked by memory-researcher where the brief leans on it. **What started it**: PR #51's macOS job
failed `tests/test_loop_lateness.py`'s thread-meter test because two threads of one process were
descheduled unequally on a loaded runner — 0.18 s counted by one, 0.03 s by the other — so a
ceiling that subtracts a lateness meter on one thread from elapsed time measured around a wait on
another is not sound. `experiments/stall_plugin.py` holds the GIL, so it stalls every thread alike
and cannot reproduce that.

**Codes in the last column**: **(a)** inject a clock, deadline or budget the product already
accepts; **(b)** assert an ordering, event, counter or structure instead of time; **(c)** needs a
new clock seam in the product; **(d)** only real time will do.

`grep -rn 'lateness\.seconds' tests/` gives 24 hits outside `test_loop_lateness.py`: one is
`loop_lateness.py`'s docstring and four are continuation lines, which leaves **19 metered
ceilings in 13 files** (A). B and C are ceilings with no meter.

**Meter against where the wait runs.** In five rows they differ in thread or process: A1, A9 and
A18 are the flake's shape (`thread_lateness` on its own thread, the wait on the test's main
thread); A4 (a subprocess on a daemon thread) and A19 (another process) use the loop meter for a
wait elsewhere. In the other loop-meter rows the elapsed time still includes round trips to
`aiosqlite` worker threads or `to_thread` embeds, which can be descheduled apart from the loop, so
the same gap exists there, smaller.

## A. Ceilings corrected by a meter (19)

| # | test : line | claim | bound | meter / where the wait runs | product code | convertible |
|---|---|---|---|---|---|---|
| A1 | `test_service_lifecycle.py::test_a_child_still_alive_at_the_deadline_ends_the_poll_as_a_plain_connection_error` :205 | a start-if-absent poll whose child neither answers nor exits ends at its deadline with a plain `ConnectionError` | 2.0 s; `lifecycle._HEALTH_POLL_DEADLINE_SECONDS` patched to 0.3 (real 10 s) | thread; `time.sleep(0.05)` and instant ENOENT connects on the main thread | `service/lifecycle.py` `_poll_until_reachable` :510, deadline :528-529, sleep :545 | (c) a `deadline=` parameter, as `hook/connect.py:345`'s twin has; or (b) a watchdog of ≥ 5 s, since the real deadline is 10 s |
| A2 | `test_event_writer.py::test_close_gives_what_is_queued_one_budget_however_many_batches_it_takes` :769 | `close()` ends the in-flight batch and the one behind it within one budget of the call | 1.5 × 400 ms; `ddl.BUSY_TIMEOUT_MS` via `patch_budget` | loop; `asyncio.sleep` between `BEGIN IMMEDIATE` tries, each a round trip to the writer's `aiosqlite` thread | `service/event_writer.py` `close` :199 (:208), `_commit` :226 (:247); `transactions.py` `_begin_immediate_by_polling` :171; `deadline.py:55` | (b) the `event_batches` spy (`contention_fixtures.py:141`) sees `**options`: assert the batch begun after close got `writer._closing`; "ends at that instant" needs (c) |
| A3 | `test_knowledge_source_hash.py::TestTheBudget::test_a_check_that_blocks_past_the_budget_is_abandoned_and_the_loop_stays_free` :335 | a check blocked in the kernel is abandoned at the budget, `UNVERIFIABLE` | 2 s against `HashBudget(1.0)` | loop timer `asyncio.timeout(budget.remaining())`; the blocked work on daemon thread `zikaron-source-hash` | `core/knowledge/source_hash.py` `_on_a_daemon_thread` :99 (:133), `HashBudget.remaining` :81-92 | (a) `hash_sources(budget=)` takes a `HashBudget` subclass whose `remaining()` is 0, as `_SpentByTheCheck` (:348) does; release the hung check after the answer |
| A4 | `test_knowledge_source_hash.py::TestAGitThatMisbehaves::test_one_that_succeeds_printing_fewer_ids_than_paths_leaves_the_rest_unverifiable` :444 | a git that exits 0 printing fewer ids than paths is not run again | 1 s; a re-running loop would spin to `LINK_HASH_TIMEOUT_SECONDS` (5 s) | loop meter; the subprocess runs from a daemon thread | `source_hash.py` `_through_git` :203 (:213, ~:225) | (b) count git runs (the fake git appends a line, or wrap `_git_hash` as :353-357 does), expect 1 |
| A5 | `test_service_writer.py::test_a_task_that_asks_again_for_a_transaction_it_holds_fails_at_once` :65 | a nested transaction raises `NestedTransactionError` at once rather than waiting out the budget | 0.5 s against 5 s | loop; a faulty version waits on `asyncio.timeout` around `asyncio.Lock.acquire` | `core/store/holders.py` `ConnectionHolder.acquire` :80 (owner check before the timeout at :96) | (a) give the inner `in_one_transaction(deadline=)` a `Deadline` that never passes, so a waiting version hangs into the watchdog; a waiting version already ends `LockWaitExpired`, which `pytest.raises` rejects |
| A6 | `test_service_writer.py::test_the_wait_for_the_write_lock_ends_at_the_deadline` :156 | polling for the write lock stops at the given deadline, under 0.25 budget after it | 0.25 × 1000 ms | loop; each `BEGIN` on the writer's `aiosqlite` thread | `transactions.py` `_begin_immediate_by_polling` :171 (:188, :192); `deadline.py:71/:75` | (a) the test passes `deadline=`; a `Deadline` subclass whose `passed()` turns true after N refusals (as `_EarlyTimer`, `test_event_writer.py:323`) counts attempts after it; the elapsed form needs (c) |
| A7 | `test_service_writer.py::test_a_write_lock_freed_during_the_wait_is_taken` :176 | a lock freed mid-wait is taken within a few polls, under 0.1 s late | 0.1 s = 4 × `_LONGEST_POLL_SECONDS` (`transactions.py:169`) | loop; the release is `call_later(0.3)` (`contention_fixtures.py:60`), a raw ROLLBACK on the loop thread | `transactions.py` :168-169, :192 | (b) release on an event after the k-th refused `BEGIN` and count attempts to success, or record `sleep`'s arguments (≤ 0.025) |
| A8 | `test_service_writer.py::test_the_wait_for_the_writers_lock_ends_at_the_budget` :212 | a writer behind another request's long transaction answers `store_busy` at its budget | 1.4 × 400 ms | loop, the meter's own thread (an `asyncio.timeout`) | `holders.py:96`; budget from `service/methods.py:38` → `deadline.py:55` | (b) for "refused rather than waiting": the holder ends only after the answer, so a waiting version deadlocks into the watchdog; "at its budget" needs (c) |
| A9 | `test_hook_connect_edge_cases.py::test_a_health_answer_arriving_in_pieces_cannot_outrun_its_timeout` :99 | `_health` bounds the whole exchange, re-arming before each read, so a byte-at-a-time peer cannot hold it | 2 × `connect._CONNECT_TIMEOUT_SECONDS` (patched 0.3) | thread; a socket `recv` on the main thread, the dribbling peer a third thread | `hook/connect.py` `_health` :424 (:442, :443/:447); `hook/rpc.py` `time_out_at` :189 (:198, `settimeout` :201) | (c) a clock seam in `rpc.time_out_at`/`_health`, advanced by the peer per byte; partly (b): `sock` is a parameter, so a socket double can record shrinking `settimeout` values |
| A10 | `test_knowledge_counters.py::TestRecordingASearch::test_a_held_writer_lock_abandons_the_write_rather_than_waiting` :218 | `record_search` under a held lock returns False at once | `ddl.BUSY_TIMEOUT_MS / 5000` = 1.0 s | loop meter; a faulty version waits in SQLite's C busy handler on the corpus connection's `aiosqlite` thread | `core/knowledge/counters.py` `record_search` :214 (busy_timeout 0 at :246, restored :254) | (b) give the caller's connection a huge busy_timeout and hold the lock until the call returns, so a version that does not drop it hangs into the watchdog; or read `PRAGMA busy_timeout` in a spy |
| A11 | `test_knowledge_registry.py::TestWhatEnsuringTheTableCosts::test_a_registry_read_on_a_read_connection_takes_no_write_lock` :260 | a registry read on a deferred reader takes no write lock | 1.0 s | loop meter; a faulty version waits in the C busy handler on the reader's thread (`store/ddl.py:27`, 5000) | `core/knowledge/registry.py` `lookup_all` :180 → `_table_exists` :131 | (b) open the reader at `busy_timeout = 0`: any write-lock request fails at once with SQLITE_BUSY, so the claim is "raises nothing" |
| A12 | `test_service_read_contention.py::test_a_read_whose_hold_outlasts_its_bound_answers_store_busy_and_records_nothing` :101 | a search whose rows wait at a held lock is withdrawn at its own bound | 1.3 × 400 ms | loop timer in `EventWriter.write`; elapsed also covers a `to_thread` embed and a pool read | `event_writer.py` `write` :122 (:142); `core/retrieval/reads.py` `_after_the_embed` :192-200 | (c) the request builds its own budget (`reads.py:200`); the withdrawal itself is already event-based |
| A13 | `test_service_read_contention.py::test_a_reads_lease_wait_and_lock_wait_share_one_bound` :173 | a read's lease wait and its rows' lock wait share one budget | 1.25 × 500 ms; timers set before the request | loop timers: the pool's `Condition.wait` under `asyncio.timeout`, then the writer's | `reads.py` :253/:263 → `_read` :219 (:222); `pool.py` `_take` :66 (:73, :77); `event_writer.py:142` | (b) a spy asserting the same `Deadline` object reaches `ReadPool.lease` and `EventWriter.write` |
| A14 | `test_service_read_contention.py::test_a_read_at_an_exhausted_pool_answers_store_busy_at_its_budget` :202 | with every lease taken, a search answers `store_busy` at its budget | 1.5 × 300 ms | loop timer in `_take` | `pool.py` `_take` :66-80; `reads.py:200` | (b) for "refused rather than waiting": the pins release only after the answer, plus a watchdog; "at budget" needs (c) |
| A15 | `test_access_log.py::test_a_knowledge_list_under_a_held_lock_answers_at_once_and_its_row_lands_after` :566 | a `knowledge_list` does not wait for a held write lock; its `call` row is posted, not awaited | `_NO_WAIT_BOUND_SECONDS` = 1.0 s | loop meter; a faulty version waits in the writer's poll | `service/access_log.py` `record` :41; `event_writer.py` `post` :155 | (b) the lock is held until after the answer; make `patch_budget` huge so an awaiting version hangs into the watchdog; already asserted structurally at :533 |
| A16 | `test_service_surface_deadline.py::test_a_writers_hold_past_the_deadline_answers_deadline_passed_and_commits_nothing` :123 | a surface's rows are withdrawn at the caller's deadline less the margin, not at the deadline | 0.45 s; `DEADLINE_MARGIN_MS` patched to 300 | loop timer in `EventWriter.write` | `service/dispatch.py` :176-199; `deadline.py` `from_caller` :58-67 | (a) `deadline_at_ms` is a request parameter: a deadline less than one margin ahead answers `deadline_passed` without waiting; plus (b) a spy on `from_caller`'s arguments |
| A17 | `test_knowledge_lock_race.py::test_a_build_arriving_during_the_winners_index_phase_is_refused_at_once` :115 | a build arriving while the winner holds `BEGIN IMMEDIATE` is refused by the fast read | 0.5 s against the corpus busy_timeout of 5 s | loop meter; a faulty version waits in the C busy handler | `core/knowledge/scan.py` `_begin` :157 (:192 before :208) | (b) the winner holds until after the answer; a waiting version ends `database is locked`, which `pytest.raises(IndexerBusyError)` rejects; to make it hang, patch `knowledge.ddl.PRAGMAS` (built at import) |
| A18 | `test_hook_rpc.py::test_an_answer_arriving_in_pieces_cannot_outrun_the_deadline` :297 | `surface_once` re-arms from `deadline.by` before each read, so a 3 s dribble cannot hold it past 0.3 s | 2.0 s | thread; a `recv` on the main thread, the peer a third thread | `hook/rpc.py` `_exchange` :123, `time_out_at` :189 (:198) | (c) `HookDeadline.by` is a parameter but `time_out_at` reads `time.monotonic()` itself; a socket double gives partial (b) |
| A19 | `test_mcp_connection_integration.py::test_a_request_waiting_out_real_store_contention_still_succeeds` :219 | an MCP write held up ~2 s by a real lock succeeds, not waiting out the 5 s budget | `hold_seconds + 2.0` = 4.0 s | loop meter on the test's loop; the wait is in the service subprocess and a `to_thread` socket read | `mcp/connection.py` `request` :262 (:339, `REQUEST_TIMEOUT_SECONDS` :68) | (b) the premise is the lower bound (`elapsed > 1.0`) plus success; a version that waits the budget still succeeds once the lock frees, so the ceiling's catch is unclear; release on an event or drop it |

## B. Ceilings with no meter, under 5 s

| # | test : line | claim | bound | where the wait runs | product | convertible |
|---|---|---|---|---|---|---|
| B1 | `test_service_writer.py::test_a_writers_whole_wait_is_one_budget_whichever_side_refuses_it` :129 | a writer's connection-lock wait and its poll share one budget | `second - first <= 0.5 × 500 ms`, two measurements' difference | loop (`holders.py:96`, `transactions.py:192`) | `transactions.py` `in_one_transaction` :228-233 | (b) spy `acquire` and `_begin_immediate_by_polling`, assert the same `Deadline` |
| B2 | `test_knowledge_source_hash.py` (A3's test) :336 `ticks > 5` | the loop keeps serving while the check is blocked | ≥ 6 turns of 0.01 s in ~1 s: a ceiling on the loop's blockage | loop | as A3 | (b) the hung check waits on an Event a task on the loop sets |
| B3 | `test_hook_push.py::test_a_late_push_to_a_service_it_found_absent_is_starting_and_raises_no_alarm[sent]` :719 | a sent-but-unanswered cold push logs `starting unanswered` | implicit: detect, connect and envelope within `_COLD_START_DEADLINE_SECONDS` (patched 0.3) | main thread and a fake-service thread | `hook/push.py` `run` :81 (:95, :131); `rpc.py` `_exchange` (~:161-164), `time_out_at` :198 | (c), or today: freeze `time.monotonic` as the file already does (:627, :828) |
| B4 | `test_hook_push.py::test_the_same_lateness_from_a_running_service_keeps_its_kind_and_the_alarm[sent]` :740 | the same, for a running service | `_DEADLINE_SECONDS` patched to 0.3 | as B3 | as B3, plus `connect._health` :442 | as B3 |
| B5 | `test_hook_push.py::test_a_running_service_still_loading_its_model_is_a_start_only_while_young[young\|stalled]` :864 | a still-loading service is a start only while young | 0.5 s / 0.2 s (:855-856) | as B3 | as B3 | as B3 |
| B6 | `test_service_context.py::test_a_request_is_described_by_method_session_and_age` :44 | `describe()` reports the request's age | implicit: under `.1f`, `startswith("…age=42.")` needs < ~0.95 s between `begin_request` and `describe()` | same thread | `service/context.py` `InFlightRequest.age` :49-51, `describe` :53-56 | (c) `now=` on `age`/`describe` |
| B7 | `test_consolidation_snapshot_planning.py::test_next_group_takes_no_write_lock_while_the_model_loads` :237 | the probe ran while the model was still loading | implicit: `sleep(0.05)` plus `memory_fetch` within the loader's 1.2 s | the loader's thread; the probe on the loop | test-only `BackgroundLoadedEncoder` | (b) block the load on an Event released after the probe answers |
| B8 | `test_knowledge_linked_search.py::TestOneBudgetForTheWholeSearch::test_a_source_that_blocks_spends_the_budget_for_the_corpora_after_it` :274 | another request is answered while the check is blocked | two timers' order: a request after `sleep(0.1)` must beat a 1.0 s budget | loop timer; the check on a daemon thread | `source_hash.py` `HashBudget` (patched to 1.0 at :242); `core/knowledge/groups.py:478` builds `HashBudget()` | (b) the check waits for an Event the other request sets on being answered; (a) at `search.Links(budget=)` |

## C. Verdicts with a ceiling of exactly 5 s

- **C1** `test_knowledge_linked_search.py:273`, `searched_for < 5` (the check blocked 10 s, the budget
  1 s): as A3 and B8.
- **C2** `test_knowledge_source_hash.py::TestTheBudget::test_a_git_that_hangs_is_given_up_on_at_the_budget`
  :412, `0.25 < elapsed < 5`: (a) a `HashBudget` subclass and a fake git that blocks until released.
- **C3** `test_knowledge_build_log.py::TestWhatTheRowMayNotCost::test_a_row_attempted_under_a_held_lock_lands_once_the_lock_releases`
  :495, `< ddl.BUSY_TIMEOUT_MS/1000` around the whole `asyncio.run`: (b) redundant — a give-up drops
  the row, which `(row,) = _rows(...)` already catches.
- **C4** `test_service_lifecycle_integration.py::test_a_spawn_that_fails_ends_start_if_absent_at_once`
  :877, `< 5.0` against the real 10 s: (b) redundant — expiry raises a plain `ConnectionError`
  (`lifecycle.py:546`), which `pytest.raises(StartFailedError)` rejects.
- **C5** `test_service_ownership.py::test_a_holder_still_here_renews_its_stamp` :104, `time.time() -
  mtime < 5.0`: (b) compare against a reading taken before `still_here()`, a lower bound.
- At 5 s and noted only: `test_hook_push.py`'s `[refused]` cases (deadline 5.0);
  `test_hook_connect_integration.py:130`; `test_hook_connect_edge_cases.py:168/:275`.

## Considered and excluded

- **Checks that something did not happen**, which a stall can only pass:
  `test_knowledge_source_hash.py:372`, `test_indexing_writes.py:659-660`,
  `test_service_write_contention.py:75/:155`, `test_service_encoder_failure_stop.py:122`,
  `test_service_lifecycle.py:125-126`.
- **`test_event_writer.py:721/:723-725`'s `wait_for(…, 1.0)`**: on 3.12 `wait_for` awaits the
  coroutine in place, and once the task has ended `flushed()` and `write()` return without
  suspending, so the timer cannot fire first.
- **`test_mcp_connection_cancellation.py:217-222`**: the socket is closed before the cancelled
  `await task` returns (`mcp/connection.py:483-500`).
- **`test_service_diagnostics.py:141-144`**: the signal's self-pipe event is handled before the 0.05 s
  timer; unclear only if the signal reaches another thread.
- **Ceilings of 5 s or more**: `test_hook_connect_integration.py:152` (30 s),
  `test_service_context.py:53/:56/:68`, `test_service_dispatch.py:73` (60 s), `test_clock.py:88/:94/:103`,
  `test_service_diagnostics.py:104-114` (30 s), `test_hook_connect_edge_cases.py:221` (55 s),
  `test_hook_connect_real_service_integration.py:195` (15 s).
- **Two-timer orders that are not ceilings**: `test_event_writer.py:559-569` (a 0.05 s deadline
  against a 0.2 s batch budget; likely safe, unclear); `test_knowledge_cli.py:1445-1482` (passes
  either way, so can only become vacuous); `test_service_ownership.py:46-53` (0.2 s against 15 s).

## Where `zikaron/` reads time for a deadline, budget or timeout

- `core/store/deadline.py`: `now_ms` `time.time()` :34; `Deadline.budget` :55, `from_caller` :67,
  `remaining` :71, `passed` :75, all `time.monotonic()`. `Deadline` is a parameter of
  `in_one_transaction(deadline=)`, `ConnectionHolder.acquire`, `ReadPool.lease`/`_take` and
  `EventWriter.write`, and tests subclass it; it reads its own clock.
- `core/store/holders.py:96`, `pool.py:73-77`, `transactions.py:168-192, 228`: waits that take a
  `Deadline`.
- `core/store/ddl.py:20, 27, 36, 55`, `core/knowledge/ddl.py:19, 37`, `core/knowledge/counters.py:246,
  254`: SQLite's busy timeouts, constants or pragmas.
- `core/knowledge/source_hash.py`: `HashBudget.remaining` :88-92, a parameter of `hash_sources(budget=)`
  and `search.Links(budget=)`; `asyncio.timeout` :133; `subprocess.run(timeout=)` :167-171;
  `groups.py:478` and `code_knowledge/survey.py:115` build `HashBudget()` themselves.
- `core/knowledge/git.py`: subprocess timeouts, constants.
- `core/retrieval/reads.py:77, 188, 200`; `core/consolidation/planning.py:111`; `service/methods.py:38`:
  `Deadline.budget()`.
- `service/dispatch.py:137` (uptime), `:187, :192, :199` (budget, bounds check, `from_caller`).
- `service/event_writer.py:128-131, 142, 208, 247`.
- `service/context.py`: `age` :51, `last_activity` :82/:95, `idle_for` :99, `assembled_at`
  `default_factory=time.monotonic` :143 (injectable).
- `service/lifecycle.py`: constants :37, :42-44; `_poll_until_reachable` :528-529, :545 (no
  deadline parameter).
- `service/ownership.py:34, 36, 78, 100-108`; `service/server.py:56, 456-472, 508-519`.
- `service/dispatch_knowledge.py:291`, `dispatch_reminder.py:66-72`: pass `now=` into
  `ServiceReminders`, injectable.
- `hook/connect.py`: `_lock_by(deadline=)` :250/:265 and `_poll_until_reachable(deadline=)` :345/:384
  take an instant but read `time.monotonic()` themselves; `settimeout` :308; `time.time()` :408;
  `_health` :442 (no parameter).
- `hook/rpc.py`: `HookDeadline.after(seconds, now=)` :60-62 (injectable); `time_out_at` :189-201
  (not).
- `hook/push.py:95, 131`; `hook/reminder.py:39, 128`; `hook/instruction_push.py:48, 155` and
  `sweep(now=)` :81/:99 (injectable).
- `mcp/connection.py:68, 269, 339, 508`; `mcp/consolidator.py`; `knowledge/main.py`;
  `install/harness.py`: timeouts as parameters or constants.

## Fake clocks and time patching already in `tests/`

- `time.monotonic`/`time.time` patched: `test_hook_push.py:574-583` (stepping), :626-627, :665-666,
  :828-829 (frozen).
- `asyncio.timeout` fired by hand: `test_event_writer.py:299-316` (`timer.reschedule(loop.time())`).
- Fake deadlines and budgets: `_EarlyTimer(Deadline)` `test_event_writer.py:323`;
  `_SpentByTheCheck(HashBudget)` `test_knowledge_source_hash.py:348`; already-past deadlines at
  `test_store_pool.py:23-24`, `test_event_writer.py:353`, `test_hook_rpc.py:316`,
  `test_hook_connect_edge_cases.py:195`; a one-hour deadline fired by hand, `test_event_writer.py:287`.
- The meters' `clock=` (PR #52), with `_StoppedClock` in `test_loop_lateness.py`.
- Aging by editing readings: `test_service_context.py`, `test_service_lifecycle.py:406`,
  `test_service_server.py:662-680`, `test_service_diagnostics.py:53, 112`, `test_service_dispatch.py:67`;
  `os.utime` on lock files at `test_hook_connect_edge_cases.py:190-191` and
  `test_service_ownership.py:101-102`.
- Injected `now=`: `test_hook_instruction_markers.py`, `test_service_reminder.py:271-292`,
  `test_signals_*.py`.

## What converts the most for the least change

**Most rows need no product change**: A3-A5, A7, A10, A11, A13, A15-A17, B1, B2, B7, B8 and C1-C5
convert to (a) or (b) with what exists — a `Deadline` or `HashBudget` subclass, `deadline_at_ms`,
the busy timeout of a connection the test owns, holds the test already releases after the answer
with the budget made huge so a faulty wait becomes a hang the watchdog catches, and spies that the
same `Deadline` reaches every wait. **Nothing is strictly (d)**: the C busy-handler rows (A10,
A11, A17) claim a wait does *not* happen, which the test's own connection's busy timeout settles;
A19's wait is in another process and is better rewritten around the release event.

The one seam with broad reach is `Deadline`'s clock (`deadline.py:55/:67/:71/:75`): read from the
running loop, which on the default loop is `time.monotonic()`, it would agree with `asyncio.timeout`
and `asyncio.sleep`, and a test loop with a hand-stepped clock would make the "ends at its budget"
halves exact (A2, A6, A8, A12, A14) — at the cost of a test loop that must not advance time while an
`aiosqlite` or `to_thread` result is pending. Second, a hook-side clock in `hook/rpc.py:198`,
`connect.py:442` and `push.py:95/:131`, for A9, A18 and B3-B5 (B3-B5 convert today by the file's own
frozen `time.monotonic`). Single-row seams: `deadline=` on `lifecycle._poll_until_reachable` (A1),
`now=` on `InFlightRequest.age`/`describe` (B6).
