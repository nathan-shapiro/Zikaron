# How Zikaron is used in `~/Memory`: an audit of its transcripts and its store (2026-12-27)

`~/Memory` is the sibling project (a memory system for character agents) where Zikaron's memory store,
its knowledge index, code knowledge and the guards have all been installed and in daily use. This note
measures how its agents actually use them, from the project's Claude Code transcripts and a read-only
snapshot of its store. Everything here was derived by scripts that print counts. The scripts are listed
at the end with the logic that matters, so each figure can be re-derived.

## Summary

- **Pushes are cheap to deliver and rarely opened in the main session.** 3,133 main-session pushes
  (5 headlines each) led to a `zikaron_memory_fetch` of a pushed id after 2.6% of them, and to any
  visible use (a fetch, or the id's prefix quoted in text or a tool input) after 6.4%. On human
  prompts, 79% of the headlines shown had already been shown earlier in the same session. Teammates
  open far more: review teammates fetched a pushed id after 31% of their pushes.
- **A third of main-session pushes answer a prompt no human wrote.** 876 fired on a
  `<task-notification>` and 129 on a `<teammate-message>`; 0.6% and 1.6% of them led to a fetch.
- **533 pushes went to agents that cannot fetch**: `py-runner` (tools: `Bash`) and `memory-assistant`
  (no Zikaron tool). None led to a search or a fetch.
- **Writing is healthy in volume and mixed in scope.** 699 `remember` calls in eight weeks; 17 of 23
  main sessions wrote. In a 40-record sample, 14 are tribal knowledge in the policy's sense, 14 are
  review-calibration records (what a review round found), 7 are operator preferences, rulings or
  spending licences, and 5 are findings about the product's own model behavior. None is wholly
  learnable from the code. Review teammates write the most (346 calls) and read their own records
  the most. Their records make up about 36% of writes and 11% of main-session push lines.
- **86% of writes are offered a near-duplicate**, at the default threshold of 0.80. Below cosine 0.85
  the writer acts on the offer 8% of the time; at 0.90 or above, 45%.
- **Code knowledge is produced at scale and read selectively.** 145 orchestrator runs spawned 2,579
  documenters, which wrote 2,516 documents. Over the same weeks agents made 453 code-knowledge
  searches. Builders (`sde`) read the top result's source within ten tool calls after 53% of their
  searches. The main session did so after 24%.
- **The reminder line after a grep is almost always passed over.** Of 1,713 lines delivered, 1.8%
  were followed by a `zikaron_knowledge_search` within five tool calls. 68% of them went to review
  teammates, 84% of whom never searched code knowledge at all.
- **The M45 failure does not occur here.** All 141 `zikaron_knowledge_refresh` calls came from the
  orchestrator. But `experiments/m45_refresh_callers.py` double-counts: corrected, `design/build-plan.md`
  §M45's figure of 295 code-knowledge refreshes across three projects is 149, and its 94
  main-session refreshes are 86. The conclusion stands.
- **Errors are rare and recoverable.** 84 of 4,524 Zikaron tool calls failed (1.9%). 51 of them
  were the 64-token gist bound, and every one was retried successfully, usually on the next call.
- **The find-replace override has become routine.** 1,308 `#ZIKARON-FORCE` overrides were accepted
  against 343 find-replace denials, and 97% of the overrides had no denial in the three tool calls
  before them. By a basename heuristic, 97% of them edit a file the agent had already viewed.
  **The cause is the harness** (operator, 2026-12-27): Claude Code's own system prompt tells an
  agent to make small file changes "with sed, heredocs, or short scripts instead of the dedicated
  Read, Edit, or Write tools", so an agent that meets the guard's denial learns to pre-empt it.
  The overrides measure that batching style, not edits to unread prose, which the 97% already
  viewed bears out.

## Sources, window and method

- **Transcripts**: `~/.claude/projects/-home-nathan-Memory/`, which holds 40 main-session transcripts
  and 4,086 subagent transcripts (2.7 GB). They span **2026-08-17 to 2026-12-27**. Zikaron's current
  tool names (`zikaron_memory_*`) first appear on 2026-11-02. Before that, from 2026-08-17 to
  2026-09-13, the main session used the pre-rename names (13 searches, 9 fetches, 29 remembers, 12
  amends), and October has no Zikaron tool call. **Unless a figure says otherwise, it covers
  2026-11-02 to 2026-12-27**, about eight weeks.
- **Callers**: `main` is a session's own transcript. A subagent is named by the `agentType` in its
  `.meta.json`, and agent-team names are folded into families: `reviewer-<n>` becomes `reviewer`
  (memory-reviewer teammates under the self-review skill) and `sde-<n>` becomes `sde` (builders).
  `memory-reviewer` means the same definition spawned as an ordinary, unnamed subagent.
- **Deduplication.** Forked and resumed sessions copy their parent's history: two pairs of main
  transcripts start at the same millisecond, and 22,210 records recur in a later file. Every count
  here is over the first transcript to hold a record, keyed on the tool-use id for calls and results
  and on timestamp, hook name and text for hooks and prompts. Without that, main-session pushes read
  3,895 instead of 3,134.
- **Store**: `~/Memory/.zikaron/memory.db` was opened `mode=ro` and copied with `VACUUM INTO` to the
  scratchpad at 2026-12-27T17:20Z. It holds schema 4, 1,140 memory rows (705 active), 113,627 events
  from 2026-08-04 on, and one registered knowledge base, `code-knowledge/harness-v1/simlab`, created
  2026-11-29.
- **Cross-check between the two sources.** Transcripts show 3,134 main-session pushes and 3,014
  agent pushes, against the store's 3,133 `surface_call` rows with `occasion: prompt` and 3,019 with
  `occasion: instruction`. Transcripts show 699 `remember` calls, against the store's 672 accepted
  plus 27 refused as `bounds` in the access log. The access log's drop rate is 0.0% over 9,461 op ids.

## 1. Memory store, read side

**Every push carried five headlines.** All 6,152 `surface_call` rows in the window have
`n_returned = 5`. The service answered in 81 ms at the median, 205 ms at p90, 719 ms at p99 and 1,156 ms
at worst. The push tells the agent what to do with it:

> If any headline is about the work in front of you, call zikaron_memory_fetch with those ids
> before you go on. One call takes every id you need.

**Conversion, by who was pushed and what triggered it.** A push's window runs to the next push in
the same transcript. *New* is the share of headlines not already pushed earlier in that transcript.
*Fetched* counts pushes after which a `zikaron_memory_fetch` in the window named at least one pushed
id. *Searched* counts pushes after which a `zikaron_memory_search` occurred in the window.

| caller / trigger | pushes | new | fetched | searched |
|---|---:|---:|---:|---:|
| main, human prompt | 2,124 | 20.8% | 73 (3.4%) | 88 (4.1%) |
| main, `<task-notification>` | 876 | 9.5% | 5 (0.6%) | 16 (1.8%) |
| main, `<teammate-message>` | 129 | 17.4% | 2 (1.6%) | 1 (0.8%) |
| main, slash command | 4 | 55% | 1 | 0 |
| sde (teammates) | 1,331 | 60.5% | 82 (6.2%) | 68 (5.1%) |
| reviewer (teammates) | 1,060 | 79.0% | 333 (31.4%) | 198 (18.7%) |
| py-runner | 515 | 100% | 0 | 0 |
| memory-reviewer | 47 | 100% | 29 (61.7%) | 44 (93.6%) |
| general-purpose | 38 | 98% | 10 (26.3%) | 7 (18.4%) |
| memory-assistant | 18 | 100% | 0 | 0 |
| Explore, fork | 5 | 100% | 4 | 0 |

- **Visible use without a fetch, main session only.** After 168 of 3,136 pushes, a pushed id's
  8-hex prefix appears in the agent's own text or a tool input other than a fetch. Usually this is a
  brief to a teammate or a cross-reference in a new record. In 120 of those cases there was no fetch.
  Counting either kind of use, 201 pushes (6.4%) were visibly used.
- **Which headlines get fetched.** By rank in the push: rank 1, 336 times; rank 2, 228; rank 3,
  195; rank 4, 135; rank 5, 144.
- **Concentration.** The window's 30,760 `surface` rows name 949 distinct memories. The most-pushed
  record (`eb3d4039`, about when a persona searches its own memory) was pushed 463 times. This project's
  subject matter is memory, so prompts about the product pull records about memory. Two of the top
  five are review-loop histories (`815d0523`, `c2d75bc3`, each about 400 pushes).
- **py-runner and memory-assistant cannot act on a push.** Their definitions in `~/Memory` grant
  `tools: Bash` and `tools: WebSearch, WebFetch, Read, Write, Edit, ToolSearch`. Their 533 pushes
  carried 818,559 characters of headlines and instructions to call a tool neither holds.

**Pull: `zikaron_memory_search`.** *Instructed* means the governing prompt names Zikaron, memory
search or the store. The governing prompt is the latest prompt record before the call; a
subagent's first prompt is its brief. *First 3* counts searches made within the first three tool
calls after that prompt.

| caller | searches | instructed | unprompted | first 3 | transcripts that searched |
|---|---:|---:|---:|---:|---:|
| reviewer | 303 | 178 | 125 | 20 | 188 of 415 |
| memory-reviewer | 177 | 58 | 119 | 4 | 83 of 104 |
| main | 129 | 2 | 127 | 68 | 16 of 23 |
| sde | 121 | 61 | 60 | 7 | 54 of 139 |
| zikaron-documenter | 86 | 86 (its definition) | 0 | 4 | 86 of 2,566 |
| general-purpose | 51 | 17 | 34 | 1 | 20 of 62 |
| others | 28 | 13 | 15 | 6 | — |

The main session searches early in a turn, with a median of three tool calls, and almost never
because a human asked it to (2 of 129). It searched in 4.1% of human-prompt turns, below the 6–11%
of turns that `design/code-knowledge.md` §6 cites for unprompted recall under Q16.

**Where fetched ids came from**: the push since the last prompt, an earlier search result in the
same transcript, or elsewhere (a document, a teammate's message, another record's text).

| caller | fetches | ids | from push | from search | elsewhere |
|---|---:|---:|---:|---:|---:|
| reviewer | 463 | 1,099 | 335 | 105 | 23 |
| main | 177 | 246 | 81 | 43 | 53 |
| sde | 138 | 305 | 82 | 30 | 26 |
| memory-reviewer | 90 | 203 | 31 | 55 | 4 |
| general-purpose | 33 | 89 | 10 | 19 | 4 |

51% of the ids review teammates fetch are review-calibration records. For `sde` the share is 27%,
and for the main session 7%.

**Q1 and Q14, two cases where a shown record did not prevent a recurrence.** These are thin (n = 2),
but they are the only direct evidence the transcripts and store give.
- `fc8570d6` says that sending a persona the plan's lines back to back reads to her as an
  interview. It was pushed 15 times between its writing on 2026-12-04 and the recurrence on
  2026-12-15, and fetched for the first time only when it was amended to record the recurrence.
- `87544a77` records the operator's wish for one commit per part, against many small commits. It was
  pushed 3 times on 2026-12-10, the day the behavior recurred; its gist ends *"again 2026-12-10
  despite this record"*. Whether the pushes came before or after the commits is not established.

## 2. Memory store, write side

**Volume by caller.** Calls are deduplicated and include refused ones. The last column counts
transcripts that called `remember`, `amend` or `retire`, against transcripts active in the window.

| caller | remember | amend | retire | transcripts writing |
|---|---:|---:|---:|---:|
| reviewer | 346 | 136 | 4 | 291 of 415 |
| main | 232 | 116 | 19 | 17 of 23 |
| sde | 78 | 25 | 7 | 54 of 139 |
| general-purpose | 25 | 3 | 0 | 17 of 62 |
| memory-reviewer | 3 | 7 | 0 | 10 of 104 |
| zikaron-documenter | 6 | 0 | 1 | 6 of 2,566 |
| zikaron-code-orchestrator | 4 | 0 | 0 | 4 of 145 |
| others | 5 | 0 | 1 | — |

- **The store's side of the same window**: 672 `remember`, 256 `amend` and 32 `retire` events (30
  superseding, 2 outright). Consolidation ran once, on 2026-12-14, recording 594 `promote` and 107
  `merge` events. The store now holds 465 active long-term rows and 240 active journal rows.
- **Size.** At write, `token_count` is 463 at the median, 802 at p90 and 1,273 at most. `gist_tokens`
  is 46 at the median and 58 at p90; 44 writes sit at 60–64, just under the bound.
- **D30's signals**, from `zikaron.core.signals` at the default 30-day horizon, over the whole store
  since 2026-08-04 rather than the window. Version conflicts:
  6 against 894 committed receipt-gated calls, with no `no_receipt`. Amend after surface: 184 (session,
  memory) pairs amended, 847 not, 2,871 pending. Link coverage: 26 of 39 hook sessions also made an
  MCP call.

**A 40-record sample.** Every 17th `remember` event in the window, which is evenly spaced across it.
The writer comes from the transcript whose `remember` result names the uuid. Classes:
**T** is tribal knowledge in the write policy's sense (build, test and run steps, silent failures and
their causes, measured constraints, third-party behavior). **R** is a review-calibration record:
what a review round or cold look found and its counts. **P** is an operator preference, ruling or
licence (Q7/Q14). **F** is a finding about the product's own model or persona behavior from a live
test or study. *Leans code* marks a record whose substance can now be read from the code.

| # | date | uuid | writer | class | why |
|---:|---|---|---|---|---|
| 1 | 11-02 | a8c01307 | main | F | world agent's acts mostly restate the operator's text, median 66%, measured |
| 2 | 11-09 | afa71720 | general-purpose | T | SDK drains past `[DONE]` under a 0.1 s cancel scope; misleading error text, measured |
| 3 | 11-10 | ab098ebc | sde | T | `report.sh` exited 2 silently on an empty `runs/`; failure and cause |
| 4 | 11-30 | d1425239 | main | P | commit-title preference (since retired, superseded) |
| 5 | 11-30 | 3a4c907f | reviewer | T | Textual 8.2.8 `anchor()` behavior confirmed by run; a general tool fact |
| 6 | 11-30 | 0d787601 | sde | T | mutation rows ran 92–93 s against a 120 s watchdog, measured |
| 7 | 12-01 | bdfd1288 | main | R | how one commit went through the review loop |
| 8 | 12-01 | 0923d8c7 | sde | T | gate time under xdist by worker count, measured |
| 9 | 12-02 | 96f182c5 | main | P | ruling on persona gender assumptions; the mechanism is now in code |
| 10 | 12-02 | 68f7038d | main | P | ruling on per-interlocutor pronouns in a persona's lines |
| 11 | 12-03 | 3be6e0c5 | sde | T | branch-swap latency, measured |
| 12 | 12-03 | 50c9be48 | sde | T | TUI test flake under the mutation run's load, and its cause |
| 13 | 12-04 | fc8570d6 | main | T | an evaluation approach that failed; recurred later |
| 14 | 12-05 | 02eda9ac | reviewer | R | round counts and findings of one milestone's review |
| 15 | 12-08 | 87544a77 | main | P | commit-granularity preference; recurred despite the record |
| 16 | 12-08 | 6958efd2 | reviewer | R | round counts for one build step |
| 17 | 12-09 | 5dba52c8 | sde | T | mutation rows survive a refactor silently |
| 18 | 12-09 | fd4d05e4 | reviewer | R | cold look after approval |
| 19 | 12-10 | 3555058e | sde | T (leans code) | an engine change let a mutation row survive silently |
| 20 | 12-10 | a17a1c0a | sde | T (leans code) | 88 tests failed until a test prompt root got the new prompt |
| 21 | 12-11 | 86ed3204 | reviewer | R | cold look counts |
| 22 | 12-11 | a9eaa660 | main | F | a persona's behavior on a live branch |
| 23 | 12-12 | b0a08acd | reviewer | R | cold look while the tree changed mid-read |
| 24 | 12-12 | d6465445 | main | P | a spending licence for a live check (retired) |
| 25 | 12-13 | 4d7d0007 | main | P | a spending licence for one draw (retired) |
| 26 | 12-14 | 9c6c86b2 | sde | T | two builders in one tree broke each other's gate |
| 27 | 12-15 | 478187ff | main | F | persona re-answered a first message, seen once |
| 28 | 12-16 | ad854387 | main | F | attribution study of a persona's regulating sentences |
| 29 | 12-17 | ca70e822 | reviewer | R | cold look counts |
| 30 | 12-18 | ef6358f6 | reviewer | R (leans code) | a naming collision in a split plan |
| 31 | 12-18 | 8f2b7b76 | reviewer | R | cold look counts |
| 32 | 12-19 | 0eb6ffaa | reviewer | R | spec review counts, with a counting-method note |
| 33 | 12-20 | 73bffdc1 | reviewer | R | cold look counts |
| 34 | 12-20 | 1a1a6e66 | reviewer | R | cold look counts |
| 35 | 12-21 | 072f199a | orchestrator | T | a document-code run during concurrent edits relists the same files (Zikaron feedback) |
| 36 | 12-22 | 0bd43f40 | main | F | a model's recurring phrasing across personas |
| 37 | 12-23 | 3c20cf2f | reviewer | T | a silent behavior change for scripts, written as a review record |
| 38 | 12-25 | 63ad9065 | reviewer | R | round review counts |
| 39 | 12-26 | 7a7b0b06 | main | P | the operator's working preference about plan questions |
| 40 | 12-26 | 133e7269 | reviewer | R | cold look counts |

The sample has 14 T, 14 R, 7 P and 5 F. None is wholly learnable from the code, and three lean that
way (#19, #20, #30). Outside the sample, the documenters' six records all state facts about the code,
for example *"inspection.py's SERVING table is classification only: nothing in engine/inspection.py
applies it"*. Their definition tells them to record only *"what the code could not tell a later
reader"*.

**Across all 672 writes**, a keyword heuristic over gists counts 242 (36%) as review records, 221 of
them by review teammates. It counts 28 (4%) as preferences or licences, which undercounts: the
sample found 7 of 40. The heuristic also counts 1,744 of 15,665 main-session push lines (11.1%) as
review-record gists. `~/Memory`'s own `CLAUDE.md` names "calibration case studies" as part of what
the store holds, so this is the project's choice, not drift. Its audience is mostly reviewers
themselves, as the fetch shares in §1 show.

**Duplicates.** 581 of 672 writes (86%) were offered at least one near-duplicate (`dedup_threshold`
0.80, `dedup_max` 3). The median top cosine was 0.858. What the writer did within seven days, per
write: nothing in 411 cases; amended an offered row and left the new one live in 50; amended and
retired, fully resolving it, in 22; retired the new row without amending in 7; 91 are still
pending. By the top offer's cosine:

| top cosine | acted within 7 days | no action | pending |
|---|---:|---:|---:|
| 0.80–0.85 | 18 (8%) | 199 | 36 |
| 0.85–0.90 | 34 (16%) | 179 | 45 |
| ≥ 0.90 | 27 (45%) | 33 | 10 |

D30's per-offer signal at 30 days, over all 1,766 offers since 2026-08-04, has matured on only 305:
23 fully resolved, 23 amended-but-duplicate-left-live, 0 discarded, 259 ignored, with 1,461 pending.
Of the 11 pairs at cosine 0.93 or above in the window, 8 are true duplicates whose new row was
retired as superseded; the other 3 are sibling review records. Below 0.90 the pairs are mostly
topical neighbors in a store where nearly every gist opens "simlab …".

**Re-deriving what the store held.** 70 writes had a neighbor at cosine 0.90 or above. In 28 of them,
that older record had not appeared earlier in the writer's transcript (not pushed, searched or
fetched), so the agent re-derived it. 16 of those 28 writers then retired their new row. In the other
42, the older record had been visible, and 40 of the new rows were left live. Reading the pairs, these
are mostly **series records**: a sibling per commit or per run, such as one validation-time record per
milestone or one review record per step, written beside the last one instead of amending it.

**Records later proved wrong.** 34 of the 705 active records state a correction of their own earlier
text. Examples: `9c98f671` (*"An earlier version of this record claimed … That was wrong"*),
`94a03193` (*"★ CORRECTION (2026-11-08 …)"*), `b88fd06c` (*"the diagnosis was wrong"*). This is D11's
in-band repair working. The two outright retires were both records of Zikaron workarounds that had
stopped being true (`fd00d159`, `cb6a42b4`).

## 3. Knowledge index and code knowledge

**Production.** The main session spawned `zikaron-code-orchestrator` 144 times and invoked the
`zikaron-document-code` skill 16 times, so most spawns came without a fresh invocation of the skill.
Of the 145 orchestrator transcripts, 143 handed back "up to date" and 2 handed back nothing.

- **Documenters.** 2,579 were spawned: 13 per run at the median, 36 at p90 and 93 at most. Six runs
  spawned none. The documenters wrote 2,516 documents.
- **Calls and builds.** Runs made 145 `knowledge_status` and 141 `knowledge_refresh` calls. The
  store recorded 141 `knowledge_build` events, totaling 3,792.7 s, with no failure.
- **Wall time.** 2.8 min per run at the median, 6.1 at p90, 10.3 h in total.
- **Tokens, summed from assistant records' `usage` and deduplicated by message id.** Documenters, on
  Haiku 5.5: 1,009.5 M cache-read, 166.8 M cache-write and 27.6 M output tokens. The orchestrator, on
  Opus 5.5: 394.0 M cache-read, 11.8 M cache-write and 1.0 M output tokens. I give no dollar figure,
  since pricing was not looked up.

**Consumption.** 453 `zikaron_knowledge_search` calls: sde 266, reviewer 91, main 62,
zikaron-documenter 29 (all but two failed or found nothing, see §4), memory-reviewer 4, fork 1.
Of the fragments returned, 7.9% (192 of 2,441) carried `source.state: changed`. That makes roughly 5.6
documents written per search in the window, a ratio, not a value judgment: one search can save many
reads.

**Verify against the code** (`design/code-knowledge.md` §6). After a search whose top result was a
code-knowledge document `<p>.md`, did a `Read`, `Grep`, `Glob` or `Bash` call within the next ten tool
calls name `<p>`?

| caller | searches with results | top source read | another result's source read | none read |
|---|---:|---:|---:|---:|
| sde | 261 | 139 (53%) | 42 | 80 |
| reviewer | 80 | 41 (51%) | 12 | 27 |
| main | 62 | 15 (24%) | 9 | 38 |
| memory-reviewer | 4 | 0 | 0 | 4 |

Split by how deep into its transcript the search came (tool-call index), builders show no decay:
49% before call 50, 81% at calls 50–199 and 68% from call 200 on. The main session's late searches
(55 of its 62 came at call 200 or later) were followed by a read 22% of the time. The main session
here is a lead that briefs builders, so a search feeding a brief is not obviously a lapse. This is the
reader traffic FINDINGS' owed item *"A reader's verification late in a long session"* was waiting
for, and it does not show the decay that item would act on.

**The reminder line.** This is what the agent sees after a grep:

> Zikaron hook: code this search covered is documented in the knowledge base
> code-knowledge/harness-v1/simlab. zikaron_knowledge_search there finds what a file is for and
> what it depends on, as a lead to check against the code.

1,713 lines were delivered. A `zikaron_knowledge_search` followed within five tool calls 31 times
(1.8%), and within twenty, 83 times (4.8%). Per transcript:

| caller | transcripts reminded | lines | searched before the first line | first search after a line | never searched |
|---|---:|---:|---:|---:|---:|
| reviewer | 394 | 1,160 | 11 | 52 | 331 |
| sde | 105 | 248 | 61 | 7 | 37 |
| memory-reviewer | 45 | 90 | 0 | 4 | 41 |
| main | 10 | 200 | 1 | 5 | 4 |

Delivering those lines took 49,499 `knowledge_remind` calls to the service, a hook process each,
which the access log shows at 0.71 ms mean service time. `~/Memory`'s `memory-reviewer` definition
tells reviewers to use code knowledge only to find the code around a change and to read the change
itself. Their passing over the line is consistent with that.

**M45: a refresh taken for regeneration.** In `~/Memory`, every one of the 141 distinct
`zikaron_knowledge_refresh` calls came from the orchestrator, and every one named the code-knowledge
corpus. No main session and no other agent refreshed it. The main session never called refresh at
all here; it reached regeneration through the orchestrator 144 times.

**A defect in `experiments/m45_refresh_callers.py`.** It counts a tool-use block in any record whose
`message.content` holds one. Claude Code also writes an `api-request-blob` record that replays the same
message, and forked transcripts copy history, so the script reports 284 refreshes here where there are
141. Counting only `type == "assistant"` records, each tool-use id once, over the three projects the
brief cites:

| project | as the script counts | corrected | breakdown |
|---|---:|---:|---|
| LeibaTrader | 101 | 91 | main: 84 other corpora, 2 none; orchestrator 4 code-knowledge; documenter 1 none |
| PythonPlayground | 6 | 4 | orchestrator 4 code-knowledge |
| `~/Memory` | 284 | 141 | orchestrator 141 code-knowledge |

§M45's *"295 refreshes … that named a code-knowledge corpus"* is 149, its main sessions' 94 is 86,
and its "two more from documenters" is one. The finding the brief draws from these counts is
unchanged.

## 4. Errors and friction

**Zikaron tool calls that failed**: 84 of 4,524 deduplicated calls (1.9%).

| count | tool | error | caller |
|---:|---|---|---|
| 27 | `memory_remember` | `-32005 bounds`, gist 65–83 tokens against 64 | reviewer 26, main 1 |
| 24 | `memory_amend` | `-32005 bounds`, gist 65–76 tokens | reviewer 23, main 1 |
| 14 | `knowledge_search` | validation: no `query` (called with `{}`) | zikaron-documenter |
| 6 | `memory_merge` | `-32005 bounds`, gist 66–75 | zikaron-consolidator |
| 4 | `memory_fetch` | `-32005 bounds`, `uuids: []` | zikaron-documenter |
| 3 | `amend` / `memory_amend` | `-32000` no memory with that uuid | main |
| 1 each | `memory_promote` bounds; `memory_search` `limit: -3`; `memory_fetch` with a string for `uuids`; `knowledge_add` with no arguments (documenter); `knowledge_search` on `"__none__"` (documenter); a call to `Mcp__zikaron__…`, miscapitalized | | |

- **Every gist-bound refusal recovered.** All 51 were followed by an accepted call of the same verb,
  at a median of one tool call later and a maximum of 53. Review teammates hit the bound on 7.5% of
  their `remember` calls and 17% of their `amend` calls.
- **The documenter's stray calls** come at the end of its run, between its `Write` and its hand-back.
  These are the 14 empty `knowledge_search` calls, the `"__none__"` probe, the argument-less
  `knowledge_add` and the 4 empty fetches: 20 calls, one in each of 20 of the 2,566 runs. The documenter's own thinking calls one of them *"the stray
  call I made by mistake"*. They are harmless and change nothing.

**The guards.**
- **Denials.** 343 by the find-replace guard (sde 288, main 48, others 7) and 53 by the self-match
  rule (main 14, sde 28, py-runner 10, general-purpose 1).
- **Overrides.** 1,308 `#ZIKARON-FORCE` overrides were accepted: sde 817, main 454, general-purpose
  37. In 1,273 of them (97%), no denial occurred in the three tool calls before. A typical one:

  > #ZIKARON-FORCE accepted by Zikaron's find-replace guard, reason: replace archived hub lines with
  > the new block, both read.

- **What the overridden commands are.** Python heredocs or `-c` scripts: 884. `sed -i`: 150. Overwrite
  redirects: 117. Appends: 66. `perl -i`: 28. Other: 63.
- **Whether the target had been viewed.** In 1,234 of the 1,278 overrides that name a file, the agent
  had viewed a file of that basename earlier in the transcript, by `Read` or by `cat`, `sed -n`, `grep`
  and the like. This heuristic is generous: one early view of `FINDINGS.md` counts for every later edit.
- **Instructions.** Nothing in `~/Memory`'s instructions prescribes the override; it was learned from
  the deny text. A store record (`db0ef92f`) notes that the auto-mode classifier once denied an
  override retry.

**`hook.log`** holds 59 lines in all, spanning 2026-08-14 to 2026-12-27.
- 56 are `instruction_unread instruction`: an agent's instruction push lost because its definition
  record or transcript could not be read. About 19 of these fall within 90 s of a `fork` subagent's
  start, and forks have no definition file.
- The rest are 1 `not_serving instruction`, 1 `transport` and 1 `session_env_mismatch`.
- There is no `push_oversize`, no `starting` and no deadline line.

**`service.log`** shows 157 starts, 77 idle stops and no warning or error. `warmup.log` shows 147
`service_warm` lines.

**Stale guidance in `~/Memory`.** Its `CLAUDE.md` still names the pre-rename tools,
`mcp__zikaron__zikaron_{search,fetch,remember,amend,retire}`. The one miscapitalized tool call above is
the only failure that might trace to it. That file is `~/Memory`'s own, not installer output.

## 5. What I would change, ranked by evidence

1. **Do not push to an agent that holds no Zikaron tool** (strong evidence, small value per push).
   - *Observed*: 533 pushes to py-runner and memory-assistant, which led to 0 searches and 0 fetches,
     and could not have, since neither definition grants a Zikaron tool.
   - *Fix*: the instruction push skips such an agent. One way is to read the definition's `tools:`
     line; the hook already reads the agent's `.meta.json` to name its definition, so this is one more
     small file read. The other is a configured list of agent types never pushed, extending D12's
     consolidator, documenter and orchestrator exclusion as data.
   - *Cost*: one check in the instruction path, a `design/harness.md` sentence, a D12 amendment.
2. **Do not push on a prompt the harness wrote** (strong evidence).
   - *Observed*: 1,005 of 3,133 main-session pushes (32%) fired on `<task-notification>` or
     `<teammate-message>` prompts. They were fetched from 0.6% and 1.6% of the time, against 3.4% on
     human prompts, and 83–91% of their headlines were repeats.
   - *Fix*: the prompt path recognizes these envelopes, as data in `zikaron/harness/` (the instruction
     path already keys on `<teammate-message`), and either skips the push or keeps the session's last
     human query.
   - *Cost*: a prefix table and a test, a `design/harness.md` row. This is a trigger filter, not the
     refused relevance floor.
3. **Make the reminder line stop for an agent that keeps passing it over** (strong evidence that it
   is ignored, thin evidence that ignoring it costs anything).
   - *Observed*: 1,713 lines, 1.8% followed within five tool calls. Two-thirds went to reviewers whose
     own definition steers them to read the change.
   - *Fix*: the service already keeps per-agent reminder times in memory; add a count, and stop
     reminding an agent after, say, two lines with no search between them. Or exclude agent types by
     configuration.
   - *Cost*: a counter in the service and a sentence in `design/code-knowledge.md` §6.
4. **Fix `experiments/m45_refresh_callers.py` before M45 cites it again** (certain, trivial).
   - *Fix*: count only records with `type == "assistant"`, and each tool-use id once.
   - *Then*: correct §M45's 295, 94 and 2 to 149, 86 and 1. The decision is unaffected.
5. **Raise `dedup_threshold` for this store to 0.85** (moderate evidence).
   - *Observed*: 86% of writes get an offer. Below 0.85 the offer is acted on 8% of the time within
     seven days, and some of those actions are coincidental amends.
   - *Fix*: a per-project `.zikaron` setting, the operator's to make. It would drop offers on 253 of
     581 offered writes.
   - *Not yet*: whether the 0.80 default should move needs the same table from LeibaTrader first.
6. **Decide where review-calibration records live** (moderate evidence; Q7 and Q19, the operator's
   decision).
   - *Observed*: they are 36% of writes and 11% of main-session push lines, and 51% of what reviewers
     fetch. They are a working reviewer-to-reviewer channel that crowds the lead's push.
   - *Options*: `~/Memory` registers `reviews/` as a hand-written knowledge-index corpus, which is
     what the index is for, and its reviewers search it. Or the write policy gains a line against
     per-round tallies, but the pushed-agent policy is at 2,976 of 3,000 units. Or nothing changes,
     and the measurement stands as Q19 evidence.
7. **No change**:
   - the gist bound: 51 refusals, all recovered at once.
   - the documenter's stray calls: 0.8% of runs, harmless.
   - `instruction_unread` for forks: a fork inherits its parent's context.
   - the guard override: it is recorded, mostly follows a read, and nothing here shows an edit gone
     wrong because of it.
   - `~/Memory`'s stale tool names: the operator's file to edit.

**Thin, or not measurable here.** Whether a mid-task push would have helped (Q1). Whether a shown but
unopened headline changed behavior; 6.4% is a floor on use, not a measure of it. Whether skipped
verifications led to mistakes. And the cost of a push to the reader, which the transcripts do not
price.

**Not re-proposed.** 79% of the headlines on human prompts were already shown earlier in the same
session, and 3.4% of those pushes were opened. Both figures bear on two proposals FINDINGS records as
refused: a relevance floor on push, and degrading the re-shown gist. They are reported here as
measurements only.

## Scripts

All are in `/tmp/claude-1000/s/983432592195/scratchpad/memory-audit/`, a session scratchpad that will
not survive, and were run with `.venv/bin/python -I`. The logic that matters is quoted so each figure
can be rebuilt:

- `extract.py` builds `tx.db` from every `*.jsonl` (main) and `*/subagents/*.jsonl`. It reads only
  records whose type is `assistant`, `user` or `attachment`.
  - Each `tool_use` block becomes a row, with its id and input. Each `tool_result` is joined by
    `tool_use_id`.
  - `hook_success` attachments are kept, and the main-session push is the one whose `hookName` is
    `UserPromptSubmit` and whose content holds `<zikaron-memories>`. `hook_additional_context`
    attachments are kept too; an agent's push is the one whose `hookName` starts with `PreToolUse`.
  - Prompt records are `user` records with no `tool_result` and no `isMeta`, plus `queued_command`
    attachments.
  - The caller is `agentType` from `.meta.json`, with a trailing `-<n>` folded.
- `dedup.py` walks transcripts in order of first timestamp and marks a record `dup` if its key
  (`(kind, tool_use_id)`, or `(kind, timestamp, hookName, text[:300])`) was seen before.
- `snap.py` runs `VACUUM INTO` from `file:…/memory.db?mode=ro`, and the same for the corpus database.
- `a1_read.py` computes push conversion. The window runs from a push to the next push in the same
  transcript. *Fetched* means
  `set(uuid regex over the fetch input) & set(ids in the push block)` is non-empty. The trigger is the
  first prompt record within five records after a main-session push, classified by its prefix.
- `a1_cite.py` finds pushed 8-hex prefixes in later assistant text or tool inputs. `a1_pull.py`
  classifies search triggers and fetch sources.
- `a2_write.py`, `a2_sample.py` (every `int(i*len/40)`-th `remember` event since 2026-11-02),
  `a2_classes.py`, `a2_dedup.py` (offers grouped by `(op_id, created_uuid)`, follow-up within 7 days),
  `a2_signals.py` (calls `zikaron.core.signals` on the snapshot at horizons 30 and 7), `a2_highcos.py`
  and `a2_wrong.py`.
- `a3_ck.py` computes verification as the top result's `path` with `.md` removed, found in a `Read`,
  `Grep`, `Glob` or `Bash` input within the next ten tool calls. Reminder follow-through counts
  `knowledge_search` calls within the next 5 and 20 tool calls. `a3_remind2.py`, `a3_orch.py` and
  `a3_cost.py` (usage summed per unique `message.id`) cover the rest of §3.
- `a4_errors.py`, `a4_guard2.py` (an override is pre-emptive when no `find-replace guard refused`
  result occurred within the three preceding tool calls), `a5_override_read.py`, `a4_bounds.py`,
  `a4_rederive.py` and `a4_logs.py` (reads both logs read-only).
- `m45_corrected.py` is the corrected refresh count shown in §3.
- The access-log figures come from `experiments/m33_call_log_queries.py` run on the snapshot.
