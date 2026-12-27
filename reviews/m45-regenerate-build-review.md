# Review — M45 build: a refresh taken for regeneration

Artifact: the M45 build in the worktree `~/ZikaronTesting/Zikaron-m45-regenerate` against `dd28d6f`
— code, tests, the normative design text, `README.md`, the re-rendered orchestrator snapshots,
`experiments/m45_refresh_callers.py` and `research/m45-live-run.md` — judged against
`design/build-plan.md` §"M45 — A refresh taken for regeneration: …". Reviewer: memory-reviewer.

## Round 1 — 2026-12-27

### Summary judgment

The build does what the brief says, and the code is small and right: `regenerate` is validated
before any store state is touched, written in the creation transaction or not at all, read as
stored, and reaches each surface through one branch (`_details_payload` for `status` and `remove`,
`_build_entry` for `add` and `refresh`), with the note decided from the entries themselves. The
three descriptions, the note, the loop's step and the prompt's bound are the brief's words, every
normative passage the brief names states what ships, and the tests for invariant 21, the bound and
the CLI each fail on the mutation they are for. It is not ready as it stands for four reasons, none
of which needs a design decision: the harness that decides whether the fix worked closes its window
on prompts the harness wrote, which is the ordinary case in the setting the mistake was seen in;
one observation done-when 2.2 asks for was not made while the brief still says it was recorded; the
branch every newly documented module takes under the new loop has no live observation; and two of
the code's own statements still count three `bounds` conditions where there are four.

Read for this round: the brief and its review; `zikaron/core/knowledge/{meta,database,lifecycle,reporting,errors,builds,repair,changes}.py`,
`zikaron/service/{dispatch_knowledge,serialize_knowledge,params}.py`, `zikaron/mcp/primary.py`'s
knowledge tools, `zikaron/knowledge/main.py`, `zikaron/install/code_knowledge.py`;
`tests/test_knowledge_regenerate.py` whole, and the M45 passages of `test_knowledge_meta.py`,
`test_knowledge_counters.py`, `test_knowledge_cli.py`, `test_knowledge_reporting.py`,
`test_install_code_knowledge.py`, `test_mcp_wire_contracts.py`, `test_mcp_tool_descriptions.py`,
`tests/design_tables.py`'s `block_quote`; `design/knowledge-index.md` §3.1a, §3.2, §8.4, §8.5, §9,
§13, §14; `design/code-knowledge.md` §5.2 step 6, §5.4, §8; `design/distribution.md` §3;
`design/schema.md` §Bounds; `design/architecture.md`'s `bounds` row; `design/write-policy.md`
§"What this still does not guarantee"; `design/coding-standards.md` §5; `README.md`'s four named
passages; the Claude Code orchestrator snapshot; `FINDINGS.md`; the harness and the live-run note;
and, for finding 1, the record shapes in the live run's own transcripts.

Two limits on this round. **I had no shell**, so I did not run `git diff`: I found M45's changes
by reading the worktree's files beside the main checkout's and by searching, so an M45 edit in a
file I did not open that shares no word with what I searched is unseen. I ran no test and no
measurement; the gate result, the four mutations and the two description lengths are the brief's.
And **the release note done-when 3 asks for lives in a pull request's description that does not
exist yet**, so it is not reviewed here.

### Findings

**1. [IMPROVEMENT] The harness ends its window at the first prompt the harness itself wrote, so on
the machine the prediction is about it reports recurrences that are not.**

`experiments/m45_refresh_callers.py:64-74`, `_is_prompt`, takes any `user` record that is not a
tool result to be a prompt, and `_follow_up` (lines 111-120) stops at the first one. The brief's
window is *"before the session's next user message"*, and it says why that is wide: *"in a long
autonomous build the next user message may be hours away"*. A background subagent's report reaches
the main session as a `user` record whose content is a string opening `<task-notification>` — in
this run's own transcript, `~/.claude/projects/-home-nathan-ZikaronTesting-m45-live/79abaf5f-….jsonl`,
lines 61, 62, 101 and 102 are such records — and `research/memory-project-usage-audit-2026-12-27.md`
counts harness-written prompts at 32% of `~/Memory`'s main-session prompts. A main session
directing subagents, which is where the mistake was seen, receives one within minutes of any call.
So *refresh, a notification, then the skill* prints *"not followed before the next prompt"*, which
the brief scores as a recurrence, and the tool-call count the brief asked for — there to discount a
skill run that comes much later — is cut at the same record.

Suggested change:
- `_is_prompt` returns false for a record whose string content opens with `<task-notification>` or
  `<teammate-message>`, the two envelopes the audit names. A compaction summary and an `isMeta`
  record are `user` records too; check both field names against a transcript and exclude them the
  same way, or say in the docstring that they still end the window.
- The docstring's second paragraph says which records end the window.
- Re-run it over the three projects afterwards: the brief's 149, 86 and 1 do not depend on the
  window, so they must not move, which shows the edit touched the window alone.

**2. [IMPROVEMENT] Done-when 2.2's first observation was not made, and the brief still says it is
recorded.**

`research/m45-live-run.md:24-27` says the skill was not run once more in the session that made the
first run. `design/build-plan.md:9961`, the cell *"a session started before the re-install"*, ends
*"Done-when 2.2 records which definition such a session runs"*, and done-when 2.2 (lines
10009-10013) still asks for it. So the brief and the note disagree, and the cell's two outcomes
(the corpus re-added without the field on every run of that session, or the add refused and the
module left unregistered) stay unsettled between them.

The note's reason is narrower than its wording. *"It cannot show what a session started before the
re-install runs"* is true of `claude -p "<prompt>"` and `--resume`. One process that takes several
turns would be a session in the brief's sense: headless with `--input-format stream-json` held open
across the re-install, if this Claude Code version keeps the process alive between turns, or an
interactive session.

The measurement changes nothing that ships: the service is the first install's either way, nothing
is re-added, and the release note's new session is the remedy whichever definition runs. So either
is acceptable:
- make the run, and record which of `zikaron_knowledge_status` naming the corpus or
  `zikaron_knowledge_list` step 7 called; or
- leave it unmeasured and make the brief say so: line 9961 ends *"Unmeasured: which definition such
  a session runs (`research/m45-live-run.md` step 2)"*, done-when 2.2's first sentence says the
  observation was not made and why, and the note's *"cannot"* becomes what was tried.

Either way it is a departure from a done-when the operator approved, so it belongs in the report to
the operator rather than only in a research note.

**3. [IMPROVEMENT] The branch every newly documented module takes under the new loop was never run
live.**

Step 1 of the live run documented the module with the code before the milestone, so its corpus was
created by the old loop: a successful `zikaron_knowledge_list`, then `add`. Steps 2 to 5 all met a
registered corpus. The new loop's first branch — `zikaron/install/code_knowledge.py:513-514`,
*"The status call fails, answering that no knowledge base has that name: create it"* — is from now
on the first run of every module, and it asks an agent whose prompt says to stop and report where
the loop says so to read a failed tool call as the signal to create. The hermetic tests hold that
the sentence is in both renderings; nothing observes an orchestrator acting on it. If it is read as
a failure instead, the module's documents are written and never indexed.

I think the likelihood is low: the step says what the failure means in so many words. The check is
one more run by the note's own figures, about $0.40 and a minute: a second module of two files in
`~/ZikaronTesting/m45-live`, documented by the worktree's install, with step 7's calls and the
resulting `status` recorded as a sixth step of the note.

**4. [IMPROVEMENT] Two of the code's own statements still describe `bounds` as it was before
`regenerate`.**

- `zikaron/service/dispatch_knowledge.py:146-149`, `_as_bounds`: *"A blank name, a root that is
  absent or is not a directory or is degenerate, and a size cap outside the range configuration
  declares. All three reuse `bounds` … the remedy for all three …"*. A refused `regenerate` goes
  through this function as the fourth. The brief moved the same count in `knowledge-index.md` §8.4
  and in `architecture.md`'s row; this is the third copy. `coding-standards.md` §5 says a count is
  stated in one place, so drop it rather than raise it: *"The refusals that reject a **parameter
  value** rather than describing a corpus (`knowledge-index.md` §8.4's `bounds` row). Each reuses
  `bounds`, whose `{field, limit, actual}` payload is exactly what a caller needs in order to call
  again with a different value for the field named — which is why none earns a code of its own."*
- `zikaron/core/knowledge/errors.py:123-132`, `InvalidSettingError`: *"outside the range
  configuration declares for it … The range is the same range either way — read from that schema"*.
  `regenerate`'s bound is `meta.REGENERATE_MAX_CODE_POINTS`, which no configuration key declares.
  Make the first line *"A per-corpus setting a caller supplied is outside what `add` accepts for
  it"*, and scope the `bad_config` paragraph to *"Where the range comes from the configuration
  schema, as `max_file_bytes`'s does, …"*.
- `zikaron/core/knowledge/database.py:50-51`, `NewKnowledgeBase`: *"`name` is normalized, `root` is
  resolved, and `max_file_bytes` is either in range or absent"* lists what is already validated
  and leaves the new field out, which reads as its not being. End the sentence at *"Everything here
  is already validated by the time one exists."*

**5. [NITPICK] A whitespace-only `regenerate` longer than the bound is echoed back whole.**
`zikaron/core/knowledge/lifecycle.py:274-277` tests emptiness first, so a text that is both all
whitespace and over 500 code points is reported as its own value. `knowledge-index.md:2442` says
*"never the long text echoed back"*. Test the length first; the two short cases still report the
text.

**6. [NITPICK] `zikaron knowledge refresh --full`'s help still gives the reason M45 struck from the
tool description.** `zikaron/knowledge/main.py:155-157`: *"a changed chunk budget, or content the
index was handed through a filter that has changed since"*. Item 4 removed *"a changed chunking
budget, or"* from `zikaron_knowledge_refresh` because §8.4 struck it, and `README.md:956-960` tells
the same reader that an existing corpus is re-chunked at the value it was created with *"even by a
full `refresh`"*. Delete *"a changed chunk budget, or"* here. `zikaron/core/knowledge/changes.py:17`
and `:88` say it a third time in docstrings; `tests/test_knowledge_repair.py:848` shows what is
true of it, a `meta` row edited by hand, and they could say that or lose the clause.

**7. [NITPICK] Nothing holds that `regenerate` survives a rebuild's drop.** `README.md`, K16's
rationale and `write-policy.md` each say it is erased only by removing the knowledge base. The
other path that rewrites `meta` while destroying a corpus's contents is `repair`'s drop, which
today upserts `identity_rows` and clears one key, so the row survives — as I read the code, with
no test holding it. One assertion in `tests/test_knowledge_repair.py`'s rebuild class: a corpus
added with `regenerate` still reports it after a rebuild under a new model.

**8. [NITPICK] `distribution.md` §3 now rests on a handler ignoring a parameter it does not read,
and no test says so.** Lines 437-441: *"a service reads its parameters by name, so `knowledge_add`'s
`regenerate` reaches one that predates it and is dropped"*. Today's service is the older one the
next optional parameter will meet. One case in `tests/test_knowledge_regenerate.py`: `knowledge_add`
with an extra key no handler reads succeeds and creates the corpus.

**9. [NITPICK] Three rows the invariant tests could hold, each one line.**
`tests/test_knowledge_regenerate.py`:
- lines 77-83 and 113-117: invariant 21 ends *"no other verb's answer carries it"*, and the
  `status` and `list` payloads are not asserted free of `regenerate_note`, as `rename`'s and
  `remove`'s are;
- lines 167-172: the non-string refusal is not asserted to create no registry row and no database,
  which the brief asks of all four refusals;
- lines 149-159: `data["limit"]` is not asserted, so the brief's *"`limit` one phrase for the three
  ways a string fails"* is unheld. Assert it equals one value across the three parameters.

**10. [NITPICK] The loop test does not hold the two clauses of step 7 that keep a run from costing
something.** `tests/test_install_code_knowledge.py:633-653` pins the four branches. Not pinned: the
refused removal's fallback to a refresh, without which the documents a run wrote are left
unindexed, and *"`regenerate` holds text, whatever it says"*, which is what keeps a change of
wording from costing every corpus a rebuild. Add *"the next run tries again"* and *"`regenerate`
holds text, whatever it says"* to the phrases; neither contains a tool name, so both renderings
carry them as written.

**11. [NITPICK] The note's guard parses the document by hand where a helper exists.**
`tests/test_knowledge_regenerate.py:182-196` finds a line ending *"a fixed sentence of the
service's:"*, skips one line and reads `>` lines. It reddens on a correct tree if that lead-in
sentence is re-wrapped, and it reads through fences. `tests/design_tables.block_quote` is what the
descriptions use: `block_quote("knowledge-index.md", "## 8. The MCP interface", "A refresh
re-indexes files as they are on disk")`, whitespace-flattened, compared with `REGENERATE_NOTE`.

**12. [NITPICK] Four sentences of the design text.**
- `design/knowledge-index.md:2052`, *"with `regenerate_note` once beside them (§8.5 below)"*: the
  note and the rule for entries are in §8.4's own paragraph on the `list` projection, further down;
  §8.5 holds `status`'s field. Make it *"(below; `status`'s field is §8.5's)"*.
- `design/code-knowledge.md:708-710`, *"The `regenerate` and the `regenerate_note` its own answers
  carry ask nothing of the orchestrator"*: the shipped paragraph says *"in any answer, step 1's
  listing included"*, and the brief's reason for that width is that step 1's unnamed `status` shows
  other creators' text to an agent with a shell. The normative sentence should carry both: *"A
  `regenerate` in any answer it reads — step 1's listing shows every corpus's, other creators'
  included — and the `regenerate_note` ask nothing of the orchestrator, which holds a shell: the
  planner's report says whether a module is up to date."*
- `README.md:826-828` and `design/code-knowledge.md:698-702` give the re-add's cost as one rebuild
  of the index. The brief's item 6 also says what a user meets meanwhile: a search naming the
  module's knowledge base answers nothing until that build completes. Add the clause to both.
- `design/build-plan.md:9843`, *"(1,749 characters on a draft, from 1,400)"*: the shipped
  description measures 1,739, the ten characters being *"each of its entries"* against the adopted
  *"its entry"*. State the measured figure.

**13. [NITPICK] The live run's one refresh is a case the harness scores as not followed.** In step
5 the session refreshed because it was told to, read the answer, said the documents were behind and
offered to run the skill, and stopped. Under §"How we will know it worked" that is a named refresh
of a code-knowledge corpus not followed before the next user message. It is the mechanism working,
and it is what an attended session does with the answer. Say so in `research/m45-live-run.md`
step 5, in one sentence, so that whoever reads the other machine's output knows that a
*"not followed"* line whose next assistant text says the documents are behind is not a recurrence.

**14. [NITPICK] Two things owed after the merge are recorded only in the brief.** `FINDINGS.md:76-86`
says what follows the build as far as the other machine's harness run. The brief's §"What it does
not reach at once" also owes the release note in the pull request's description — *"the migration
happens nowhere unless that note is read"* — and, on this machine, a re-install of each of the five
projects, a new session and one documentation run, with `~/Memory`'s timing the operator's. When
the paragraph is rewritten at landing, carry both, the second under *"Owed, the operator's"*.

**15. [NITPICK] Three passages are wrapped mid-line by their edits**:
`zikaron/core/knowledge/meta.py:401-403` (`defaults_at_creation`'s docstring),
`zikaron/mcp/primary.py:344-348` (the `full` paragraph), and `design/knowledge-index.md:2121` and
`:2674`. Re-wrap them.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-27

### Summary judgment

Every round-1 finding is applied, and I checked each against the files rather than against the
brief's account of it. The build implements the approved brief completely: the code is unchanged in
substance and still right, each normative passage the brief names states what ships, the tests for
invariant 21, the bound, the CLI and the installed loop each fail on the mutation they are for, and
the live run now covers the branch every new module takes. What remains is three nitpicks, none of
which changes what ships or what is decided; I would ship it as it stands.

Read for this round: the brief (`design/build-plan.md` §M45, whole) and round 1;
`zikaron/core/knowledge/{meta,lifecycle,builds}.py` whole and the M45 passages of `database.py`,
`reporting.py`, `errors.py`, `changes.py`; `zikaron/service/serialize_knowledge.py` whole and the
M45 passages of `dispatch_knowledge.py` and `params.py`; `zikaron/mcp/primary.py`'s knowledge tools;
`zikaron/knowledge/main.py`'s parser, `_add`, `_refresh` and the printing helpers;
`zikaron/install/code_knowledge.py`'s prompt, constants and `_LOOP`, and `install/targets.py`'s
allow rules; `tests/test_knowledge_regenerate.py` whole and the M45 passages of
`test_knowledge_meta.py`, `test_knowledge_counters.py`, `test_knowledge_cli.py`,
`test_knowledge_repair.py`, `test_knowledge_reporting.py`, `test_install_code_knowledge.py`,
`test_mcp_wire_contracts.py`, `test_mcp_tool_descriptions.py`; `design/knowledge-index.md` §3.1a,
§3.2, §8.4, §8.5, §9, §13, §14; `design/code-knowledge.md` §5.2 step 6, §5.4, §8;
`design/distribution.md` §3; `design/schema.md`'s `regenerate` bound and its `call` row;
`design/architecture.md`'s `bounds` row; `design/write-policy.md`'s first bullet;
`design/coding-standards.md` §5; `README.md`'s four passages; the Claude Code orchestrator
snapshot; `FINDINGS.md`; the harness and the live-run note; and the record shapes in the live
run's and `~/Memory`'s transcripts, for the harness.

The same two limits as round 1. **I had no shell**: I ran no test, no gate and no measurement, and
found M45's changes by reading the worktree beside the main checkout and by searching, so the gate
result, the coverage figure and the harness's three counts are the brief's. And **the release note
is in a pull request that does not exist yet**, so done-when 3's second half is still unreviewed;
`FINDINGS.md`'s *"In progress: M45"* paragraph is likewise the landing edit's to replace.

**Round 1's findings, checked.** 1: `_is_prompt` passes over `isMeta` and `isCompactSummary`
records and the two envelopes, and the docstring says which records end the window. I checked the
claim it rests on: in the live run's transcripts each `<task-notification>` record follows a
`<system-reminder>` `user` record (in `79abaf5f….jsonl`, lines 61 and 101 — round 1 called all
four lines notifications, and two are these), and all seven such records in that directory carry
`isMeta: true`, so the window now passes both. 2: the brief's cell and done-when 2.2 and the note
say the observation was not made, why, and what would have made it. 3: step 6 is recorded, and is
done-when 2's sixth step. 4: the three docstrings state no count and no stale list. 5: length is
tested first, with a case for it. 6: the help and both `changes.py` docstrings lost the clause.
7–11: each test is there and asserts what the finding asked. 12: the four sentences read as
proposed, and the brief gives the shipped 1,739. 13–14: said in the note and in `FINDINGS.md`. 15:
the four named passages are re-wrapped. I also re-derived `add`'s 1,884 from the two edits to its
1,836 (80 characters out, 128 in), and confirmed that `regenerate` reaches no table of `memory.db`:
the access log's `call` row carries `{method, ok, error_code, duration_ms}` and no parameter, so
`write-policy.md`'s sentence that `remove` erases it is true of everything Zikaron stores.

### Findings

**1. [NITPICK] The harness's lines name neither the transcript nor the corpus, and the brief's
next step for each is to read the transcript.** `experiments/m45_refresh_callers.py:147` records
`f"{kind}: {_follow_up(events, index)}"`, so a run prints *"a code-knowledge corpus: not followed
before the next prompt (14 tool calls)"* and nothing that says where. §"How we will know it worked"
has every such line read in its transcript, and every unnamed candidate too, and the script runs on
a machine where its author is not, so whoever runs it must search the transcripts again for the
call the script has just found. Weighed by the rule for a harness, it changes no decision, only
what the decision costs to reach, which is why it is a nitpick; it is the one I would do before
the script travels.

Suggested change: append the name as the call gave it and the transcript's file name to the line —
`f"{kind}: {_follow_up(events, index)} — {name or 'no name'}, {transcript.name}"`, with `name` read
from `event.arguments` as `_corpus_kind` reads it. The two `startswith` filters at lines 152-153
still hold, since the line's opening is unchanged. With the transcript named, the one window-closer
the docstring does not list is cheap to dismiss as well: a local slash command typed during a run
(`/context`, `/model`) leaves a `user` record opening `<local-command-stdout>` that is not
`isMeta` (`~/Memory`'s transcripts hold many), so a refresh followed by one prints *"not
followed"*. One clause in the docstring's last paragraph saying so is enough; filtering them is
not worth the code.

**2. [NITPICK] `README.md:95-99`: the inserted sentence strands the pronoun after it, and reads as
`status` carrying the note.** *"… and erased only by removing the knowledge base, so no place for
a credential. The agent reaches them through `zikaron_knowledge_search` …"* — *them* was the
knowledge bases two sentences back and now follows *a credential*. And *"repeated by `status` and
every refresh under the note that a refresh does not regenerate anything"* puts `status` under a
note it never carries (invariant 21). Suggested: *"… stored verbatim beside the index, reported by
`status`, repeated by every refresh under a note that a refresh regenerates nothing, never run by
Zikaron, and erased only by removing the knowledge base, so no place for a credential. The agent
reaches knowledge bases through `zikaron_knowledge_search` …"*.

**3. [NITPICK] Round 1's finding 15 was applied to the passages it named, and the same edits left
others wrapped mid-line.** Each is a short line stranded by an M45 insertion or deletion; none
changes what renders:
- `README.md:98-99` (*"…for a credential." / "The agent reaches them through"*) and `:828-829`
  (*"…until that build" / "completes. A directory"*);
- `design/knowledge-index.md:160-161` (*"…`regenerate` where" / "one was given, lock, counters.
  The KB database also"*), `:2053-2054` (*"moved. It is text a"*) and `:2560-2561` (the `full`
  paragraph of the refresh quote, *"…its results report"*);
- `design/code-knowledge.md:838-840` (*"and that its" / "last answer is the report, handed back
  as the"*);
- `design/distribution.md:440-441` (*"idles out. **That is about the service, not"*);
- `zikaron/core/knowledge/changes.py:17-19` (*"…and nothing else about the" / "scan differs."*);
- `design/build-plan.md:10013-10016` (*"Then documented again in a **new session"*).

VERDICT: APPROVED
