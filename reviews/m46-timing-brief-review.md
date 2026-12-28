# Review — M46 brief: no test bounds elapsed time from above

Artifact: `design/build-plan.md` §"M46 — Two threads of one process descheduled unequally: …"
(lines 10073–10239, to the line before §"Standing notes for whoever picks this up"), with
`research/m46-timing-ceiling-survey.md` as its evidence. Tree: the `m46-timing` worktree at
`ea5cf4a`. Reviewer: memory-reviewer.

## Round 1 — 2026-12-27

### Summary judgment

The diagnosis is right and well evidenced, the scope is cleanly cut, and substituting a module's own
`time` name does remove the three product seams: all five modules look `time` up through their own
global, and A1, A9, A18 and B3–B6 are synchronous, so the substitution reaches them. But item 2 —
the part the build executes row by row — is wrong as written for ten rows: followed literally some
go red on correct code, one cannot be built, and three pass against the behavior they exist to rule
out; and "one mutation per form" is exactly too coarse to notice that last kind. Not ready to build
from, though every fix below is a sentence or two in the brief.

**What was and was not checked.** This agent has no shell, so nothing here was run. I confirmed by
reading: the 19 metered asserts in 13 files; the nine exempt sites behind item 4's count
(`test_hook_connect_integration.py:152`, `test_service_context.py:53` and `:56`,
`test_service_dispatch.py:72`, `test_knowledge_cli_integration.py:263`, and C1, C2, C4, C5), so
30 − 9 = 21 reconciles site by site; `_LONGEST_POLL_SECONDS`; `knowledge.ddl.PRAGMAS` built at import
and read at call time by `database.py:299` and `:373`; C1, C2 and C4's 10 s, 20 s and 10 s. Where a
finding rests on run-time behavior it says so and gives the command.

### Findings

1. **[BLOCKER] Item 2's forms do not hold for ten of the rows filed under them.** The brief lets the
   build re-form "a row whose form below turns out wrong" (`build-plan.md:10140-10142`), which
   covers the rows that go red. It does not cover the three that stay green — (b), (c), (g).

   a. **A8 and A14 are under a form that hangs correct code** (`:10143-10147`). In both, the correct
      version waits its budget out and that expiry *is* the answer — `holders.py:96` for A8,
      `pool.py:73-80` for A14 — which is why `tests/test_service_writer.py:189` and
      `tests/test_service_read_contention.py:179` set 400 and 300 ms. "The budget … it would wait
      out is set beyond the watchdog" makes the correct version the one that reaches the watchdog.
      *Edit*: split the form. "**Refuses at once rather than waiting out a budget** — A5, A10, A11,
      A15, A17" keeps the present text. "**Refuses at its budget rather than waiting for the hold**
      — A8, A14: the budget stays short and real; the hold is released only after the answer, as
      both tests already do; the verdict is the `store_busy` answer and the lower bound that stays;
      and the request is awaited under a watchdog, which A14 lacks today — a version that waits for
      a lease deadlocks against pins released only after it answers."

   b. **A16 passes against the wrong behavior** (`:10156-10157`). With the writer held, as
      `tests/test_service_surface_deadline.py:114-115` holds it, a version that ignores the margin
      is refused nothing at check point 1, embeds, reads, queues its rows and is withdrawn when the
      raw deadline arrives: `(_DEADLINE_PASSED, {"verb": "surface"})` and no rows — the correct
      version's answer exactly, a fraction of a second later. "Without waiting" is then the only
      difference, and nothing in the form observes it. *Edit*: "A16: no held lock, and the margin
      and the deadline both made long — `DEADLINE_MARGIN_MS` patched to 60 s, `deadline_at_ms` 30 s
      ahead, `BUSY_TIMEOUT_MS` raised as `:91` raises it so the bounds check admits it. A correct
      version answers `deadline_passed` before the model is asked (`len(ctx.encoder.embedded)`
      unchanged, as `:287-291` asserts); one that ignores the margin is 30 s inside its deadline and
      answers a result." The verdict is then the answer.

   c. **A3 has a vacuous variant on offer** (`:10153-10155`, "a `HashBudget` subclass that has
      passed"). `source_hash.py:246` returns every source `UNVERIFIABLE` before any check starts
      when `budget.remaining() <= 0`, so that variant never starts the hung check and passes on any
      implementation. And `UNVERIFIABLE` is also what a check that was waited for and then raised
      yields (`:250`, `contextlib.suppress(Exception)`; the test's `_hung` raises once released), so
      the state never told abandoned from waited-for — the ceiling did. *Edit*: "A3: a `HashBudget`
      whose first reading is open and whose second is zero — `:246` reads it on entry and
      `_on_a_daemon_thread` (`:133`) for its timeout — so the check is running when it is abandoned;
      the hung check is released only after the answer, and the verdict is that the answer came
      while it was still held."

   d. **B2, B8 and C1 release the check too early, and name no watchdog that can fire**
      (`:10165-10167`). `tests/test_knowledge_linked_search.py:269-272` requires `b` and `c`
      `unverifiable` and `len(calls) == 2`, which hold only because the second check outlasts the
      budget. Released when the other request answers — milliseconds in — it returns inside the
      budget, `b` reads `fresh`, `c` is checked, and the test is red on correct code. And a check
      run on the loop blocks the loop, so an `asyncio.timeout` or `wait_for` around the search never
      runs. *Edit*: "the hung check waits on a `threading.Event` the test sets only after the search
      has answered, with a timeout of at least twice C1's 5 s. While it is blocked, a task on the
      loop (B2) or the other request (B8) completes, awaited under a watchdog. The verdicts are that
      it completed before the release, and that the check's own wait ended by release and not by
      its timeout — that return value is the only detector of a blocked loop."

   e. **A19 cannot be built as written** (`:10172-10174`). The wait is in a spawned service
      (`tests/test_mcp_connection_integration.py:55-74`), so nothing in the test process can know
      the request "is waiting", and "the request's budget" — `ddl.BUSY_TIMEOUT_MS`, read by
      `Deadline.budget()` in that process — is out of `monkeypatch`'s reach, as
      `tests/conftest.py:165` and `:180` say of every child process. *Edit*: "A19: the ceiling is
      deleted — what it caught, a poll that does not notice the lock freed, is A7's, in-process.
      The hold starts only once the request has been sent and lasts the 1 s the premise needs plus
      margin, where today a timer set before the request (`:196`) must still block it, §4's second
      rule. The lower bound and the success stay."

   f. **C5's form fails on Linux and trips item 4's own predicate** (`:10177-10179`). (i) The kernel
      stamps `os.utime(fd)` — `ownership.py:56` — from its coarse clock, the last timer tick, while
      `time.time()` reads the fine one, so a reading taken just before `still_here()` is usually
      *later* than the stamp and `st_mtime >= before` fails on correct code; CPython's own `test_os`
      tolerates 50 ms for this. Not run here; this counts how often per thousand:
      `python3 -c "import os,time,tempfile; f=tempfile.NamedTemporaryFile(); print(sum((time.time(), os.utime(f.fileno()))[0] > os.fstat(f.fileno()).st_mtime for _ in range(1000)))"`.
      (ii) `stamp >= reading` is `>=` with the clock-derived side on the right, the false positive
      the brief already records for `test_loop_lateness.py:78`, so "no allowlist" fails on the
      brief's own conversion. *Edit*: "C5: the bound is raised to half the 600 s the test aged the
      stamp by — `assert time.time() - lock.stat().st_mtime < 300.0` — as
      `tests/test_service_context.py:50-56` already bounds a refreshed reading aged by 1000 s at
      100." A stall would have to last five minutes, the coarse clock moves it by a tick, and the
      exemption passes it.

   g. **A7's two verdicts are joined by "or", and each alone loses half the claim**
      (`:10158-10160`). The count of attempts to success is the same whatever the pause between
      them, so it drops "not at a pause long enough to cost a request its deadline"
      (`tests/test_service_writer.py:160-162`). A pause compared with
      `transactions._LONGEST_POLL_SECONDS` passes whatever that constant is raised to, which the
      test's own comment rules out (`:173-174`: "rather than one read from the constant it exists to
      hold down"). *Edit*: "A7: both — the attempt after the release succeeds, and every pause
      handed to `asyncio.sleep` between attempts is at most a literal 0.025 s", the survey's form.

2. **[BLOCKER] "One mutation per form" cannot detect a vacuous row** (`:10201-10205`). The heading
   says each converted test fails against the behavior it rules out; the text asks for one mutation
   per form. A form groups rows by shape, not by mechanism — "Ends at the deadline it was given"
   holds a stepped module clock (A1), a `HashBudget` (A3), a `Deadline` subclass (A6) and a request
   parameter (A16) — so a mutation run on A6 says nothing about 1b or 1c, which would ship green.
   This suite has been here before: `tests/test_knowledge_counters.py:192-196` records that "a
   version that waited the full five seconds passed every other assertion here", found only by
   mutation. Each conversion removes the one assertion that told fast from slow, which is the edit
   most likely to leave a test that cannot fail. *Edit*: "One mutation per converted row, named in
   the review with its result — including a row whose ceiling is deleted as redundant (C3, A19),
   where the mutation shows that the assert said to cover it does." About thirty one-line product
   mutations, each a single-test run.

3. **[IMPROVEMENT] "Caught by the watchdog" assumes a hang something can interrupt**
   (`:10106-10114`, `:10132-10134`). Behind a test-level watchdog the gate has only `check.sh:99`'s
   `timeout 600` over the whole run — there is no per-test timeout in `pyproject.toml` — which
   names no test, the failure `check.sh:64-67` calls worse than a bounded one. Three of the brief's
   hangs are beyond an `asyncio` timer: (a) a check run on the loop (1d); (b) a synchronous loop on
   a clock or socket double the test owns — A1, A9, A18 — where a version that ignores its deadline
   spins forever on a clock only its own `sleep` moves; (c) SQLite's busy handler on an `aiosqlite`
   worker — A10, A17 — where `wait_for` cancels the coroutine, but `in_one_transaction`'s `finally`
   (`transactions.py:248-251`) and `record_search`'s (`counters.py:253-254`) queue statements behind
   the blocked one on the same worker, so the cancellation itself waits the busy timeout out.
   *Edit*, in the mechanism paragraph and item 1's substance: "A watchdog is whatever can end that
   hang: an `asyncio` timeout for an awaited wait; the blocking call's own timeout where the loop or
   a synchronous test is what blocks; and a double or a test-owned clock fails the test when
   consulted past its end, since nothing can interrupt a loop spinning on it. A wait made long on
   purpose is finite — twice the watchdog — wherever the watchdog cannot cancel it, so a wrong
   version costs seconds and not the gate."

4. **[IMPROVEMENT] The guard's predicate was measured on the tree as it stands, not on the one
   item 2 leaves, and item 2's shapes are the ones it misjudges** (`:10183-10194`).
   - *False positives.* To count `tracker.idle_for() < 100.0` (`tests/test_service_context.py:50-56`)
     and `status.uptime_seconds < 60.0` (`tests/test_service_dispatch.py:66-72`) among its five
     watchdogs, the prototype must carry derivation through a constructor call and an attribute —
     further than "a name assigned from one" says. Carried that far it flags a count on any double
     built from a reading (`d = _Counting(at=time.monotonic() + …)`, then
     `assert d.attempts_after <= 1`, A6's verdict), and a lower bound on an instant
     (`stamp >= reading`), which item 1 allows, 1f prescribed, and `tests/test_event_writer.py:403`
     already asserts — unflagged only because its reading arrives through a `list.append` in a
     nested function. With no allowlist, each is a contortion in a converted test.
   - *Edit*: derive through arithmetic only, and flag an elapsed time — "the bounded side is a
     subtraction from a clock reading, or a name bound to one through arithmetic alone; or a bare
     reading compared against a reading plus a number." By my reading that still leaves the same 21
     (27 before the exemption, the three age checks no longer matching) and none of the shapes
     above. Re-measure it, and run it on the converted tree before the review.
   - *False negatives to state in the item*, which says only "B1–B8, whose bounds are implicit".
     B1's bound is explicit — `second - first <= 0.5 * budget_ms / 1000`,
     `tests/test_service_writer.py:129` — and unseen because its readings return from a nested
     coroutine through `gather` and `sorted`; any elapsed time a helper returns is the same. A
     watchdog under 5 s written as a timeout argument is invisible too, and after this milestone
     that is the usual way time is bounded: `tests/test_event_writer.py:721` and `:724` pass `1.0`
     to `wait_for`. The survey argues that timer cannot fire first; raising both to
     `_WATCHDOG_SECONDS`, in a file item 2 already edits, removes the need for the argument. A
     helper module is not `tests/test_*.py`: parse `tests/**/*.py`. A scaled value
     (`elapsed_ms < 500`) passes the literal test.
   - *The predicate's own tests.* `:10198-10200` protects it once, by hand. Make it a function the
     guard's file tests against inline source — each flagged shape, each exempt one — as
     `tests/test_harness_tier_guard.py` tests the hook it guards, so the next edit to it is held too.

5. **[IMPROVEMENT] Item 1's substance says two things the converted tree contradicts**
   (`:10128-10134`, and the mechanism paragraph at `:10106-10110`).
   - "A count", unqualified. "It cannot … change a count" is false of a count taken over a span of
     real time: B2's `ticks > 5` (`tests/test_knowledge_source_hash.py:336`) is one, item 2 converts
     it for that reason, and the paragraph that "stays forbidden as it is" already forbids "a count
     of polls in a fixed sleep". *Edit*: "a count of what the test drives — attempts, runs, reads —
     never of how many happened in a span of real time."
   - "Real time appears only as a lower bound, or as a watchdog" forbids two things that stay. A
     short real budget the code under test waits out, whose expiry is the event and which nothing
     races: A8's, A12's and A14's 300–400 ms, A2's close, B3–B5's socket timeout once the clock is
     stopped. And an age checked against a stamp the test set far in the past: the three asserts
     item 4 counts as watchdogs (`test_service_context.py:53`, `:56`, `test_service_dispatch.py:72`)
     catch no hang, and 1f adds a fourth. *Edit*: name both as allowed appearances, the second on
     the watchdog's terms — at least 5 s, and at most half the aging.

6. **[IMPROVEMENT] The "at its budget" half of A8, A12 and A14 is dropped without being said**
   (`:10103-10104`: "None needs real time … — the survey's last column"). That column marks those
   halves (c), a clock seam — the survey's closing section lists A2, A6, A8, A12, A14 — which the
   scope rules out, and item 2 converts the three rows to "refused, not waited for": after the
   build, a wait handed three budgets passes A8. Either say so, in a sentence naming the rows and
   what no longer fails, or keep the half in the brief's own terms with no seam: a spy records the
   `Deadline` the wait is handed and the test brackets its instant between two of its own readings,
   `started + budget <= handed.at <= seen_at + budget`. Both hold exactly for a correct version
   under any stall, since `Deadline.budget()` reads the clock once, between the two;
   `tests/test_event_writer.py:403` already asserts the lower half. That the wait then ends at the
   deadline it was handed is the event the row already waits for.

7. **[IMPROVEMENT] No done-when item sweeps what the withdrawal strands**, as M41-1's item 2 and
   M44's item 4 do. Present today and outliving items 2 and 3 as written:
   `tests/test_knowledge_linked_search.py:237-241` and `tests/test_knowledge_source_hash.py:403-406`
   justify C1's and C2's ceilings as "not corrected for lateness", in tests the brief leaves "as
   they stand"; `experiments/stall_plugin.py:8` says the stall reaches "any meter alike", beside
   the one sentence the normative list names; and docstrings whose subject is the removed ceiling,
   such as `tests/test_knowledge_counters.py:192-196`. *Edit*: add "Every passage in `design/`,
   `CLAUDE.md`, `zikaron/`, `tests/` and `experiments/stall_plugin.py` that names a lateness meter,
   the subtracting form, or a ceiling this milestone removed says what is true after it", and widen
   the normative line on the plugin's docstring to both places.

8. **[IMPROVEMENT] "How we will know" has a falsifier and no usable comparison** (`:10222-10226`).
   One recurrence refutes; that part is sound. The base rate is deferred to a query the author can
   run today, and it decides what a clean month means: if it is the two failures the documents name
   — run 40891600850 in §4 and PR #51's job — that is about one a month, and a month with none
   happens 37% of the time with nothing fixed. *Edit*: state the count from the two months before
   in the brief; say that a recurrence refutes and a clean month confirms little at that rate, the
   direct evidence being the mutations, the guard and the stall runs; and give the check an owner —
   an entry in `FINDINGS.md` §"Owed work" dated a month after landing, since nothing else survives
   the session.
   Two cheap strengthenings of that direct evidence, the author's to take or leave. `:10206-10207`
   samples five random phases per file, where the plugin's own docstring needed fifteen runs to see
   failures of one and two in fifteen (`experiments/stall_plugin.py:19-21`): fifteen. And no run
   reproduces the condition that failed, which the plugin cannot: the converted files a few times
   pinned to one core beside busy processes, the load `tests/loop_lateness.py:12-14` was once
   measured under.

9. **[NITPICK]**
   - `:10239`, "**Not** `experiments/` or `spikes/`", contradicts item 3's edit of
     `experiments/stall_plugin.py`; add "beyond the docstring item 3 names".
   - `:10233-10234`, "the two-timer orders it judged safe": the survey says of
     `tests/test_event_writer.py:559-569` "likely safe, unclear". By my reading the 0.05 s
     withdrawal loses to the batch's refusal only if a stall begins inside a `BEGIN` round trip
     before 0.05 s and outlasts the 0.2 s budget, since `_settle_failed` then answers the short item
     `store_busy` first — a window of microseconds. Say "judged safe or likely safe", or fire the
     short timer by hand as `:296-317` does.
   - Survey line 15: 24 hits outside `test_loop_lateness.py`, not 23 (24 − 1 − 4 = 19; the 19 is
     right).
   - `:10080`, "built on PR #52": say whether #52 merges first and this branch is rebased onto
     `main`, since the PR is one commit and item 3 deletes both files #52 changed.
   - Item 4: say that a chained comparison is judged pair by pair (C2's `0.25 < elapsed < 5`), and
     where the prototype lives or that the guard supersedes it — 30, 9 and 21 cannot be re-derived
     from the brief.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-27

### Summary judgment

Every round-1 finding is applied, and applied correctly: I re-walked each changed row against the
tree and found none that goes red on correct code as written, and none that stays green against the
behavior its own bullet names. What is left is smaller and is not about soundness of the plan: one
row whose conversion keeps two timers and a short budget its own choreography must beat, a guard
whose stated predicate does not produce its stated measurement, and a stall criterion whose
operating point is left to whoever runs it. No blocker; three sentence-sized improvements and nits.

**What was and was not checked.** No shell, so nothing was run — the prototype, the tests and `gh`
included. Confirmed by reading: the nine round-1 edits are in the text as the change list says;
A16's path through `caller_deadline` (`zikaron/service/dispatch.py:185-199`), and that the
held-writer answer the rebuilt A16 no longer exercises is still asserted at
`tests/test_event_writer.py:246-258`; A3's two readings (`source_hash.py:246`, `:133`), with the
thread started before the second (`:131`); the bracket against `Deadline.budget()`'s one reading
(`deadline.py:55`) for A2 (`event_writer.py:208`, `:247`), A8, A12 (`reads.py:253-263`) and A14
(`pool.py:66-80`), and that item 4's predicate does not flag it; B3–B5 under a stopped clock ending
by the socket's own timeout with no poll loop reached; B6's `started` read through `context`'s
`time` (`context.py:82-83`); the 21 flagged sites and the five exempt ones, by shape; `e104140` is
`origin/main`.

### Findings

1. **[IMPROVEMENT] A13 keeps two timers set before the request, and a budget its second wait must
   be reached inside** (`build-plan.md:10185-10189`). The bullet gives A13 a spy and the verdict
   "one object", and says nothing of how the read gets from its first wait to its second. Today the
   pins are released by `call_later(0.5 * budget)` and the writer by `release_after(10 * budget)`,
   both set before the request (`tests/test_service_read_contention.py:163-164`) — the form §4's
   second paragraph forbids, and what the survey's row records. The second wait exists only if the
   lease comes free, the read runs and `EventWriter.write` is reached, all inside a real 500 ms. A
   stall that begins before the release is due and ends after the lease wait's timeout is makes
   both due in one loop iteration: the release runs, the timeout then cancels the waiter before any
   pin has given a connection back, and the read answers `store_busy` from the lease wait. Today
   that passes — `:171` asserts the code alone and the meter subtracts the stall — which is the
   vacuous pass the meter's docstring concedes. Under the identity verdict it is red on correct
   code, the spy having seen one `Deadline`. By my reading of `experiments/stall_plugin.py:55-65`,
   at `--stall 0.75 --every 1.0` the stall that follows the request's start does this in most
   phases, so the brief's own fifteen runs would find it; not run.
   *Edit*, appended to the bullet: "A13's budget is made long; the pins are released when the spy
   sees the lease wait and the writer when it sees the write, where today both are timers set
   before the request; the request then answers a result under the watchdog, and the verdict is the
   one object, so nothing has to expire. B1's `release_after` (`tests/test_service_writer.py:116`)
   goes likewise: the hold ends after both answers." The general form, for the mechanism paragraph
   if wanted: a budget stays short only where its expiry is the verdict and nothing else has to
   happen inside it.
   One sibling I would leave alone, and say so: B8/C1's 1 s budget is raced too, by corpus `a`'s own
   check and git run (`tests/test_knowledge_linked_search.py:242`, `:269`), but only a stall of
   nearly the whole second crosses it.

2. **[IMPROVEMENT] Item 4's predicate, as worded, does not produce item 4's measurement**
   (`:10248-10261`). Two places, both from reading the words against the sites.
   - *C5.* `time.time() - lock.stat().st_mtime < 5.0` (`tests/test_service_ownership.py:104`) is,
     word for word, "a subtraction from a clock reading (a call to … `time` with no arguments, on
     any object)", with a literal bound of 5. By the words it matches and is exempt, which would
     make 27 before the exemption and six passed, not 26 and five. The item says it does not match
     "since derivation stops at a call or an attribute", but nothing is derived there — the minuend
     is the reading itself — and the same shape with the same kind of subtrahend,
     `time.monotonic() - deadline.at` (`tests/test_service_writer.py:154`), is one of the 19 that
     do match. So the prototype separates the two by something the words do not carry.
   - *The 19.* `elapsed - lateness.seconds` is neither "a subtraction from a clock reading" nor "a
     name bound … to one": it is arithmetic on such a name, written in the assert itself. The words
     cover the rows this milestone exists for only if "through arithmetic alone" is read as
     reaching the assert's own expression.

   *Edit*: state the predicate as the recursion it is — "an expression is an elapsed time when it
   is a clock reading minus anything; a name bound in the same function to an elapsed time; or an
   elapsed time plus, minus, times or divided by anything" — then settle C5 in the open and correct
   whichever sentence is wrong. I would let it match: item 1 allows an age only at 5 s or more, and
   a guard that sees `time.time() - stamp < 2.0` is what holds that. The counts are then re-measured
   rather than taken from me. If the narrower reading is the one wanted, put what narrows it — the
   clock, or the subtrahend — in the predicate's own sentence. And one more line for "what it
   cannot see": a bound outside an `assert`, the `if time.monotonic() > …: raise` of a polling
   helper (`tests/test_mcp_connection_integration.py:44-52`).

3. **[IMPROVEMENT] The stall invariant leaves its operating point, and what a red means, to whoever
   runs it** (`:10281-10286`). `:10317-10318` names these runs as the direct evidence, so they
   should be reproducible from the brief.
   - *The pinned run names no load.* "CPU-bound processes on the same core" is one or eight. At one
     the run shows little. At several, whatever spawns — `tests/test_mcp_connection_integration.py`'s
     service, which `taskset` pins too — runs at a fraction of a core against waits of 5 and 10 s,
     and a red there says nothing about this milestone while `:10311` counts a watchdog firing on a
     correct version as a recurrence. `tests/loop_lateness.py:12-14`, which item 3 deletes, records
     the load the meter was measured under: every core loaded twice over. *Edit*: "beside two
     CPU-bound processes on that core", with the count recorded beside the result.
   - *"The converted files" run tests this milestone does not convert.* The fence leaves the
     two-timer orders "judged safe or likely safe" alone, `tests/test_event_writer.py:559-569` is
     in a converted file, and the plugin's docstring shows the whole suite green only at
     `--stall 0.35 --every 0.6` (`experiments/stall_plugin.py:16-18`). So "pass every time" can go
     red on a test the fence forbids touching, and the brief does not say which rule yields.
     *Edit*: "A test this milestone did not convert that fails in these runs is read. If its
     verdict rests on elapsed time bounded from above, the survey missed a row and it is converted
     here; otherwise it is recorded with its cause, entered in `FINDINGS.md` §"Owed work", and does
     not hold the milestone."
   - *Trivial, same sentence*: the failures "of one and two in fifteen" were seen at
     `--stall 0.3 --every 0.4` (`experiments/stall_plugin.py:19-21`), not at the parameters the
     sentence sets beside them.

4. **[NITPICK]**
   - `:10228-10232`, A19, "The hold starts only once the request has been sent" — my round-1
     wording, and wrong as written: taken literally the request races the holder for the lock,
     which the test's own comment rules out (`tests/test_mcp_connection_integration.py:197-200`).
     "The lock is held before the request, as today, and released 1 s plus a margin after the
     request is started, where today that count starts before it." Then `elapsed > 1.0` holds for a
     correct version under any stall, since the write cannot finish before the release.
   - `:10200-10201`, A6: "counts the attempts after it … the count is the whole verdict" passes a
     poll that never consults the injected deadline. It is never asked, so it never passes, nothing
     follows it, and the poll ends `OperationalError` at the service's own budget, which
     `pytest.raises` accepts (`tests/test_service_writer.py:147`) — "a whole budget after it", the
     docstring's own case. B1's identity verdict catches that version, so the suite loses nothing;
     "exactly N attempts in all" makes A6 catch it too.
   - `:10191-10193`, A1: a clock that "fails the test when read past the deadline" cannot catch "a
     poll that ignores it": such a poll never reads the clock again (`lifecycle.py:529`), it only
     sleeps (`:545`), and spins. "Read or slept past" — the watchdog paragraph's "consulted"
     already says it.
   - `:10153-10155`, item 1's four places leave out two things that stay. A window in which
     something must not happen (`assert not git_ran.wait(timeout=0.5)`,
     `tests/test_knowledge_source_hash.py:372`, and the fence's other excluded checks) is a lower
     bound on when it happens; name it as one. And "at most half the aging" fits a renewed stamp
     only: `tests/test_service_dispatch.py:67-72` ages by 3 s and bounds at 60, an age read back,
     not renewed. "… at least 5 s above what a correct version reads, and, where the claim is a
     renewal, at most half the aging."
   - `:10125-10134` against `:10233-10235`: a watchdog is now defined as "whatever can end the hang
     it watches", and C1, C2 and C4 are asserts on elapsed time that end nothing — the wrong
     behavior's own wait ends. Their staying is settled; the definition excluding the form the
     guard's exemption passes is new. One clause: "or, where the wrong behavior's wait ends by
     itself, an assert of at least 5 s and at most half that wait".
   - `:10243-10245` against `:10079-10081`: the normative paragraph says item 3 "rewrites" the
     docstring's two sentences, item 3 that the docstring "loses" them. The first cannot be lost —
     it is the plugin's whole description (`experiments/stall_plugin.py:6-8`) — and it ends "the
     way a loaded runner or a collection pause does", the premise this milestone refutes; `:1-2`
     restates the rule being replaced. Say what the docstring says afterwards: what the plugin
     stalls, that a loaded runner does not stall threads alike, and that it checks item 1's
     remaining exposure.
   - `:10202-10208`, A16: add that the held-writer answer stays asserted at
     `tests/test_event_writer.py:246-258`, so the builder neither keeps the hold nor goes looking
     for what replaced it.
   - `:10175-10178`, A17, optional: its wrong version ends `database is locked`, which
     `pytest.raises(IndexerBusyError)` already rejects (the survey's row), so the ceiling can
     simply go; a longer timeout through `PRAGMAS` only makes the wrong version slower to fail.
     A10 does need it, its two versions answering alike.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-12-27

### Summary judgment

Every round-2 finding is in the text as the change list says, and each is right against the tree:
A13 has no timer left and nothing that must expire, the predicate's words now produce the 27 and
the 21 when walked over the sites by hand, and the stall criterion names its load and what a red
means. A full re-walk of item 2 found one row where a prescribed verdict cannot fail the way the
brief says it does — A2's bracket, whose second reading comes a budget after the stamp — and nothing
else above a nit. No blocker; one sentence-sized improvement.

**What was and was not checked.** No shell, so nothing was run: not the prototype, the six
prose-guard tests, `gh`, or any mutation; the base-rate figures are taken as given. Confirmed by
reading:
- *A13 and B1.* One `bound` reaches `ReadPool.lease` and `EventWriter.write` (`reads.py:253-263`,
  `:222`); one `wait` reaches `acquire` and the poll (`transactions.py:228-234`). With the pins
  released at the lease and the writer at the write, the read answers a result under any stall.
  B1's two writers answer `store_busy` whichever side refuses the second, and a fresh deadline at
  the poll shows on the first writer's pair.
- *The guard's counts.* 19 metered asserts, C3 (`tests/test_knowledge_build_log.py:495`) and
  `tests/test_loop_lateness.py:78` flagged; the six named sites exempt. No other `assert` under
  `tests/` has a reading, or a name bound to a subtraction from one, on its bounded side: the
  shifted instants at `tests/test_hook_connect_edge_cases.py:190`,
  `tests/test_hook_instruction_markers.py:128`, `tests/test_hook_instruction_push.py:180` and
  `:346`, `tests/test_service_context.py:50` and `:72`, and `tests/test_service_ownership.py:101`
  reach `os.utime` or a constructor only. The bracket and A7's pause bound are not flagged.
- *The rows not changed this round*, each against its product lines again: A1 (`lifecycle.py:528-545`),
  A3 and B2 (`source_hash.py:131-136`, `:246-250`), A6 (`passed()` is read once per refused
  attempt, `transactions.py:188`), A9 and A18 (`connect.py:442-448`, `rpc.py:163-170`, `:198-201`),
  A10's cost under a cancelled `wait_for` (`counters.py:246-254`), A16 (`dispatch.py:185-199`,
  `deadline.py:66-67`: a 60 s margin on a deadline 30 s ahead clamps to just past), A17
  (`scan.py:174-179`), B3–B6, B7, and that the five modules reach the clock only as
  `time.monotonic`, `time.sleep` and `time.time` through their own `time`.
- *The plugin's docstring* against the corrected sentence (`experiments/stall_plugin.py:15-23`), and
  that the brief's two `FINDINGS.md` §"Owed work" pointers resolve in this worktree's `FINDINGS.md`.

### Findings

1. **[IMPROVEMENT] A2's bracket takes its second reading a budget after the stamp, so its upper
   half passes the row's own wrong behavior** (`build-plan.md:10170-10176`, `:10189-10193`). The
   bracket is exact where the spy sees a deadline as it is stamped: A8, A12 and A14, each within a
   step or an embed of `Deadline.budget()`. For A2 the spy is `event_batches`' wrapper, which sees
   the batch behind only when the writer takes it, and the writer takes it only once the in-flight
   batch's own budget has run out against the held lock (`event_writer.py:223-224`, `:247`). So
   `seen_at` is about `started + budget`, and the upper half reads, roughly,
   `closing.at <= started + 2 × budget`.
   A `close()` whose budget is stamped when the next batch is taken — `_commit` setting
   `self._closing` on first use while stopping, say — hands that batch `writer._closing`, so the
   identity verdict passes; stamps it at `seen_at`, so the bracket passes; and ends two budgets
   after the call. That is "one each", what the test's docstring rules out
   (`tests/test_event_writer.py:752-754`) and what today's `<= 1.5 × budget` fails. A closing
   budget of twice the constant passes likewise. Nothing else in the suite holds it:
   `tests/test_service_ownership.py:114-120` is arithmetic on constants. So "item 2 keeps the half
   with no seam" (`:10109-10112`) is untrue of A2 alone, and "a wait handed a later or a stacked
   deadline fails the upper one" (`:10175`) with it.
   *Edit*, after "A2's and A12's deadline is also bracketed": "For A2 the bracket is on
   `writer._closing.at`, and its second reading is taken once `close()` has run to its first
   `await` — started as a task and given one turn of the loop — since the spy sees the batch behind
   only a budget later, where the upper half would pass a budget stamped at that batch." `close()`
   stamps before it first awaits (`event_writer.py:207-213`), so both halves then hold exactly for
   a correct version under any stall, and A2's mutation is the late stamp as well as the fresh
   deadline.

2. **[NITPICK]**
   - `:10284-10285`: the example and its pointer disagree, and the pointer was mine (round 2,
     finding 2). `tests/test_mcp_connection_integration.py:44-52` is a
     `while time.monotonic() < deadline:` loop that raises after it; the
     `if time.monotonic() > deadline:` form is `tests/test_service_diagnostics_integration.py:38-46`.
     The sentence goes into the guard's docstring, so cite the second.
   - `:10105-10106` against `:10280-10283`: "What was found" gives all of B1–B8 a bound "implicit
     in a patched deadline, a formatted age or two timers' order", and item 4 gives B2–B8 the same
     three. B1's is an explicit difference of two measurements (`tests/test_service_writer.py:129`),
     which item 4 already says, and B2's is a count over a span of real time
     (`tests/test_knowledge_source_hash.py:336`, `ticks > 5`), which is none of the three. In the
     first: "a difference of two measurements (B1), a count of loop turns in a span of real time
     (B2), and bounds implicit in … (B3–B8)". In the guard's list: "(B3–B8); a count taken over a
     span of real time (B2)", and, since that list is the guard's whole statement of what it is
     blind to, "a reading in nanoseconds (`monotonic_ns`), which its three names do not match".
     Then "governs all five" is a tally the edit falsifies: "governs every one".
   - `:10196-10197`, B1: "goes likewise" follows "A13's budget is made long". B1's budget stays
     short — both writers answer `store_busy` at its expiry, under the hold — and a long one would
     make the correct version the one that reaches the watchdog. Say "B1 keeps its short budget,
     whose expiry is both answers; its `release_after` goes, and the hold ends after them."
   - `:10266-10267`, "a clock reading minus anything": a reading minus a *number* is an instant
     moved into the past, not an elapsed time (`long_ago = time.time() - 600.0`,
     `tests/test_service_ownership.py:101`). None is bounded in an `assert` today, so the 27
     stands; but `assert lock.stat().st_mtime > long_ago`, a lower bound on an instant, which item
     1 allows and which is the natural way to write a renewal, is flagged whichever way round it is
     written. Except "minus a numeric literal, or a name bound to one" from the first clause — by
     my reading no flagged site moves, A7's `late` keeping its inner `reading - started` — or put
     the shape among the predicate's inline cases with the decision, so it is met there and not in
     somebody's test.
   - `:10247`, C3: a give-up drops the row only if the row is attempted under the lock, and the
     lock is released by a 0.2 s timer started before the build
     (`tests/test_knowledge_build_log.py:509`, `:516-518`), the form §4's second paragraph names.
     It cannot fail correct code; it passes a give-up whenever the build reaches its row after the
     release, and C3's mutation is the run that shows which. If that mutation is not red every
     time, release on the row write's first refused attempt.
   - `:10241-10244`, A19, a clause and no change to the test: the release has to reach the spawned
     service inside its real 5 s budget, which the test cannot lengthen, so this row keeps a margin
     of about 3.5 s where the rule asks 5 of a watchdog (today's 2 s hold leaves 3). Said in the
     bullet, a failure there in the month's record is read as the known exposure.
   - `:10335-10336`: the window ends 2026-12-28, a day after the brief's own decision date. If that
     is `gh`'s UTC, say so; the 56 is re-derivable only from the window.

VERDICT: NEEDS_CHANGES

## Round 4 — 2026-12-27

### Summary judgment

Every round-3 finding is in the text as the change list says, and each holds against the tree. A2's
bracket now fails the behavior the row exists for: `close()` stamps before its first `await`
(`zikaron/service/event_writer.py:207-213`), so a reading taken after one turn of the loop brackets
the stamp exactly, a stamp made when the next batch is taken leaves `writer._closing` unset at that
reading, and a fresh deadline fails the identity. A full re-walk of item 2, the guard's predicate
and the done-when found nothing that goes red on correct code or stays green against the behavior
its bullet names. What is left is a query in "How we will know it worked" that cannot see what it
is for, and one phrase the round-2 fix did not reach; neither touches the build. Ready to build
from.

**What was and was not checked.** No shell, so nothing was run: not the prototype, the prose
guards, `gh`, or any mutation; the 27 and 21 are the author's measurement, which I reconciled by
reading. Confirmed by reading:
- *A2.* The stamp, `_stopping` and `_wake.set()` all precede `await self._task`; `_commit` hands
  `self._closing or Deadline.budget()` (`:247`); `event_batches`' wrapper receives `**options`
  (`tests/contention_fixtures.py:141-143`). A task created and given `sleep(0)` has run its first
  step before the test resumes.
- *The guard.* The 19 metered asserts in 13 files, C3 (`tests/test_knowledge_build_log.py:495`) and
  `tests/test_loop_lateness.py:78` flagged; the two 30 s watchdogs, C1, C2's second pair, C4 and C5
  exempt: 27 and 21. The `_ns` forms move nothing — the one call under `tests/` is a `return`
  (`tests/contention_fixtures.py:68`). The exception for a reading less a number moves nothing:
  A7's `late` keeps its inner `reading - started` (`tests/test_service_writer.py:172`), and the
  shifted instants reach `os.utime` or a constructor only. The bracket, A2's bracket, A7's pause
  bound, A19's `elapsed > 1.0` and C5 at 300 are not flagged or are exempt, so "no allowlist" holds
  for the shapes item 2 prescribes.
- *The round-3 nits.* `tests/test_service_diagnostics_integration.py:38-46` is the
  `if time.monotonic() > deadline: pytest.fail(…)` form; C3's lock is released by a 0.2 s task
  started before the build (`tests/test_knowledge_build_log.py:509`, `:516-518`); B1's two writers
  answer `store_busy` at the budget with the hold still in place; "the first three … the fourth"
  counts correctly against the reordered blind list.
- *Not changed this round, read again*: the five modules reach the clock only through their own
  `time` (`lifecycle.py:528-545`, `context.py:51`, `:82`, `rpc.py:198`, `connect.py:442`,
  `push.py:95`, `:131`); A3's two readings (`source_hash.py:246`, `:133`, thread started at
  `:131`); A16 (`dispatch.py:185-199`, `deadline.py:66-67`,
  `tests/test_service_surface_deadline.py:91`); the bracket's lower half at
  `tests/test_event_writer.py:403`; the held-writer answer at `:246-258`; §4's two paragraphs and
  the plugin's docstring against the normative list; and that no passage under `zikaron/`, in
  `CLAUDE.md` or in `FINDINGS.md` names a meter, so the done-when's sweep lands in `tests/`,
  `design/coding-standards.md` and the plugin alone.
- *Timeout arguments under 5 s other than `tests/test_event_writer.py:721` and `:724`* are reaper
  and teardown sockets whose expiry is "nothing there" (`tests/conftest.py:379`,
  `tests/test_service_lifecycle_integration.py:256`, `tests/test_knowledge_cli_integration.py:53`,
  `tests/test_hook_main.py:133`) or checks that something did not happen, so item 2's last bullet
  does cover the fourth blind shape as the tree stands.

### Findings

1. **[NITPICK] The record the prediction is read from cannot see a failure that was re-run, and as
   written returns twenty runs** (`build-plan.md:10352-10360`). Two things, both in the command.
   The one to apply before the `FINDINGS.md` entry is written; it needs a shell and no re-review.
   - `gh run list` fetches 20 runs unless given `--limit` (its documented default). The base-rate
     command at `:10356-10357` therefore does not return the 56 it is cited for, and the month's
     record at `:10353` — about 28 runs at the paragraph's own rate — is cut to the newest 20, which
     drops the first third of the month.
   - A run that is re-run keeps its id and takes the last attempt's conclusion. The paragraph's own
     evidence shows what that hides: PR #51's macOS failure, the one that started this milestone,
     is not among the "five ended failed" and is counted only because somebody remembered it
     (`:10359-10360`). Re-running is the ordinary answer to a flake, so the month's query reads a
     recurrence handled that way as a clean month — and the base rate is a floor for the same
     reason: "two timing failures in two months" is "at least two".
   *Edit*: the command becomes
   `gh run list --workflow check.yml --limit 200 --created '<window>' --json databaseId,attempt,conclusion,createdAt`;
   the record reads "every run that ended failed, and every run whose `attempt` is above 1, has
   each failed attempt's failing test read (`gh run view <id> --attempt <n> --log-failed`)"; and the
   base-rate sentence either counts the window's re-run runs the same way or says "at least two".
   Not run here; the author has the means to run it and should, since the entry a month out will
   be executed by someone with none of this context.

2. **[NITPICK]** `:10110-10112`, "for A6 … by counting the attempts made after it passes": round 2
   replaced that verdict in item 2 with "exactly N attempts in all" (`:10214-10216`), because a
   count of attempts after the deadline passes a poll that never consults it. The summary still
   carries the old form. "…by counting its attempts in all."

VERDICT: APPROVED
