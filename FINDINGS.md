# FINDINGS — Zikaron

> **Working memory for this project, loaded every session.** It holds what a fresh session would
> act differently without: the decision index, where the work stands, the constraints that bind
> how to work here, what is owed with its proposed fix, and the open questions with what would
> close them. Everything else is elsewhere — rationale in `design/overview.md` (never
> re-litigate a decision from the one-line index below), measurements in `research/`, review trails in
> `reviews/`, the finished record in `FINDINGS-archive.md`, whose `##` headings are its index. Read
> the archive's §"Dogfooding notes" before proposing anything. `CLAUDE.md` §"Project memory" says
> what belongs here and what goes nowhere.

## Settled decisions — index
One line each. **Rationale, measurements and rejected alternatives are in `design/overview.md` §4.**

| # | Decision |
|---|---|
| D1 | Tribal knowledge only; ~~codebase KB is a separate system~~ — **amended 2026-09-15: that separate system is now Zikaron's own** (`design/knowledge-index.md`). What `remember` accepts is unchanged |
| D2 | No extra LLM on the write path — hard constraint |
| D3 | Two tiers: journal (unconsolidated) + long-term (consolidated) |
| D4 | Memory record = `{uuid, gist, content}` |
| D5 | Read = hybrid vector + full-text top-K → ids + gists |
| D6 | Write = primary agent's own judgment: new entry / amend (if read first) / nothing; it authors its own gist |
| D7 | Consolidation is the only extra LLM; code picks candidates, model judges — **amended 2026-10-14 (D39)**: the memory store's only one; D39's documenter is a second, outside both stores |
| D8 | Store scoped to the harness's directory; no global tier in v0 |
| D9 | Delivered as an MCP server plus a distributed skill and hooks |
| D10 | Consolidation trigger = a manually-invoked skill spawning a subagent (no compaction hook exists) |
| D11 | Staleness is repaired in-band by the agent the memory misled |
| D12 | Read = push **and** pull; a `userPromptSubmit` hook injects the top 5 gists — **amended 2026-11-09 (M43)**: under Claude Code a subagent or teammate is pushed on its first tool call after each instruction, never the consolidator, documenter or orchestrator |
| D13 | The gist's job is relevance triage |
| D14 | End-to-end task-benefit evaluation stoved until an implementation exists (component benchmarks are not) |
| D15 | Write-time dedup, agent-resolved: `remember` writes, then hands back near-duplicates for the agent to resolve |
| D16 | Soft delete only — retire, never `DELETE` |
| D17 | Scope key = the harness's own project directory where it names one, else the cwd (**amended 2026-08-18**) |
| D18 | Write policy injected by an `agentSpawn` hook |
| D19 | Python venv, latest stable; SQLite + FTS5 + sqlite-vec + fastembed; store never in git |
| D20 | Keep `bge-small-en-v1.5`, pass the BGE query prefix, record model id + dim per vector |
| D21 | Embed gist + content, not gist alone |
| D22 | The hook must never load an embedding model |
| D23 | No cross-encoder reranker on the push path; open for pull |
| D24 | Reject the extracted-identifier `tokens` column as specified |
| D25 | Supersession is structural via `superseded_by`, and it **demotes rather than hides** |
| D26 | Optimistic concurrency: `version` + a read receipt required on every `amend`/`retire` |
| D27 | Provenance = `created_at`, `updated_at`, `session_id` only |
| D28 | Chunk the dense side, parameterized; FTS5 stays unchunked; `max` rollup |
| D29 | Consolidation groups topically using retrieval as the adjacency function, mutual-K plus a cohesion pass; session grouping rejected |
| D30 | Write policy v0 drafted, to be experimented against; six signals instrumented |
| D31 | ~~Four~~ **Five** components: core / service / mcp / hook, plus the detached knowledge indexer (D1's amendment), over a Unix-socket JSON-RPC — **amended at M31**: the typed `zikaron` commands are clients, not store-openers, and `init` alone creates a store — **amended 2026-10-13 (M39)**: `health()` reports the service's package version, and a typed command refuses a service of any other version |
| D32 | Two tool sets: ~~five for the primary agent~~ — **five memory verbs plus the knowledge index's seven, twelve in all** (D1's amendment) — and four for the consolidator — **amended 2026-11-09 (M43)**: the push's door into the consolidator is shut by its definition, read from the harness's record of it |
| D33 | Config = two TOML layers (system-wide + `.zikaron` override, per-key amend); `meta` keeps only store-coupled values |
| D34 | Two harnesses, one implementation: kiro-cli and Claude Code, differences carried as data behind one seam — **amended 2026-10-28 (M41-1)**: kiro-cli means its V3 engine at 2.35.1 or later; V2 is dropped |
| D35 | Supported platforms = Linux + macOS arm64; Windows out by transport, Intel Macs out on `onnxruntime` |
| D36 | Obtained by `uv tool install --managed-python zikaron` from PyPI (the flag is load-bearing), host Python still supported; MIT; model fetched never redistributed; semver `0.x`, ~~with an artefact-shape rule~~ — **amended 2026-10-11**: a minor bump means a schema bump, nothing else — **amended 2026-11-30**: the command carries `--python 3.14`, the newest of the supported 3.12–3.14, since uv otherwise picks its newest CPython and ignores `requires-python`'s upper bound |
| D37 | `meta.schema_version` is a supported range; only the service migrates a store forward, in one transaction; nothing migrates back — **amended 2026-10-13 (M39)**: a corpus database is brought forward by whichever process opens it with `memory.db` at version 4 or later, and a corpus schema move moves `memory.db`'s too; a corpus schema version is the `memory.db` version that introduced its shape (corpora go 1 → 4), so a corpus is never ahead of its store |
| D38 | Guards: deterministic regex-only Claude Code hooks deny find-replace edits (override `#ZIKARON-FORCE #Reason: …`) and nudge a re-read after edits; installed only on request, memory/guards/both; ~~not on kiro~~ — **amended 2026-10-07**: a script run from scratch is judged too, the guard's one file read — **amended 2026-10-11 (M38)**: a `pgrep -f`/`pkill -f` matching its own command is denied too, on `Bash` and `Monitor`, per platform — **amended 2026-10-29 (M41-2)**: both guards on kiro's shell tool, a deny on stderr with exit 2, no re-read nudge there; the guard's harness is its `--harness` argument |
| D39 | Code knowledge: primitives, no workflow — a command classifies a module's per-source-file documents and removes or moves what that implies, a skill has the agent spawn documenters for the rest until the command reports it up to date; K14 front matter on every document; forward `Depends on:` lines only; on demand; corpus `git_mode: off` (operator, 2026-10-14; `design/code-knowledge.md`) — **amended 2026-10-16**: under Claude Code a background orchestrator subagent runs the loop — the session spawns it since **2026-10-21 (M40-5)**, where the skill had forked to it; one corpus per module; the documenter and orchestrator hold Zikaron's tools — **amended 2026-10-20 (M40-4)**: under Claude Code a search of a documented module is followed by one line naming its knowledge bases, at most once per agent each `retrieval.knowledge_reminder_interval` — **amended 2026-10-29 (M41-2)**: under kiro too the session spawns the orchestrator, and waits for it |

## Current state — resume here

**M0–M43, M40-6, M41-1 and M41-2 are built, reviewed and landed**, the last through PR #39 as
`43d34fc`, and since then two fixes: the planner's allow rule with the escaped document name,
through PR #41 as `ec8c844`, and the Python 3.15 install (D36's `--python 3.14`), through PR #42
as `90d12ab`. Each milestone's record is in `FINDINGS-archive.md` — from M40 on, §"M<N> as
built", and the fixes' in §"The planner's allow rule as built" and §"The Python 3.15 install fix
as built" — and its brief in `design/build-plan.md`; the Warp evaluation's results are in
`research/m40-evaluation.md` §4–§6.

**In progress: M44, reads that write nothing and events committed in batches** — under 30–100
agents on one store a push leased one of 4 pool connections across its embed and wrote its own
events, so nearly every read was refused and retried and the access log dropped rows. Now
`memory_search` and `memory_surface` embed before their lease, read in a transaction that writes
nothing, and hand their rows to one event writer that commits many requests' rows a batch, the
answer waiting for its batch (`design/build-plan.md` §M44;
`research/hook-concurrency-2026-11-30.md`).
**Built in the worktree `~/Zikaron-m44-build`** (branch `m44-event-writer`, its own `.venv`; its
`experiments/` copies are the current ones), the brief and the build each reviewed to APPROVED
(`reviews/m44-event-writer-review.md`, `reviews/m44-event-writer-build-review.md`). Decided in the
build: `DEADLINE_MARGIN_MS` 20 → 300 (operator, 2026-11-30), above every claim-to-`recv` path
measured (`research/m35-implementation-evidence.md` §"M44"). Measured: at 100 concurrent pushes
136 a second against the shipped 78, with every row in the store (note §7). Lands through its pull
request as `0.4.5` (operator, 2026-12-01: released sooner than later). Owed after the merge:
`.venv/bin/pip install -e . --no-deps` here, so the five projects on this `.venv` report `0.4.5`
(their installed artifacts are unchanged); once `v0.4.5` is tagged, the next change moves the tree
to `0.4.6.dev0` and that install is repeated; and on the VM, `experiments/hook_concurrency.py`,
`hook_concurrency_phases.py`, the note's §6 query, `experiments/m35_commit_path_margin.py` against
a `VACUUM INTO` copy of that store — the margin was set on a 12-core host, and a VM of another
character either returns time to every push or shows the margin short — and the size of
`memory.db-wal` at the busiest, since a WAL restarts only when no reader is inside it.

**Release.** `0.4.4` is released (tag `v0.4.4` on `ec8c844`, 2026-11-29), a patch carrying the
planner's allow rule; M44's pull request sets `0.4.5`, to be tagged on its merge. A minor bump
means a `meta.schema_version` bump and nothing else (D36, `design/distribution.md` §3).

**Owed, the operator's**: send `research/teammate-hook-feedback.md` to Anthropic through
`/feedback`.

**Each milestone is brainstormed with the operator before its brief is written** (operator,
2026-10-13), and chosen from §"Owed work". **Next: the next milestone, chosen from there with the
operator.**

**Guards (D38, `design/guards.md`).** Installed with the memory store (`--components both`) in
`~/Trading/LeibaTrader`, `~/Dividends`, `~/Memory`, `~/PythonPlayground` and
`~/api-platform-interview`; a project that
installs them instructs agents about edits not at all. This repository installs nothing (its
`.venv` runs the code under development). §3's rules and §9's self-match rule move only on an
observed command, never on a conceived edge, and never toward evaluating the shell; after any §3
or §8 edit run `.venv/bin/pytest --no-cov tests/test_guard_rule_table.py`. The replay's
verbatim deny list stays out of the repository (`experiments/m37_guard_replay.py --dump`
re-derives it here).

### Facts that constrain how you work in this repository

- **A schema change is one commit with its design**: `test_ddl.py` and `test_event_kinds.py`
  read `schema.md`'s DDL and per-kind table verbatim.
- **The pushed-agent write policy is at 2,976 of the 3,000 units** kiro's budget allows, which
  `tests/test_hook_write_policy.py` holds every shipped policy to, so a sentence added to the
  shared paragraphs must be paid for.
- **The knowledge status tool's description is at 1,896 of the 1,900 characters**
  `tests/test_mcp_tool_descriptions.py` allows, and the search tool's at 1,880, so a sentence
  added to either must be paid for.
- **`sun_path` is tighter on macOS**; `design/architecture.md` §Paths holds every figure. A long
  `TMPDIR` reproduces macOS's path geometry on Linux:
  `d=/tmp/mac/$(printf 'x%.0s' {1..39}); mkdir -p "$d" && TMPDIR="$d" .venv/bin/pytest`.
- **`design/harness.md` is normative for every harness-coupled fact**; read it before touching
  the hook, the MCP client or the installer.
- **`research/`, `experiments/` and `spikes/` are out of scope for any sweep** (operator,
  2026-09-22); `design/build-plan.md` and `design/evaluation.md` are in.
- **Use `Explore`, not `general-purpose`, for a read-only sweep**; `general-purpose` fans out.
- **The task tracker does not survive compaction** (operator, 2026-09-28): a plan lives here.
- **Harness versions are recorded, never re-probed** (operator, 2026-10-16). kiro-cli's
  auto-update stays on, and each result records its kiro version (operator, 2026-10-29). kiro-cli
  3.0 is to make V3 the default; this machine still had 2.35.1 on 2026-11-23, which reaches V3 by
  `--v3` (`research/kiro-v3-probe.md`).
- **Live tests stay small**: one module of a few files for code knowledge, never a large codebase
  (operator, 2026-10-28).
- **The host is busy** (operator, 2026-09-29 and 2026-10-11): no latency figure measured on it is
  comparable with an idle-host budget.
- **CI runs four jobs on `main`** — linux 3.12/3.13/3.14 and macOS 3.12, the last required; the
  operator merges, and there is no branch protection (`design/distribution.md`).

### Where the stores are

`<project>/.zikaron/`, one per directory, no global tier. **`~/Trading/LeibaTrader`,
`~/Dividends`, `~/Memory`, `~/PythonPlayground` and `~/api-platform-interview` run this
repository's `.venv`**, an editable install, deliberately (operator, 2026-09-30): an uncommitted
edit here is live there at their next service or MCP start; all five were re-installed from it on
2026-11-29, for `0.4.4`. The evaluation copies under `~/Zikaron-m40/` and `~/Zikaron-m42/` and the
`~/ZikaronTesting/` scratch projects are installs too, left as their runs recorded them. **So code
is changed in a git worktree with a `.venv` of its own, never in this tree** (operator, 2026-11-09: *"make code changes in a worktree as ~/Memory is actively
working and it will be distractive if zikaron breaks"*); prose may be edited here. Ask a venv
which code it runs from outside any checkout, or with `-P`: run inside one, `python -c` imports
that checkout's `zikaron` from the current directory instead. LeibaTrader is the primary real-work
store and documents its code with code knowledge; its memory
`f6eb10e5-6cf1-4805-bdf4-5d24ed0a71f5` has been false since M40-1, and retiring it is the
operator's. `~/Memory` is a sibling project's store, read-only for this agent
without the operator's per-task say-so; the consolidation A/B there has no pre-run baseline.

**Never snapshot a store with `cp memory.db`**: copied while a service holds its WAL, the file
can open and answer with nothing. Use `Connection.backup()`, `VACUUM INTO`, or all three of
`memory.db`, `-wal` and `-shm`. `experiments/m33_call_log_queries.py` holds the access log's five
queries.

### Owed work — the candidate pool for the next milestone

Nothing here is scoped; each entry says what it is, the fix proposed and what to measure first.
An owed item goes here the moment it is identified. The detail behind each is in
`FINDINGS-archive.md` §"FINDINGS as it stood before the 2026-10-22 trim" and the notes named.

- **18 `ResourceWarning`s on 3.13 and 3.14**, an unclosed `sqlite3` connection collected during
  `tests/test_error_codes.py`, so attributed to `tests/design_tables.py:349`, which opens none; on
  `main` too (`check-matrix.3.14.log`, 2026-11-29). The test alone does not reproduce it, so the
  leak is an earlier test's. Next: the full suite on `.venv-matrix/3.14` with `-X tracemalloc=25
  -W always::ResourceWarning`, whose traceback names the allocation; the fix is closing it there.
- **Python 3.15**, once `uv pip compile pyproject.toml --python-version 3.15` resolves, which
  waits on an `onnxruntime` `cp315` wheel (upstream gives no date, and the 3.14 lag was 121 days;
  `research/python-315-onnxruntime.md`). Then add 3.15 to `minors` and CI and run the matrix;
  the version test fails until the documents and the documented `--python` move with it. Not
  measured: whatever needs the embedder on 3.15. Everything else passes there
  (`research/python-315-install-probe.md` §3).
- **The corpus repair pass**: re-seed live long-term records as journal entries (a `--tier
  long_term` option on `m34_gist_replay.py`) and consolidate them in a replay store, judged on
  M34's four bars, before any live store. **Not urgent** (operator, 2026-10-30): Q22's rule binds
  on new writes (26% marked since `0.3.0` against 56% before,
  `research/owed-measurements-2026-10-30.md` §1), and what remains is the old corpus, 79 of
  LeibaTrader's 150 pre-release live long-term rows marked.
- **A prompt-only arm for the Warp evaluation's medium issues** — approved (operator, 2026-10-30)
  and not yet run; M42's paged-against-unpaged check ran without it, both of its arms reading the
  documents. The treatment's prompt with no documents, about $65–90, to separate the prompt's
  checking paragraph from the documents as the cause of the extra cost
  (`research/m40-evaluation.md` §6). It needs `prepare` again, since the rebase replaced the
  commit `state.json` records. The earlier documents and slice are in `~/Zikaron-m40-archive/`.
- **The closed-issue stage of the evaluation** — a milestone of its own: closed issues at the
  commits their fixes merged onto, the documents rebuilt there by the planner.
- **A dependency that moves while its users' bytes do not** leaves `Depends on:` naming a gone
  path under a `fresh` document. Proposed, once one is seen to mislead: the planner rewrites the
  path on a move it detects and lists a document naming a missing path as stale
  (`design/code-knowledge.md` §8).
- **Code knowledge documents prose as code** (low priority): the planner skips `.md`, `.rst` and
  `.txt` under code knowledge by default, `--include` keeping the way back.
- **A push block that fits the harness's budget by construction** — **built only once a
  `push_oversize` line appears in a store's `hook.log`** (operator, 2026-10-30): kiro V3 cuts hook
  output at 3,000 characters, marked `...[truncated]` to the model alone
  (`research/kiro-v3-probe.md` §21). The 1,024-character gist bound admits a five-row block of
  6,097 units, but of the 7,003 pushes the four stores recorded none passes 1,921, and the longest
  live gist is 246 (`research/owed-measurements-2026-10-30.md` §2). The fix, then: render rows only
  while the block fits, and record surface rows for what was shown.
- **A kiro install with no custom agent** (after M41): kiro V3 reads workspace `.kiro/hooks/*.json`
  and `.kiro/settings/mcp.json` for its default agent, measured working
  (`research/kiro-v3-probe.md` §15), so `--agent` could become optional, as Claude Code needs
  none. Two things block it: a per-call approval that no install can pre-answer there, and a
  custom agent that sees workspace servers only with `includeMcpJson`. One exists, outside the
  repository: `~/.kiro/workspace-roots/<hash>/permissions.yaml`, holding `rules: []` and
  `workspaceTrusted: true` after a trusted interactive session (2026-10-29). Measure first whether
  kiro honors a rule written there, and whether an installer writing kiro's own trust record is
  acceptable at all.
- **Clients that open `memory.db`**: `zikaron-mcp` and the typed commands `Store.open` an
  existing store on every connect to read `meta.store_id`
  (`mcp/connection.py:_read_store_identity`). That open checks identity, which the service's own
  inode poll already covers, and refuses a broken store with its reason before a service starts
  (`design/knowledge-index.md` §11). It also refuses an
  open session's older `zikaron-mcp` `schema_incompatible` once an upgrade migrates the store
  (`reviews/m39-linked-knowledge-brief-review.md`). Proposed, once that refusal costs a session
  again: path-only identity for every client, as the hook has, with `StartFailedError` carrying
  the spawned service's own startup error, so only the service and the indexer open `memory.db`.
- **More files per documenter** — not now (operator, 2026-10-21: *"I don't want context of
  documenters to overfill"*); if taken up, measure *k* = 5 against *k* = 1 on forty files
  (`research/m40-toy-run.md` §16).
- **A cheap reader in the triage evaluation**: Haiku 5.5 as a third reader over the same copies,
  on the hypothesis that the documents help a weak reader more.
- **A reader's verification late in a long session**: measure, where a session crosses
  unfamiliar code, how often a code-knowledge search is followed by a read of the top result's
  source; if it decays, a `PostToolUse` line on `zikaron_knowledge_search` to verify before
  editing. **Waits on reader traffic**: readers searched code knowledge 27 times in all the
  transcripts, in five sessions, 4 followed by a read of the top source
  (`research/transcript-measurements-2026-10-30.md` §2). Proposed: measure it first in the
  transcripts M42's live runs left under `~/Zikaron-m42/` — both arms of the paged check read the
  documents — and in the closed-issue stage's when it runs.
- **Cheap and never run**: trademark clearance on `Zikaron`.
- **Refused, so not re-proposed**: a relevance floor on push, and degrading the re-shown gist
  (archive §"The read path is barely used"); retrieval-quality tuning has no non-proxy dependent
  variable while D14 defers end-task evaluation. **Declined on measurement** (operator,
  2026-10-30; `research/owed-measurements-2026-10-30.md`): a native hook client, since the hooks
  take 57–81 ms a call and 0.18% of a session's active time, so one that started in no time would
  return under 0.2% (§5); K14's `zikaron-coverage: partial` field, since 4 of Warp's 407
  documents and none of LeibaTrader's 196 are partial, and each already says so in the role line
  every search result shows (§3); and a D38 stop guard for the turn that ends on a promise, since
  7 to about 25 of 5,608 turn endings do, every narrow-screen hit Opus 5's and none in Opus 5.5's
  1,143, a miss costing the user one message
  (`research/transcript-measurements-2026-10-30.md` §1).

### How the next review should be briefed

- **The brief is the self-review skill's template, filled with facts and nothing else**; operator
  direction goes in its `On the operator's authority:` line in the operator's exact words.
- **Do not narrow a review's scope to cut it**, and do not name where you expect the findings.
- **Size a preregistered bar to the decision it forces**; with nothing to do differently either
  side of it, measure and report without one.
- **State the predicate, never the tally**: a count in a brief becomes the specification.
- **Research notes and harnesses are reviewed for the decision they support** (operator,
  2026-09-29): a finding counts only if it would change what ships or is decided. Put this in the
  operator's line for such a note, unless the operator asks for the writing itself to be reviewed,
  as for the 2026-10-22 report.
- **A finding is weighed by its likelihood against its fix's cost** — the operator's words, for
  every brief: *"Reviewer tends to find crazy edge cases (and stuck network drive sounds like
  that). Please escalate to me if reviewer continues pushing for over-engineered solutions against
  unlikely to happen situations."*

### Live design questions

Ids are stable and never reused; closed ones are in `FINDINGS-archive.md`. Detail in the archive's
§"FINDINGS as it stood before the 2026-10-22 trim" and the documents named.

- **Q1** — push fires once per prompt, but a memory is most needed mid-task; under Claude Code
  `PostToolUse` could carry one (M40-4's seam), untried.
- **Q2** — fusion erases an embedder upgrade's gain (both `bge-large` and `granite`), structural
  within RRF; M25 closed the config sweep, so the open test is score-based fusion, amending D5. No
  embedder swap until then (`design/retrieval.md`).
- **Q3** — chunking follows entry length, not provenance, and an amendment can make a record
  chunked.
- **Q5** — nothing tells the agent why a demoted memory is shown; the editorial half is open.
- **Q6** — staleness D11 cannot catch: memories silently obsolete, no longer surfacing, or wrong
  when written (one consolidation-authored claim surfaced for days;
  `research/leibatrader-consolidation-2026-09-24.md`).
- **Q7** — the scope test: whether a decision taken in conversation belongs in the store at all,
  a D1 question rather than prompt wording (`research/kiro-container-run.md`).
- **Q9** — end-task evaluation (D14); `design/evaluation.md` is a proposal. The Warp triage
  evaluation is the first controlled result for code knowledge, and none yet exists for memory.
- **Q12** — merging degrades a gist's triage value, at consolidation and at write time; do not
  revert the prompt's lean toward splitting (operator).
- **Q14** — preferences collect in a store designed not to bind; `CLAUDE.md` is the side of the
  seam for a rule that must bind (`research/m30-docker-end-to-end.md` §Coexistence).
- **Q16** — does the agent reach for memory unprompted? Unattributable from the store; the
  harness transcripts can answer it while they last, and for pushed agents, on a seeded fact, did
  (`research/teammate-hook-probe.md` §"What the pushed agents did with it").
- **Q19** — the corpus skews negative by the scope gate's construction; closing it needs Q7 first,
  then whether outcome belongs in the record and in push's selection.
- **Q21** — a consolidator pass that neutralizes register without touching severity; closed only
  by an offline, blind, preregistered replay on a `VACUUM INTO` snapshot, scoring a fact dropped,
  a condition dropped and severity reduced apart — machinery Q12 and Q19 lack too.
- **The knowledge index's own** — nothing owns refreshing a hand-written corpus (proposed: the
  session-start helper, once a no-change refresh is measured); keep `git_mode: tracked` as the
  default for hand-written corpora; no representation for intra-document supersession (no change
  until a withdrawn claim is seen quoted); stop freezing `rrf_k` and `fusion_depth` in a corpus's
  `meta` at creation.

### Harness

`.claude/` is the live crew and `.kiro/` the fallback; what an install ships is snapshotted under
`tests/fixtures/installed/` (`CLAUDE.md` §Harness). memory-reviewer runs `fable` against the
author's `opus`, so an APPROVED carries no cross-vendor independence; per-agent write scoping is
stated in prompts and enforced by nothing; the self-review loop halts when the reviewer model is
down. Do not compare recall numbers across the kiro→Claude Code boundary.
