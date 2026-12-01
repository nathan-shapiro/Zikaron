# M44 brief — reads that write nothing, and events committed in batches — review

Artifact: `design/build-plan.md` §"M44 — A hundred agents' pushes queued on one write lock: reads
that write nothing, and events committed in batches" (lines 9405–9577 at the time of round 1).

## Round 1 — 2026-11-30

**Summary judgment.** The diagnosis is evidenced and the shape of the fix is sound: every figure in
"What was found" is in `research/hook-concurrency-2026-11-30.md` §2, §3 and §5, the mechanism is the
one `reads.py`, `server.py`, `access_log.py` and `pool.py` implement today, the cycle argument for
the event writer holds, and the choice of a private connection over the store's writer is right for
the reason given. What stops it shipping is that the brief is exact about the steady state and
loose at the edges of the new component: one statement about the pool is false of the code and is
headed for two normative texts, the deadline rule names two mechanisms and not the handoff between
them, and the batch's own wait, its shutdown order and its failure by anything but a closed
connection are left for the builder to decide. Two of the four done-when clauses that carry the
ship decision are counted by a harness that matches the shipped service's internals by name, so on
the build they pass without measuring anything.

Basis: I read the section, the research note, the three `hook_concurrency*` harnesses,
`m35_commit_path_margin.py` and its `sitecustomize.py`, the eight code files the rubric names plus
`holders.py`, `context.py`, `main.py`, `dispatch_knowledge.py` and `records/memory.py::log_event`,
and the cited sections of `retrieval.md`, `architecture.md` and `schema.md`. I ran nothing; the four
guard-test passes are taken as reported.

### Findings

1. **[BLOCKER] Items 2 and 6 say no read verb holds a lease while it embeds. `knowledge_search`
   does, so the pool's rationale does not change the way item 6 says, and the false sentence is
   headed for `pool.py` and `architecture.md`.** Lines 9459–9460: *"A read verb therefore never
   holds a lease while it waits for the write lock or for its model."* Lines 9509–9511: *"It was
   sized for one session's clients each holding a lease across a cold model load, and no read verb
   now holds one while it embeds."* `knowledge_search` is `Access.READ`
   (`service/dispatch_knowledge.py:676`), so `server._connection` leases for its handler's whole
   span, and inside that span `groups.search_all` embeds the query
   (`core/knowledge/groups.py:467`, `asyncio.to_thread` over `encoder`). The same item 2 says two
   sentences later that the knowledge reads keep their lease for their whole handler, so the brief
   contradicts itself, and the cold-load case the pool was sized for is still live: a
   `knowledge_search` from each of several sessions during a load pins leases exactly as
   `pool.py:23–27` describes. Suggested text. Item 2: *"Neither memory read verb therefore holds a
   lease while it waits for the write lock or for its model."* Item 6: *"It was sized for one
   session's clients each holding a lease across a cold model load. That case is now the knowledge
   reads' alone, which embed inside their lease; `memory_surface` and `memory_search` embed before
   they take one. It is kept at 4 because a larger pool measured worse (§"What was found")."*
   Item 3 already says "the two read verbs"; use one name for the pair throughout, since "a read
   verb" elsewhere in the corpus means every `Access.READ` method.

2. **[BLOCKER] Item 4 gives a committed item two deadline mechanisms and no handoff between them,
   and the plain implementation of each overlaps in the `COMMIT` window, where it answers
   `deadline_passed` for rows it then commits.** Lines 9488–9494: the batch checks each item
   "immediately before `COMMIT`", and "a requester whose deadline passes while its batch waits for
   the write lock answers at its deadline … and its item is withdrawn". Three phases are not
   covered by either sentence: the item is queued while the *previous* batch commits or waits for
   the lock; the batch is inserting; and the batch's last check has passed and `COMMIT` is running
   (10–16 ms p50 in the prototype, more with item 3's checkpoint inside it). A builder who bounds
   the requester's wait by its deadline in every phase — the only way the first uncovered phase
   answers on time — gets a requester that fires during `COMMIT`, answers `deadline_passed`, and
   "withdraws" an item that is already being committed. The hook then prints the failure relay
   while `surface` rows count the block as shown: not the stated margin race, in which a success
   arrives late, but the service's own refusal beside its own commit. Today this cannot happen,
   because the check and the `COMMIT` are consecutive statements of one task
   (`reads.py:359–361`, then `transactions.finalize`). It is not exotic in the deployment this
   milestone is for, whose reported symptom is pushes at the 2 s edge. Suggested text, after
   "An item found late there is withdrawn and the batch committed without it.": *"An item has one
   owner at a time. Until the batch's last check claims it, its requester may withdraw it, at its
   deadline or on cancellation, in whatever phase the batch is in. Once claimed, the requester's
   wait is no longer cut: it answers what the `COMMIT` returns, and the margin covers the rest, as
   today. The claim and the withdrawal are both made on the event loop with no `await` between
   test and mark, so no item is both answered `deadline_passed` and committed."* And one line
   under "Deadlines" in the invariants: *"With `COMMIT` held open, a requester whose deadline
   passes after its item was claimed answers its block, and its rows are present."*

3. **[IMPROVEMENT] Item 4 does not say how a late item leaves a batch whose rows are already
   inserted, and done-when 3's stamp point depends on the answer.** "Immediately before `COMMIT`
   … withdrawn and the batch committed without it" (lines 9490–9491) is either a check after the
   inserts followed by a delete of that item's rows, or a check before the inserts with the margin
   covering them. They differ in what the margin spans and in what is ever written for a refused
   push. Suggested: *"The batch checks every committed item's deadline, then inserts the rows of
   those that passed in one statement, then commits; nothing is written for a withdrawn item, and
   the margin runs from that check."* If the delete form is preferred instead, say that it deletes
   by the item's own `event.id` range and not by `op_id`, which the client supplies and nothing
   makes unique within a batch.

4. **[IMPROVEMENT] The batch's own wait for the write lock has no stated bound, and item 5's
   "contention past the deadline" has no referent for a batch.** A batch holds items with different
   deadlines and posted rows with none, and `transactions.in_one_transaction` needs one `deadline`
   argument (absent, it is the service's budget from now). Lines 9497–9499 and 9514–9515 read
   differently under each choice: bounded, a write lock held longer than the bound still drops
   every posted row, in bound-sized runs; unbounded, rows queue for as long as the lock is held and
   shutdown is what drops them. The wedge account item 7 has the build restate — which wedge leaves
   `call` rows behind it — cannot be written until this is fixed. Suggested text for item 3: *"A
   batch polls for the write lock for one `ddl.BUSY_TIMEOUT_MS` from its own `BEGIN`. Refused at
   that, it fails as contention: a committed item still in it answers by its own bound, its posted
   rows are dropped under the latch, and the next batch starts a fresh budget."* Then item 7's
   sentence becomes "no longer dropped merely because the write lock is held at that instant: it
   is dropped only when the lock outlasts its batch's budget." **State also where `memory_search`'s
   budget now starts.** `architecture.md:1065` has a read's budget start at dispatch and cover its
   embed, "so an embed that outlasts the budget, a cold load, leaves the retry no wait" — harmless
   today, since the deferred first attempt needs no wait on an uncontended store. Under item 3
   every search waits for its batch, so a budget spent by the embed is `store_busy` on an idle
   store. One sentence either way: the budget for the lease and the batch starts after the embed,
   as a write's starts at its `BEGIN`; or it stays at dispatch and that outcome is accepted.

5. **[IMPROVEMENT] Item 1's last sentence gives the pure read's contention refusal a
   `deadline_passed` case that has no mechanism.** Lines 9454–9456: *"answers `store_busy`, or
   `deadline_passed` when its caller's deadline cut it"*. A deferred transaction on a
   `busy_timeout = 0` connection never waits, so no bound cuts anything; today's
   `_retry_failure_map` (`reads.py:167–182`) picks the code from `deadline.set_by_caller` only
   because the `IMMEDIATE` retry's wait was necessarily the thing that ended. A builder has to pick
   which code a deadline-carrying `surface` answers here. Suggested: *"A read that SQLite still
   refuses as contention answers `store_busy`, on a `surface` carrying a deadline too: nothing
   waited, so no bound cut it, and the hook already relays that code. It is not retried."*

6. **[IMPROVEMENT] Item 5 stops the service for a closed connection and says nothing of the event
   writer's task ending any other way; and the stop it adds has no reason word.** Today's
   `AccessLog.record` treats two causes alike — a connection `finalize` closed, "or the failure is
   one no layer below named" (`access_log.py:154–175`, held by
   `test_a_failure_no_layer_named_closes_the_connection_it_abandons`). The brief carries the first
   across and drops the second, which is now the worse one: an event writer whose task has died
   leaves every `surface` and `search` awaiting a batch that will never commit, behind a `health()`
   that answers ready — the state `architecture.md` §"The model loads behind the socket" calls the
   worst this service can occupy. Suggested, after "start-if-absent replaces only a service that
   has stopped": *"Its task ending for any reason but shutdown stops the service the same way: it
   is one of `main`'s self-stopping tasks, so an exception no layer named is raised through
   `_raise_if_any_task_genuinely_failed` and not left as a writer nobody is running."* Name the
   stop line too — `reason=event_writer_failed`, say — and add to the normative list
   `architecture.md`'s enumeration of clean-stop reasons (lines 485–499), as M35's brief did when
   it added `sigterm` and `sigint` there.

7. **[IMPROVEMENT] Item 5's two shutdown sentences and the "Shutdown" invariant disagree about a
   committed item, because the order of handler cancellation and the event writer's drain is not
   given.** Lines 9504–9506: a requester cancelled while it waits withdraws its item. Lines
   9506–9507 and 9546: "commits what is still queued within one budget"; "Items queued before
   shutdown are committed". On every stop path `RunningServer.shut_down` cancels the handler tasks
   first (`main.py:328`, `server.py:498`) and the context closes afterwards (`main.py:437`,
   `context.py:308–318`), so by the time anything drains, every committed item has been withdrawn
   and only posted rows remain. If instead the drain is hung on `on_shut_down`, which runs before
   the cancel, committed items commit and their requesters are then cancelled before answering —
   rows for blocks nobody received. The builder must not be left to choose. Suggested: *"At
   shutdown the handlers are cancelled first, so every committed item is withdrawn; then
   `ServiceContext.close` stops the event writer, which takes nothing more, commits the posted rows
   still queued within one `ddl.BUSY_TIMEOUT_MS`, drops them silently if that is refused, and
   closes its connection before the store's."* Invariant: *"Posted rows queued before shutdown are
   committed; a committed item whose requester shutdown cancelled leaves no row; an item posted
   after the event writer stops is dropped without a report."* "One budget" should name its
   constant in either case, since `shut_down` has a 5 s budget of its own that this is outside of.

8. **[IMPROVEMENT] The "Normative, written by the build" list omits text the items falsify, one
   piece of it an observable contract.** By the convention M35's brief set for these same sections
   (lines 4543–4580), add:
   - **`architecture.md` §"Validation precedence"** (lines 2227–2236). It says `prompt` and `limit`
     run "in the handler after the lease", and that a malformed and late request answers `bounds`
     "unless it had to wait for a lease and its deadline cut that wait, which answers
     `deadline_passed` before the handler's rung runs". Under item 2 the rung runs before any
     lease, so the exception goes and such a request answers `bounds` always. The section's own
     title is "fixed, because the order is observable"; the brief should state the new order, not
     leave it to be discovered.
   - **`architecture.md` §Errors**, which the brief cites as already sufficient (line 9455). The
     `deadline_passed` row names "its retry's wait for the write lock" (line 2367); the
     `store_busy` row (2361) needs the wait for a batch that reached the service's budget; "A read
     has no `index_failed`" speaks of "the stale-snapshot case a read that also writes its
     instrumentation can hit" (2377); and §"What a rejected call does and does not change" has the
     `call` row "written after the handler in its own transaction" (2202–2203).
   - **`schema.md` invariant 10's own text** (lines 1732–1734: a `call` row "commits in its own
     transaction afterwards"), and a decision on its sentence "No **semantic** event outside the
     transaction it describes": `surface_call`, `surface` and `search` now commit in the event
     writer's transaction and not the read's. `retrieval.md:247` already reads the invariant as
     being about mutations, so one clause saying so in the invariant closes it; item 7 speaks only
     to `call`'s exemption.
   - **`schema.md`** §"The `event` log, per kind", its opening (line 683, "in its own transaction")
     and its paragraph on a refused push (769, "rolls back by design"); the DDL comment on `call`
     (169–172), which the DDL guard strips, so the code is untouched; and §"D30's six signals, as
     queries", whose third ground (1403–1407) is that a `store_busy` refusal is the likeliest to
     lose its row because "the store that just refused the mutation is apt to refuse the row
     recording it" — false once the row waits in the queue.
   - The code's own statements, of which the brief names one: `pool.py`'s module docstring (lines
     5–10: the lease covers a whole handler; "a read's retry polls"), `holders.py:12–14` ("a
     read-pool connection's one `IMMEDIATE` transaction is a read's retry"), `methods.py:3–7`,
     `log_event`'s docstring (`records/memory.py:227–230`) and `ddl.py:38–54` with
     `test_ddl.py:62–67`, which pins the pragma difference item 3 changes.

9. **[IMPROVEMENT] Item 2 moves the lease inside the handler and does not say how the dispatcher
   knows not to take one.** `server._connection` (lines 183–197) leases for every `Access.READ`
   before the handler runs, and the request's deadline reaches the core read only through the
   leased handle (`dispatch._read_call` → `pool.lease_deadline(db)`, `dispatch.py:153–161`), which
   under item 2 does not exist yet when the first two checks run. So the build needs a
   classification under which the dispatcher hands these two methods no connection, and the
   deadline passed to the handler directly. Both land in `methods.py` and in `architecture.md`'s
   paragraph "classified once, beside its handler, as a read or a write", which the brief does name
   for restating. Say which: a third `Access` member, named, is the form that keeps "a method cannot
   arrive unclassified" true.

10. **[IMPROVEMENT] Say which instant a queued row's `at` records.** `log_event` stamps
    `timestamp()` at the `INSERT` (`records/memory.py:260–264`). In a batch the insert is the
    batch's, so a `call` row that "now lands behind a held write lock" (item 7) would carry the
    time the lock was released, and every row of a batch one instant. The wedge account item 7
    restates, and the per-minute query in the research note's §6, both read `at` as when the call
    happened and match it against `hook.log`. Suggested, in item 3: *"A row's `at` is stamped when
    the row is built — by the read for its events, at the seam for a `call` row — so a row
    committed late says when its call happened. `event.id` is the order, as it was."*

11. **[IMPROVEMENT] Done-when 2's "no read is refused and no `call` row is dropped" is counted by
    name-matching the shipped service's internals, so on the build both pass without measuring.**
    `hook_concurrency_phases.py:126–135` takes every `in_one_transaction` call the timed service
    recorded and classifies it by the qualname of its `work`: `"surface" in work` and not
    `immediate` is a push's first attempt, `"AccessLog" in work` is a `call` row, and line 154
    looks for `"EventBatcher"`, the prototype's class. On the build no transaction's work is the
    access log's, so the report reads "dropped: 0 of 0"; the batch line prints only if the build
    happens to reuse the prototype's name; and `hook_concurrency_timed_service.py:45` patches
    `reads._prepare`, a private name whose removal makes the timed service fail at import. Item 8
    calls the three "re-runnable on any machine from a checkout", which is true only of the
    checkout they were written against. Suggested. Done-when 2: *"counted from the wire and the
    store, not from the service's internals: no request answers an error; after the service has
    stopped, `surface_call` rows and `call` rows with `method = 'memory_surface'` each equal the
    pushes sent."* Item 8: *"The phases harness's counters are restated against the build's seams
    in this milestone, and it reports the two store counts above on either tree."* Note too that
    `hook_concurrency.py:245–247` reads the `call` rows the instant the burst returns, which under
    posting can precede the last batch; it should read after a short settle or after the stop.

12. **[IMPROVEMENT] Done-when 3 cannot run as written at 100 at once, and need not include the one
    new cost item 3 puts on the margin's path.** (a) `m35_commit_path_margin.py` pairs the i-th
    service stamp with the i-th answer because "pushes are sequential" (lines 13 and 98); a burst
    breaks the pairing, and a batch's check is one instant for many requesters. Say that the stamp
    carries the item's `op_id` and the client stamps the same. (b) Item 3 moves the automatic
    checkpoint onto the event writer, so a batch crossing the page threshold runs it — WAL and
    database `fsync` — inside the `COMMIT` that every requester in that batch is waiting on. A run
    of 300 pushes may or may not cross the threshold. Add: *"each run is long enough that the event
    writer checkpoints at least once, and the note says whether the largest path is a batch that
    did."*

13. **[IMPROVEMENT] Nothing measures a write verb during the burst, and the event writer changes
    who wins the write lock.** The store's writer waits for SQLite's lock by polling, pausing from
    1 ms up to 25 ms (`transactions.py:168–193`). The event writer never polls in steady state: it
    asks for the lock the moment its own `COMMIT` returns, with the next batch already queued. In
    the prototype about 150 batches at 10–16 ms p50 ran inside a burst of about 2.1 s, so on those
    figures the lock is held for most of the burst and the polling writer has to land in the gaps
    between batches — an inference from the note's numbers, which is why this asks for a
    measurement. Today the writer competes with other pollers on equal terms. This is the
    deployment's ordinary condition — the
    agents that push also write — and the cost of knowing is one request. Suggested addition to
    done-when 2, with no mechanism asked for: *"A `memory_remember` sent 100 ms into each burst, on
    both trees: its latency is recorded without a bar, and the build does not answer it
    `store_busy` where the shipped service answers."*

14. **[IMPROVEMENT] The invariants list has one test that depends on timing and omits four
    properties the items state.**
    - "Batching" (lines 9531–9532): *twenty concurrent calls in fewer than twenty transactions* is
      a statement about scheduling, not about the mechanism, which promises only that what queues
      while a batch commits or waits is committed together. Deterministic form: *"With the write
      lock held while twenty `surface` calls queue, they are committed in one transaction once it
      is released"* — the same fixture as the next bullet.
    - Missing: a requester cancelled while it waits leaves no row (item 5); a committed item whose
      payload is refused at validation fails its own request and its batch commits (item 3 — the
      list has only the posted half); pushes answer while the store writer's connection lock is
      held with no transaction open, which is item 3's whole reason for a private connection and
      the one place the brief departs from the prototype; and a store taking pushes and no writes
      has its WAL checkpointed, item 3's reason for the pragma change.

15. **[NITPICK] "What was found" compares 140 a second with 110 and 101 across two arms.** Lines
    9439–9442. The pool-8 and pool-16 rows of the note's §5 ran with onnxruntime at one thread,
    whose pool-4 row is 144, not 140. Suggested: *"With onnxruntime at one thread the same
    prototype served 144, 110 and 101 a second at pools of 4, 8 and 16."*

16. **[NITPICK] The paragraph names one difference between the prototype and the brief and there
    are two.** Line 9443. The note's §5 has the prototype commit "on the writer"; item 3 uses the
    access log's connection. Suggested: *"The prototype held its lease until its events committed
    and committed them on the store's writer; this brief does neither, so done-when 2 measures
    the build and not the prototype."*

17. **[NITPICK] `synchronous = NORMAL` is justified for the semantic kinds by the access log's
    concession.** Lines 9483–9485. `schema.md:990` concedes the last few `call` rows as "already
    inside best-effort"; `surface_call`, `surface` and `search` are not best-effort and today
    commit `FULL`. The reason that holds for them: a later `amend`'s `FULL` commit on the writer
    syncs every WAL frame before it, so a durable `amend` never lacks its `surface`, and what a
    power loss can take is trailing pushes with nothing after them. One clause saying so.

18. **[NITPICK] Done-when 2's wording.** "Within 5 ms of the shipped service's" (line 9558) reads
    two-sided; "no more than 5 ms above" is the bar meant. And "every push answers before its
    deadline" is the one absolute clause on a host `FINDINGS.md` records as busy: have the phases
    harness print the load average per arm, as `hook_concurrency.py:274` does, and treat a run in
    which the shipped arm misses that clause too as void rather than as the build failing.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-11-30

**Summary judgment.** All eighteen round-1 findings are applied, and I checked each against the
section as it now reads (lines 9405–9641): the ownership rule, the batch's budget, the shutdown
order, the event writer's stop, the normative list and the wire-and-store counting are specified
well enough to build from, and no decision is reopened below. What remains is narrower. One
invariant contradicts the mechanism item 3 describes — the wording is the one I proposed in round 1,
finding 14, and it is wrong for a batch whose membership is fixed before its `BEGIN`. One ship bar
is a median of three samples. Item 2's first mechanism has no covering property. The rest are nits.

Basis: the section; round 1; the research note; the rubric's code files plus `holders.py`,
`events.py`, `lifecycle.py` and `mcp/connection.py`; the cited sections of `retrieval.md`,
`architecture.md` and `schema.md`; `m35_commit_path_margin.py`, `hook_concurrency_phases.py` and
`research/m35-implementation-evidence.md`; and `~/Zikaron-m44`'s `core/store/event_batch.py`,
`service/dispatch.py:158–165` and `service/server.py:205`, which bear out the two things "What was
found" says of the prototype (lease held for the handler, events on the store's writer). I ran
nothing; the four guard-test passes, the line widths and the `synchronous` measurement are taken as
reported.

### Findings

1. **[IMPROVEMENT] The "Batching" invariant is false of the event writer item 3 describes, because
   the brief never says when an item joins a batch.** Item 3 (lines 9490–9493): the event writer
   "takes everything queued, commits it in one `IMMEDIATE` transaction, and while that commits the
   next batch accumulates"; a batch has a budget "from its own `BEGIN`". The "Deadlines" invariant
   (9582–9583) speaks the same way: "while its batch waits for the lock, and while the batch before
   it commits". So membership is fixed when the writer takes the queue, before `BEGIN` — which is
   also what the measured prototype does (`event_batch.py:48–50`, the swap precedes the
   transaction). Under that, "Batching" (9575–9577) cannot hold: with the lock held, the first
   `surface` to finish its read wakes the writer, which takes a batch of one and starts polling;
   the other nineteen accumulate as the next batch; on release there are two transactions, not
   one. A test written from the invariant is red on a correct build, and the way to turn it green
   is to gather the batch once the lock is held instead — a different mechanism, under which "its
   batch's budget" (item 7), "every item still in it" (item 5) and "while its batch waits for the
   lock" all need new meanings, and a `call` row queued 10 ms before a refusal is dropped having
   waited 10 ms. The builder should not be choosing between them. Suggested, keeping the measured
   shape. Item 3, after "so no timer sets a batch's size": *"A batch is what was queued when the
   event writer took it, before its `BEGIN`; whatever queues while it waits for the lock or
   commits is the next batch."* Invariant: *"**Batching.** With the write lock held and one batch
   already waiting for it, twenty `surface` calls that queue behind it are committed in one
   transaction, the one after that batch's, once the lock is released, each call's `surface_call`
   present exactly once with its own `surface` rows."*
   **The same decision empties one clause, and the brief should say so.** Under take-before-`BEGIN`
   no committed item is still in a batch when its budget ends: a `search`'s budget starts after its
   embed and a `surface`'s deadline is at most one `BUSY_TIMEOUT_MS` from its dispatch
   (`dispatch.py:193`), both before the batch's `BEGIN`, so each requester's own bound cuts first
   and answers by item 4. Item 5's "answers every item still in it `store_busy`" (9531–9533) and
   the "Failure" invariant's first clause (9596) are then reachable only at the event writer's own
   seam, with a synthetic item whose bound outlasts the batch's. Suggested for item 5: *"A batch
   refused the write lock at its budget drops its posted rows. No committed item is normally still
   in it, since each one's own bound began before the batch's `BEGIN` and its requester withdrew
   it first (item 4); one a late timer left there answers `store_busy`."* — and the invariant says
   it is tested at that seam, so nobody hunts for the request that produces it.

2. **[IMPROVEMENT] Done-when 2's concurrency-1 bar is a median of three pushes.** Lines 9610–9612
   and 9617–9618: "`ZK_DIRECT=1 hook_concurrency_phases.py 100 3` and the same at 1". The second
   argument is rounds (`hook_concurrency_phases.py:25–26`), and a round at concurrency 1 is one
   push (lines 101–106), so "the same at 1" yields three latencies per arm, and "its p50 is no
   more than 5 ms above the shipped service's" compares two middle-of-three values on a host
   `FINDINGS.md` records at load 10–30, where the note's own c = 1 row spreads 15 to 24 ms. That
   clause guards the ordinary single-session user against the batch hop, so it should be able to
   fail for a reason. Suggested: *"and at concurrency 1 for 300 rounds, so each arm's p50 is over
   as many pushes as the burst arm's"*. The `memory_remember` "sent 100 ms in" has nothing to land
   inside at concurrency 1, where a burst is one push of about 15 ms: say it rides the 100-wide
   bursts only.

3. **[IMPROVEMENT] Nothing in the invariants list holds the embed outside the lease.** Item 2
   (9472–9474) and item 6 (9551–9552) both rest on it — "neither holds a lease while it waits …
   for its model"; "`memory_surface` and `memory_search` embed before they take one" — and it is
   the half of the mechanism a refactor regresses silently, since today's `reads.surface` embeds
   inside the function that is handed the connection (`reads.py:328`). "No lease is held across the
   wait for the write lock" (9578–9579) stays green with the embed back inside the lease, and so
   does every other bullet. Suggested bullet: *"**No lease is held across the embed.** With the
   encoder held, more memory read calls than the pool has connections all wait on it, and a
   `knowledge_list` sent meanwhile is leased and answers."*

4. **[NITPICK] Item 5's "It is one of `main`'s self-stopping tasks" reads as the event writer's
   own task, which cannot be what is meant.** Lines 9536–9541. `main` cancels every task in that
   list (`main.py:360–362`) before the context closes (`main.py:437`), so an event writer that sat
   in it would be cancelled before the drain the same item gives `ServiceContext.close`; and a
   listed task that *raises* is re-raised by `_raise_if_any_task_genuinely_failed`
   (`main.py:79–97`) as a process failure, not "a clean stop recorded as
   `reason=event_writer_failed`". The shape that satisfies both sentences is the load watch's.
   Suggested: *"A watch on its task is one of `main`'s self-stopping tasks, as
   `lifecycle.stop_on_encoder_failure` is on the load: when the task ends it logs the task's
   exception with its traceback, writes the stop line, unlinks and shuts the server down. The task
   itself is the context's, and `ServiceContext.close` is what stops it."* The traceback clause is
   there because `reason=event_writer_failed` alone names no cause, and today's stop logs one
   (`access_log.py:175`).

5. **[NITPICK] "With the access log's latched reporting kept" describes a change as a
   continuation.** Lines 9535–9536, and the invariant at 9590–9591 ("drops its posted rows and
   reports once"). Today a contention drop is silent — `access_log.py:151–153` reports only what is
   *not* contention, and `schema.md:957` says "Contention is dropped silently" — and the latch
   covers driver errors and refused payloads. Reporting a batch refused at a whole budget is the
   right call, since a lock held that long is a wedge where a lock busy at one instant was
   routine; but a builder holding the code beside "kept" finds the two disagree. Suggested: *"Either
   way its posted rows are dropped under the access log's latch — one log line per run of failures,
   cleared by the next batch that lands — which now covers contention too: a row dropped at once
   behind a busy lock was routine and silent, and a lock that outlasts a whole budget is not."*

6. **[NITPICK] Three statements the items falsify are in files the build has no other reason to
   open, and the normative list omits them.** `zikaron/core/events.py:51–54`, the `CALL` member's
   comment ("this row commits after it, in its own transaction"); `zikaron/mcp/connection.py:58–62`,
   the request timeout's rationale ("a read one budget for its lease and its retry"); and
   `schema.md:1311–1313`, §"Linked sessions"' paragraph "Honest limit on the session denominator"
   ("one answered `deadline_passed` rolls back by design" — the same phrase as the refused-push
   paragraph the list does name, where under item 4 nothing was written to roll back). Add the
   three to the list's last clause.

7. **[NITPICK] Done-when 3 lets the margin rise without limit, and M35 sized it as a share of the
   hook's deadline.** Lines 9628–9629: "stays above the largest path either run measures, or is
   raised to clear it". `research/m35-implementation-evidence.md:82–84` set 20 ms above a 15.81 ms
   maximum of sequential pushes and justified it as "1% of the hook's 2 s". Item 4 now puts a
   batch's inserts and the waking of every requester it committed on that path, and the prototype's
   batch commit was 10–16 ms at its *median* (note §5), so the burst run will very probably exceed
   20 ms and may do so several-fold. The constant binds every push, single-session ones included.
   One sentence keeps that a decision rather than an arithmetic result: *"The note states the new
   margin as a share of the hook's 2 s; past 100 ms, 5%, the distribution goes to the operator
   before the constant moves, the alternative on that side being the claiming check after the
   inserts."* The figure is mine and is the operator's to change.

Outside the artifact, for the same sweep: `FINDINGS.md:159–161` still says the pool's size is
"awaiting the operator's confirmation", which the brief's first paragraph quotes as given.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-11-30

**Summary judgment.** All seven round-2 findings are applied as reported, and I checked each against
the section as it now reads (lines 9405–9663): the batch's membership and the clause it empties, the
restated "Batching" and the new embed invariant, the watch on the event writer's task, the latch
that now covers contention, the 300-round concurrency-1 arm and the margin's escalation line agree
with one another and with the code. The mechanism is buildable as written, and nothing below reopens
it. What remains is one class for the third round running — text the items falsify that the list of
what the build writes does not name — and this time two of the passages are the ones an operator
diagnoses from, which is why it is above a nitpick. The other two findings are a sentence each and
ask for no mechanism.

Basis: the section; rounds 1 and 2; the research note; the rubric's code files plus `holders.py`,
`core/store/deadline.py`, `dispatch_knowledge.py`, `dispatch_reminder.py`, `service/log.py`,
`hook/reminder.py` and `hook/push.py`; the cited sections of `retrieval.md`, `architecture.md` and
`schema.md`; `README.md`'s Files-and-logs and When-something-is-wrong sections; the three
`hook_concurrency*` harnesses and `m35_commit_path_margin.py`; `tests/test_design_pointers_resolve.py`.
I ran nothing; the four guard-test passes and the line widths are taken as reported. Read and found
as the brief says: `core/events.py:51–54`, `mcp/connection.py:58–68`, `schema.md:1308–1317`, that
`m35_commit_path_margin.py`'s default source store is gone, and `FINDINGS.md`'s pool line.

### Findings

1. **[IMPROVEMENT] Two passages of `README.md` that items 5 and 7 falsify are not on the list of
   what the build writes, nor is one docstring, and nothing in "Done when" would catch the next
   one.** Lines 9407–9431 are the whole of what the builder is told to rewrite; rounds 1 and 2 each
   added to them, and three more are outside them now.
   - **`README.md:1089`**, the troubleshooting row for a service that is running but stops
     answering: `deadline_passed` or `unanswered` "on every push with **no `call` rows** behind them
     in the event table is a request holding the store's writer, and the same run **with** `call`
     rows is every read connection taken". That is `architecture.md:1444–1459`'s wedge account,
     which item 7 has the build restate, in the document the VM's operator will open. Under item 7
     a `call` row waits out a write lock held for less than its batch's budget and lands, so a
     writer held for three seconds leaves a run of `deadline_passed` pushes *with* `call` rows —
     which the row as it stands reads as an exhausted pool. The build would ship a troubleshooting
     row naming the wrong wedge for the symptom this milestone exists for.
   - **`README.md:1021–1024`**: "A clean stop writes one `stopping: reason=…` line: `idle`,
     `store_replaced`, `socket_lost` …, `encoder_failed`, or `sigterm` / `sigint`". Item 5 adds
     `reason=event_writer_failed`. The list names `architecture.md`'s enumeration (lines 485–499)
     and not this one, which is the one a user reading `service.log` looks the word up in.
   - **`zikaron/core/store/deadline.py:7–9`**, the module docstring: the service's budget runs "from
     when the wait is asked for — a read's dispatch, a write's own `BEGIN`". Under item 2 a
     `memory_search`'s starts after its embed, and item 3 adds a batch's own `BEGIN`. The build
     calls `Deadline.budget()` and has no other reason to open the module — round 2's finding 6
     again, one file further out.

   Suggested, in the list's last clauses: *"… `mcp/connection.py`'s rationale for its request
   timeout, and `core/store/deadline.py`'s module docstring on where a budget starts;
   **`README.md`**'s list of `stopping: reason=…` values under Files and logs, which gains item
   5's, and its troubleshooting row for a service that is running but stops answering, the wedge
   account's second copy, restated with `architecture.md`'s (item 7); and `schema.md` §"Linked
   sessions"' paragraph …"*. **Write the README passages descriptively, as above, and not in the
   `§"…"` pointer form**: `README.md` exists more than once in the tree, and
   `test_no_pointer_names_a_filename_this_tree_has_twice` (`tests/test_design_pointers_resolve.py:257`)
   reddens on the first such pointer outside `reviews/`.

   **And close the class instead of its instances**, as M41-2's brief does at lines 8799–8802. A new
   done-when 4, the reviewer line becoming 5 — nothing cites the last item by number, where "What
   was found" and item 4 cite 2 and 3: *"Every passage in `design/`, `README.md`, `CLAUDE.md`,
   `FINDINGS.md`, `zikaron/` and `tests/` that states a fact items 1–7 contradict is rewritten,
   judged by meaning, not by match. The briefs above, which record what each milestone shipped, are
   excepted. The list under "Normative, written by the build" seeds that sweep and does not bound
   it."*

2. **[NITPICK] Done-when 3 moves a constant that a second hook-called method shares, and sizes its
   escalation by one hook's deadline.** Lines 9647–9652. `DEADLINE_MARGIN_MS` reaches
   `knowledge_remind` through the same `caller_deadline` (`dispatch_knowledge.py:688–693`,
   `dispatch.py:200`; `architecture.md:2481–2482`, "less the margin"), and that hook waits 1 s, not
   2 (`hook/reminder.py:39`). Its path has no `COMMIT` and no batch, so whatever the burst run adds
   to the push's path is added to the reminder's margin for nothing, and "past 100 ms, 5%" is 10%
   there. Nothing needs building — one constant is the cheaper choice, and the reminder answers in
   a registry read — but the builder should not be the one deciding whether to split it, and the
   threshold should say whose deadline it is a share of. Suggested, after "as M35 did at 1%": *"The
   constant stays one, so it is `knowledge_remind`'s margin too, on a hook that waits 1 s and whose
   path has no `COMMIT`; the note states the share of each."*

3. **[NITPICK] Item 5 names two ways a batch fails, and the primitive has a third.** Lines
   9536–9544: refused the lock at its budget, or failed after its claim. `_begin_immediate_by_polling`
   also raises a refusal that is not contention at once (`transactions.py:187–189`) — the first of
   the "three places" `in_one_transaction`'s docstring names — before any item is claimed. "Either
   way" then covers neither half: the posted rows are not said to be dropped, and the committed
   items are unclaimed, so absent a rule their requesters wait out their own bounds and answer
   `deadline_passed` or `store_busy` for a driver failure. `architecture.md` §Errors rules that out
   for a read today — "map contention, propagate everything else", and a failure that is not
   contention "keeps its own code past the deadline, so a defect is never masked as lateness" — and
   the brief keeps both sentences. No mechanism is asked for: the `except` exists either way, and
   only its scope is unstated. Suggested, replacing the sentence that begins "A batch that fails
   after its claim": *"A batch that fails any other way — a `BEGIN` refused for a reason that is
   not contention, an insert, the `COMMIT` — gives each committed item still in it, claimed or not,
   the failure the primitive's failure map names, as a read's own failure does today."* "Either
   way" becomes "In each case", and the "Failure" invariant's second clause reads *"a batch that
   fails any other way gives each committed item still in it its mapped code"*, tested where it is
   tested now.

Outside the artifact, for the build: `architecture.md:485–487`, the enumeration item 5 extends,
already omits `socket_lost`, which `README.md:1022` and `lifecycle.py:127` both have.

VERDICT: NEEDS_CHANGES

## Round 4 — 2026-11-30

**Summary judgment.** All three round-3 findings are applied as reported, and I checked each against
the section as it now reads (lines 9405–9674): the widened list with its README passages written
descriptively, the sweep in done-when 4, item 5's "any other way" class with its invariant, and the
shared margin all agree with the code and with one another. The mechanism is buildable as written
and matches the note's evidence; I would hand this brief to a builder as it stands. Five nitpicks
remain, each a clause or a sentence, and none changes what is built.

Basis: the section; rounds 1–3; the research note; every code file the rubric names plus
`holders.py`, `ownership.py`, `service/log.py`, `hook/push.py`, `hook/rpc.py` and `test_ddl.py`;
`retrieval.md` §"One read is one transaction", `architecture.md`'s six cited sections and
`schema.md`'s cited sections; `README.md`'s two passages; the three `hook_concurrency*` harnesses,
`m35_commit_path_margin.py` and `tests/test_design_pointers_resolve.py`. I ran nothing; the four
guard-test passes and the line widths are taken as reported. Re-derived and found sound: item 5's
"no committed item is normally still in it" (a caller's deadline is refused past one
`BUSY_TIMEOUT_MS` at `dispatch.py:193`, and the hook sends at most 4.5 s); the cycle argument with
the event writer added; the shutdown order against `main.py:328–437`; the watch's shape against
`stop_on_encoder_failure`; and done-when 2's harness sending a 2 s `deadline_at_ms`
(`hook_concurrency_phases.py:74`).

### Findings

1. **[NITPICK] The section's first sentence cites, in pointer form, the whole title that the same
   sentence has the build retitle.** Lines 9407–9409. A pointer resolves by containment in the
   target's text (`tests/test_design_pointers_resolve.py:252`), and outside `reviews/` two places
   carry the whole title as a pointer: M35's brief at line 4562, which the parenthetical moves to
   the short form, and this sentence. So the build's first gate run after the retitle reddens on
   the M44 brief itself. Suggested, as line 9452 already cites it: *"Normative, written by the
   build: **`design/retrieval.md` §"One read is one transaction"**, retitled past those first
   words, which stay what the corpus cites (`build-plan.md`'s M35 brief cites the whole title and
   moves to the short form), and its consequences restated as items 1–4 make them;"*. Do not quote
   the old tail in its place: it stops being verbatim at the same edit.

2. **[NITPICK] Item 2 leaves a `surface` that carries no `deadline_at_ms` between two rules.**
   Lines 9481–9485. `architecture.md:1410` says "Absent, a `surface` has no deadline and takes the
   `search` budget", and `caller_deadline` answers `Deadline.budget()` at dispatch for it
   (`dispatch.py:187–188`). Item 2 has the dispatcher read `surface`'s deadline "as it does today"
   and moves `search`'s budget to after its embed. So such a `surface` either keeps a budget from
   dispatch — the architecture sentence stops holding, and it alone answers `store_busy` on an
   idle store when a cold load outlasts the budget, which round 1's finding 4 closed for `search`
   — or follows `search`. Only tests and a hook older than the parameter send one
   (`hook/rpc.py:158` always sends it), so little rides on which; the builder should not be the
   one choosing. Suggested: *"`memory_search`, whose caller sends none, and a `surface` that
   carries none, take the service's budget for the lease and the batch from after the embed, as a
   write takes it at its `BEGIN`, so an embed that outlasts the budget, a cold load, leaves each a
   whole one."* And under "Deadlines": *"`memory_search`'s budget, and that of a `surface`
   carrying no deadline, starts after its embed."*

3. **[NITPICK] Two clauses of done-when 2 judge one observation differently.** Lines 9638–9643.
   "No request answers an error" covers the `memory_remember`, while the last clause fails the
   build on its `store_busy` only "where the shipped service answers it" — so a burst in which
   both arms refuse it fails by the first clause and passes by the last, and "answers it" also
   reads as "answers it `store_busy`". Suggested: *"no push answers an error, and every push
   answers before its deadline; … and the build does not answer the `memory_remember`
   `store_busy` in a burst where the shipped service served it, its latency recorded on both."*

4. **[NITPICK] Two sentences stranded by earlier rounds' insertions.** (a) Line 9502, "It has two
   entries:" — the subject was the event writer until rounds 1 and 2 put three sentences about a
   batch ahead of it, and it now reads as the batch. *"The event writer has two entries:"*.
   (b) Lines 9433–9435 list `schema.md` §"Linked sessions"' paragraph after the code and
   `README.md`, apart from the `schema.md` clause at 9420–9425; move it there, after the D30
   ground, so the document's passages are one group.

5. **[NITPICK] The `socket_lost` omission is not held by done-when 4, whose predicate does not
   reach it.** The brief for this round says round 3's outside note is held for the build under
   done-when 4. Lines 9661–9662 bind the build to passages stating "a fact items 1–7 contradict",
   and no item contradicts an enumeration that lacks `socket_lost`; neither the section nor
   `FINDINGS.md` names it, so it lives only in this file. The builder already rewrites that
   enumeration for item 5's reason. Suggested, lines 9418–9420: *"… and the paragraph naming the
   clean-stop record's reasons under §"Validation: unknown keys per file, ranges on the effective
   config", which gains item 5's, and `socket_lost`, which `README.md`'s list and `lifecycle.py`
   have and it lacks;"*.

Outside the artifact, for the sweep done-when 4 already requires: `zikaron/service/ownership.py:29–32`
sizes `PREDECESSOR_WAIT_SECONDS` on "the close after it is short", which item 5's drain makes up to
one `BUSY_TIMEOUT_MS` when posted rows are queued behind a held write lock. The constant still
covers it, since a `shut_down` that spends its own 5 s forces the exit and skips the close; the
sentence is what moves.

VERDICT: APPROVED

## Round 5 — 2026-11-30

**Summary judgment.** All five round-4 nitpicks are applied as reported, and I checked each against
the section as it now reads (lines 9405–9675). The edits agree with the code and the design corpus,
none of them strands a sentence or contradicts another part of the brief, and a fresh pass over the
whole section against the note, the cited design sections and the code it names found nothing a
builder would have to decide and nothing that would change what ships. I would hand it to a builder
as it stands.

Basis: the section; rounds 1–4; the research note, all six sections; `service/dispatch.py` and
`service/methods.py` whole, every `Access` classification under `zikaron/`, `core/store/ddl.py`'s
pragma block, `core/store/deadline.py`, `mcp/connection.py`'s timeout rationale, and the
`socket_lost` sites in `lifecycle.py`, `service/log.py`, `README.md` and `architecture.md`;
`retrieval.md` §"One read is one transaction", `architecture.md` §"Validation: unknown keys per
file, ranges on the effective config", §"The service's connections" and §"A push the agent never
saw is never recorded as shown", and `schema.md` invariant 10 and §"Linked sessions". I ran nothing;
the four guard-test passes are taken as reported, and so is the line width, which I read as a claim
about the body, since the section's heading is 117 characters and cannot wrap, as M35's and M39's
cannot.

What each applied edit was checked against:

- **The first sentence.** `retrieval.md:240` carries the whole title; every pointer to it outside
  `reviews/` is the short form except `build-plan.md:4562`, the one the parenthetical moves. The
  sentence no longer quotes the tail, so the retitle reddens nothing in this brief.
- **A `surface` carrying no deadline.** `caller_deadline` answers `Deadline.budget()` at dispatch
  for an absent value today (`dispatch.py:186–188`), and `architecture.md:1410` gives such a push
  "the `search` budget"; item 2 and the "Deadlines" invariant now give both the same budget from
  after the embed, so that sentence stays true and neither verb answers `store_busy` on an idle
  store after a cold load. The MCP client's 10 s request timeout still clears it by the reasoning
  it already uses for a write, whose budget also starts after its embed, so only the rationale's
  wording moves, which the list names.
- **Done-when 2.** "No push answers an error" and the `memory_remember` clause no longer judge one
  observation twice, and "served it" cannot be read as "answered it `store_busy`".
- **"The event writer has two entries:"** and the `schema.md` group: each reads as its subject now,
  and §"Linked sessions"' paragraph (`schema.md:1308–1317`, "rolls back by design") is beside the
  refused-push paragraph that shares its phrase.
- **`socket_lost`.** `architecture.md:485–487` lacks it; `README.md:1022` and `lifecycle.py:127`
  have it; the paragraph is under the heading the brief names.

Re-derived on the fresh pass and found sound: every figure in "What was found" against the note's
§2, §3 and §5; that the embed outside the lease is the measured shape and not a new one (note §5,
"The query is embedded before the pool lease", with its 186 ms embed queue recorded there), so the
one concurrency the pool used to throttle is inside what done-when 2's bar was sized from; that
`memory_fetch` and the five consolidator methods are `Access.WRITE` and every remaining `READ` is
the knowledge index's, so "the two memory read verbs" is exhaustive and the scope fence's list is
right; that `ACCESS_LOG_PRAGMAS` sets `synchronous = NORMAL` and `wal_autocheckpoint = 0`, the two
values item 3 keeps and changes; and that nothing in `schema.md` orders by `at` where item 3's
build-time stamp would reorder it, `event.id` being the stated order at lines 1333 and 1372.

### Findings

None.

VERDICT: APPROVED
