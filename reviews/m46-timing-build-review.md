# Review — M46 build: no test bounds elapsed time from above

Artifact: the `m46-timing` worktree's change against `e104140` — the 19 converted test files,
`tests/contention_fixtures.py`, `tests/clock_doubles.py`, `tests/test_no_elapsed_time_ceilings.py`,
`experiments/m46_mutations.py`, `design/coding-standards.md` §4, `experiments/stall_plugin.py`'s
docstring — against `design/build-plan.md` §M46, with `research/m46-build-evidence.md` and
`research/m46-timing-ceiling-survey.md` as its evidence. Reviewer: memory-reviewer.

## Round 1 — 2026-12-27

### Summary judgment

The conversions are sound row by row: I traced every converted test against the product code it
bounds and found none that passes against the behavior its row rules out, none that still asserts a
ceiling under 5 s, and the bracket exact in every place it is used (float addition is monotonic, so
both halves hold for a correct version under any stall). §4 says what item 1 fixes, the stall
plugin's docstring says what item 3 fixes, and the guard's predicate matches its docstring on every
shape its own tests name. What is left is one done-when line with nothing recorded against it, one
converted row whose new verdict made a real-time order load-bearing that its old ceiling tolerated,
two verdicts that assert less than their docstrings say, and two holes in the guard that its
"cannot see" list does not own.

**What was and was not checked.** This agent has no shell: nothing was run, and `git diff HEAD` was
not readable, so "before" was read from `/home/nathan/Zikaron` (at `dd28d6f`) where a comparison
was needed, and "nothing under `zikaron/` changes" rests on the researcher's
`new_line_coverage.py` result. Mutation outcomes are the evidence's; I traced A3, A6, A10, B7, B8,
C3 and both A2 mutations by hand through the product and each is consistent with what the evidence
records. Rows read and found to establish their claim as the brief states it, with nothing to add:
A1, A4, A5, A7, A8, A9, A11, A12, A13, A15, A16, A17, A18, A19, B3, B4, B5, B6, C3, C5, and the two
`wait_for` raises.

### Findings

1. **[BLOCKER] Done-when's second line has nothing recorded against it.**
   `design/build-plan.md:10336-10337` requires the guard's predicate *"run with the exemption off on
   the converted tree"* to be reported. `research/m46-build-evidence.md:10-12` reports only the
   unconverted tree's 21 sites. It is a few minutes' work and the only reason this is tagged as it
   is: the brief makes it a condition of done. *Edit*: run `ceilings` over `tests/` with
   `is_ceiling` returning before its watchdog test, and add the sites to the evidence's "The guard"
   paragraph. From reading I expect exactly six, which is the number to compare against —
   `test_hook_connect_integration.py:152`, `test_knowledge_cli_integration.py:263`,
   `test_knowledge_linked_search.py:277`, `test_knowledge_source_hash.py:417`,
   `test_service_lifecycle_integration.py:877`, `test_service_ownership.py:108`. A seventh is a
   ceiling the conversion left behind an exemption and should be read.

2. **[IMPROVEMENT] A2's identity verdict rests on the in-flight batch's 400 ms budget outlasting the
   test's own post and close** — `tests/test_event_writer.py:761-785`. The test must see batch 1
   through `_until`'s 5 ms poll, post `behind` and start `close()` before batch 1 gives up. If batch
   1 has already ended, the writer task is parked on `_wake`; `writer.post("behind")` schedules its
   wake-up *before* `create_task(writer.close())` schedules close's first step, so the writer takes
   `behind` with `self._closing` still `None` (`zikaron/service/event_writer.py:247`), hands it a
   fresh `Deadline.budget()`, and `behind.deadline is stamp` fails on correct code. The old ceiling
   passed either order (batch 2's own budget from about the call still ended inside 1.5 budgets), so
   this is an exposure the conversion created, and it is the shape §4's new text forbids: a short
   real budget inside which something else has to happen. **Likelihood is low** — it needs a stall
   of 0.4 s or more inside the few milliseconds between batch 1's start and `_until` seeing it, with
   the refused `BEGIN` delivered first; I would put it well under 0.1% a run under
   `--stall 0.75 --every 1.0`, so fifteen runs would not show it. The reason to take the fix is that
   it is a simplification, not that the flake is probable. *Edit*, the form A13 already takes —
   nothing has to expire, so nothing is raced:
   `patch_budget(monkeypatch, int(2 * _WATCHDOG_SECONDS * 1000))`, and `holder.release()` on the
   line after `stamped_by = time.monotonic()`. Batch 1 then cannot end before the stamp, batch 2 is
   always taken after it, both commit, and the bracket, the identity and both A2 mutations stand as
   they are (a stamp made lazily at batch 2 is later than `stamped_by + budget`); the docstring's
   last sentence loses "a budget later". The test also stops waiting 0.4 s. If declined, record it
   in the evidence as A19's margin is recorded, so a failure in the month's record is read as this.

3. **[IMPROVEMENT] A6 counts how often its double was consulted, not how many attempts the poll
   made, so it cannot see one of the two behaviors its docstring names** —
   `tests/test_service_writer.py:141-182`. `_PassesAtAsking.passed()` turns true at its fourth
   *asking*, so any loop that stops when `passed()` is true is asked exactly four times however many
   `BEGIN`s it makes between askings: a poll that consults the deadline at every other refusal makes
   eight attempts and leaves `len(deadline.asked) == 4`. The docstring says *"one that asks late, or
   never, makes more"*; only "never" is caught, and by the watchdog, not by the count — which is
   also why `A6-poll-ignores-deadline` goes red at 10.3 s without the count ever being evaluated.
   The brief's form is *"passes after N refusals … exactly N attempts in all"*
   (`build-plan.md:10214-10216`), and the evidence records the re-form (`:38`) without its
   consequence. *Edit*: count refusals independently, as A7 does forty lines below — wrap
   `transactions.is_contention` with a counter, have the deadline's `passed()` and `remaining()`
   read that counter (`refusals >= _REFUSALS`), and assert `refusals == _REFUSALS`. The poll calls
   `is_contention` before `passed()`, so a correct poll stops at exactly N; one that asks late makes
   more; one that never asks still hangs into the watchdog.
   **And one more added verdict no mutation has turned red**: A14's bracket
   (`tests/test_service_read_contention.py:214-216`), since `A14-lease-ignores-deadline` dies at the
   watchdog first. *Edit*: run `A8-stacked-budget` over A14's test and record it; by reading it goes
   red at the upper half.

4. **[IMPROVEMENT] "Answered while held" cannot be false in either test that asserts it** —
   `tests/test_knowledge_source_hash.py:337, 341` and `tests/test_knowledge_linked_search.py:266,
   278`. Both compute `not released.is_set()`, and `released` is set by the test alone, in the
   `finally` below that line. With the check run on the loop the test either dies at the watchdog
   before reaching the line or reaches it with `released` still unset, after the check's wait ran
   out — the one case the name says it excludes. The detector is `ended_by_release == [True]`, as
   the A3 docstring already says (*"the only witness"*). *Edit*: delete both variables and their
   asserts, and drop "answered while held" from the evidence's rows `:32` and `:35`; or, to keep the
   reading, make it the check's own state — `not returned.is_set()` in A3, `not ended_by_release`
   in B8.

5. **[IMPROVEMENT] Two shapes the guard misses are in neither its docstring's "cannot see" list nor
   the brief's** — `tests/test_no_elapsed_time_ceilings.py`.
   a. **Derived names are bound in `ast.walk`'s order, which is breadth-first, not source order**
      (`:69-78`). A reading bound inside a `with` or `try` and subtracted outside it is visited
      after the subtraction: `async with …: started = time.monotonic(); …; finished =
      time.monotonic()` then `elapsed = finished - started; assert elapsed < 0.5` is not flagged,
      because `finished` is not yet a reading when `elapsed` is bound. That is the old metered
      tests' own layout with the second reading named. *Edit*: bind in source order —
      `sorted(…, key=lambda node: (node.lineno, node.col_offset))` over the assignments — and add
      the case to `_FLAGGED`.
   b. **Only an `assert` whose test is itself a `Compare` is judged** (`:166`), so
      `assert refused is not None and elapsed < 0.5` passes. *Edit*: judge every `ast.Compare`
      under `node.test`, and add the case to `_FLAGGED`.
   Smaller, same file: `is_number` (`:93-96`) reads a file-wide map, so `reading - started` is not
   an elapsed time in a file where any other function binds `started = 0.0`; a name in
   `self.readings` should not count as a number. If any of the three is left open, name it in the
   docstring's list, since §4 now says the guard *"holds the rule wherever an `assert` states the
   bound"* (`design/coding-standards.md:222-223`).

6. **[IMPROVEMENT] `ExternalWriter.release_after` has no caller left** —
   `tests/contention_fixtures.py:60-62`. A7 and B1 were its users. It is dead code, and what it
   offers the next author is precisely *"a lock released by a timer set before the request it must
   still block"* (`design/coding-standards.md:226-227`). *Edit*: delete it.

7. **[NITPICK] A10's docstring says two things the evidence contradicts** —
   `tests/test_knowledge_counters.py:192-197`. *"the wait would not end"*: it ends, at 20 s, on
   purpose. *"costs it only until the lock is released below"*: the release below is never reached
   by a waiting version, which costs the whole 20.2 s the evidence measured (`:41`). *Edit*: "…so
   what tells the two apart is how long the wait lasts: the connection's timeout, and the one
   `record_search` restores, are set to twice the watchdog. A version that waited is caught by the
   watchdog and costs that whole wait, since SQLite's wait on the worker thread cannot be cancelled
   and the cancelled call's rollback queues behind it."

8. **[NITPICK] The evidence's final batch cannot be re-derived as written** —
   `research/m46-build-evidence.md:64-67`. `mutate.sh` is not in the tree; name the command
   (`experiments/m46_mutations.py:5`) instead. And "30" does not follow from the table:
   `MUTATIONS` holds 28, and the table's lines carry 29 runs (`A3-check-on-the-loop` twice). State
   the predicate — each mutation over its row's test, that one over both — rather than the tally.

9. **[NITPICK] Three passages annotate the repair, which §5 forbids in `tests/`.**
   `tests/test_knowledge_build_log.py:492` (*"a timer set before the build raced it, and lost every
   time"*) and `tests/test_consolidation_snapshot_planning.py:234-235` (*"a sleep of a fixed length
   raced both"*) describe the version a reader never saw; the sentence before each already gives the
   reason. And `tests/contention_fixtures.py:1` still reads *"a wait budget small enough to measure
   against"*, where half the callers now set it past the watchdog. Beside the second:
   `budget_ms = 400` and its `patch_budget` (`test_consolidation_snapshot_planning.py:236-237`) are
   vestigial — the old test sized its sleep on them, and now nothing waits the budget out, so they
   only leave a 400 ms ceiling on the correct path's own transactions. Drop both lines.

10. **[NITPICK] Small things, take or leave.**
    - `tests/test_service_context.py:12-22`: `_StoppedClock` is `SteppedClock()` never moved, which
      `_stop_the_hook_clocks` already uses for the same purpose (`request.started -= 42` reads 42.0
      against either).
    - `tests/clock_doubles.py:40`: the clock fails by `assert`, which any `except Exception` in the
      code under test swallows — `hook/push.py:157` is one, so a limited clock under `push.run`
      would log `transport` and pass. `pytest.fail(…)` raises past it. No current use is affected.
    - `experiments/stall_plugin.py:11` is one long line in a docstring wrapped at 100, and "at
      start-up" there is per test (`_hold_n` is called inside the fixture).
    - `tests/test_service_writer.py:134-138`: `polled` takes in the event writer's task as well as
      the two requests'. One poll each is all it has before the snapshot unless its first batch
      expires in the millisecond between the two answers; filtering to the two request tasks
      removes the question.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-27

### Summary judgment

Every round-1 finding is applied as described, and each changed test still establishes its row's
claim: I re-traced A2, A6, B1, A3, B8, B6, B7 and the guard against the product and found no verdict
that rests on elapsed time bounded from above, on two timers' order, or on threads being scheduled
alike, and none that a correct version can fail. The tests, the guard, §4 and the plugin's docstring
need nothing more. What holds the round is one record: the stall and pinned-core runs — the brief's
third invariant — are not shown to be of the tree that ships, and seven tests and the clock double
changed after round 1. It is a measurement to re-take or to date, not a change to any code.

**What was and was not checked.** As in round 1 this agent has no shell: nothing was run, and
`git diff HEAD` was not readable, so "nothing under `zikaron/` changes" rests on the researcher's
`new_line_coverage.py` result. Traced by hand this round, each consistent with what the evidence
records: A2's correct path and both its mutations; A6 at exactly 4 refusals, at 6 under
`A6-deadline-honoured-late` (the pause reaches 0.025 at the sixth), and into the watchdog under
`A6-poll-ignores-deadline`; B1's one `acquire` per polled writer task whichever of the two timers
runs first; A3 and B8 under `A3-check-on-the-loop`, which die at the watchdog once the loop resumes;
B6 at `age=42.0s`; A1, A9 and A18 on a `SteppedClock` that now fails by `pytest.fail`; the brackets
in A8, A12 and A14, exact under float addition. The guard's three new flagged cases are each
unflagged by round 1's predicate and flagged by this one, so each is a regression test and not a
restatement.

**Recorded against done-when's second line**: the predicate with its exemption off finds six sites
on the converted tree (`research/m46-build-evidence.md:12-18`), and they are the six a search for
the shapes finds by reading — two 30 s watchdogs, C1, C2, C4, and C5 at its 300 s. No seventh.

### Findings

1. **[IMPROVEMENT] The stall and pinned-core runs are not shown to be of the tree that ships** —
   `research/m46-build-evidence.md:78-85`. The section says *"15 of 15"* and *"3 of 3"* over the
   19 files and does not say when; the list of what was re-run after round 1 names the gate, the
   31 mutation runs, and for A2 forty clean runs and five under stalls, and not these two batches.
   Changed since they would have been taken: A2 (budget, and where the lock is released), A6 (what
   is counted), A3 and B8 (where the verdict reads from), B1 (which polls), B6 (the clock), B7 (its
   budget, now the real 5 s), and `SteppedClock`'s failure, which reaches A1, A9, A18 and B3–B5.
   **By reading, I expect both batches to pass**: every one of those changes took real time out of
   a verdict and none put any in. The reason to take the finding is the record, on the same ground
   the mutations were re-run: the brief makes the runs an invariant to cover
   (`design/build-plan.md:10321-10326`) and done-when asks for them recorded (`:10345`), and for
   A2's new form the record is five stall runs where the brief's count is fifteen, no pinned-core
   run — the only check there is on the failure that started this milestone — and one clean run of
   16 s with no account of where the time went.
   *Edit*: if the fifteen and the three were taken on the finished tree, say so in the section's
   first line and this is closed. If not, re-run both on it — the same two commands, about what
   they took before; the files that changed are enough if the whole batch is not wanted — with
   `--durations=5` added, and replace the figures.
   The `--durations` is for line 36. *"took 16 s"* names no quantity: the command's wall time,
   pytest's session line (which includes collection), or the test's own call. And *"the test bounds
   no time, so it passed"* is beside what a later reader needs: both of the test's waits sit under
   a 10 s watchdog, and the brief's prediction counts a watchdog firing on a correct version as a
   recurrence (`:10357-10359`), so whether those seconds were inside a wait or in start-up on a
   loaded host is the whole question. I found no mechanism in the test that would produce it — the
   lock is free within one 25 ms pause of the release and nothing else is queued — which is why I
   read it as the host. Say which quantity it was if it is known, and *"not recorded"* if it is not.

2. **[NITPICK] The evidence's B6 row describes the clock round 1 replaced** —
   `research/m46-build-evidence.md:58`: *"a stopped clock (monotonic 1 000, wall 1.8e9)"*.
   `SteppedClock()` reads 0.0 (`tests/clock_doubles.py:25`). *Edit*: "`context`'s `time` a
   `SteppedClock` never moved; verdict `age=42.0s` exactly".

3. **[NITPICK] A name is a watchdog number wherever in the file it was bound to one** —
   `tests/test_no_elapsed_time_ceilings.py:38-55, 129`. The brief's exemption is *"a module-level
   name bound to one"* (`design/build-plan.md:10286`); `_numbers` takes every binding in the file
   and the last one wins, so `budget = 20` in one test makes `assert elapsed < budget` a watchdog in
   another whose `budget` is `budget_ms / 1000` — C3's computed bound under a name, and the name
   four converted tests already use. Round 1's fix closed this for a reading's name only. Nothing in
   the tree trips it. *Edit*, take or leave: build the map from `tree.body` alone, plus the names
   the function under judgment binds to a literal and to nothing else; or add it to the docstring's
   "cannot see" list.

4. **[NITPICK] A2 asserts nothing of the in-flight batch its docstring's first sentence is about**
   — `tests/test_event_writer.py:786-787`. `_in_flight` is unpacked and unused. *Edit*, one line,
   exact under any stall since both are a reading plus the one budget:
   `assert _in_flight.deadline.at <= stamp.at`. Then both batches' waits are shown to end within
   the bracketed stamp, which is the row's claim whole.

5. **[NITPICK] The prediction's check has no owner in the tree yet** —
   `design/build-plan.md:10366-10368` puts an entry in `FINDINGS.md` §"Owed work", dated a month
   after landing, to run the `check.yml` query and read the failures. Neither this worktree's
   `FINDINGS.md` nor `main`'s has it. It is due at landing and not before; named here so it is not
   the one item that falls between the PR and the merge.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-12-27

### Summary judgment

Every round-2 finding is applied as described: the stall and pinned-core runs are dated to the
finished tree with their slowest phases, the B6 row names the clock that is there, the guard takes a
number's name from the module or the function judged and from nowhere else, and A2 bounds the
in-flight batch's deadline by the stamp, exactly. The guard, §4, the plugin's docstring and the
mutation record need nothing more. One converted test still has a verdict under a real budget of
one second with other work inside it — the B8/C1 test, where it was before this milestone and where
neither earlier round saw it. It is unlikely to fire, and it is the one place left where the tree
does what the rewritten §4 says a test may not; closing it is a dozen lines in that test, or one
sentence in the evidence if the lines are not wanted.

**What was and was not checked.** As before this agent has no shell: nothing was run, `git diff
HEAD` was not readable, and "nothing under `zikaron/` changes" rests on the researcher's
`new_line_coverage.py` result. Read against the product this round: A2 with its added assertion
(both instants are a monotonic reading plus the one budget, the in-flight batch's reading the
earlier, so it holds exactly under any stall, and `close`'s first step runs before the test's
`sleep(0)` returns because its handle is queued first); A5–A8 and B1; A12–A14; A3; B7; B8/C1; C3;
A19. **For each short real budget the conversion kept, I asked what a correct version answers when
a stall carries it past the budget before the wait is reached**: A8 (400 ms), A12 (400 ms), A14
(300 ms), B1 (500 ms) and C2 (0.3 s) answer the same thing either way — the refusal is the answer
whether the wait timed out or found its deadline already passed, and each spy records at entry.
The sixth is finding 1. The guard: its new flagged case is unflagged under round 2's file-wide map
and flagged now, so it is a regression test; the six watchdog sites staying exempt is the
researcher's green gate and exemption-off run, not mine.

**Considered and not raised.** In the guard, a function that rebinds a module-level number's name
to something computed keeps the module's value (`tests/test_no_elapsed_time_ceilings.py:77`, the
merge of the two maps). It needs a local that shadows a module constant, which nothing in the tree
does and this codebase's naming does not produce. No change asked.

**Recorded against done-when's fourth line** (`design/build-plan.md:10345`), from
`research/m46-build-evidence.md`, the researcher's runs. Every row of tables A and B, and C3 and
C5, has a named mutation in `experiments/m46_mutations.py`, each recorded red over its row's test
and that test green unmutated: A1 `A1-poll-ignores-deadline`; A2 `A2-late-closing-stamp` and
`A2-fresh-deadline-behind`; A3 and B2 `A3-check-on-the-loop`; A4 `A4-git-run-again`; A5
`A5-waits-on-itself`; A6 `A6-poll-ignores-deadline` and `A6-deadline-honoured-late`; A7
`A7-longer-pause`; A8 `A8-stacked-budget`; A9 `A9-health-armed-once`; A10 `A10-keeps-its-timeout`;
A11 `A11-read-takes-write-lock`; A12 `A12-stacked-row-deadline`; A13 `A13-fresh-row-deadline`; A14
`A14-lease-ignores-deadline`, and `A8-stacked-budget` for its bracket; A15
`A15-call-waits-for-its-row`; A16 `A16-margin-ignored`; A17 `A17-no-fast-read`; A18
`A18-exchange-armed-once`; A19 `A19-connect-timeout-kept`; B1 `B1-fresh-deadline-at-poll`; B3
`B3-cold-push-is-a-wedge`; B4 `B4-wedge-is-a-start`; B5 `B5-never-too-old-to-start`; B6
`B6-age-on-the-wall-clock`; B7 `B7-serve-embeds-cold`; B8 and C1 `A3-check-on-the-loop`; C3
`C3-row-gives-up-at-once`; C5 `C5-stamp-not-renewed`. Where the wrong behavior is a hang the run is
red at the watchdog (A3, A5, A6's first, A10, A14's first, A15, B7, B8). Two conversions were
re-formed because a first mutation stayed green, B7 and C3, and one mutation was re-aimed for the
same reason, A19. **The stall runs**: the converted files, on the finished tree, fifteen runs under
`--stall 0.75 --every 1.0`, 15 of 15 passed; three runs pinned to core 0 beside two CPU-bound
loops, 3 of 3 passed; no phase over 4.7 s in any of the eighteen.

### Findings

1. **[IMPROVEMENT] B8/C1's test still decides two verdicts inside a real second, with a thread, a
   `git` and a corpus search to fit in it** — `tests/test_knowledge_linked_search.py:246`. The
   patched `LINK_HASH_TIMEOUT_SECONDS = 1.0` is one budget for the whole search, and it starts at
   its first reading (`zikaron/core/knowledge/source_hash.py:88-92`), which is corpus `a`'s entry
   to `hash_sources` (`:246`). So inside that second a correct version must finish `a`'s check on
   its daemon thread (`:251`), run `git hash-object` to completion (`:167-171`, under
   `timeout=budget.remaining()`), and open and search corpus `b` far enough to reach its own entry
   reading with the budget still open. If it does not, a correct version fails one of two ways: `a`
   reads `unverifiable` at `:273`, or `b`'s check never starts and the wait for `len(calls) == 2`
   at `:262` runs out at the watchdog's ten seconds — a watchdog firing on a correct version, which
   the prediction counts as a recurrence (`design/build-plan.md:10357-10359`).
   This is what §4 as rewritten excludes in so many words — *"a short real budget whose expiry is
   itself the answer, inside which nothing else has to happen"* (`design/coding-standards.md:210-211`)
   — and it is the survey's own B-class, a bound implicit in a patched budget, on a row the survey
   listed for a different reason (its two timers' order, which the conversion did fix). The old
   test had it too (`LINK_HASH_TIMEOUT_SECONDS` at 1.0 before this milestone), so the build
   introduced nothing; it converted the row and left this beside it.
   **Likelihood is low, and I am not claiming otherwise.** Under the plugin, once its stalls have
   begun, a one-second window holds about a quarter-second unstalled, so fifteen passes say the
   work needs well under that on this host. The margin against a delay is about 0.9 s: three times
   the 0.3 s stall that failed run 40891600850, and a fifth of what §4 asks of anything a stall can
   cross. What the window holds that most converted tests' do not is a process spawn, and CI runs
   it on the macOS job as well, where PR #51's failure was.
   *Edit*, the one I would make — start the real second at the corpus that blocks, so its expiry
   stays the event and nothing but that check is inside it. After line 246:
   ```python
   real_hash_sources = source_hash.hash_sources
   corpora_reached = 0

   async def _counted(*arguments: object, **options: object) -> object:
       nonlocal corpora_reached
       corpora_reached += 1
       return await real_hash_sources(*arguments, **options)  # type: ignore[arg-type]

   class _StartedAtTheSecondCorpus(source_hash.HashBudget):
       def remaining(self) -> float:
           if corpora_reached < 2:
               return 2 * WATCHDOG_SECONDS
           return super().remaining()

   monkeypatch.setattr(source_hash, "hash_sources", _counted)
   monkeypatch.setattr(source_hash, "HashBudget", _StartedAtTheSecondCorpus)
   ```
   `search.py:323` and `groups.py:478` both look the names up on the module, so both patches reach
   them. `a` is then checked under twenty seconds; `b`'s entry starts the real second, its check is
   abandoned at it, and `c` finds it spent. The count is taken on the loop at `hash_sources`' entry
   and not from `calls`, which the check's thread appends to while the loop reads the budget. The
   test's claim survives whole — a product that built a budget per corpus hands `c` a fresh one,
   its check runs, and `len(calls) == 2` at `:276` is red — and C1's watchdog still stands over the
   whole search. Then `A3-check-on-the-loop` over this test again, and this one file under the two
   stall commands; nothing else moves.
   **If the edit is not wanted, one sentence closes this**: record it in the evidence beside A19's,
   as `design/build-plan.md:10250-10253` records that one — the B8/C1 test keeps a real one-second
   budget begun at corpus `a`'s check, with that check, its `git` and corpus `b`'s search inside it,
   a margin of about 0.9 s, and a failure reading `a` as `unverifiable` or running out the wait for
   the second check is read in the month's record as that exposure. Without one or the other, the
   first such failure is diagnosed from nothing and counted against the milestone.

2. **[NITPICK] Two rows of the evidence are a round behind the code** —
   `research/m46-build-evidence.md`. Line 17-18 says the six exemption-off sites are *"the same six
   after the predicate learned to bind in source order, to judge every comparison inside an
   `assert`, and to refuse a reading's name as a number"*; the predicate has since also learned
   where a number's name may come from, which is the change that could move that result, since
   `is_number` reads the same map. *Edit*: add "and to take a number's name from the module or the
   function judged alone". And the A2 row (line 36) lists the bracket and the identity, not the
   assertion round 2 added. *Edit*: after "`is` the stamp" add "; the in-flight batch's is no later
   than it".

VERDICT: NEEDS_CHANGES

## Round 4 — 2026-12-27

### Summary judgment

Both round-3 findings are applied as described, and the one test they changed now does what the
rewritten §4 asks: the B8/C1 test's real second starts at the corpus that blocks, and nothing but
that check's abandonment is inside it. I traced its correct path and both of its mutations against
the product, and each ends where the evidence records. With that, no converted test read in these
four rounds passes against the behavior its row rules out, and none bounds elapsed time from above
short of a watchdog, or rests on two timers' order, on threads being scheduled alike, or on a short
real budget with other work inside it. One nitpick, which does not hold the build.

**What was and was not checked.** As before this agent has no shell: nothing was run, `git diff
HEAD` was not readable, and "nothing under `zikaron/` changes" rests on the researcher's
`new_line_coverage.py` result, as the gate's figures (6,166 passed, 1 skipped, 25 deselected,
coverage 99.05%, `ruff` and `mypy` clean) are the researcher's. Read against the product this
round:

- **B8/C1 as it now stands** (`tests/test_knowledge_linked_search.py:248-299`). `groups.py:478`
  and `search.py:323` both take the names from the module, so the subclass and the counting
  wrapper reach them, and the subclass's `_seconds` is the patched 1.0, read at construction
  (`source_hash.py:85`). For corpus `a` the count is 1 at every reading — entry (`:246`), the
  check's timeout (`:133`), git's (`:213`) — so each answers twenty seconds and none reaches
  `HashBudget.remaining`, whose deadline stays unset. For `b` the count is 2 before the product's
  entry reading, which is therefore the first to start the second. The check's thread is started
  (`:131`) before its timeout is armed (`:133`), so a stall that carries the process past the
  second between those two lines changes no verdict: the thread still blocks, `calls` still
  reaches 2, the timeout is armed already spent, and `b` reads `unverifiable`. `c` finds the
  budget spent at its entry reading and runs no check. `remaining()` and the count are both
  touched on the loop alone — `_git_hash` is handed a float — so nothing is read across threads.
- **`B8-budget-per-corpus`**: `a`'s own budget answers twenty seconds; `b`'s starts a second of
  its own and is abandoned at it; `c`'s is a third object whose first reading opens a fresh
  second, so its check runs — a third entry in `calls`, which does not wait — and `c` reads
  `fresh`. Red at `:293`, as recorded. So the substitution has not made the test blind to what its
  name claims.
- **`A3-check-on-the-loop` over it**: `b`'s check holds the loop for its twenty seconds; when it
  returns, `until`'s sleep and its ten-second timeout are both due, the timeout cancels the test's
  task, and `until` raises. Red at the watchdog after the check's wait, as recorded. The same
  mutation over A3's own test ends at `wait_for`'s ten seconds for the same reason: both timeouts
  are due at once, so the inner one does not turn its cancellation into an abandonment.
- **Again, with one question** — what a correct version answers when a stall lands inside each
  real budget it keeps: A2, A6, A7, A8, B1, B3–B5, B7, C3 and A19. Nothing to add to rounds 1–3.
- **Done-when's third line**: searched `design/`, `CLAUDE.md`, `tests/`, `zikaron/` and
  `experiments/stall_plugin.py` for a lateness meter and the subtracting form. What remains is the
  brief itself, §4's sentence on why the subtraction is withdrawn, and the guard's docstring and
  one of its flagged cases. Every other "lateness" there is a push's, which is another thing.
- **The evidence against the code**: the guard paragraph, and the A2, A3/B2 and B8/C1 rows, say
  what the files do.

**Recorded against done-when's fourth line**, added to round 3's list, the researcher's runs:
`B8-budget-per-corpus` over the B8/C1 test, red (`c` reads `fresh`), and that test green
unmutated; `A3-check-on-the-loop` over the changed test, still red at the watchdog; and
`tests/test_knowledge_linked_search.py` alone after the change, fifteen runs under `--stall 0.75
--every 1.0`, 15 of 15 passed, and three pinned to core 0 beside two CPU-bound loops, 3 of 3
passed.

**Considered and not raised.** C1's `searched_for < 5`
(`tests/test_knowledge_linked_search.py:295`) is kept on purpose and was not weighed. For whoever
reads the month's record: since the conversion, a search that waits for its check is ended by
`wait_for(searching, WATCHDOG_SECONDS)` at `:285` before that line is reached, so a failure *of
that line* is a correct search that took over five seconds, not a check that was waited for.

### Findings

1. **[NITPICK] One exempt shape the guard's docstring names has no passing case** —
   `tests/test_no_elapsed_time_ceilings.py:14-16` against `_PASSED` (`:290-340`). The docstring
   lets a watchdog's number be *"a name bound to one and to nothing else, at module level or in
   the function itself"*. `_PASSED` holds the module-level name (`"a named watchdog"`) and nothing
   for the function's own, where the brief's item 4 asks for each exempt shape tested inline
   (`design/build-plan.md:10287-10289`). All six watchdogs in the tree are literals, so nothing
   would notice `_Scope.numbers` losing its second half; it would fail toward flagging more, which
   is why this is a nitpick. *Edit*, take or leave — add to `_PASSED`:
   ```python
       "a watchdog named in the function": """
   def test() -> None:
       watchdog = 10.0
       started = time.monotonic()
       assert time.monotonic() - started < watchdog
   """,
   ```
   By reading it passes as the predicate stands: `watchdog` is the function's one numeric binding,
   `started` is a reading and so no number, and the bound reads 10.

VERDICT: APPROVED
