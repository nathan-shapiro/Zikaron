# Review — M48 brief: promotion keeps an entry's own prose unless the consolidator passes the half it changes

Artifact: `design/build-plan.md` §"M48 — Promotion keeps an entry's own prose unless the
consolidator passes the half it changes" (lines 10735–10879, to the line before §"Standing notes
for whoever picks this up"). Tree: the worktree `~/ZikaronTesting/Zikaron-m48-promote`, on M47's
commit, which the brief gives as `268bd6d`. Reviewer: memory-reviewer.

## Round 1 — 2026-12-29

### Summary judgment

The shape is right and small: the wire is untouched, the composition is the service's, the
stored-gist bound stays behind the receipt, and both fences are honest about what they leave out.
It is not yet a brief a builder can execute without re-deciding. One done-when item cannot be met
as written — the test named for the version match cannot go red under the mutation named for it —
and the bar that decides the milestone has two readings, no command behind its number, and a
description item that drops the one condition M34 measured as binding only there. Every fix below
is a sentence or a clause of the brief, one test, or one mode of the script; none asks for new
machinery.

**What was and was not checked.** This agent has no shell, so nothing was run. Read: the section
and §M47 above it; `zikaron/core/consolidation/{verbs,authorization}.py`,
`zikaron/service/{dispatch_consolidation,dispatch,params}.py`, `zikaron/mcp/consolidator.py`,
`zikaron/core/indexing/{writes,chunking}.py`, `zikaron/core/records/receipts.py`,
`zikaron/core/store/transactions.py`, the consolidator prompt in `zikaron/install/assets.py`;
`design/architecture.md` §§"Consolidator tool surface", "Validation precedence", "Errors", "The
service's connections"; `design/indexing.md` §"Implementation constraints";
`research/m47-live-run.md`; `experiments/m47_consolidator_transcripts.py`;
`tests/test_consolidation_promote_by_reference.py`, `tests/test_install_consolidation_loop_prose.py`,
the promote pin in `tests/test_mcp_tool_descriptions.py`, one test of `tests/test_service_writer.py`;
and `fastmcp/tools/function_tool.py` in the worktree's `.venv`, for finding 10. No transcript was
opened. The figures the brief says were verified are taken as verified.

### Findings

1. **[BLOCKER] The test named for the version match cannot go red under the mutation named for
   it: rung 4 answers that interleaving first.**
   `build-plan.md:10787-10790` writes the composed record "only if the row the ladder loads has the
   version the composition read"; `:10824-10826` tests it by amending the entry between the
   service's read and the transaction; `:10834-10835` requires that test red with "the version
   match removed". It will stay green. The call presents the version it was served, V; the service
   reads V; the amendment moves the row to V+1; inside the transaction
   `authorization._version_conflicts` (`authorization.py:177`) compares the loaded V+1 with the
   presented V and returns the conflict, before anything that compares against the composition's
   version can run. Delete the match and the same test gets the same conflict and the same nothing
   written. The match decides only where the loaded version equals the presented one and differs
   from the one read — and with a committed read and versions that only grow, that needs a caller
   presenting a version that did not exist when the service read the row, with a receipt for it.
   No sequence of the four tools produces that. So the builder either finds the done-when
   unmeetable or invents the state, which is the re-deciding this brief exists to prevent.
   The same sentence leaves the answer undefined: "answers as a conflict naming the current record,
   and writes nothing" comes after rung 4 has passed, so `record_version_conflict` would log a
   `version_conflict` event whose presented version *is* the current one — a non-conflict in D30's
   signal — and mint a receipt, which is not "writes nothing".
   **Suggested change**, either of:
   (a) Keep the match as the structural guard and say what it is: "Rung 4 already answers an entry
   amended between the read and the transaction, since the call presents the version read. The
   match holds the remaining case — the two reads disagreeing while the presented version is
   current — which the tools cannot produce; it raises, as `_apply_merge` does for a missing
   target, and everything rolls back." Then two invariants in place of the one: the amended-in-
   between interleaving answers the ordinary conflict and writes nothing (it names no mutation of
   the match); and the match is driven directly with a state the test fabricates and says it
   fabricates — the row at V+1, a consolidator receipt planted at V+1, the call presenting V+1,
   the read having seen V — red under "the version match removed".
   (b) Drop the in-transaction match: compose only when the version read equals `expected_version`
   (otherwise prepare nothing, since rung 4 or an earlier rung will answer, and the embed is
   saved), state the argument in `architecture.md` — committed read, monotonic versions, rung 4 —
   and take "the version match removed" out of the mutation list; a call the ladder authorizes
   with nothing prepared raises.
   (a) keeps "asserted, not argued", so I would take it.

2. **[IMPROVEMENT] The bar counts "kept verbatim" without saying of what, and the two readings can
   decide differently.**
   `:10857-10859`. The reference set is defined by content — the 22 whose *content* `a25ec294`
   changed (`:10751-10752`) — but "entries … kept verbatim" reads as the whole entry. An
   `updated_gist`-alone promotion of a reference entry leaves the instruction in its content exactly
   where `adb97c59` left it, is not "verbatim", and so counts toward the bar being met. Item 3 now
   sends every promoted gist through the gist rule, and M47's run read 2 to 6 of 44 kept gists as
   carrying a verdict, so a few such calls are the expected case, against a threshold of 11 of 22.
   **Suggested change**: "more than half **with the entry's content kept byte for byte** — by
   reference, under `updated_gist` alone, or retyped identically"; and in the prediction, "changes
   the content of some".

3. **[IMPROVEMENT] The number the bar reads has no command.**
   Item 5 (`:10810-10814`) splits one consolidator's calls. Nothing it prints is the reference set
   or a count over it, and the script as it stands has no cross-run comparison
   (`experiments/m47_consolidator_transcripts.py:222-275` reports per transcript; `--entry` asks
   one in-context question). So the 22 rests on a derivation that is not in the tree, and the
   builder re-derives it and the bar by hand, finding 2's choice included.
   **Suggested change**, added to item 5: given the two reference session directories, the script
   derives the reference set — entries `adb97c59` promoted by reference whose content `a25ec294`'s
   own single-entry promotion changed, each against the record that consolidator was served —
   prints its size, 22, as the control, and for the run under test prints how many of the set it
   promoted alone and how many of those kept the content byte for byte. Two more controls, as
   M47's done-when had them. Run on `1341c38b` after the change it still prints
   `research/m47-live-run.md` §2's row (44, 0, 15; 0 characters; 44/0/0): the script reads
   `call.arguments.get("gist")` today (`:249`), so on an M48 transcript an unported read classes
   every promotion as by reference with 0 characters — the first prediction confirmed, and the bar
   failed, by a bug. And the set's 22 uuid prefixes go into `research/m48-live-run.md` when
   derived: `a25ec294`'s transcript is another project's Claude Code session, kept only as long as
   that harness keeps it.

4. **[IMPROVEMENT] Item 4's list drops the condition M34 measured as binding only in the
   description.**
   `:10807-10809`. The list is "the two parameters, what omitting each means, that each is passed
   only to change that half, and the condition — the entry's text read in full". M47's description
   carries a second condition, pinned by `tests/test_mcp_tool_descriptions.py:143-144` with its
   reason in the docstring above it: "fits only an entry whose gist and content already satisfy" —
   stated only in the prompt, it "did not bind: a replay promoted 41 entries in place, verdicts and
   an order among them". Written from item 4's list, the description gains an efficiency rule
   (pass a half only to change it) and loses the quality one (omit a half only where the entry's
   own already satisfies the rules) — in the text read as the call is built, in the milestone
   whose finding is that the condition "was read and not applied". "Says the same" does not carry
   it; the enumeration is what a wording author works from.
   **Suggested change**: add to the list "and M34's condition, per half: a half is omitted only
   where the entry's own already satisfies the authoring rules", and say the pin's second phrase
   moves to the new wording rather than being deleted. 414 characters are free; if both conditions
   and both parameters do not fit, the brief should say which sentence of M47's description pays.

5. **[IMPROVEMENT] "Refuted" and "it ships" are not reconciled, one refutation has no instrument,
   and the waste the prompt warns of has no row.**
   `:10861` says at half or under "it ships"; `:10867-10869` says the milestone is refuted by a
   single verbatim promotion carrying prose. A run under the bar with one byte-identical retype is
   both. State what each refutation does.
   - *A kept stored half not in context*: stops and goes to the operator, as M47 — implied; say it.
   - *A composed record whose kept half differs from the presented version*: no transcript shows
     it. The written record is in the store, and item 5's script reads "never from the store".
     Either the script takes the run's `memory.db` and compares each composed record's kept half
     with the served record's, counts only, or this leaves the live list and stays where it is
     already asserted, in the second and fourth invariants.
   - *A verbatim promotion carrying prose*: under M48 there are two ways to overpay — the
     byte-identical spelling, and a half passed unchanged beside one that changed — and item 5's
     split (`:10811-10812`) has a row for the first only. "Both" does not separate both-changed
     from gist-changed-content-retyped, which is what the prediction's "a corrected gist carries
     no content" (`:10854`) and item 3's "passing a half unchanged buys nothing" are about. Add the
     row — halves passed byte-identical to the served record's, with their characters. I would
     make a nonzero count *reported*, with the sentence that says a half is passed only when it
     changes going back to memory-reviewer, not a refutation: nothing in the mechanism is wrong
     when a consolidator overpays.

6. **[IMPROVEMENT] "The mechanism is the form's cost" is stated as found; the note it cites says it
   cannot be told, and the design leaves that cost nearly where it was for the entries the bar
   reads.**
   `:10758-10761`. `research/m47-live-run.md` §2: "Whether the form causes that cannot be told from
   one run of each", for the reason the brief itself gives at `:10862`. And if the cost of
   correcting a content is the mechanism, M48 moves it from the whole entry to the whole content —
   by the brief's own shares, 90–94% of what it was (`:10766-10768`, `:10873-10874`). On the
   reference set, which is content corrections, the parameters change almost nothing; what is
   under test there is item 3's ask.
   **Suggested change**: "the likely mechanism", with `a7e8d588`'s 0 of 18 beside it; and under the
   bar one sentence — "a content correction still costs the content retyped, so on these entries
   the bar tests the prompt's check on every entry; the parameters are what make a gist-only
   correction cost a tenth" — so that a failed bar reaches the operator as *the ask did not
   overcome the cost*, with the 90–94% beside the count.

7. **[IMPROVEMENT] What would reopen a required gist is "the bar above", which is a content bar;
   and the gist bar sits under "not used as an indicator" with a consequence attached.**
   `:10876-10878`, `:10863-10866`. Whether a consolidator keeps contents verbatim says nothing
   about whether the gists it keeps carry verdicts, which is the only thing a required
   `updated_gist` would change. The measure that does is M47's, which the brief carries — in the
   list of things reported and not used, while saying it "opens its follow-up".
   **Suggested change**: take it out of that list and state it as this milestone's second bar,
   over **every gist kept as its entry wrote it** — in place, and now also in a new record under
   `updated_content` alone, which item 3 already recognizes (`:10803-10806`): more than one in
   five carrying a verdict or an order reopens the required gist with the operator. Point the
   fence at it by name.

8. **[IMPROVEMENT] "Before the transaction opens" does not say on which connection, and the naive
   reading is the read `design/architecture.md` §"The service's connections" forbids.**
   `:10783-10786`. A consolidator method runs on the writer, where "a statement issued outside a
   transaction while another task's is open runs *inside* it and reads its uncommitted rows", so
   "every statement a handler issues on the writer goes through it, reads included"
   (`architecture.md:1044-1051`). A bare `SELECT` on `db` ahead of `in_one_transaction` composes
   from a concurrent `amend`'s uncommitted half — the one case in which finding 1's match becomes
   reachable through the tools, when that amend rolls back. The tree has both lawful shapes: a
   transaction of its own on the writer (the knowledge writes' registry read, pinned by
   `tests/test_service_writer.py:454`), or a read on a pool lease released before the writer is
   taken (`next_group`'s snapshot plan).
   **Suggested change**: name one, and its cost — a second transaction on the writer is a second
   wait budget (`architecture.md:1096-1107`), a lease is a `store_busy` on an exhausted pool. If it
   is the writer, add the sibling of the knowledge test to the invariants. And name
   `zikaron/core/consolidation/verbs.py`'s module docstring in the header: its "Deciding it from a
   pre-transaction read would have been sound … but it buys nothing and adds a disagreement between
   two reads that would have to be handled somewhere" (`verbs.py:28-30`) is the road this
   milestone takes, and it shares no words with either of the sweep's predicates.

9. **[IMPROVEMENT] "M47's `tests/test_consolidation_promote_by_reference.py` passes unchanged in
   what it asserts" is false of one test in it.**
   `:10818-10819`. `test_gist_and_content_come_together_or_not_at_all` (`:272-296` of that file)
   asserts that one half with **one** `absorb` row is `bounds` — three cases, `{"gist": …}`,
   `{"content": …}` and `{"gist": …, "content": None}` — which is the call item 1 now accepts and
   composes.
   **Suggested change**: "that file's by-reference tests pass unchanged; its
   `test_gist_and_content_come_together_or_not_at_all` moves to two rows, where the refusal now
   lives". The refusal's `limit` text, "given with the other, or both omitted"
   (`dispatch_consolidation.py:359`), is also false where it now fires, since with two rows both
   omitted is refused too; the `bounds` row's edit should carry the new wording.

10. **[IMPROVEMENT] The compatibility sentence covers the wire and not the tool: an installed
    prompt older than this release meets renamed parameters, and what the tool boundary does with
    `gist=` and `content=` is unpinned.**
    `:10773-10775`. The five real projects run this repository's editable install (`FINDINGS.md`
    §"Where the stores are"), so from the day `main` carries M48 until each is re-installed, their
    consolidator definitions name `gist` and `content` to a tool whose schema has neither. If a
    call spelled the old way is refused at the boundary, the consolidator reads the schema and goes
    on, and nothing is lost. If the two arguments are dropped, the client sends `gist: null,
    content: null`, and a one-row call becomes a by-reference promotion that discards the
    rewritten text it was handed and answers success. I read
    `fastmcp/tools/function_tool.py:178-194` — input validated through a pydantic adapter over the
    function — and expect the refusal; I could not run it, and nothing in the tree holds it across
    the next FastMCP bump.
    **Suggested change**: one invariant — a `zikaron_memory_promote` tool call carrying `gist` or
    `content` is refused and sends no request (`tests/test_mcp_wire_contracts.py`) — and one
    sentence saying the window exists and is closed by that refusal and the re-install M47's
    release note already asks for. This is not a request to accept the old names.

11. **[IMPROVEMENT] Item 3 narrows what a kept half must satisfy from "every rule" to two, and the
    one dropped is the secrets rule.**
    `:10797-10799`. M47's prompt and description hold the by-reference form to "every rule there"
    and "every one of those rules" (`assets.py:116-117`, `consolidator.py:322-323`), and the
    section those words point at includes "Never record a secret or personal data"
    (`assets.py:209-212`). The brief's list is "both authoring rules — the gist's … and the
    content's". Wording written from it checks two rules on every entry and stops asking about a
    credential in a content promoted verbatim — in the milestone whose `updated_content` is the way
    to take one out while keeping the gist.
    **Suggested change**: "every rule of the authoring section — the gist's, the content's and the
    secrets rule, named — applies to each half it keeps".

12. **[NITPICK] Rung 1 for a passed half should not depend on the read.** `:10790-10793`. "A
    pre-read that finds no row … composes nothing and lets the ladder answer", read literally,
    skips the preflight, so an over-long `updated_gist` answers `bounds` when the named uuid has a
    row and `not_in_group` when it has none; rung 1 is "independent of store state"
    (`architecture.md:2316`). One clause: the passed half is held to its bounds on its own, before
    the read.

13. **[NITPICK] Zero rows.** `:10776-10781` gives one row and two or more. One half with an empty
    `absorb` is `bounds` today (the pair check runs first, `dispatch_consolidation.py:351-361`) and
    by the brief's rule becomes `not_in_group`. Say which; "as every empty `absorb` is" would do.

14. **[NITPICK] What a refusal calls the halves.** The service still names `gist` and `content` in
    `data.field`, and the consolidator's parameters are now `updated_gist` and `updated_content`.
    Item 3 should have the prompt carry the mapping, and widen M47's first refusal: a gist limit
    named in a refusal now also comes from an `updated_content`-alone call, whose remedy is to pass
    `updated_gist` too.

15. **[NITPICK] Where the wording is written.** `:10743-10745`, `:10832-10833`.
    `tests/test_install_consolidation_loop_prose.py` reads blocks 1–7 from
    `reviews/m47-consolidator-build-review.md`; M48 changes blocks 4 and 7 and one sentence outside
    any block. Name the file the new wording goes in — the build review's §"Wording" — and say
    those two pins read from there.

16. **[NITPICK] The run's model.** `:10844-10848` records the Claude Code version. The comparison
    is with two Sonnet 5.5 consolidators (`research/m47-live-run.md` §2); record the consolidator's
    model and hold it to theirs.

17. **[NITPICK] M47's owed check is written to M47's forms.** §M47 has `FINDINGS.md` §"Owed work"
    gain a field reading of "in-place promote calls … carry no prose". With both milestones in one
    release, one sentence here should have that entry written to M48's forms instead: the split by
    what was passed, and the contents kept verbatim that carry an instruction, read at `~/Memory`'s
    next large consolidation.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-29

### Summary judgment

Each of round 1's seventeen findings is applied, and applied as asked; I checked every one against
the section as it now stands (`design/build-plan.md:10735-10936`). The brief is close. One
done-when item is unmeetable again, and it follows from round 1's own fix: composing only when the
read matches the presented version makes the rung-6½ invariant's discriminating case — "a call
with a stale version" — a call that is never composed, so its test stays green with the deferral
removed. Two more would have the builder re-decide or would lean on the run the bar reads: the
reference set's predicate probably does not yield its control number, and the prompt is required
to tell the consolidator that passing nothing is "the common case". And the milestone measures
that rewriting came back without anyone reading what the rewriting did. Every fix is a clause or a
sentence of the brief.

**What was and was not checked.** No shell, so nothing was run. Read: the section, round 1, §M47
above it; `zikaron/core/consolidation/{verbs,authorization}.py`, `planning.snapshot`,
`serving.next_group`, `zikaron/service/dispatch_consolidation.py`, `server._refusal`,
`params.optional_str`, `zikaron/core/indexing/{writes,chunking}.py`, `receipts.spend`,
`zikaron/mcp/consolidator.py`, the consolidator prompt in `zikaron/install/assets.py`;
`design/architecture.md`'s promote entry, the consolidator ladder, §Errors and §"The service's
connections"; `design/indexing.md` §"Implementation constraints"; `research/m47-live-run.md`;
`experiments/m47_consolidator_transcripts.py`; `tests/test_consolidation_promote_by_reference.py`
and the promote cases and pins of `tests/test_mcp_wire_contracts.py` and
`tests/test_mcp_tool_descriptions.py`. Confirmed: an exhausted pool is `LockWaitExpired`, which
`server._refusal` answers `store_busy` (`server.py:201-209`), as the brief says; and the note's
figures the brief quotes — 44 / 0 / 15, 44 / 0 / 0, 22 / 18 / 4, 6% and 10%, 89,834 output tokens
over 67 groups for 1,341. No transcript was opened.

### Findings

1. **[BLOCKER] The rung-6½ invariant's test cannot go red under "the rung-6½ deferral removed": a
   call stale when it arrives is never composed, so there is no kept gist for either version of
   the code to refuse.**
   `build-plan.md:10869-10870` asserts the deferral by "a call with a stale version answers the
   conflict, not the bound"; `:10877-10878` requires that test red with the deferral removed, run.
   But `:10799-10803` — round 1's option (b) — composes and prepares only when the version read
   equals the version presented. A call presenting a stale version reads a different one, prepares
   nothing, and is answered by rung 4 whether the preparation defers a gist bound or raises it at
   once. The positive half does not discriminate either: a valid call over the bound answers the
   same `bounds`, same field, same counts, from the preparation or from the transaction. So the
   builder writes the test as worded, removes the deferral, and it stays green. M47's sibling test
   could be written this way because by reference the check sits inside the transaction; here the
   read gate has taken that case away.
   What does discriminate is a call whose read **matches** and which an earlier rung refuses —
   which is also the reason the brief gives for the rung, "the count is disclosed only to a caller
   whose receipt passed".
   **Suggested change**, replacing the invariant: "The entry's own gist over a lowered bound, kept
   by an `updated_content` call, is refused at rung 6½ and no earlier: **the same call presenting
   the entry's current version with no receipt for it** — the entry amended by a primary agent
   after the serve, its gist left over the bound — answers `no_read_receipt` and names no count; a
   call with the receipt answers `bounds` with the limit and the count, writes nothing, and the
   same call with `updated_gist` added at the same `expected_version` then succeeds." The first
   clause is red when the preparation raises; the last is the remedy item 3 teaches, as M47's
   test holds its own. A uuid outside the group at its current version answering `not_in_group`
   would serve as well. If the stale-version sentence is kept, it has to be the interleaved one —
   the amendment between the read and the transaction, as the fourth invariant already says.

2. **[IMPROVEMENT] The reference set's predicate, as written, probably does not produce its own
   control number.**
   `:10838-10842` defines the set as entries `adb97c59` promoted by reference "whose content
   `a25ec294`'s own single-entry promotion changed", and has the script print "its size, 22, as a
   control". The 22 is `research/m47-live-run.md` §2's, and that note partitions the 44 by the
   script's rows: "changed the content of 22, kept 18 in place, and merged or rewrote the gist of
   the other 4" — so its 22 are *gist kept, content changed*, and a promotion that rewrote the
   gist is counted apart whatever it did to the content. The brief's predicate takes those in. By
   §M47's own figures (`:10446-10449`, `:10705-10706`) `a25ec294` made 24 gist-changed
   single-entry promotions and 154 − 137 = 17 of them changed the content too, so any of the 4
   that is a gist rewrite more likely than not belongs to the set as defined, and the control
   prints 23 to 26. The builder then cannot tell a script bug from a predicate that never matched
   its tally, which is the case `FINDINGS.md`'s "state the predicate, never the tally" is about.
   **Suggested change**: "…that `a25ec294` promoted alone **with the gist kept byte for byte and
   the content changed** — the script's *gist kept, content changed* row, which is how the note
   counts its 22". That keeps every figure already written, `:10755` and `:10914-10915`'s "137 of
   211" included, which use the same convention. If the wider set is wanted instead, drop 22 as
   the control and record whatever it yields.

3. **[IMPROVEMENT] Item 3 requires the prompt to say that passing neither half "is the common
   case" — a base rate the retyping run contradicts, in the sentence the content bar then
   measures.**
   `:10816-10817`. The operator's rule is carried whole by the two clauses before it: a half is
   passed only if it changes, and passing one unchanged buys nothing and costs its characters.
   "The common case" adds a prior about how often the check should come up empty. On the
   snapshot's rows `a25ec294` kept 22 single-entry promotions in place and changed 43 (36 and 7,
   note §2), and 50 of 211 overall; it is the run this milestone wants back, and for it keeping
   was the minority. The milestone's finding is that a consolidator read the condition and kept
   everything, and the bar counts contents kept on 22 entries of which the wanted answer is "most
   changed". A prompt that says keeping is what usually happens leans on that count from the
   wrong side, and nothing in the verbatim saving needs it.
   **Suggested change**: "…and that neither passed, where the check changes nothing, costs
   nothing." No statement of how often.

4. **[IMPROVEMENT] The run is read for whether contents were changed and never for what the
   changes did to them.**
   `:10906-10923`. Both bars and every reported reading are about prose *kept*: contents kept
   byte for byte, gists kept as written, kept contents that carry an instruction. The milestone's
   effect is the other half — item 3 asks for a rewrite of every content that reads as an order —
   and a rewritten content becomes the live long-term record while the entry it came from is
   demoted. The same run of the same snapshot has already produced one consolidation-authored
   error, a wrong year in a merged gist (`research/m47-live-run.md` §2, last paragraph), and what a
   register-neutralizing pass drops is `FINDINGS.md`'s Q21, open, whose three scores are a fact
   dropped, a condition dropped and severity reduced. Both of the decisions a failed bar puts to
   the operator — keep by reference, or have every promotion retype — set how much gets rewritten,
   and he would take either without the one count that says what a rewrite costs.
   **Suggested change**, added to the reported list, no bar: "and, by reading each content this
   run changed in a single-entry promotion against the entry's own, how many drop a fact, a
   condition or a specific (a number, a path, a command, an error string), or state the finding
   more weakly than the entry did — counts and uuid prefixes; any nonzero count goes to the
   operator beside the content bar's." It is a reading of a few dozen diffs the run already
   produces.

5. **[NITPICK] The argument that goes into `architecture.md` is one rung short.** `:10804-10806`:
   "a presented version that is current at rung 4 was current at the read" is false of a guessed
   version that an amendment then makes current — the case the ladder's own prose names ("an agent
   that guessed a version it never read passes the version step … and is caught by the receipt
   step", `architecture.md:2396-2398`). The conclusion stands; the sentence should rest on rung 5
   as well: "a caller holds a receipt only for a version it was shown, which was committed before
   it called, so the read saw that version or a later one; a later one is rung 4's conflict, and a
   version it was never shown is rung 5's."

6. **[NITPICK] Two of the three named mutations are not yet runnable as named.** `:10877-10878`.
   "The composition swapped to the passed half" does not say what is swapped; say it in the
   code's terms, e.g. "the kept half taken from the passed text's field". And "the old-name
   refusal removed" may have no line of ours to remove: if the refusal is FastMCP's validation of
   the function's signature, the mutation is the tool given `gist` and `content` parameters it
   drops — which is the failure item 1 names — and the brief should say so, or say that the
   refusal is to be the tool's own.

7. **[NITPICK] A promote call spelled with the old names needs a row of its own in item 5's
   split.** `:10843-10849`. The script now reads both spellings, so in an M48 session a call
   carrying `gist` or `content` — refused at the boundary, having sent the prose once for nothing
   — lands in "refused" beside the ladder's refusals, or is read as a half that was passed.
   `merge` keeps the old names beside it in the same prompt, so the slip is the expected one.
   Count it apart and report it with the overpay row, to the same consequence.

8. **[NITPICK] Two small things in the text.** `:10802` runs to about 115 columns where an edit
   joined two lines. And item 5 says "the two reference session directories" without naming the
   second: `a25ec294` is a consolidator of session `86be0e2c`, which only §M47 says.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-12-29

### Summary judgment

Round 2's findings 2 to 8 are applied as asked, checked against the section as it stands
(`design/build-plan.md:10735-10955`). Finding 1 was answered by a different road — the composed
form's kept gist is refused by the preparation, before the ladder — and I judged that road on its
own terms: it is what `writes.prepare` already does to any record, it needs no new code, and the
invariant that replaced the unmeetable one can be written as worded. Nothing structural remains.
Two sentences still leave a decision to the builder or to a later session: the disclosure the new
road accepts is stated narrower than it is, with the design passages that say the opposite off the
builder's list; and the done-when sends the field reading to a bar that cannot be computed there.
Each fix is a clause.

**What was and was not checked.** No shell, so nothing was run. Read: the section, rounds 1 and 2,
§M47 above it; `zikaron/core/consolidation/{verbs,authorization}.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/mcp/consolidator.py`, `chunking.check_gist`
and `writes.prepare`, the promote passages of the consolidator prompt in
`zikaron/install/assets.py`; the promote entry, the consolidator ladder and the Errors rows of
`design/architecture.md`; D32's row in `design/overview.md`; `design/indexing.md` §"Implementation
constraints"; `research/m47-live-run.md`; `experiments/m47_consolidator_transcripts.py`; the
bound and pairing tests of `tests/test_consolidation_promote_by_reference.py` and the promote
cases of `tests/test_mcp_wire_contracts.py`; and FastMCP's `tools/function_tool.py` in the
worktree's `.venv`. No transcript was opened.

**Three things walked, with what was found.**
- *The new invariant.* An `updated_content` call for an authorized entry whose gist is over a
  lowered bound reaches `writes.prepare` with the entry's gist, which raises `bounds` with field
  `gist`, the limit and the count before any transaction; no receipt is spent, so the same call
  with `updated_gist` added at the same version succeeds. Meetable as written, and it is the
  remedy item 3 teaches.
- *The gate's mutation.* With the read-version gate removed, the amended-in-between test stays
  green — rung 4 answers either way — and the fabricated-state test goes red: the call the ladder
  authorizes is written from the stale read where it should raise. So the mutation has its test,
  as the list says, and it is the fabricated one.
- *The old-name refusal.* FastMCP validates a call's arguments through a `TypeAdapter` over the
  tool function before the body runs (`function_tool.py:178-194`, `:536-545`), so a call carrying
  `gist` is refused there, as the brief says; the invariant pins it against the next bump.

### Findings

1. **[IMPROVEMENT] The property item 2 says moves is stated as the receipt's. It is the
   authorization's too, and the passages that state the old property are not on the builder's
   list.**
   `build-plan.md:10808-10814`. The read and the preparation come before rung 2, so the refusal is
   reachable for any row of the store, not only for an entry served to this caller: a
   consolidator call naming any uuid at its current version — 1 for a never-amended row, as §M47
   itself notes at `:10468` — with `updated_content`, under any `group_id`, answers `bounds` with
   the count where that row's gist is over a bound, and `not_in_group` or `group_unknown`
   otherwise. Before: nothing about a row is answered until the caller is shown to have been
   handed it. After: for a row whose gist is over a bound, its existence at the presented version
   and that count are. "A caller presenting the current version without a receipt for it" covers
   this literally and reads as rung 5 alone.
   **I am not asking for the deferral back.** A count is not prose, the case needs the lowered
   bound, and what D32 withholds — a record and a licence to write it, read "one conflict at a
   time" — stays withheld, since no prose and no receipt is handed out. The acceptance stands. But
   that sentence is what the build writes the normative text from, and three passages state the
   property it replaces, none sharing a word with the sweep's two predicates:
   - `architecture.md:2351-2353`, rung 6½, places the by-reference check last because "the count
     is disclosed only to a caller whose receipt passed". After M48 the same count for the same
     row is one `updated_content` call away with no receipt, so the rung keeps its first reason —
     only the stored row can answer it — and loses this one. The header no longer names rung 6½;
     its reason still needs the edit.
   - `architecture.md:2277-2278` and `:2382-2390`, with `authorization.py:3-15`: the order is
     fixed because "different orders leak different amounts of the store", and steps 2 and 3
     answer with "uuids and nothing else".
   - `overview.md:216`, D32's rationale: authorization "now runs **first**".
   (`architecture.md:1823-1826`, which calls reading the absorbed row's stored prose "rung 2
   work", is inside the promote entry and so already on the list.)
   **Suggested change.** In item 2: "That moves one property for one case: a caller naming **any
   row of the store** at its current version — in its group or not, with no receipt — learns that
   the row exists at that version and its gist's count, where that gist is over a bound. No prose
   and no receipt is given, so what D32 withholds stays withheld." In the header, after rung 1:
   "rung 6½'s reason, the ladder's sentence on what an order leaks with its twin in
   `authorization.py`, and D32's row in the decision table where it says authorization runs first
   — each gains the exception." And since this is a sentence added to a settled decision's
   rationale, taken in review and not part of the operator's design as the brief quotes it, the
   brief should say the commit message carries it, which is where it reaches him.

2. **[IMPROVEMENT] The done-when sends the field reading to "both bars below", and the content
   bar cannot be computed in the field.**
   `:10908-10910` against `:10920-10922`. The content bar is over "the reference set's entries
   this run promotes alone" — 22 uuids of the 2026-12-29 snapshot, which `a25ec294` consolidated
   in `~/Memory` that morning, so none is a journal entry there any more. The `FINDINGS.md` entry
   as specified tells a later session to read a bar whose population is empty in the
   consolidation it reads; that session then picks a population and a threshold of its own,
   between two reference consolidators that changed the content of none of 18 and of 137 of 211.
   **Suggested change**: "…for item 5's split, the contents kept byte for byte that carry an
   instruction, and **the gist bar below; the content bar is the re-run's alone**, its reference
   set being this snapshot's entries." The count of kept contents that carry an instruction is
   already the field's content reading, reported without a bar — which is what this project's own
   rule asks where nothing would be done differently either side of one.

3. **[NITPICK] The old-name row's consequence names the wrong sentence.** `:10934-10936`. A call
   spelled `gist` and `content` is not a half passed unchanged; what it implicates is the prompt's
   statement of promote's parameters beside `merge`'s, which keeps the old names. "…sends the
   wording it implicates back to memory-reviewer — item 3's sentence on passing a half only when
   it changes, or, for the old names, the prompt's statement of the parameters".

4. **[NITPICK] Two small things in the text.** `:10901` says "in an interactive auto-mode
   session" without saying whose; §M47 says operator-driven (`:10622-10624`), and a builder
   reading this brief alone cannot start one. And this round's edits left two short lines
   mid-paragraph, at `:10826` and `:10850-10851`.

VERDICT: NEEDS_CHANGES

## Round 4 — 2026-12-29

### Summary judgment

Round 3's four findings are applied, checked against the section as it stands
(`design/build-plan.md:10735-10966`). Finding 1 was answered by restoring the deferral instead of
accepting the disclosure, and that is the better of the two: D32's rationale stays as written, the
held refusal is a few lines over what `promote` already does by reference, and the invariant that
pins it is round 2's, which discriminates. I walked the restored mechanism and its test against the
code and found nothing that fails. A builder can execute this without re-deciding anything; three
nitpicks remain, each a clause.

**What was and was not checked.** No shell, so nothing was run. Read this round: the section and
rounds 1 to 3; `zikaron/core/consolidation/{verbs,authorization}.py`,
`zikaron/service/dispatch_consolidation.py`, `chunking.check_gist`, `writes.prepare` and its module
docstring, `transactions.in_one_transaction` and its carve-out codes, `planning.snapshot`, the
promote passages of the consolidator prompt and the tool's description; `design/architecture.md`'s
promote entry, the consolidator ladder with rung 6½, the `bounds` row and §"The service's
connections"; `design/indexing.md` §"Implementation constraints"; `research/m47-live-run.md`;
`tests/test_consolidation_promote_by_reference.py` and `tests/consolidation_fixtures.py`'s `amend`;
`zikaron/mcp/connection.py`'s request timeout. The line-length and prose-guard claims are taken as
the brief gives them. No transcript was opened.

**Walked, with what was found.**
- *The held refusal.* It is computed from the pre-read gist and raised only after `authorize`
  returns `Authorized`, so rung 4 has matched the presented version to the loaded one and the gate
  has matched it to the one read: the gist the refusal counted is the gist of the row the ladder
  loaded. `bounds` is not a carve-out code (`transactions.py:65`), so the receipt rung 5 spent
  rolls back with it, and the same call with `updated_gist` added succeeds at the same version, as
  the invariant says.
- *The rung-6½ invariant, under its mutation.* Entry served at V, amended by the primary agent to
  V+1 (`consolidation_fixtures.py:140`, which runs under its own bound, so the gist can sit over
  the consolidator call's lowered one as M47's test lowers it), then an `updated_content` call
  presenting V+1: the read matches, the refusal is held, rungs 2 to 4 pass, rung 5 answers
  `no_read_receipt` with uuids and a hint. With the refusal raised at once the same call answers
  `bounds` with the count. Red under the mutation, as named.
- *The read-version gate, under its mutation.* Unchanged from round 3: the fabricated-state test
  is the one that goes red, and "neither a preparation nor a held refusal" is the right predicate
  now that a matched read can leave either.
- *What else the preparation can answer before rung 2.* `index_failed`, for a composed record
  whose embed fails. It says the read matched and nothing of the row, needs a failing embedder,
  and a both-halves call has always answered it there. Not raised.
- *The lease.* `in_one_transaction` takes the writer's lock itself, so a lease released before it
  is called is implementable as worded, and it keeps §"The service's connections"' rule that
  nothing holding the writer waits on a lease.

### Findings

1. **[NITPICK] Item 3's list for the prompt leaves out the operator's read condition, which item 4
   lists for the description and item 5 now measures for every kept half.**
   `build-plan.md:10818-10823`. M47's prompt has it for the by-reference form ("only an entry whose
   gist and content you have read in full", `assets.py:117-119`); this milestone widens what it
   covers — a content kept under `updated_gist` alone is text the consolidator vouches for too,
   and a kept half out of context stops the build (`:10954-10955`). The wording author will have
   M47's block in front of them, so I expect it kept; the list is what they write from.
   **Suggested change**, one clause after "whether or not it changes the other": "that a half is
   kept only from an entry whose text it has read in full — M47's sentence, widened from the
   by-reference form to every kept half;".

2. **[NITPICK] The lease is a second wait budget ahead of the transaction's, and one comment says
   there is exactly one call like that.**
   `:10796-10800`. `planning.snapshot` leases with `Deadline.budget()` and the write then takes its
   own, which `next_group`'s 300 s client timeout absorbs. `memory_apply_promote` goes out under
   the 10 s default, whose comment reads "The one call it does not cover is a knowledge write
   whose two transactions each wait nearly the whole budget and then both succeed"
   (`zikaron/mcp/connection.py:66-67`). A one-half promote becomes the second, and the sentence
   shares no word with either of the sweep's predicates.
   **Suggested change**: in the header's list, "`zikaron/mcp/connection.py`'s
   `REQUEST_TIMEOUT_SECONDS` comment, whose 'the one call it does not cover' gains the composed
   promote"; and in item 2, after `store_busy`, "the lease's budget is its own, ahead of the
   transaction's, accepted as the knowledge write's two are". **Not a request for one shared
   deadline**: that would charge the embed between them to the budget, which the same section
   rules out ("after any embed its method does first"), for a case that needs an exhausted pool
   and a contended writer at once.

3. **[NITPICK] This round's edits left three short lines mid-paragraph**, at `:10740`, `:10853`
   and `:10907-10908`.

VERDICT: APPROVED

### Author's application of round 4 (2026-12-29)

All three nits applied: item 3 carries the read condition widened to every kept half; the header
names `zikaron/mcp/connection.py`'s `REQUEST_TIMEOUT_SECONDS` comment and item 2 states the lease's
budget as its own, ahead of the transaction's; the short lines rejoined.
