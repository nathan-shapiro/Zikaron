# Review — M47 build: the skill spawns the next consolidator, and an unchanged entry is promoted by reference

Brief: `design/build-plan.md` §"M47 — A consolidator stops partway through a large backlog: the
skill spawns the next, and an unchanged entry is promoted by reference" (approved in
`reviews/m47-consolidator-brief-review.md`, round 7). That brief makes memory-reviewer the author
of the final wording of three shipped texts; the section below is that deliverable, written before
the code that ships it. Build review rounds follow it under `## Round N` headers.

## Wording — 2026-12-29

Written against the brief's "What ships" items 1 and 2 and its pinned-prose invariant;
`zikaron/install/assets.py` (`CONSOLIDATOR_PROMPT`, `_SKILL_BODY`, both spawn instructions, both
`FileReadingTexts`) and the `zikaron_memory_promote` docstring in `zikaron/mcp/consolidator.py` as
the worktree has them; `zikaron/core/errors.py`, `zikaron/mcp/errors.py` and
`zikaron/service/params.py` for what a refusal looks like to the model;
`zikaron/service/dispatch_consolidation.py`'s promote handler and
`zikaron/core/consolidation/verbs.py`'s `promote` as the worktree has them, which already carry
item 2's code, and `chunking.check_gist`; `serving.py`'s run resolution and serve loop;
`design/architecture.md` §"Consolidator tool surface", **Serving**, §"Validation precedence" and
the error table; `design/harness.md` §"Subagents" and §"Consolidation ownership under a shared MCP
process"; `design/code-knowledge.md` §5.2; and the pins in `tests/test_mcp_tool_descriptions.py`
and `tests/test_install_assets.py`. Nothing was run: this agent has no shell.

**Properties of this section, for the builder and the tests.**

- **Every fenced block below is text to ship, and nothing else is fenced.** Each numbered
  subsection holds one block; where a text attaches is said in prose above its block.
- The blocks keep the conventions of the texts they join: em dashes, tool names and payload fields
  in backticks, bold lead sentences, hard-wrapped under 100 columns. Where a block keeps existing
  lines byte for byte, its subsection names them, and some of those are over 100 columns today
  and stay so.
- No block contains `{` or `}` other than the literal payload shapes these texts already write,
  no `@@` other than the one placeholder subsection 5 keeps, and no `zikaron_`-prefixed token
  other than `zikaron_memory_next_group`, `zikaron_memory_promote` and `zikaron_memory_merge`, each
  registered on the server whose text names it.
- The four prompt blocks contain neither the word *spilled* nor a backticked `Read`, so
  `test_a_harness_that_cannot_read_files_gets_no_mention_of_reading_them` holds for them.
- A comparison of a shipped constant with a block here should be made on flattened text, as
  `tests/test_install_assets.py`'s `_flat` does: the wrapping is by hand.

**Assumptions.** The promote tool's parameter order is the build's; every text names parameters,
never positions. What a compaction looks like to the model is the harness's; the prompt says only
that the consolidator cannot tell what one kept. The three status lines are literals with `<k>` and
`<n>` as the two numbers, `groups` in the plural whatever `<k>` is, as the brief's stub writes
them.

### 1. The report's status line (`CONSOLIDATOR_PROMPT`, `## Reporting`)

Replaces the whole section: from the line `## Reporting` to the constant's closing quotes, which
follow *exist.* with no newline between, as now. The last paragraph is the existing one with its
first five words, *When the run is done,* replaced by *Then*; *If you stopped early, say exactly
where and why* is kept word for word and now reads after a line that has already said where.

```
## Reporting

Your report opens with one status line, alone on its first line. There are three, and you write
the first that is true of this run:

- `Run finished.` — `zikaron_memory_next_group` answered `{"done": true}`.
- `Run busy.` — `zikaron_memory_next_group` answered `{"busy": true, ...}`, at any point in the
  run and whatever you had handled before it.
- `Run not finished: <k> groups completed, <n> remain.` — you chose to stop between groups,
  before either answer. `<k>` is the number of groups you brought to `group_complete: true`, and
  `<n>` is `remaining_groups` from the last group you were served. Fill in the two numbers and
  change nothing else.

The status line states where the run stands and never asks. Do not turn it into a question, and
do not add to it: the session that spawned you decides what happens next from that line as
written.

If an error stopped you — a tool that kept failing — none of the three is true of that stop,
whether or not it fell between groups. Open with no status line, and say what failed and what
the error said.

Then report in a few lines: how many groups you handled, how many records you merged into,
created, and promoted in place, how many entries you discarded and why, and anything you could
not complete. If you stopped early, say exactly where and why. Be concrete and brief — nobody is
watching this run, and your report is the only account of your judgment that will exist.
```

**The precedence** is the order of the list plus one word. `Run finished.` and `Run busy.` are
each decided by an answer the consolidator holds, and `Run busy.` carries *at any point in the run
and whatever you had handled before it*, so a displaced consolidator with groups behind it does not
reach the third line. The third is for a stop the consolidator *chose*, which is what keeps an
error that happens to fall between groups out of it; the error paragraph then says so outright.
**Nothing here says when to stop**, and nothing says what the session does with the line: a
consolidator told that a successor follows has been given a reason to stop.

### 2. After a compaction (`CONSOLIDATOR_PROMPT`, `## The loop`)

A new paragraph, the section's last: after the paragraph that ends *what you lose is the ability
to trust what you are being told about what is left.*, with one blank line before it and one after,
so that the line holding `@@SPILL_GUIDANCE@@` and the next heading follows that blank line as it
follows one today.

```
**After your context is compacted, call `zikaron_memory_next_group` before you decide anything
more.** You cannot tell what a compaction kept of the payloads you had read and what it replaced
with a summary, and that call serves again what is left of the group you were working on. Work
from the payload it returns, not from what you recall of the earlier one. This holds for every
verb: no merge, promotion or discard comes between a compaction and that call.
```

**The reason is the one the brief settled on**: the consolidator cannot tell what was kept, not
that a compaction drops the payload, which the one observed did not. **The rule binds what comes
before a decision, not whether there is one**: its last sentence is the operative form, and it is
what the brief's refutation measures — a write verb after a compaction with no
`zikaron_memory_next_group` between them. *Serves again what is left of the group* is true while
that group is inside `max_group_serves` and the lease holds; past either, the same call answers
with another group, `{"done": true}` or `{"busy": true}`, and *work from the payload it returns*
is still the right instruction. The existing `serve_count` bullet already tells the consolidator
what the re-served payload is.

### 3. A write refused because the run is no longer the caller's (`CONSOLIDATOR_PROMPT`, `## Details that will come up`)

A new bullet, the list's second: after the conflict bullet, which ends *It is not an error and not
a reason to skip the group.*, and before the `anchor_vacated` bullet.

```
- **A write refused with error `-32011`** — "that group's consolidation run is not active for
  this caller" — means the run that group belonged to has closed, been taken over, or outlived
  its lease. The write changed nothing and the `group_id` you hold is dead, so do not retry it.
  Call `zikaron_memory_next_group` once more and go on by its answer: `{"busy": true, ...}` is
  `Run busy.`, `{"done": true}` is `Run finished.`, and a group is worked as any other.
```

**The text does not say `group_expired`, because the consolidator never sees that name.** A
refusal reaches the model as `zikaron error <code>: <message> (<data>)`
(`zikaron/mcp/errors.py`'s `ServiceRejectionError`), and the service sends the code's number and
`ERROR_SPECS`' message, never `wire_name` (`zikaron/service/server.py`'s `encode_error` calls). So
the bullet is keyed on the number, written with an ASCII hyphen as the wire prints it, and quotes
the message. The three causes are the error table's row for the code, all of them and not one.

### 4. The promote verb (`CONSOLIDATOR_PROMPT`, `## The three verbs`)

Replaces the paragraph that opens with the bold `zikaron_memory_promote(group_id, gist, content,
absorb)` signature and ends *the corrected text.* The block's first three lines are the existing
ones, byte for byte, the first already over 100 columns. Its second paragraph is new; the blank
line before the `zikaron_memory_discard` paragraph stays.

```
**`zikaron_memory_promote(group_id, gist, content, absorb)`** — make a long-term record out of entries with
no good home. Ordinarily a new record is created from the gist and content you pass, and every
absorbed entry is retired against it, pointing at the record. One case differs: absorb exactly one
entry and omit `gist` and `content`, both of them, and that entry is promoted in place, by
reference — its tier flips, no prose is written, and its gist reaches long-term as its author
wrote it, so nothing under "Authoring gists and content" below reaches it. That form fits an
entry whose gist and content already satisfy every rule there, and only an entry whose gist and
content you have read in full: a uuid you know only from `remaining_uuids` is not one you have
read. An entry whose gist or content needs any change, however small, is promoted as a new
record, with both passed in full — one without the other is refused — and nothing is lost by
that: it is retired pointing at the record that carries the corrected text.

Two refusals of a by-reference call look alike, and their remedies are opposite. A refusal that
names a gist limit and the count that broke it means the entry's own gist is over a gist bound:
promote the entry as a new record, with a shorter gist that you write. A refusal that says `gist`
or `content` is missing, or must be a string, means the server answering is older than these
instructions and knows only an earlier spelling of the same form: repeat the entry's gist and
content byte-for-byte, and it promotes the entry in place. Nothing else calls for retyping an
entry you are keeping as written.
```

**What changed in the first paragraph**: *repeat its gist and content byte-for-byte* became
*omit `gist` and `content`, both of them* with *by reference* named; the read condition joined the
fit condition in one sentence; and *whose gist needed any change* became *whose gist or content
needs any change … with both passed in full — one without the other is refused*, since by
reference there is no call that corrects one and keeps the other. `no prose is written` and the
authoring section's *The one gist you do not write* are untouched, so both existing pins hold.
**The second paragraph is what the brief means by the prompt telling the two refusals apart.**
It says the two look alike, not that they are the only ones: a by-reference call meets every
other rung of the ladder as any call does. Checked against the worktree's code: by reference, a stored gist over either bound is refused by
`chunking.check_gist` with a numeric `limit` and `actual`; a service older than this release
refuses the same call in `require_str` with `limit: 'a string'` and `actual: None`. *Is missing,
or must be a string* also covers an older `zikaron-mcp`, whose schema requires both fields and
whose refusal is the MCP layer's own; that wording is not measured. The heading keeps all four
parameter names in the existing order: a call names its parameters, and the paragraph says which
are left out.

### 5. The skill's loop (`_SKILL_BODY`, `## How to run it`)

Replaces the section: from the line `## How to run it` to the blank line before the heading *If a
run reports `busy`*, which stays with its whole section. The placeholder line is kept. Of the
paragraph after it, the first sentence is new and the rest is the existing text byte for byte, its
second line over 100 columns as today. The sentence *Then relay its report to the user…* is gone;
the section's last paragraph replaces it.

```
## How to run it

@@SPAWN_INSTRUCTION@@

That is all one spawn takes. The consolidator's own tooling claims the store's consolidation lock
when it asks for its first group, works through the groups code has planned for it, and exits. You do
not need to tell it how to decide anything; its own instructions cover that.

**One consolidator may not finish the journal, and the next one is yours to spawn.** A
consolidator may stop between groups, on its own judgment, with groups still open. Nothing is
lost when it does: every entry it did not reach is still in the journal, and the next
consolidator picks up what is left. So running this skill is a loop: spawn one, read the first
line of its report, and spawn the next or stop.

**Decide from the first line of the report alone, when the report arrives.** That line is a
status line: it states where the run stands and asks nothing. What to do about each is
written below, so the next spawn is this skill's instruction and never the report's. The rest of
the report is the consolidator's account of what it did and why it stopped: keep it for the
user, and do not let it change the decision. A report can reach you as the spawn's own result,
or later, as a message that arrives while you are doing something else; a spawn's answer that it
is running in the background is not its report. Decide when the report itself arrives, whenever
that is.

- **`Run not finished: <k> groups completed, <n> remain.`**, with one or more groups completed,
  is routine: not an error, not a question for the user, and not a reason to stop what you were
  doing. Spawn the next consolidator exactly as you spawned the first, with the same prompt, say
  nothing to the user yet, and go back to what you were doing. Whatever reason the report gives
  for stopping, the next step is the same.
- **`Run finished.`** ends the loop.
- **`Run busy.`** ends the loop. The next section says what to do about it.
- **`Run not finished`** with no group completed ends the loop. Tell the user the run is not
  progressing: a consolidator ran and completed nothing.
- **A report that opens with none of these** ends the loop, and is not answered with another
  spawn. Either an error ended that consolidator, or its definition is older than this skill and
  writes no status line. Tell the user what it reported.

**The next consolidator is always a new spawn, never a message to the one that reported.** A new
spawn starts on a fresh context. Continuing the one that reported — by sending it a message, or
by resuming it where this harness offers that — puts the work back into the context it stopped
with.

**One consolidator at a time.** Spawn the next only when the last one's report has arrived. A
second one started while the first is still working does not share the work: depending on the
harness it is served the very groups the first is working on, or it displaces the first and
throws away its reasoning in flight.

When the loop ends, give the user one account of the whole run, from every consolidator's report
together: how many consolidators it took, groups handled, records merged and created, entries
discarded, and anything that could not be finished.
```

**True on both harnesses, sentence by sentence.** The body names neither harness. *As the spawn's
own result, or later, as a message* is kiro's shape or Claude Code's; *a spawn's answer that it is
running in the background is not its report* and *where this harness offers that* are conditions
that never arise under kiro and are the two things the observed Claude Code session was handed.
*The next consolidator picks up what is left* holds whether it is served the same run or takes the
stopped one's over and replans, and the text says neither. *Served the very groups the first is
working on, or it displaces the first* is the pair of outcomes, one per harness: a `next_group`
from the same owner re-serves the earliest group still open (**Serving**, step 1), and under kiro
the second client's bridge takes the run over.
**The sentence carrying most of the weight is *the next spawn is this skill's instruction and
never the report's*.** The report is a subagent's output and the session is right to give it no
authority; what the session acts on is this text, with the status line as the fact it is applied
to. *Whatever reason the report gives for stopping, the next step is the same* is there because
the report that made a session ask had the right facts and a body about its context.
**Each closing condition is a bullet of its own that says it ends the loop**, and the last is
*opens with none of these* rather than *has no status line*, so a line that is malformed is
closed the same safe way as one that is absent.

### 6. What to expect (`_SKILL_BODY`, `## What to expect`)

Replaces the section, from its heading to the end of the constant, which ends with the newline
after *knows.* as now. The first bullet's first line and the whole last bullet are the existing
text byte for byte, that first line over 100 columns as today.

```
## What to expect

- On a project whose journal is empty, the consolidator gets `{"done": true}` immediately and reports
  `Run finished.` with nothing to do. That is a successful run, not a failure.
- A large journal takes a long time, and may take several consolidators one after another: a
  backlog of about 120 groups took about 45 minutes and two consolidators. How far each one goes
  before it stops is its own judgment, so the number varies. That is normal.
- If the consolidator reports `busy` with a holder session and pid, see the section above: the
  question is whether that holder is working or stranded, and the user is the one who knows.
```

**The figures are the brief's measured pair and nothing extrapolated**: about 120 groups, two
consolidators, about 45 minutes. The dozen consolidators of the brief's arithmetic is a
supposition about where each would stop and is not in the text; *the number varies* says what the
arithmetic shows.

### 7. The promote tool's description (`zikaron_memory_promote`, `zikaron/mcp/consolidator.py`)

Replaces the docstring whole. The block is the description as `inspect.cleandoc` delivers it. In
the source it is this text indented by eight spaces, the opening quotes immediately before
*Create* and the closing quotes alone on the line after the last; the widest line is 87 columns,
95 indented, and the first is 79, 90 with its indent and quotes.

```
Create a long-term record from part or all of this group. `absorb` is a list of
`{uuid, expected_version}` naming journal entries delivered in this group and not yet
dispositioned. Two forms, decided by what you pass. With `gist` and `content`, a new
record is created from them and every absorbed entry is retired against it, pointing at
the new uuid. With both omitted (both null is the same) and exactly one entry in
`absorb`, that entry is promoted in place, by reference: its own tier is flipped and no
prose is written, so its gist and content go to long-term exactly as the entry's author
wrote them, and none of the authoring rules in your instructions reaches them. The
by-reference form therefore fits only an entry whose gist and content already satisfy
every one of those rules — a symptom with no verdict in the line, an observation rather
than an order, its condition present — and only an entry whose gist and content you
have read in full, which a uuid known from `remaining_uuids` alone is not. Any change
to either, however small, takes the new-record form, with both passed in full, and
nothing is lost by it: the entry is retired pointing at the record that carries its
corrected text. One without the other is refused, and so is omitting both with more
than one entry in `absorb`. Returns `{uuid, version, remaining_uuids, group_complete}`
on success, or `{conflict: true, current: [...], remaining_uuids}` on the same
stale-version terms as `zikaron_memory_merge`.
```

**Count: 1,486 code points**, counted by hand: 18 lines of 79, 85, 84, 87, 80, 87, 87, 82, 85, 87,
83, 85, 82, 83, 83, 86, 78 and 46, summing to 1,469, plus 17 newlines. Counted a second way, as
nine sentences of 57, 122, 36, 134, 321, 336, 193, 95 and 184 with eight separators, it is 1,486
again. That is 414 under `DESCRIPTION_BUDGET`. Every character is in the BMP: the only non-ASCII
code points are the two em dashes. If the measured length differs from 1,486 the miscount is
here and the measured figure is the one to trust; the margin covers it.

**What it carries.** By reference is the only in-place spelling it teaches; the byte-identical
one is nowhere in it. Both pinned phrases survive flattening: *no prose is written* spans the
break between lines 6 and 7, and *fits only an entry whose gist and content already satisfy* is
whole on line 9. The read condition is the prompt's clause, *you have read in full*, with the
brief's *a uuid known from `remaining_uuids` alone*. *Both null is the same* is the wire fact the
brief's test pins. The two shapes rung 1 refuses are said once, without their code. A stored gist
over a bound is not mentioned: the description is read as the call is built, that refusal is read
after it, and the prompt's second paragraph is where its remedy is.

### What the texts leave as they are, on purpose

- **The prompt's opening, loop steps 2 and 3, and *never stop in the middle of a group***, and
  **both spawn prompts**, with *Work through every group until … `{"done": true}`*. The brief
  keeps them, and the status lines are worded to agree with them: step 2's stop is `Run
  finished.`, step 3's is `Run busy.` with the holder named as that step already asks.
- **The skill's section *If a run reports `busy`***, whole. Its sentence that the only evidence a
  holder has stopped is a human saying so stays true of what it is about, a `busy` answer naming
  a holder whose report this session will never see. The loop's next spawn rests on a different
  fact, the consolidator's own report to the session that spawned it, and the skill does not call
  that a takeover; the design documents the brief names are where both are said.
- **`_SKILL_DESCRIPTION`** and the section *You do not do this yourself*.

### Notes for the build

1. **Pin the expired-run bullet to the code and the message, read from `zikaron.core.errors`.**
   The brief's invariant calls it the `group_expired` rule; the string the prompt can carry is
   `str(int(ErrorCode.GROUP_EXPIRED))` and `ERROR_SPECS[ErrorCode.GROUP_EXPIRED].message`, the
   second matched on flattened text since it wraps. A test that reads both from the module
   reddens when either moves, where a typed copy would let the prompt name an error no consolidator
   is shown.
2. **Two `limit` values are now read by a model as well as by a person**: `require_str`'s
   `'a string'`, which is what tells an older service's refusal from this release's, and
   `check_gist`'s numbers. The first is released code and cannot move. If the by-reference check
   is ever raised any other way than through `check_gist`, subsection 4's second paragraph goes
   stale with nothing comparing them; a test that makes the by-reference refusal and asserts a
   numeric `limit` and `actual` is what holds it.
3. **Phrases worth pinning, each an operative clause and none an example.** Prompt: the three
   status lines as written; *you write the first that is true of this run*; *whatever you had
   handled before it*; *never asks*; *Open with no status line*; *before you decide anything
   more*; *This holds for every verb*; *once more and go on by its answer*; *omit `gist` and
   `content`*; *you have read in full*; *older than these instructions*. Skill: *is routine: not
   an error, not a question for the user, and not a reason to stop what you were doing*; *always
   a new spawn, never a message to the one that reported*; *One consolidator at a time.*; and
   *ends the loop*, which each closing bullet carries once and nothing else in the body does.
   Description: the two existing pins, *you have read in full* and *both null is the same*. *You
   have read in full* is one literal on both surfaces, which is the read condition's row in the
   brief's invariant.
4. **That the prompt says nothing about when to stop is a property of the whole text**, so no
   phrase pins it. The nearest mechanical check is that the words the brief withdrew are absent:
   no *context is filling*, no *legitimate*, no group or token budget.
5. **Three files hold renderings of these constants** and are re-rendered, never typed: both
   harnesses' snapshots under `tests/fixtures/installed/` and `tests/fixtures/kiro_artefacts.json`.
6. **The prompt's two additions to `## The loop` and `## Details that will come up` sit outside
   both `FileReadingTexts`**, so they ship identically on both harnesses and on a harness that
   reads no file.
7. **The tool's signature has to accept `None` for `gist` and for `content`**, not only their
   absence. The description says *both null is the same*, which the service makes true on the
   wire (`optional_str`); a signature that only defaults them would have the MCP layer refuse a
   null before the service is asked.

## Round 1 — 2026-12-29

Read as the worktree has them: `zikaron/core/consolidation/verbs.py`, `authorization.py`,
`planning.py` and `payload.py`'s `NamedRows`; `zikaron/service/dispatch_consolidation.py` and
`params.py`; `zikaron/core/store/transactions.py`; `chunking.check_gist`; the encoder's background
load; `zikaron/mcp/consolidator.py`; `zikaron/install/assets.py`; the three new test files and the
tests they borrow from; `experiments/m47_consolidator_transcripts.py`; the passages of
`design/architecture.md`, `harness.md`, `schema.md`, `indexing.md`, `write-policy.md`,
`knowledge-index.md` and `README.md` that the brief names or its sweep reaches; and the Claude Code
skill snapshot. **This agent has no shell**: nothing was run, no diff was taken — the main checkout
was compared by search — and every statement below about what a test would do under a mutation is
from reading the code, and says so.

**Summary judgment.** The product code does what "What ships" says and I found no defect in it:
the by-reference path runs the unchanged ladder, the stored-gist check sits after rung 6 and before
the flip, its refusal rolls the spent receipt back, the handler waits on the encoder before the
writer, and the shipped texts are the wording blocks. It is not ready, for two reasons outside that
code. The transcript script — the instrument the operator's condition is measured by — reports the
one case that condition exists for under a fourth label that neither the brief's stop rule nor the
script's own docstring names. And the done-when's sweep left six passages saying a takeover rests
on a human's second invocation. Three of the brief's invariants are also tested more weakly than
they are stated.

**Checked and found sound**, so the next round need not: an empty `absorb` by reference reaches
`_require_actionable_members` and answers `not_in_group` before `authorized.absorbed[0]` is read;
`bounds` is not a carve-out code, so the rung-6½ refusal rolls back the receipt `spend` and the
test's follow-up promote at the same `expected_version` is a real check of that; `optional_str`
makes `null` and absent one value; the version reads `0.4.7.dev0`; `README.md` §Consolidating,
`harness.md` §"Consolidation ownership under a shared MCP process", `schema.md` invariant 17's
prose, `runs.py`, `events.py`, `serving.py` and `_closing_status` each say both routes to a
takeover; `harness.md` §"Subagents" and `code-knowledge.md` §5.2 carry the facts the new paragraph
cites them for. Appending this round does not move what
`tests/test_install_consolidation_loop_prose.py` reads: `_wording_block` cuts at the first
`## Round` header.

### Findings

1. **[BLOCKER] The transcript script answers "no served record" for exactly the call the
   operator's condition is about.** `experiments/m47_consolidator_transcripts.py:211-214`: for a
   by-reference call, `report()` looks the entry up in this consolidator's own `served_records`,
   and where there is none it prints `no served record` and never calls `in_context`. A
   consolidator that names an entry it knows only from `remaining_uuids`, having never read the
   spill file that carried it, has no served record by construction — that is the brief's own
   example of the failure ("a consolidator could name an entry it never read"). So the failing
   case prints a label the brief's rule does not name ("Any by-reference call whose entry's text
   was **not in context** stops the build"), the prediction's refutation does not name, and the
   script's own docstring does not list among its three answers. By the brief's definition it
   *is* not in context: no tool result before the call carries the record.
   The same label also covers a record that was read and could not be rebuilt: `served_records`
   (lines 151-156) joins a file's pages and discards the whole file on any `JSONDecodeError` — a
   file read only in part, or one page read twice at the same offset, loses every record in it.
   And the brief's third control does not cover this path: it went through `ask()`, which takes
   the record from the union of every consolidator's serves and so always reaches `in_context`;
   `report()`, which the live run and the owed check will read, was never shown able to say no.
   **Change**: (a) at line 213 answer `not in context (no record of this entry at this version in
   this transcript)` — the stop rule's own words, with the reason after them; (b) have `report()`
   and `ask()` call one function for the answer, so the control exercises the code the live run
   reads, and re-run the three controls; (c) in `served_records`, keep one page per offset before
   joining, and print a count of spill files read but not parsed, so a false alarm can be told
   from a true one without opening the transcript; (d) add the fourth bucket the split needs —
   at lines 220-223 a promote whose served record is missing falls into `gist changed`, so the
   brief's 24 may hold calls that were never classified; print them as `record not found` and
   correct the brief's 137/24 if the count is not zero; (e) bring the docstring's list of answers
   into line with what is printed.

2. **[BLOCKER] The done-when's sweep is not finished: six passages still say a takeover rests on a
   human's second invocation.** The brief's second done-when bullet covers every passage in
   `design/`, `zikaron/` and `tests/` that says so, and the build amended some — `serving.py:371`,
   `architecture.md:1236` and `:2527`, `schema.md:1839` — with "or the skill's loop spawning the
   next consolidator on the last one's own report". These say the old thing still:
   - `zikaron/core/consolidation/planning.py:10-13`, the module docstring: "so a human invoking the
     skill again is the evidence". Same file, `plan_groups`' docstring, `:212-214` ("The evidence
     that settles it is outside the store altogether: a human invoking the consolidation skill a
     second time") and `:219-220` ("what the human chose to discard"). `_closing_status` forty
     lines above was amended, so the file now says both.
   - `zikaron/core/knowledge/lock.py:3-5`: "That lease is taken over only by an explicit human
     act" — false under kiro after this milestone.
   - `design/knowledge-index.md:1115-1118`: "taken over only by an explicit human reinvocation
     through `plan_groups`, on the reasoning that a human act is the only liveness evidence that
     exists".
   - `design/architecture.md:1964-1968`, the paragraph the whole takeover rule rests on: "That fact
     lives outside the store entirely: **a human invoking the consolidation skill a second
     time.**" And `:2046-2049`, "without a new human invocation", where the amended sentence
     twelve lines up now says a spawn is "decided on evidence — a human's invocation, or the
     skill's loop".
   - `tests/test_consolidation_planning.py:219-221`: "A human invoking the skill a second time is
     the evidence that does exist, and it arrives here."
   **Change**: give each the clause its siblings got — for the two lock passages, "taken over only
   on evidence from outside the store: a human reinvoking the skill, or the skill's loop acting on
   the holder's own final report"; for `planning.py:219-220`, "what the human chose to discard, and
   nothing when the loop takes over a predecessor that already reported"; for
   `architecture.md:2048`, "without a new spawn". Optional, same class: `schema.md:1845` opens "A
   human invoking the skill supplies a fresh consolidator client", which the loop now does too.

3. **[IMPROVEMENT] The test for "both omitted with two `absorb` rows" stays green with the check
   removed.** `tests/test_consolidation_promote_by_reference.py:238` sends `[row, row]` — one uuid
   twice — and asserts only the code and `field == "absorb"`. With
   `dispatch_consolidation.py:365-371` deleted, the call reaches `verbs.promote`, whose first line
   builds `NamedRows`, and `NamedRows.__post_init__` refuses a repeated uuid as `bounds` with
   `field="absorb"`: the same two values the test reads. Read, not run. The check it fails to hold
   is load-bearing: without it, by reference with two distinct members flips
   `authorized.absorbed[0]` and `_disposition_and_close` then marks **both** `promoted`, so a
   member is recorded dispositioned while still `tier='journal' AND active=1` and the group can
   close over it.
   **Change**: name two distinct uuids — rung 1 precedes the store, so the second can be any uuid
   string — and assert `actual == 2`, which only the by-reference check produces (`NamedRows`
   reports the uuid there). Run the mutation. **And consider** making the bound the verb's own: a
   `bounds` raise at the top of `verbs.promote` when `rewrite is None and len(absorb) > 1`, five
   lines, so `core` does not depend on the one caller it has today to keep a member from being
   mis-dispositioned; the dispatcher's copy can stay so the refusal still precedes the encoder
   wait. The test change is the part that matters.

4. **[IMPROVEMENT] Three of the brief's invariants are stated and not covered.**
   - *"with a uuid outside the group … it is refused as the byte-identical spelling is today"* —
     the by-reference file tests a stale version and a member already dispositioned, and no uuid
     outside the group; `tests/test_consolidation_refusals.py` has the same number of promote
     calls as on `main`, so it gained none. One test: `rewrite=None`, a uuid that is not a member,
     `NOT_IN_GROUP`, the row unchanged.
   - *"or over `GIST_MAX_CHARACTERS`, is refused in place in both spellings"* — the character
     bound is tested on `chunking.check_gist` alone
     (`test_a_gist_over_the_character_bound_is_refused_before_it_is_tokenized`), never through
     `promote`. A by-reference path that counted tokens without `check_gist` would pass every
     test. `monkeypatch.setattr(chunking, "GIST_MAX_CHARACTERS", <below the stored gist>)` and the
     existing loop over both spellings, asserting `field == "gist.characters"`.
   - *"The wire contract for promote with and without the two fields; `gist: null, content: null`
     … the test pins it"* — pinned at the service (`test_null_gist_and_content_…`), and
     `tests/test_mcp_wire_contracts.py`'s promote case is unchanged from `main`: with both fields.
     Nothing sends an explicit `null` through the MCP tool, which is where Wording note 7 says a
     wrong signature would refuse it. Two `_ToolCase`s beside the existing one: the fields
     omitted, and both `None`, each expecting `{"group_id", "gist": None, "content": None,
     "absorb"}` on the wire.

5. **[IMPROVEMENT] The kiro-shape test does not pin the shape the brief names.** The invariant is
   "a first real client that **completed a group**, then a second".
   `tests/test_install_consolidator_loop.py` promotes one entry and asserts nothing about
   `promoted["group_complete"]` or the first serve's `remaining_groups`. Its journal is
   `_seed_journal`'s two entries about one vendored parser, embedded by the real model in this
   tier, so the likelier shape is one group of two — a first client that stopped **in the middle
   of a group**, which the prompt forbids and the loop never produces — and the comment at
   `:59-60` ("completes one entry … as a consolidator that judged its context full does")
   describes neither shape exactly. I could not run it to see which it is; the test cannot tell
   either.
   **Change**: seed one more entry on an unrelated subject, have the first client disposition
   every entry of the group it is served until `group_complete` is true, assert
   `remaining_groups >= 1` on that serve, then keep the existing assertions; and assert
   `after[0]["session_id"] == after[1]["session_id"]`, since "of one session" is in the docstring
   and only the pid is checked.

6. **[NITPICK]**
   - `design/architecture.md:2349`: `6½.` is not a list marker and has no blank line before it, so
     it renders as a sentence inside step 6's paragraph. A blank line before it, or `6a`.
   - `design/schema.md:1842-1843`: "Under kiro the skill's loop is the commoner producer" is a
     frequency nobody measured — `harness.md` records the kiro session's half as unmeasured.
     `architecture.md:2064-2066` says "produces it too"; say the same.
   - `zikaron/core/consolidation/verbs.py:375`: "the prose is byte-identical to what is stored" —
     by reference there is no prose to compare. "No prose changes" covers both spellings.
   - `tests/test_install_consolidator_loop.py:7-9` credits `test_consolidation_planning.py` with
     the Claude Code shape, a same-owner `next_group` served the same run. That file's tests are
     about planning and takeover; the same-owner serve is in `tests/test_consolidation_serving.py`
     and `test_consolidation_snapshot_planning.py`'s
     `test_next_group_finding_its_own_run_at_the_write_discards_its_plan_and_serves_it`.
   - Outside the worktree, carried by the pull request: the main checkout's `FINDINGS.md`, in
     "Next: M47", says the operator's condition is one "which `absorb`'s `{uuid,
     expected_version}` from the served payload already guarantees". The brief says the opposite —
     the ladder proves the entry was served, not read. Replace it when the block is rewritten for
     landing, with the owed-work entry the brief's "The check has an owner" specifies.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-29

Read as the worktree has them: `experiments/m47_consolidator_transcripts.py`, whole;
`tests/test_consolidation_promote_by_reference.py`, `tests/test_install_consolidator_loop.py` and
`tests/test_install_consolidation_loop_prose.py`, whole; `zikaron/core/consolidation/verbs.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/mcp/consolidator.py` and
`zikaron/install/assets.py`, whole; `planning.py`'s and `lock.py`'s docstrings;
`chunking.check_gist`, `params.optional_str`, `zikaron/mcp/errors.py` and `spill.py`'s file format;
the promote cases of `tests/test_mcp_wire_contracts.py`; `design/architecture.md`'s promote entry,
ownership paragraph, takeover paragraphs, ladder and `bounds` row; `design/harness.md`'s
shared-process section and spilled-payload row; `design/schema.md`'s run states;
`design/knowledge-index.md`'s lock paragraph; `README.md` §Consolidating; the main checkout's
`FINDINGS.md`; and `/tmp/pyrun-check-m47b.log`, which ends `6190 passed, 1 skipped, 25 deselected`,
99.05%, `EXIT=0`. **This agent has no shell**: nothing was run, and what is said below about the
script at run time is from reading it.

**Summary judgment.** Every round-1 finding is applied as the brief for this round says, and the
product code, its tests, the shipped texts and the design passages are ready: nothing below asks
for a change to any of them beyond two one-line nits. The build is held by one defect in the
transcript script, and it came in with round 1's own fix: `report()` now raises on the first
by-reference call it meets, so the instrument cannot print the answer the operator's condition is
read from. No run made so far could show it — the cited session holds no by-reference call, and
the three controls go through `ask()`. It is loud and one rename fixes it; what this round asks
beyond the rename is that `report()`'s by-reference branch be executed once before a live run
depends on it, since that branch has now been wrong in two rounds and run in neither.

**Checked and found sound**, so the next round need not:
- Round 1's finding 2: the six passages and `schema.md`'s optional sentence each say both routes.
  A search of `design/`, `zikaron/`, `tests/`, `README.md` and `CLAUDE.md` for the done-when's four
  predicates, in several phrasings each, found one more sentence, a test comment (nit below).
- Finding 3: the verb's bound sits before `NamedRows`, and with it removed the store test's call
  with two distinct members would return `Promoted`, not raise. The service test names two
  distinct uuids and reads `actual == 2`.
- Finding 4: the uuid-outside-the-group test, the character bound through `promote` in both
  spellings, and the two wire cases, omitted and both `None`, each expecting both fields `None` on
  the wire.
- Finding 5: the first client completes its group by reference with `remaining_groups >= 1`
  asserted on its serve, and both runs' `session_id` are compared.
- Finding 6: all five.
- The gate log's missing-line lists for `verbs.py` (244) and `dispatch_consolidation.py` (64, 68,
  181, 258, 382, 422) hold no line this build adds or changes.
- Both harnesses' snapshots and `tests/fixtures/kiro_artefacts.json` carry the new texts.
- The existing consolidation tests' per-file counts of `rewrite=` and `Rewrite(` equal the main
  checkout's — a search, not a diff.
- In the script's split, a refusal cannot be counted as a success: `ServiceRejectionError` prints
  its `data` as a Python `dict`, single-quoted, so the `'"uuid"'` test does not match it.
- Appending this round moves nothing `_wording_block` reads.

### Findings

1. **[BLOCKER] `report()` raises `UnboundLocalError` on the first by-reference call, so the script
   prints no in-context answer for any consolidator that made one.**
   `experiments/m47_consolidator_transcripts.py:252` binds `answer` as a loop target —
   `for uuid, answer in by_reference:` — inside `report`, which makes `answer` a local name for
   the whole function. Line 237, `by_reference.append((key[0][:8], answer(transcript, records,
   key, call.position)))`, therefore reads an unbound local, not the module's `answer` function,
   and raises the moment a single-entry promote has neither `gist` nor `content`. The function
   `answer` was introduced by round 1's fix; the loop variable of that name was already there.
   **Why the verification did not see it**: line 237 runs only for a by-reference call, the cited
   `86be0e2c` session predates the form and has none, and the three controls call `ask()`, which
   binds no such name. So "prints the same figures as before" is true and says nothing about this
   branch. The gate cannot see it either: `pyproject.toml` excludes `experiments` from ruff with
   `force-exclude`, and `check.sh` type-checks `zikaron tests` only.
   The done-when's criterion — "for each by-reference call whether its entry's text was in
   context, not in context or undetermined" — is the one thing the script does not do: the real
   live run and the owed check after it would each stop at the first such call, after the header
   lines and before the split.
   **Change**: (a) rename the loop variable at lines 252–253, `for uuid, verdict in by_reference:`
   and `{verdict}` in the print. (b) Run `report()` once over a transcript that holds
   by-reference calls, and say in the next brief what it printed. A synthetic session directory
   in the scratchpad is enough and no gated test is asked for: `subagents/agent-<id>.meta.json`
   holding `{"agentType": "zikaron-consolidator"}`, and a six-line `agent-<id>.jsonl` — an
   assistant `tool_use` of `zikaron_memory_next_group`; a user `tool_result` whose text is a
   served group with one journal entry `{uuid, expected_version: 1, gist, content}`; an assistant
   `tool_use` of `zikaron_memory_promote` with `group_id` and one `absorb` row for that uuid and
   no `gist` or `content`; its result, `{"uuid": <the same>, "version": 2, "remaining_uuids": [],
   "group_complete": true}`; a second by-reference `tool_use` naming a uuid that was never
   served; and its refusal text. Expected: `in context` for the first, the `not in context (no
   record of this entry at this version in this transcript)` line for the second, a split of one
   in place and one refused, and 0 characters of prose. A copy with a `compact_boundary` line
   between the serve's result and the first promote should print `undetermined`. That is the
   three answers through `report()`, which is what round 1's change (b) was for and what `ask()`
   cannot show. (c) Optional and not run by me: `.venv/bin/ruff check --isolated --select F
   experiments/m47_consolidator_transcripts.py` should name this as F823, and would say whether
   the file holds another of its kind.

2. **[NITPICK]**
   - `tests/test_install_takeover.py:187-188`: "what makes a human's second invocation the
     evidence it rests on" is a seventh sentence of round 1's finding 2, in a file whose module
     docstring was amended eleven lines into it. True of that test's stranded run, and no longer
     the only evidence: "and therefore what the takeover rests on is the evidence behind that
     call — here, a human's second invocation."
   - `zikaron/core/consolidation/verbs.py:316-319`: `promote`'s `Raises:` names the stored-gist
     refusal and not the bound this round added eight lines below it. "and, by reference, `BOUNDS`
     when `absorb` names more than one row, or when the stored gist is over either gist bound —
     the latter the ladder's last rung, after the version check, since only the stored row can
     answer it."
   - `experiments/m47_consolidator_transcripts.py`, optional, while line 252 is being edited.
     `served_records` keeps the first `Read` result per offset, so a first read that was denied
     or failed and then repeated at the same offset leaves the error text as that page and the
     file counted unparsed — a false alarm the count does flag; carrying the result's `is_error`
     onto `Call` and skipping such pages removes it. And line 84's `splitlines()` also breaks on
     U+2028, U+2029 and U+0085, which a JSON line may hold raw inside a string, so such a line is
     dropped by the `JSONDecodeError` branch with nothing printed; `split("\n")` and a printed
     count of lines that did not parse would make any drop visible. Neither was seen in the cited
     session, where the unparsed count is 0.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-12-29

Read as the worktree has them: `experiments/m47_consolidator_transcripts.py`, whole;
`zikaron/core/consolidation/verbs.py`, whole; `zikaron/service/dispatch_consolidation.py`'s
`next_group` and promote handlers; the promote tool in `zikaron/mcp/consolidator.py`;
`CONSOLIDATOR_PROMPT`, `_SKILL_BODY` and both spawn instructions in `zikaron/install/assets.py`;
the three new test files and `tests/test_install_takeover.py`, whole; `_WatchedLoad`,
`contention_fixtures.until` and `BackgroundLoadedEncoder`'s two waits; `chunking.check_gist`;
`design/architecture.md`'s promote entry and consolidator ladder; `design/harness.md`'s
shared-process section; the two synthetic sessions this round's brief names, in the scratchpad; and
the main checkout's `FINDINGS.md`. **This agent has no shell**: nothing was run, and what is said
below about the script's output is a trace by hand.

**Summary judgment.** Round 2's blocker is fixed, and the branch that was wrong in two rounds has
now been executed: `report()` gives all three answers over the synthetic sessions, and a trace by
hand of both files agrees with what the brief reports. Both nits and the optional one are applied.
Read fresh, the product code, its tests, the shipped texts and the design passages show no defect.
The build is ready for what the brief puts after this review — the gate on the settled tree and the
two live runs; two nits remain, and neither needs a round.

**Checked and found sound.**
- Round 2's finding 1 (a): `report()`'s loop binds `verdict`, and nothing in `report` or `ask`
  binds `answer`, so line 248 reads the module's function.
- Finding 1 (b): the two synthetic sessions are as the brief describes — six records, and seven
  with a `compact_boundary` between the serve's result and the first promote. Traced through
  `read_transcript`, `served_records`, `answer` and `report`: the served record is harvested from
  the `next_group` result at position 1; the by-reference call at position 2 finds its gist and
  its content there with no boundary between, `in context`; the second call names a uuid with no
  record, the `NOT_SERVED` line; the split is one `in place` and one `refused`, with 0 characters.
  In the copy the boundary at position 2 lies between the result at 1 and the call at 3,
  `undetermined`. The spill path is not in the synthetic and did not need to be: `ask()` reaches
  it through the same `served_records` and `answer`, on the cited session.
- Nit 2: `tests/test_install_takeover.py:187-189` and `verbs.promote`'s `Raises:` say what was
  asked.
- The optional nit: `Call.failed` comes from the result's `is_error`, and a failed `Read` is not
  kept as a page, so a later read at the same offset is; lines are split on `"\n"` over text read
  with universal newlines; the count of lines that did not parse is printed beside the spill
  count.
- The product path, read whole: the verb's two-row bound precedes `NamedRows`; by reference,
  `check_gist` runs on the stored gist after `authorize` and before the flip; the handler waits
  on the load only by reference, and after both rung-1 refusals.
- `test_promote_by_reference_takes_no_write_lock_while_the_model_loads` is red under its mutation,
  by a route that is not `next_group`'s: by reference the count is a synchronous call on the
  loop's own thread, so with the handler's wait removed the loop itself blocks inside the write
  transaction for the `2 * WATCHDOG_SECONDS` the load is held, and `until`'s
  `asyncio.timeout(WATCHDOG_SECONDS)` has lapsed when the loop next runs. Read, not run; the main
  checkout's `FINDINGS.md` records the mutation as run.
- The takeover predicate, searched again over `design/`, `zikaron/` and `tests/` by the phrasings
  rounds 1 and 2 quoted: every passage found says both routes.
- Appending this round moves nothing `_wording_block` reads.

### Findings

1. **[NITPICK]** `tests/test_install_consolidation_loop_prose.py:75-76`: the docstring of
   `test_each_closing_condition_ends_the_loop_once` says "a new bullet that forgets it is seen".
   The assertion is `count("ends the loop") == 4`, and a fifth closing bullet written without the
   phrase leaves the count at 4. What the count sees is a bullet that loses the phrase, or a fifth
   use of it. **Change**: "so a closing bullet that loses it, or a fifth use of it, is seen."

2. **[NITPICK]** `experiments/m47_consolidator_transcripts.py`.
   - Lines 14-18: the docstring's list of what is printed per consolidator has the spill files
     that could not be put back together and not the transcript lines that did not parse, which
     line 262 prints beside it. Add "and how many transcript lines did not parse" after the spill
     clause.
   - Optional, and the brief's criterion is met without it: a by-reference line does not say
     whether its call landed. The `NOT_SERVED` answer has two producers — a uuid that is no member
     of the group, which the ladder always refuses, and a member of a spilled group whose file
     this consolidator did not read whole, which lands — and only the second is the operator's
     condition failed. With several by-reference calls the split's totals do not say which line is
     which. Deciding the outcome before the append and carrying it in the tuple — `by reference
     aaaaaaaa: in context, in place` or `…, refused` — would say it on the line the stop rule is
     read from. If `report()` is edited for this, the two synthetic sessions are run again before
     a live run reads it.

**Owed after this review, by the brief's done-when and not by a finding**: `./check.sh` on the
settled tree, since the last run predates this round's edits and round 2's; the two live runs and
`research/m47-live-run.md`, with the stop rule read from `report()`'s by-reference lines; and, on
landing, the `FINDINGS.md` §"Owed work" entry the brief's "The check has an owner" specifies. This
verdict is on the tree as read and covers none of the three.

VERDICT: APPROVED
