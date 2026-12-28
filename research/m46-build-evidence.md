# M46 build evidence (2026-12-27)

The build's working record for `design/build-plan.md` §M46: each row's conversion, its mutation and
result, the stall and pinned-core runs, and the suite's run time. Row ids are
`research/m46-timing-ceiling-survey.md`'s.

**Baseline**, before any change (the 20 affected files, `--no-cov`): 362 tests in 38–41 s wall,
29–32 s CPU, `load1` ~3.

**The guard**, `tests/test_no_elapsed_time_ceilings.py`, flags 21 sites on the unconverted tree —
the 19 metered rows, C3 (`test_knowledge_build_log.py:495`) and `test_loop_lateness.py:78` — the
brief's measurement. On the converted tree it flags none; **run with its exemption off** (its
`is_ceiling` returning before the watchdog test), it finds the six watchdogs and nothing else:
`test_hook_connect_integration.py:152`, `test_knowledge_cli_integration.py:263`,
`test_knowledge_linked_search.py:277` (C1), `test_knowledge_source_hash.py:417` (C2),
`test_service_lifecycle_integration.py:877` (C4) and `test_service_ownership.py:108` (C5, at its
300 s). The same six after the predicate learned to bind in source order, to judge every
comparison inside an `assert`, to refuse a reading's name as a number, and to take a number's name
from the module or the function judged alone.

## Rows

Mutations are applied in memory by `experiments/m46_mutations.py`: one function's source is edited
and compiled at session start, and the result replaces the original function's `__code__`, so a
method table or a name another module imported runs it too; no file changes. Two earlier forms of
the plugin missed — a copy of the module's namespace, which a test's own monkeypatch then did not
reach, and a replaced module attribute, which a table holding the function by reference did not
see — and every result below is from the form described. Each row's test runs alone, mutated and
then clean.

| row | file | conversion | mutation | result |
|---|---|---|---|---|
| A1 | `test_service_lifecycle.py` | `lifecycle`'s `time` a `SteppedClock(limit=1.0)` (`tests/clock_doubles.py`), deadline 1.0, interval 0.25; verdict a plain `ConnectionError` after exactly 4 polls | `A1-poll-ignores-deadline` | red: the clock refuses 1.25 s |
| A9 | `test_hook_connect_edge_cases.py` | `connect`'s and `rpc`'s `time` one `SteppedClock(limit=1.0)`; a `DribblingSocket` whose every byte takes 0.25 s; verdicts the timeouts `[1.0, 1.0, 0.75, 0.5, 0.25]` and 4 reads | `A9-health-armed-once` | red: the clock refuses 1.25 s |
| A18 | `test_hook_rpc.py` | as A9, on `surface_once` | `A18-exchange-armed-once` | red: the clock refuses 1.25 s |
| A19 | `test_mcp_connection_integration.py` | the ceiling deleted; the lock held from before the request and released 1.5 s after the request starts; the lower bound and the success stay | `A19-connect-timeout-kept`: the request's socket timeout set to the connect phase's 1 s. **Removing the reset alone stayed green** — `_connected_socket` resets it too | red: `AmbiguousMutationError` |
| A2 | `test_event_writer.py` | budget past the watchdog, the lock released only after `close()` has run to its first `await` (started as a task and given one turn), so the in-flight batch cannot end first and nothing has to expire; the bracket on `writer._closing.at` between a reading before the call and one after that turn; the batch behind's `acquire` deadline `is` the stamp; the in-flight batch's is no later than it | `A2-late-closing-stamp`; `A2-fresh-deadline-behind` | red: the bracket's upper half; red: `Deadline(…) is Deadline(…)`. One clean run of 46 read `1 passed in 16.00s` on pytest's session line, which includes collection and the fixtures' setup and teardown; which phase took the time was not recorded, and it did not recur in 40 more runs, 5 under stalls, or the stall and pinned-core runs below, which record each test's durations |
| — | `test_event_writer.py` | the two `wait_for(…, 1.0)` raised to the watchdog | — | — |
| A3, B2 | `test_knowledge_source_hash.py` | `_OpenThenSpent` budget (open at the entry reading, spent at the timeout's); the hung check released only after the answer, its wait 20 s; verdicts `UNVERIFIABLE`, answered while the check's thread had not returned, and the check's wait ended by release; the ticker gone | `A3-check-on-the-loop`: `_run()` in place of the thread | red at the watchdog, after the check's 20 s |
| A4 | `test_knowledge_source_hash.py` | the fake git appends a line per run; verdict exactly one run | `A4-git-run-again` | red: many runs (5.3 s, to the budget) |
| B7 | `test_consolidation_snapshot_planning.py` | the load waits for the probe's answer (20 s at most); the probe runs once the serve is seen waiting on the load, through `_WatchedLoad`'s `failure()`/`_resolved()`. **A first version keyed the probe on the load's start and its mutation was green**: `BackgroundLoadedEncoder` starts loading at construction, so the probe could run before the serve did | `B7-serve-embeds-cold`: the wait for the load removed | first version green; as built red 2/2 at the watchdog, after the load's 20 s |
| B8, C1 | `test_knowledge_linked_search.py` | the second check waits for a release set only after the search answers (20 s at most); the search's one-second budget starts at the corpus that blocks (`HashBudget` and `hash_sources` substituted on the module, which `search` and `groups` read them through), so corpus `a`'s check and git run sit under a budget past the watchdog and nothing but the abandonment is inside the real second; the other request made once the check is seen blocked, under the watchdog; verdicts: answered before the check's wait ended, and that wait ended by release; C1's 5 s watchdog stays | `A3-check-on-the-loop`; `B8-budget-per-corpus` | red at the watchdog, after the check's 20 s; red: `c` reads `fresh`. Its file alone after the change: 15 of 15 stall runs, 3 of 3 pinned-core runs |
| C2 | `test_knowledge_source_hash.py` | stays a watchdog; its comment no longer speaks of lateness | — | — |
| A5 | `test_service_writer.py` | budget past the watchdog; the nested call under `asyncio.timeout(WATCHDOG_SECONDS)` | `A5-waits-on-itself`: the owner check removed | red at the watchdog (`TimeoutError`, 10.3 s) |
| A6 | `test_service_writer.py` | refusals counted through `is_contention`; `_PassesAfterRefusals` has passed once 4 are counted; verdict exactly 4 refusals | `A6-poll-ignores-deadline`; `A6-deadline-honoured-late` (the deadline honored only once the pause is at its longest) | red at the watchdog (10.2 s); red: 6 refusals |
| A7 | `test_service_writer.py` | lock released at the 8th refused `BEGIN` (counted through `is_contention`); `transactions.asyncio` replaced by a recorder; verdicts 8 refusals, 8 pauses, each ≤ 0.025 | `A7-longer-pause`: the cap doubled | red: `assert 0.05 <= 0.025` |
| A8 | `test_service_writer.py` | budget 400 ms kept; the bracket on the `acquire` deadline | `A8-stacked-budget`: every budget two budgets | red: the bracket's upper half |
| A10 | `test_knowledge_counters.py` | the connection's `busy_timeout` and the restored `ddl.BUSY_TIMEOUT_MS` set to 20 s; `record_search` under `wait_for(…, WATCHDOG_SECONDS)`; verdict `False` and counters unchanged | `A10-keeps-its-timeout`: the drop to 0 removed | red at the watchdog; the run takes 20.2 s, the cancelled wait finishing SQLite's busy wait as the brief says |
| A11 | `test_knowledge_registry.py` | the reader at `busy_timeout = 0`; verdict: the read raises nothing | `A11-read-takes-write-lock`: `immediate=True` | red: `database is locked` |
| A12 | `test_service_read_contention.py` | budget 400 ms kept, lock held past the answer, the call under the watchdog; the bracket on the rows' `write` deadline | `A12-stacked-row-deadline`: rows handed a budget more than the read | red: the bracket's upper half |
| A13 | `test_service_read_contention.py` | budget past the watchdog; pins released when the `lease` wait is seen, the lock when the `write` is; answers a result; the `lease` deadline `is` the `write` deadline | `A13-fresh-row-deadline` | red: `Deadline(…) is Deadline(…)` |
| A14 | `test_service_read_contention.py` | budget 300 ms kept, pins released after the answer, the call under the watchdog; the bracket on the `lease` deadline | `A14-lease-ignores-deadline`; `A8-stacked-budget`, for the bracket | red at the watchdog (10.4 s); red: the bracket's upper half |
| A15 | `test_access_log.py` | budget past the watchdog, lock held past the answer, the call under `asyncio.timeout(WATCHDOG_SECONDS)`; `_NO_WAIT_BOUND_SECONDS` gone | `A15-call-waits-for-its-row`: the call awaits `events.flushed()` | red at the watchdog (10.2 s) |
| A16 | `test_service_surface_deadline.py` | renamed `…_a_deadline_inside_the_margin_answers_deadline_passed_before_the_model_is_asked`; no held lock; margin 60 s, deadline 30 s ahead, budget 60 s; verdict `deadline_passed`, no embed, no rows | `A16-margin-ignored`: `margin_ms=0` | red: answers a result |
| A17 | `test_knowledge_lock_race.py` | the ceiling deleted | `A17-no-fast-read`: `refuse_if_running` skipped | red: `database is locked`, which `pytest.raises(IndexerBusyError)` rejects |
| B3 | `test_hook_push.py` | `push`'s, `rpc`'s and `connect`'s `time` one `SteppedClock` that never moves, so no time passes before the send; the real socket timeout ends the wait | `B3-cold-push-is-a-wedge` | red: the alarm relay |
| B4 | `test_hook_push.py` | as B3 | `B4-wedge-is-a-start` | red: no `operator` in the relay |
| B5 | `test_hook_push.py` | as B3 | `B5-never-too-old-to-start` | red on `[stalled]`: `starting unanswered` |
| B6 | `test_service_context.py` | `context`'s `time` a `SteppedClock` never moved; verdict `age=42.0s` exactly | `B6-age-on-the-wall-clock` | red |
| C5 | `test_service_ownership.py` | the bound raised to 300 s, half the 600 s aging | `C5-stamp-not-renewed` | red: a 600 s age |
| C3 | `test_knowledge_build_log.py` | the ceiling deleted. **Its mutation was green five runs in five with the 0.2 s release timer** — the build reached its row after the release, so the row never met the lock; holding the lock until the row's refusal instead blocked the build's earlier `memory.db` writes. So another connection takes the lock as the row's write begins and releases it at that write's first refusal | `C3-row-gives-up-at-once`: the row's transaction handed a passed deadline | with the timer: **green 5/5**; as built: red 3/3 (`(row,) = _rows(…)` finds none), clean 3/3 |
| B1 | `test_service_writer.py` | release timer removed, hold ends after both answers; each poll's deadline `is` its task's `acquire` deadline | `B1-fresh-deadline-at-poll` | red: `Deadline(…) is Deadline(…)` |

Shared by the rows: `contention_fixtures.handed_deadlines`, a spy recording the deadline each wait
is handed (`acquire`, `poll`, `lease`, `write`) with its task and the instant it was seen; and
`tests/clock_doubles.py`, a `SteppedClock` substituted for a module's `time` and a
`DribblingSocket`.

## The final batch

Every mutation in the table, over the test of each row it names, run one after another over the
finished tree, each as `PYTHONPATH=experiments .venv/bin/pytest --no-cov -p no:cacheprovider -p
m46_mutations --m46-mutation NAME <test>` followed by the same test unmutated: **every mutated run
red, every clean run green.** The runs whose wrong version is a hang the watchdog ends take its
10 s or more (A6, A14, A15; A5 10–26 s across the two batches), and those whose wait the watchdog
cannot cancel take the long wait's 20 s (A3 and B8, A10, B7) — the brief's cost for a wrong
version, never the gate's.

## Stalls and a pinned core

The 19 converted files, 357 tests, on the finished tree (after build review round 2's changes),
each run with `--durations=5`:

- **fifteen runs** under `PYTHONPATH=experiments … -p stall_plugin --stall 0.75 --every 1.0`:
  **15 of 15 passed**, 47–85 s each;
- **three runs pinned to core 0** (`taskset -c 0`) beside two CPU-bound `sh` loops on that core:
  **3 of 3 passed**, 50–51 s each.

Across all eighteen runs the five slowest test phases were 1.3–4.7 s, the slowest the prose guard
`test_nothing_spells_out_how_many_there_are` and A19's test (its 1.5 s hold and a spawned
service); no phase of A2's test was among them. An earlier pair of batches, taken before round 2's
changes, passed the same way (15 of 15, 3 of 3).

## Run time

The converted files, `--no-cov`, two runs each:

| tree | tests | wall | CPU (user + sys) | `load1` |
|---|---|---|---|---|
| before, `ea5cf4a` (20 files, with the meters' own) | 362 | 38.1–40.9 s | 29.6–32.2 s | ~3 |
| after (19 files) | 357 | 32.5–32.8 s | 30.0–30.2 s | 5.2–7.5 |

Faster at a heavier load: the meters' own file is gone, B7's load no longer sleeps 1.2 s before
the serve it holds up can finish, and A19's hold is half a second shorter; the CPU spent is about
the same.
The gate on the finished tree: 6,166 passed, 1 skipped, 25 deselected in 242 s, coverage 99.05%
(its time reflects the host's load: other gates on this machine today took 328–503 s).
