# Review — M48 build: promotion keeps an entry's own prose unless the consolidator passes the half it changes

Brief: `design/build-plan.md` §"M48 — Promotion keeps an entry's own prose unless the consolidator
passes the half it changes" (approved in `reviews/m48-promote-rewrite-brief-review.md`, round 4,
its nits applied). That brief makes memory-reviewer the author of the final wording of the shipped
texts its items 3 and 4 change; the section below is that deliverable. Build review rounds follow
it under `## Round N` headers.

## Wording — 2026-12-29

Written against the brief's "What ships" items 3 and 4, and its items 1 and 2 for what the tool
and the service do; M47's wording (`reviews/m47-consolidator-build-review.md`, its wording
section, whose blocks 4 and 7 the blocks below replace); `CONSOLIDATOR_PROMPT` in
`zikaron/install/assets.py` and the `zikaron_memory_promote` docstring in
`zikaron/mcp/consolidator.py`, both still M47's text when read; the promote handler in
`zikaron/service/dispatch_consolidation.py` and `compose` and `promote` in
`zikaron/core/consolidation/verbs.py`; `chunking.check_gist` and `check_present`;
`zikaron/core/errors.py`, `zikaron/mcp/errors.py` and `zikaron/service/params.py` for what a
refusal looks like to the model; `design/architecture.md`'s promote entry and consolidator ladder;
the released service's promote handler, in the main checkout at `0.4.6`; and the pins in
`tests/test_mcp_tool_descriptions.py`, `tests/test_install_assets.py` and
`tests/test_install_consolidation_loop_prose.py`.

**The build was being written while this was.** The service handler changed between two reads,
from M47's both-or-neither to the composing one, and the tool's signature gained `updated_gist`
and `updated_content` after the first read. What is said below about the code is as last read.
Nothing was run: this agent has no shell, and every count below is by hand. No model has read
these texts; the brief's content bar and item 5's rows are what test them.

**Properties of this section, for the builder and the tests.**

- **Every fenced block below is text to ship, and nothing else is fenced.** There are three
  numbered subsections with one block each, in the form M47's section has, so `_wording_block` in
  `tests/test_install_consolidation_loop_prose.py` parses this file as it parses that one.
- The blocks keep the conventions of the texts they join: em dashes, tool names, parameters and
  payload fields in backticks, bold lead sentences. Every new line is under 100 columns. Block 2
  keeps four existing lines byte for byte, which are at 99 and 100.
- Neither prompt block contains `{`, `}` or `@@`. Block 3's braces are the literal payload shapes
  the description already writes. The only `zikaron_`-prefixed tokens are
  `zikaron_memory_promote` and `zikaron_memory_merge`, both registered on the consolidator's
  server.
- Neither prompt block contains the word *spilled*, a backticked `Read`, or any of the three
  strings `test_nothing_tells_a_consolidator_when_to_stop` refuses anywhere in the prompt. One of
  those is *budget*, so a cost is said in characters.
- Neither text says how often the check changes something, in either direction (brief review,
  round 2, finding 3).
- A comparison of a shipped constant with a block here should be made on flattened text, as
  `_flat` does: the wrapping is by hand.

**Assumptions.**

- The tool's signature is the brief's, `zikaron_memory_promote(group_id, absorb, updated_gist,
  updated_content)`, the last two accepting a string or null and defaulting to null. Block 1's
  heading writes that order; every sentence names parameters, never positions.
- A call that passes `gist` or `content` to the tool is refused before a request is sent: the
  brief's item 1, FastMCP's validation, which `tests/test_mcp_wire_contracts.py` pins. Block 1 says
  only that such a call is refused, not by what or in what words.
- The `limit` texts the service gives a call with two or more rows and not both halves are the
  build's, and were moving when read. No block quotes them, and block 1's older-server sentence
  is scoped to a call that absorbs one entry so that it is not read onto them.

### 1. The promote verb (`CONSOLIDATOR_PROMPT`, `## The three verbs`)

Replaces M47's block 4 whole: from the line that opens with the bold
`zikaron_memory_promote(group_id, gist, content, absorb)` signature to the end of the paragraph
that closes *an entry you are keeping as written.* Two paragraphs become four. The blank line
after the `zikaron_memory_merge` paragraph and the blank line before the `zikaron_memory_discard`
paragraph stay. No line is kept byte for byte; the verb's opening clause, *make a long-term record
out of entries with no good home.*, is kept word for word.

```
**`zikaron_memory_promote(group_id, absorb, updated_gist, updated_content)`** — make a long-term
record out of entries with no good home. Absorb two or more entries and the record is yours to
write: `updated_gist` and `updated_content` are both required, a new record is created from them,
and every absorbed entry is retired against it, pointing at the record. Absorb exactly one entry
and each of the two is optional: a half you pass replaces that half of the entry, whole, and a
half you omit is kept as the entry's author wrote it. Omit both and the entry is promoted in
place, by reference — its tier flips and no prose is written. Pass either or both and a new
record is made of what you passed and the entry's own for the rest; the entry is retired
pointing at it, so nothing is lost. The two names are not `zikaron_memory_merge`'s: this verb
has no `gist` and no `content` parameter, and a call that passes either is refused.

**Before you promote an entry on its own, hold each half of it to every rule under "Authoring
gists and content" below, and pass a half only if you are changing it.** A half you omit reaches
long-term exactly as written, and beyond a gist's length bounds nothing applies a rule to it but
you: omitting it is your statement that it passes. A gist that passes leads with the symptom or
situation, carries no verdict and no order, and has its condition in it. A content that passes is
an observation, not an instruction. Neither holds a secret or a person's private details. Each
half is held to its rules separately, whether or not you change the other: a gist you rewrite
does not vouch for the content you keep beside it. And a half is kept only from an entry whose
gist and content you have read in full: a uuid you know only from `remaining_uuids` is not one
you have read.

A half that fails a rule is rewritten and passed in full: the whole gist, or the whole content, as
it should now read. A half that passes every rule is omitted: passed unchanged, it makes the same
record and costs you its characters. So a call that corrects only the gist carries no content, a
call that corrects only the content carries no gist, and an entry whose halves both pass takes
neither, which costs nothing. Recasting an order or taking out a verdict changes how a finding is
put, never the finding: every specific stays, at the strength the entry gave it. A verdict you
take out of the gist still has to be in the record, so where the entry's own content does not
state it, the content changes too: pass `updated_content`, with the conclusion stated in it.

A refusal calls the two halves `gist` and `content`, the server's own names for them: those are
your `updated_gist` and `updated_content`. Two refusals of a call that absorbs one entry look
alike, and their remedies differ. A refusal that names a gist limit and the count that broke it is
about the gist the record would have carried: the one you passed or, where you passed none, the
entry's own — kept by a call that passed `updated_content` alone as much as by one that passed
neither. Either way, make the same call again with a shorter gist that you write, in
`updated_gist`. A refusal that says `gist` or `content` is missing, must be a string, or must come
with the other means the server answering is older than these instructions and takes the two
halves only together: pass both in full, repeating byte-for-byte the entry's own text for a half
you are not changing. Nothing else calls for retyping a half you are keeping as written.
```

**The first paragraph** sorts the call by how many entries it absorbs, since that is what decides
whether the two parameters are required or optional, then says what a passed half and an omitted
half each mean. *No prose is written* is kept, so that pin holds. Its last sentence is the brief's
"statement of promote's parameters beside `merge`'s": the `merge` paragraph two above it names
`gist` and `content`, and this is the sentence a call spelled with the old names sends back here.

**The second paragraph is the check, written as an act and not as a property of a form.** M47's
sentence was *That form fits an entry whose gist and content already satisfy every rule there* — a
condition on a form, which a consolidator read and did not apply on 22 entries. Here it is an
imperative on every entry promoted on its own, and an omitted half is called *your statement that
it passes*, so that keeping is something the consolidator asserts and not what happens when it
does nothing. *Every rule* is the brief's scope, and the rules it requires named are named: the
gist's three, the content's one and the secrets rule. *Whether or not you change the other* is
made concrete once, in the direction the new form opens — a content kept under `updated_gist`
alone. The read condition is M47's clause word for word from *whose gist and content you have
read in full*, now governing every kept half. *Beyond a gist's length bounds* is there because
the service does hold a kept gist to them, and M47's *nothing … reaches it* was not exact about
that.

**The third paragraph is the operator's rule**: a half goes in the call only when it changes. It
is said as a rule in the second paragraph's bold lead, as a reason here — *the same record*,
*costs you its characters* — and as the three cases a consolidator meets, the last of them the
verbatim promotion, which *costs nothing*. *In full* is said as *the whole gist, or the whole
content*, since nothing in the tool's shape says a half is not a patch. Its last two sentences are
beyond the brief's list; see "Beyond the brief's lists" below.

**The fourth paragraph is M47's, widened as item 3 asks.** The mapping comes first and is not
scoped to one entry, since every refusal names the halves the server's way, the two-or-more-rows
ones included. The gist-limit refusal now has one reading for its three sources and one remedy,
*the same call again* with `updated_gist`: for a call that passed neither that is `updated_gist`
alone, where M47's remedy retyped the content too; for an `updated_content` call it is the brief's
"pass `updated_gist` too", which its rung-6½ invariant shows succeeding at the same version. The
older-server sentence keeps *older than these instructions* and gains *must come with the other*.

**Checked against the code as last read.** A gist passed over either bound is refused in `compose`
by `chunking.check_gist` before the entry is read, and by the preflight when both halves are
passed (`verbs.py`'s module docstring; `writes.prepare` was not opened). The entry's own gist,
kept, is refused by the same function: inside the transaction by reference, and as `compose`'s
held refusal, raised after the receipt, under `updated_content` alone. Each carries a numeric
`limit` and `actual` under `field: 'gist'` or `'gist.characters'`, which is what *names a gist
limit and the count that broke it* keys on. With one `absorb` row the M48 handler has no refusal
for a missing half at all, so on a call that absorbs one entry such a refusal can only be an
older server's: `0.4.6` takes both through `require_str` and answers `limit: 'a string'`, `actual:
None`; M47's answers one half without the other `limit: 'given with the other, or both omitted'`
(the worktree's handler at first read, and the brief review's round 1, finding 9). Passing both,
with the kept half byte-identical, is accepted by all three services, and promotes in place where
both are identical.

**Not covered, by choice.** An older `zikaron-mcp` shows the consolidator a tool whose schema
names `gist` and `content`, and the first paragraph's *has no `gist` and no `content` parameter*
is false of that tool. The schema is what a call is built from, and the fourth paragraph's remedy
is the right one there too; nothing was measured. A half passed as an empty string is refused by
`check_present` with a `limit` of 1 and an `actual` of 0, which the fourth paragraph's first
refusal describes badly; both texts say *omit*, and the description says null is the same.

### 2. The gist an entry keeps (`CONSOLIDATOR_PROMPT`, `## Authoring gists and content`)

Replaces the paragraph that opens **Every gist you write passes through this rule**. The block's
first four lines are the existing ones byte for byte, and the fifth to *says.* The paragraph's
last sentence — *The one gist you do not write is an entry's own, promoted in place: that form
changes no prose, and `zikaron_memory_promote` above says which entries it fits.* — is replaced
by the two that end the block.

```
**Every gist you write passes through this rule, and nothing else applies it.** The agents who wrote
these entries were asked for the same form, and many entries still arrive as verdicts; the gist you
write is the one that lasts. That covers the gist you give a promoted record and the gist you give a
merge target, whose existing gist may itself be a verdict whether or not the entries changed what it
says. The one gist you do not write is an entry's own, where you keep it: promoted in place, or
carried into a new record by a `zikaron_memory_promote` call that passes `updated_content` alone.
The rule covers that gist all the same, and still nothing else applies it: one that fails is one
you write after all, in `updated_gist`.
```

**It names both places an entry's own gist is kept, and puts the rule on it in both**, which is
what the brief asks of this sentence. *The one gist you do not write* survives as a literal, and
stays true: a merge target's gist is always written, a discarded entry's reaches nothing, and a
candidate is not touched, so a kept entry's own is the only gist that reaches long-term through
the consolidator without being written by it. *This rule* in the paragraph is the verdict rule
above it; the other rules reach a kept gist through block 1's second paragraph.

### 3. The promote tool's description (`zikaron_memory_promote`, `zikaron/mcp/consolidator.py`)

Replaces the docstring whole. The block is the description as `inspect.cleandoc` delivers it. In
the source it is this text indented by eight spaces, the opening quotes immediately before
*Create* and the closing quotes alone on the line after the last; the widest line is 88 columns,
96 indented, and the first is 79, 90 with its indent and quotes.

```
Create a long-term record from part or all of this group. `absorb` is a list of
`{uuid, expected_version}` naming journal entries delivered in this group and not yet
dispositioned. With two or more entries, `updated_gist` and `updated_content` are both
required: a new record is created from them and every absorbed entry is retired against
it, pointing at the new uuid. With exactly one entry, each is optional and replaces that
half of the entry whole: pass one only if you are changing that half. A half you omit
(null is the same) is kept exactly as the entry's author wrote it, and none of the
authoring rules in your instructions reaches it. So omit a half only where the entry's
own already satisfies every one of those rules — a symptom with no verdict in the line,
an observation rather than an order, its condition present, no secret — and only from
an entry whose gist and content you have read in full, which a uuid known from
`remaining_uuids` alone is not. With both omitted the entry is promoted in place, by
reference: its tier is flipped and no prose is written. With either or both passed, a
new record is made of what you passed and the entry's own for the rest, and the entry
is retired pointing at it, so nothing is lost. If you take a verdict out of the gist
and the entry's content does not state it, pass `updated_content` too. A half passed
unchanged makes the same record as one omitted and only costs its characters. With two
or more entries, one half or none is refused. Returns
`{uuid, version, remaining_uuids, group_complete}` on success, or
`{conflict: true, current: [...], remaining_uuids}` on the same stale-version terms as
`zikaron_memory_merge`.
```

**Count: 1,683 code points**, by hand, two ways. As 21 lines of 79, 85, 86, 87, 88, 85, 82, 86,
87, 85, 78, 84, 85, 85, 84, 84, 86, 53, 65, 86 and 23, summing to 1,663, plus 20 newlines. As
twelve sentences of 57, 122, 189, 128, 147, 322, 108, 162, 108, 91, 54 and 184, summing to 1,672,
plus eleven separators. That is 217 under `DESCRIPTION_BUDGET`. Every character is in the BMP: the
only non-ASCII code points are the two em dashes. If the measured length differs from 1,683 the
miscount is here and the measured figure is the one to trust; the margin covers it.

**What it carries, against item 4's list.** The two parameters, and what omitting each means: *A
half you omit … is kept exactly as the entry's author wrote it*. That each is passed only to
change its half: *pass one only if you are changing that half*, with the reason three sentences
from the end. The read condition: M47's clause, *you have read in full*, the same literal as the
prompt's. M34's condition, per half: *So omit a half only where the entry's own already satisfies
every one of those rules*, with M47's three short names and *no secret* added, since the brief
has the secrets rule named. *No prose is written* is kept. *(Null is the same)* is the wire fact
M47's *both null is the same* carried, now per half.

**Nothing of M47's description pays, since both conditions and both parameters fit.** What is
gone is what the milestone makes untrue or redundant: *Two forms, decided by what you pass*; *Any
change to either, however small, takes the new-record form, with both passed in full*; and *One
without the other is refused*, whose remainder is the sentence before *Returns*. *None of the
authoring rules in your instructions reaches it* is M47's sentence kept, to which a kept gist's
length bound is the one exception; the prompt's fourth paragraph is where that is said, as M47
left it.

### What the texts leave as they are, on purpose

- **The `zikaron_memory_merge` paragraph and its `gist` and `content`**, and that tool's
  description: the scope fence. Block 1's sentence on the names is what stands between the two
  spellings.
- **The authoring rules themselves**, the secrets paragraph included. Block 1 points at them and
  repeats none beyond the short names the brief requires. *A condition … must survive into the
  gist you write* and the length paragraph's *A write over either is rejected outright* both
  speak of what is written; a kept gist comes under the first through block 1's second paragraph
  and under the second through its fourth.
- **`## Reporting`'s *merged into, created, and promoted in place***: a record made from one
  passed half is created, and an entry kept whole is promoted in place, so the list is true as
  written.
- **The conflict bullet under `## Details that will come up`**: *re-decide against their new
  versions and prose* already covers a half kept from an entry amended under the call, since the
  kept half would be the new version's and has not been read.
- **The compaction paragraph, the skill and both spawn prompts.**
- **No worked example of an order or a verdict in block 1.** The authoring section's own are the
  ones the rules are pinned by, and a second set beside the call would be a list of words to
  match.

### Beyond the brief's lists

Three sentences carry something items 3 and 4 do not list. Each can be struck without touching
another sentence; the description would then be 1,574.

- **Block 1, third paragraph: *A verdict you take out of the gist still has to be in the record
  … pass `updated_content`, with the conclusion stated in it*, and block 3's *If you take a
  verdict out of the gist and the entry's content does not state it, pass `updated_content`
  too.*** The authoring section says a conclusion dropped from a gist *goes in the content*, and
  that *the content states the conclusion in full*. Until M47 every promotion wrote both halves,
  so the consolidator that moved a verdict was writing the content it moved it into. An
  `updated_gist` call alone writes no content: where the entry stated its conclusion only in the
  gist, the new record has it nowhere, and the entry that has it is retired. That is the brief's
  own reported reading, a fact dropped, produced by the form this milestone adds and by a
  consolidator doing exactly what the texts ask. It is in the description as well because that is
  where which halves to pass is decided.
- **Block 1, third paragraph: *Recasting an order or taking out a verdict changes how a finding
  is put, never the finding: every specific stays, at the strength the entry gave it.*** This
  restates `## Judgment`'s *Preserve the specifics* and the authoring section's *softens nothing*
  at the point where the prompt newly asks for a single entry's content to be rewritten. It is
  scoped to those two rewrites so that it does not contradict the secrets rule, which does take
  a value out.

### Notes for the build

1. **Where the pins read from.** `tests/test_install_consolidation_loop_prose.py` reads seven
   blocks from M47's file. After this milestone M47's blocks 4 and 7 no longer ship, and that file
   is an audit trail. The prompt test reads M47's blocks 1 to 3 and this file's blocks 1 and 2;
   the description test reads this file's block 3. `_wording_block` needs only the file as a
   parameter.
2. **Two existing pins, one of which moves.** In `tests/test_mcp_tool_descriptions.py`, *no prose
   is written* stays and *fits only an entry whose gist and content already satisfy* becomes
   *omit a half only where the entry's own already satisfies*; that test's name and docstring
   speak of the in-place form, and the condition is now per half. In
   `tests/test_install_assets.py`, *no prose is written* and *The one gist you do not write* both
   survive as literals; its docstring's "only acknowledges the one gist the consolidator does not
   write" no longer describes a paragraph that also puts the rule on that gist.
3. **Phrases worth pinning, each an operative clause.** Prompt: *pass a half only if you are
   changing it*; *omitting it is your statement that it passes*; *whether or not you change the
   other*; *you have read in full*; *passed unchanged, it makes the same record and costs you its
   characters*; *takes neither, which costs nothing*; *has no `gist` and no `content` parameter*;
   *those are your `updated_gist` and `updated_content`*; *older than these instructions*; *one
   you write after all, in `updated_gist`*. Description: the two in note 2; *pass one only if you
   are changing that half*; *you have read in full*; *null is the same*. *You have read in full*
   is one literal on both surfaces.
4. **What block 1's fourth paragraph rests on in code.** Every gist-bound refusal a promotion can
   meet comes through `check_gist`, with a numeric `limit` and `actual`: the passed gist in
   `compose`, the held refusal of a kept one, the by-reference check, and the preflight. One
   raised any other way makes the paragraph stale with nothing comparing them; the brief's
   rung-6½ invariant, which asserts the limit and the count, is the test that holds the new site.
   And the service must keep having no missing-half refusal for a call with one row, or the
   older-server sentence misreads the current one.
5. **The tool's signature has to accept null for each parameter**, not only its absence, as the
   worktree's had when last read: the description says *null is the same*.
6. **Which sentence a live-run row implicates**, since the brief sends the wording back here. A
   half passed byte-identical: block 1's third paragraph, its second and third sentences, and the
   description's *pass one only if you are changing that half*. A call spelled with the old names:
   block 1's first paragraph, its last sentence. The content bar failed: block 1's second
   paragraph, its lead and *omitting it is your statement that it passes*. A rewritten content
   that drops a fact or weakens the finding: block 1's third paragraph, its last two sentences.
7. **Three files hold renderings of these constants** and are re-rendered, never typed: both
   harnesses' snapshots under `tests/fixtures/installed/` and `tests/fixtures/kiro_artefacts.json`.

## Round 1 — 2026-12-29

### Summary judgment

The build does what the brief's "What ships" says, and I found nothing wrong under `zikaron/`: the
handler's branches, `compose`'s rung-1 checks ahead of its read, the version gate and the refusal
held to rung 6½ each match the brief and the design passages the build rewrote, and the tests
named for the four mutations discriminate as worded. Two things at the edges are not done. One
done-when bullet is unmet: the owed field reading in `FINDINGS.md` still sends a later session to
§M47's forms. And the transcript script answers the operator's in-context condition for three of
the five shapes of call that keep a stored half, which has to be closed before the re-run is read
with it. Each is a few lines; the rest are nitpicks.

**What was and was not checked.** No shell, so nothing was run, `git diff` included: the main
checkout is on `1b9e40d` and no tree on this machine holds `fdf2d37`, so every file was read as it
stands in the worktree, and what the build changed in each was not established line by line. The
gate, the coverage figure, the four mutations, the script's printed figures and the 1,683 are
taken as the brief gives them. Read in full: §M48 and §M47's "How we will know it worked"; the
brief review's four rounds; `zikaron/core/consolidation/{verbs,authorization}.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/mcp/consolidator.py`,
`zikaron/core/store/transactions.py`, the consolidator prompt in `zikaron/install/assets.py`;
`tests/test_consolidation_promote_half.py`, `tests/test_consolidation_promote_by_reference.py`,
`tests/test_install_consolidation_loop_prose.py`; `experiments/m47_consolidator_transcripts.py`
and the synthetic session in the scratchpad; `research/m48-build-evidence.md`. Read in the parts
that bear on this: `chunking.check_gist` and `check_present`, `writes.py`'s module docstring,
`records.load`, `planning.snapshot`, `reads._read` and its failure map, `server._invoke` and
`_refusal`, `params.optional_str`, `NamedRows`, `mcp/connection.py`'s timeout comment,
`mcp/errors.py`; the promote cases of `tests/test_mcp_wire_contracts.py`,
`tests/test_mcp_tool_descriptions.py`, `tests/test_install_assets.py`, `tests/test_install_e2e.py`
and `tests/test_install_consolidator_loop.py`; `design/architecture.md`'s promote entry, the
consolidator ladder, the `bounds` row and §"The service's connections"; `design/indexing.md`
§"Implementation constraints"; `design/write-policy.md`'s sentence on the consolidator; and
`FINDINGS.md` in the worktree and in the main checkout. The worktree's `FINDINGS.md` carries M47's
"Current state"; I took the main checkout's, which says M47 landed and where M48 stands, as the
copy the pull request carries. No transcript of a real run was opened.

**Walked, with what was found.**

- *The gate's argument.* `compose` returns nothing prepared when the read finds no row or another
  version. For the ladder then to authorize, rung 4 needs the loaded version equal to the one
  presented and rung 5 a receipt at it; a receipt is minted only by a serve or a conflict
  response, each of which committed that version before the caller could name it, so the lease's
  read saw it or a later one, and a later one fails rung 4. Versions only grow and every mutation
  bumps one, so the prose the record was composed from is the prose of the row the ladder loads.
  The `ValueError` is unreachable through the tools, as the docstring says.
- *The held refusal, and its test under the mutation.* Served at 1, amended to 2 by the primary
  agent, an `updated_content` call presenting 2 under the lowered bound: the read matches, the
  refusal is held, rungs 2 to 4 pass, rung 5 answers `no_read_receipt` with no count. With the
  refusal raised in `compose` the same call answers `bounds` first, so the test is red as named.
  The call presenting 1 in the middle is what earns the receipt at 2, through rung 4's conflict;
  the `bounds` that follows is not a carve-out code, so the receipt rung 5 spent rolls back and
  the same call with a gist added succeeds at the same version.
- *Lease, lock and budgets.* `_connection` hands a write method the writer without its lock, which
  `in_one_transaction` takes; `compose`'s `async with` has closed before `promote` is called, so
  nothing holding the writer waits on a lease. `LockWaitExpired` is a `TransactionRefused`, which
  `_invoke` answers `store_busy` with the method as its verb, so an exhausted pool answers as the
  brief says, by construction.
- *The model's load.* A composed call's first encoder use is `check_gist` in `compose`, on either
  branch, outside the lease and the lock; the one path that uses the encoder inside the
  transaction, `_stored_size` for a half passed unchanged, therefore meets a loaded model. The
  by-reference wait is as M47 left it.
- *Who reaches the read.* `_consolidation_call` is evaluated as `compose`'s argument, so an
  envelope of another kind is refused `bounds` on `client.kind` before any row is read.
- *The design passages.* The promote entry, rung 1, rung 6½, the `bounds` row,
  `design/indexing.md`'s exception, `design/write-policy.md`'s sentence, `verbs.py`'s module
  docstring and the timeout comment were each read against the code, and each is true of it.
  `writes.py`'s "The preflight reads nothing from the store" is said of `prepare`, and still holds.
- *The shipped texts.* Read against the handler, every statement of what a call does holds,
  including the fourth paragraph's premise: with one row the handler has no refusal for a missing
  half, so such a refusal is an older server's.
- *The script's synthetic control.* The session in the scratchpad holds one call for each of the
  nine rows, as the brief was told.

**Not raised.**

- One half with an empty `absorb` skips the passed half's rung-1 check, so an over-long
  `updated_gist` there answers `not_in_group` where both halves answer `bounds`. Either answer is
  true of a call that is malformed twice.
- `index_failed` from the preparation, before rung 2: the brief review's round 4 weighed it.
- A half passed as an empty string is `bounds` with a limit of 1 and an actual of 0, which
  §"Wording" left out by choice. If a consolidator sends `""` for a half it means to keep, the
  re-run's `refused` row is where it shows.
- The old-name refusal is pinned at FastMCP's boundary through FastMCP's own client. Whether each
  harness forwards an argument the schema lacks is unmeasured, and only an old prompt in a live
  session would show it.

### Findings

1. **[IMPROVEMENT] A done-when bullet is unmet: the owed field reading is still written to M47's
   forms.**
   `FINDINGS.md` §"Owed work", the entry that opens "M47's prediction, once M48 has landed"
   (worktree `:192-197`; the main checkout's copy, `:197-202`, reads the same). It sends the
   later session to "§M47 §'How we will know it worked' — its prediction, its refutations and its
   bar, with M48's measures beside them". The brief's done-when (`design/build-plan.md:10918-10922`)
   asks for the entry to read `~/Memory`'s next large consolidation "for item 5's split, the
   contents kept byte for byte that carry an instruction, and the gist bar below", and to say the
   content bar is the re-run's alone. As it stands the entry gets three things wrong for whoever
   acts on it. §M47's refutations include "an in-place call carrying prose to a server of this
   release" (`:10687`), which §M48 makes a reported row that sends wording back and refutes
   nothing. §M47's gist bar is over in-place gists only, where §M48's is over every gist kept as
   its entry wrote it. And "M48's measures" takes in the content bar, whose reference set is 22
   entries of the snapshot and is empty in any consolidation `~/Memory` runs — the case the brief
   review's round 3, finding 2, was about.
   **Suggested change**, the entry rewritten:
   "**M47's and M48's field reading, once M48 has landed and `~/Memory` is re-installed with
   both**: when `~/Memory`'s store holds a `consolidate_run` event with `phase: 'planned'` and
   `n_groups` of 20 or more, dated after that re-install, run
   `experiments/m47_consolidator_transcripts.py` over that consolidation's transcripts. For the
   skill's loop, read `design/build-plan.md` §M47 §"How we will know it worked": its prediction
   and its refutations, the one on an in-place call carrying prose excepted. For promotion, read
   §M48's: the split of single-entry promotions by what was passed, where a half passed unchanged
   or a call spelled with the old names sends the wording it implicates back to memory-reviewer
   and refutes nothing; every kept stored half in context, and one that was not goes to the
   operator; by reading, how many contents kept byte for byte carry an instruction, reported; and
   the gist bar over every gist kept as its entry wrote it, in place or under `updated_content`
   alone — more than one in five carrying a verdict or an order reopens the required gist with
   the operator. The content bar is the snapshot re-run's alone (`research/m48-live-run.md`) and
   is not read here. If no report opens `Run not finished`, the entry stays open for the skill's
   loop until one does."

2. **[IMPROVEMENT] The script answers the in-context question by the row a call landed in, so two
   shapes of call that keep a stored half get no answer — one of them the shape the condition is
   about.**
   `experiments/m47_consolidator_transcripts.py:351-354` prints an answer for the kinds
   `by reference`, `gist alone` and `content alone`. Item 5 asks for it "for every call that
   keeps a stored half", and "A kept stored half not in context" stops the build and goes to the
   operator (`design/build-plan.md:10957-10958`). Two landed calls keep a stored half and are
   classed elsewhere (`:285-300`):
   - *One half passed, for an entry this consolidator was never served at that version.* The
     `served is None` test comes before the split, so the call is `record not found` and prints
     as a count in that row. Its omitted half was kept from an entry with no record in the
     transcript, which is the docstring's own "entry named from `remaining_uuids` alone" and the
     answer `NOT_SERVED` exists for. By reference the same entry is answered, since that test
     comes first; with one half passed it is not. The synthetic session's last call is this case
     (`updated_gist` on an entry the group never held), and the control passes with no line
     printed for it.
   - *One half passed byte-identical, the other omitted.* Classed `a half passed unchanged`. The
     omitted half is kept from the store and never asked about.
   So the re-run could meet the operator's stop condition and show it only as a 1 in a row whose
   name says something else.
   **Suggested change.** Decide it from the call, not the kind: give `Promotion` a
   `keeps_stored` field, `landed and (gist is None or content is None)`, and have `report` print
   `answer(...)` for every promotion with it set, labelled by its kind. Change the docstring's
   "by reference, the gist alone or the content alone" (`:24-25`) to say so. Add to the synthetic
   session one call that passes `updated_gist` byte-identical with the content omitted, and state
   the control as its in-context lines as well as its rows: five answers, the never-served one
   reading *not in context* with its reason.

3. **[NITPICK] The prose test's docstring names a pin the file does not hold.**
   `tests/test_install_consolidation_loop_prose.py:6-8`: "The rest of this file pins … that
   nothing tells a consolidator when to stop, and that a half is passed only when it changes."
   The first three items of that list have a test each below; the last has none, there or in
   `tests/test_install_assets.py`, which pins "omitting it is your statement that it passes". The
   block comparison does hold the sentence, but against this file, which the same edit can move;
   and it is the operator's rule, and the sentence a nonzero row of halves passed unchanged sends
   back here. Either strike the clause or add the test:

       def test_a_half_is_passed_only_when_it_changes() -> None:
           """A verbatim promotion stays free (operator, 2026-12-29): the prompt says a half goes
           in the call only when it changes, what passing one unchanged costs, and that passing
           neither costs nothing."""
           prompt = _flat(CONSOLIDATOR_PROMPT)
           for clause in (
               "pass a half only if you are changing it",
               "passed unchanged, it makes the same record and costs you its characters",
               "takes neither, which costs nothing",
           ):
               assert clause in prompt

4. **[NITPICK] `compose`'s read is the one statement on a service connection issued outside the
   transaction primitive, so its contention has no name.**
   `zikaron/core/consolidation/verbs.py:344-345`. Every other lease in the tree runs its read
   through `transactions.in_one_transaction` with a failure map (`planning.py:114-117`,
   `reads.py:222-225`), which is what turns a driver's `SQLITE_BUSY` on a pool connection — they
   run at `busy_timeout = 0` — into `store_busy`. Here a refused `SELECT` leaves `compose` as a
   raw driver exception and is answered `internal_error`, and `records.load`'s docstring
   ("Assumes the caller's own transaction", `records/memory.py:192-199`) is not true of this
   caller. The read itself is sound: the lease is exclusive, one statement reads one row, and
   under WAL a reader is refused only during recovery or a restart checkpoint, so this is
   unlikely and costs one unretried call when it happens. I raise it because the fix is the
   shape the brief cites, not new machinery:

       async def read(connection: aiosqlite.Connection) -> Memory | None:
           return await records.load(connection, absorbed.uuid)

       budget = Deadline.budget()
       async with pool.lease(budget) as connection:
           entry = await transactions.in_one_transaction(
               connection, read, failure=<contention as store_busy, else propagate>, deadline=budget
           )

   with the failure map `reads._read_failure_map`'s, since this is a read and has no
   `index_failed` to report. Take it or leave it.

5. **[NITPICK] The gate's "no row" half is not asserted where a half passes rung 1.**
   The brief's two cases are "no row, or another version".
   `tests/test_consolidation_promote_half.py:134-144` drives another version; the only call
   naming a uuid with no row (`:218-243`) carries an over-long gist and is refused before the
   read. `mypy` holds the `entry is None` test against deletion, so what is unpinned is only the
   answer: a consolidator that mistypes a uuid beside a valid half should be told `not_in_group`.
   **Suggested change**: a second case for `test_a_read_of_another_version_prepares_nothing`,
   `NamedRow(uuid=str(uuid4()), expected_version=1)`, and one service call beside
   `test_an_empty_absorb_with_a_half_is_not_in_group` — `content` alone, a uuid with no row —
   asserting `not_in_group`.

6. **[NITPICK] Two small things in the script's report, both about numbers the re-run is read
   for.**
   - `:355-360` prints the reference-set line once per consolidator. The content bar is over the
     run, and the brief expects the loop may spawn several, so the deciding number is a sum made
     by hand. Print one more line after the loop when `--reference` is given and more than one
     consolidator was read: the set's size, promoted alone, content kept, over all of them.
   - `:231-233` and `:281` class a call as `old names` by the refusal's wording alone,
     `unexpected_keyword_argument`. That matches any argument the schema lacks, and misses a
     harness that words the refusal itself, in which case the call falls into `refused` and the
     row reads 0. Require the call to carry `gist` or `content` as well, and in
     `research/m48-live-run.md` say the row's zero was checked against the count of failed
     promote calls carrying either key.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-29

### Summary judgment

Every round-1 finding is applied, and each change reads correctly against what it was asked for:
the owed entry carries M48's forms, the script answers the in-context question from the call
rather than from the row it landed in, `compose`'s read runs through the transaction primitive
under the lease's deadline, and the three added tests assert what their names say. Read again with
fresh context against the brief's "What ships", its invariants and the design passages it names, I
found nothing wrong in what the package does or in the shipped texts. Three nitpicks remain; none
changes behaviour, and the second is cheapest taken before the re-run's note is written.

**What was and was not checked.** No shell, so nothing was run and `git diff` was not seen; the
gate, the `62 new statements, 0 uncovered` figure and the script's output on the synthetic session,
`1341c38b` and `86be0e2c` are taken as the brief gives them. Read in full this round, as they stand
in the worktree: §M48; `zikaron/core/consolidation/verbs.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/mcp/consolidator.py`,
`zikaron/core/store/transactions.py`, `zikaron/core/store/pool.py`; the consolidator prompt in
`zikaron/install/assets.py` against §"Wording" blocks 1 and 2, and the promote description against
block 3; `tests/test_consolidation_promote_half.py`,
`tests/test_consolidation_promote_by_reference.py`,
`tests/test_install_consolidation_loop_prose.py`; `experiments/m47_consolidator_transcripts.py`,
`experiments/new_line_coverage.py`; `research/m48-build-evidence.md`, `research/m47-live-run.md`.
Read in the parts that bear: the promote cases of `tests/test_mcp_wire_contracts.py`,
`tests/test_mcp_tool_descriptions.py`, `tests/test_install_assets.py` and
`tests/test_install_e2e.py`; `reads._read` and `planning.snapshot`, the two leases `compose` is
modelled on; `chunking`'s raise sites; `design/architecture.md`'s promote entry, rungs 1 and 6½ and
the `bounds` row; `design/indexing.md` §"Implementation constraints"; `design/write-policy.md`'s
sentence; the `REQUEST_TIMEOUT_SECONDS` comment; `FINDINGS.md` in both checkouts and the `##`
headings of `FINDINGS-archive.md`.

**Walked, with what was found.**

- *The read as applied.* A pool handle is held deferred, so the transaction opens with a plain
  `BEGIN`; the budget is made after the rung-1 checks, so a cold load a passed gist's count
  triggers is not charged to it; and the lease and the handle's lock wait under that one budget,
  as `reads._read` does. The lease has closed before `promote` is called.
- *The `ValueError`, with two calls from one consolidator.* For the ladder to authorize a call
  whose read did not match, the row has to reach the presented version and a receipt for it has to
  be minted to this consolidator, both between that call's read and its transaction. The read and
  the transaction are inside one request and `zikaron-mcp` sends one request at a time, so no
  conflict response of the same consolidator can land between them. Unreachable through the tools,
  as the docstring says, and it writes nothing if reached.
- *Rung-1 parity.* `plan_chunks` raises `bounds` only through `check_present` and `check_gist`,
  the same checks `compose` applies to a passed half before it reads, so no bound on a passed half
  is left to be discovered after the read.
- *The script.* `keeps_stored` is `landed and a half omitted`, decided before and apart from the
  row; an entry never served and a half passed unchanged beside an omitted one are both answered;
  the old-names row needs the key in the call as well as the wording in the refusal; the run line
  sums over consolidators by uuid, and an entry lands at most once.
- *The owed entry against the done-when.* Item 5's split, the contents kept byte for byte that
  carry an instruction, the gist bar over every kept gist, and the content bar named as the
  re-run's alone are each there.

### Findings

1. **[NITPICK] The failure map `compose` gained is never called by a test, and the coverage
   figure cannot show that.**
   `zikaron/core/consolidation/verbs.py:354-358`. The only caller of `compose` under `tests/` is
   `tests/test_consolidation_promote_half.py`, which refuses no read, and no
   `tests/test_consolidation*.py` names `store_busy`. `experiments/new_line_coverage.py` counts
   coverage's statements, and the lambda's lines belong to the one statement that opens at `:351`,
   which every composing test executes; so `0 uncovered` is true and says nothing about the map.
   The `Raises:` at `:334` now promises `STORE_BUSY`. The expression is the one
   `reads._read_failure_map` holds, so the risk is small; the test is short and has a precedent at
   `tests/test_service_dispatch_knowledge.py:228-235`:

       async def test_a_refused_read_is_store_busy_and_any_other_failure_is_the_drivers(
           tmp_path: Path, monkeypatch: pytest.MonkeyPatch
       ) -> None:
           """The entry is read on a pool handle at `busy_timeout = 0`: a refused read is
           contention the caller may retry, and no code describes any other failure."""
           locked = aiosqlite.OperationalError("database is locked")
           locked.sqlite_errorcode = sqlite3.SQLITE_BUSY
           async with consolidator(tmp_path) as c:
               entry = await c.write(gist=_A[0], content=_A[1], minute=1, degrees=0.0)
               for failure, raised in (
                   (locked, ZikaronError),
                   (aiosqlite.OperationalError("disk I/O error"), aiosqlite.OperationalError),
               ):
                   with monkeypatch.context() as patched:
                       patched.setattr(verbs.records, "load", _raising(failure))
                       with pytest.raises(raised) as caught:
                           await verbs.compose(
                               c.harness.store.pool,
                               update=HalfUpdate(gist=None, content=_CONTENT),
                               absorbed=NamedRow(uuid=entry, expected_version=1),
                               call=c.call(op_id="promote"),
                           )
               ...

   where `_raising(failure)` is a helper to write, returning an `async def` that takes any
   arguments and raises `failure`, and the elided lines assert `ErrorCode.STORE_BUSY` and
   `data["verb"] == "promote"` on the first case. Its mutation: the map answering `None` for
   contention.

2. **[NITPICK] The script prints the reference set's size and not its members, and the note has
   to carry the members.**
   `experiments/m47_consolidator_transcripts.py:372-376` and `:425-431`. The done-when has
   `research/m48-live-run.md` record "the reference set's 22 uuid prefixes", because `a25ec294`'s
   transcript is kept only as long as another project's harness keeps it; once it is gone the set
   cannot be derived again, and the content bar is read over it. As built the documented command
   gives 22 and no prefix, so the list would come from an unrecorded call to `reference_set`.
   **Suggested change**: in `main`, after the set is derived,

       print("reference set: " + " ".join(sorted(uuid[:8] for uuid in reference)))

   and in `_print_reference`, the kept ones by prefix after the count —
   `kept = sorted(uuid[:8] for uuid, was_kept in alone.items() if was_kept)` — since those are the
   contents the operator is shown beside a failed bar. One clause in the docstring's `--reference`
   paragraph: "its size and its uuid prefixes".

3. **[NITPICK] Two sentences of `FINDINGS.md` §"Current state" are behind M47's landing.**
   `:70-71`: "with `pyproject.toml` at `0.4.7.dev0`, **uncommitted**, to ride with the next pull
   request". By `:91` that pull request was #55, and this worktree, branched from `fdf2d37`, holds
   `0.4.7.dev0` (read from its `pyproject.toml`; not checked with git). As written it tells a fresh
   session a version change is still waiting to be carried. Suggested: "…at `0.4.7.dev0`,
   uncommitted there and on `main` since #55". And `:63-65` sends the reader to
   `FINDINGS-archive.md` §"M<N> as built" for every milestone from M40 on, with M47 among the
   landed at `:59`; neither checkout's archive has an "M47 as built". Either say so there — "M47's
   is the paragraph below until M48 lands" — or move it when this pull request is cut.

VERDICT: APPROVED

### Author's application of round 2 (2026-12-29)

All three nits applied. 1 — `test_a_refused_read_is_store_busy_and_any_other_failure_is_the_drivers`,
over contention and a disk error; red with the map leaving contention unnamed, recorded in
`research/m48-build-evidence.md`. 2 — the script prints the reference set's prefixes after deriving
it, and the kept ones by prefix on each reference line; the docstring says so. 3 — FINDINGS'
release paragraph says `main` carries `0.4.7.dev0` since #55, and `FINDINGS-archive.md` gains
§"M47 as built".
