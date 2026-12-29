# Build plan

> Per-milestone briefs. `FINDINGS.md` carries the sequence and current position; this carries the detail a
> session needs to actually do one. Read `design/coding-standards.md` first — the check gate in §9 is the
> definition of "done" for every milestone below: `./check.sh` is the per-edit gate and the definition of
> done for a change, and `./check-matrix.sh` is additionally required before a milestone lands.
> **CI is not a third thing a milestone must run.** `.github/workflows/check.yml` asserts the matrix's own
> claim against a commit, by running `check.sh` once per version rather than `check-matrix.sh` at all — so
> a milestone's local obligation is unchanged, and what CI adds is that the tree identity comes from the
> SHA. `design/distribution.md` §"What CI asserts" is normative.
>
> **How to use this:** pick the lowest-numbered incomplete milestone, read its brief, read the design sections
> it names as normative, build it, make the check gate pass, then update the status line in `FINDINGS.md`.
> Do not skip ahead: every milestone assumes its predecessors exist and are tested.

## The decomposition decision, and why

**`zikaron-core` is split into seven milestones rather than built in one pass.** The reasoning matters, because
the opposite choice is defensible for smaller systems:

- Core is roughly the whole system's logic — store, config, records, chunking, retrieval, write path,
  consolidation, signals, and, since D1's amendment, the knowledge index. One-shot, that is a few
  thousand lines with **no verifiable intermediate state**, and the first end-to-end test arrives
  only after all of it exists. Every bug then surfaces at once, in a stack
  where no layer has ever been exercised alone.
- The design already supplies natural seams: an invariant per layer, in `schema.md` for the memory store
  and `knowledge-index.md` §13 for the knowledge index, plus two
  validation ladders and a state machine. Those seams are what make intermediate states *checkable* — a
  milestone is done when its invariants have tests that fail when violated.
- Each milestone below is independently testable with a fake at its lower boundary, so none waits on the next.

**What is deliberately *not* split further:** M1, M8, M10 and M11. The two clients are thin *by design* — D31's
entire argument is that they are stdlib-only and do almost nothing — so splitting them would create
coordination overhead around a few hundred lines.

**M0 comes first and is throwaway.** Four assumptions underpin the architecture and none has been exercised in
code. Discovering a broken one after M2 means rewriting the store; discovering it in a 50-line spike costs an
afternoon. This is the hook→service transport question turned into a task.

---

## M0 — Spikes: exercise the four unverified assumptions

**Throwaway scripts under `spikes/`, no production code, no tests required.** Write findings to
`research/spike-results.md` and raise any design correction before M1.

1. **sqlite-vec loads and the schema pattern works.** Load the extension from a venv install; create
   `memory_vec` from the `float[<embed_dim>]` template at a non-384 width; confirm explicit-rowid inserts work
   and that `memory_vec.rowid == memory_chunk.chunk_id` supports the join; confirm a KNN query returns
   distances. Confirm what happens on a dimension mismatch — the error, and whether it is detectable before
   insert.
2. **FTS5 external-content behaves as `design/schema.md` assumes** under the amend sequence: delete-then-insert
   inside one transaction with `content='memory'`, and the documented erasure sequence (the `'delete'` command
   using current values). Confirm a stale term is genuinely unmatchable afterwards.
3. **The transport, end to end.** A UDS JSON-RPC server plus a *cold* client process: measure round-trip from
   process start, then warm. Two clients racing start-if-absent under `flock`. A client connecting exactly as
   the server exits on idle. `busy_timeout` behaviour with two writers.
4. **fastembed cold vs warm, in this venv.** Confirm the 783 ms / 5.5 ms figures the architecture rests on, and
   the on-disk footprint.

**Done when:** `research/spike-results.md` records each measurement, and any assumption that failed has a
design correction applied and re-indexed in the knowledge base.

**Fence:** do not start writing `zikaron/` here. Spikes are allowed to be ugly; they are not allowed to become
the implementation.

---

## M1 — Skeleton and the check gate

Package layout per `design/coding-standards.md` §1. venv, exact-pinned dependencies, `ruff`, `mypy --strict`,
`pytest` + `pytest-cov`, and the single check command wired and passing on an empty typed package.

Then the three declarative singletons, because everything downstream references them: the **error-code
`IntEnum`** (`design/architecture.md` §Errors), the **config key schema** with type/range/default per key
(`design/schema.md` §"Configuration keys"), and the **`event` kind enum** (`design/schema.md` §"The `event` log,
per kind").

**Done when:** the check gate passes, and a test asserts each of the three singletons matches its design table
exactly — every name, every number, every range. That test is the guard against the drift class this corpus
spent sixteen review rounds fighting.

**Fence:** no store, no SQL, no behaviour. This milestone is scaffolding plus three tables.

---

## M2 — Store and configuration

Normative: `design/schema.md` §Tables, §`meta`, §"Creating the dense index", §"File permissions";
`design/architecture.md` §Configuration, §Paths.

Schema creation from the DDL template with the validated effective dimension and the embedder-width check;
open-path `meta` validation; the `reindexing` sentinel including the present-on-open case; layered config
resolution (two files, per-key amend at depth 2, unknown-key rejection per file, range validation on the merged
result, `bad_config` naming source and key); `0600` permissions; WAL and `busy_timeout`.

**Invariants:** 1, 3, 11. **Done when:** those have failing-when-violated tests, a store round-trips
create→close→open, a config fixture set covers missing/partial/unknown-key/out-of-range/wrong-type across both
layers, and a dimension mismatch is rejected before any table exists.

**Carried from M1:** the schema version this build supports is already declared once, as the fixed value of
`schema_incompatible`'s `supported` field in `zikaron/core/errors.py`. Whatever `store/` needs the number for,
it must agree with that declaration rather than restate it — a test asserting the two are equal is cheaper than
discovering they are not.

**Fence:** no records, no embedding. A fake embedder that reports a width is enough.

---

## M3 — Records, versioning, receipts

Normative: `design/schema.md` §Tables, invariants 4–9; `design/architecture.md` §"Validation precedence".

`memory` row lifecycle; monotonic `version` on every mutation including tier flips and `superseded_by` writes;
soft retire; supersession edges with the terminal-component case; `read_receipt` mint and spend on the
`(session_id, client_kind, memory_uuid, version)` key; version-before-receipt ordering in both ladders.

**Invariants:** 4–9, **and 10** — every `event` row commits in the same transaction as the mutation it
describes. Invariant 10 is **cross-cutting**: it is first testable here, and M4, M6 and M7 each add write
paths that must re-assert it, so each of those milestones repeats the check for its own verbs rather than
assuming this one covered them. A rolled-back mutation that left an event behind makes every D30 signal
carry an unquantifiable error term, which is why it is an invariant and not a convention.
**Done when:** each has a test; a version bump provably revokes other clients' receipts but
not the writer's; retired-vs-superseded are distinguishable and no query assumes `active=0 ⇒ superseded_by NOT
NULL`; a consolidator receipt does **not** license a `kind='mcp'` amend.

**Fence:** fake embedder, no chunking yet — rows only.

**Settle before building, carried from M1:** `inactive_row`'s payload is `{uuid, state}` and the design states
no value set for `state`, while §"MCP tool surface" gives the row-state vocabulary as
`live | superseded | retired`. An `inactive_row` cannot be `live`, so the intended subset is presumably
`superseded | retired` — but two implementations can currently disagree, and closing it to all three would be
wrong. Decide the subset in `architecture.md` §Errors, then define the row-state enum here and have
`ERROR_SPECS` reference the subset of it. M1's payload guard already fails the moment the design states a set,
so this cannot be forgotten, only deferred.

---

## M4 — Indexing

Normative: `design/indexing.md` in full; `design/schema.md` invariant 2.

Paragraph-greedy chunking to `chunk_max_tokens`, no overlap, gist prepended to every chunk, hard-split only an
oversized paragraph; FTS5 sync over the whole record; `vec0` writes keyed to `chunk_id`; `token_count` and the
`truncated` canary; **atomic amend** — version bump, prose rewrite, FTS resync, chunk delete and reinsert, all
in one transaction.

**Invariants:** 2. **Done when:** a killed amend leaves no partial state (simulate by raising mid-transaction);
chunk boundaries are deterministic across runs; a short memory yields exactly one chunk; the oversized-paragraph
path sets `truncated`.

**Fence:** no retrieval. Writing the indexes only.

---

## M5 — Retrieval

Normative: `design/retrieval.md` in full; `design/schema.md` §"Retrieval eligibility", §Bounds, invariants
18–20.

Both arms; RRF at `rrf_k`; the eligibility predicate with its per-consumer filter table; `max` rollup then
memory-level dedup; supersession demotion with the labelling and precedence rules; query construction and
bounds on both arms; the depth and stop-reason instrumentation with its three terminal reasons.

**The push block's text is `core`'s, not the service's.** `architecture.md` §"Service RPC surface" says
`surface` returns ready-to-print text so the hook stays dumb, and names `retrieval.md` §"Push output format" as
the spec — so the formatter is a pure function in `core/retrieval/`, built here, and M9's service only calls it.
Leaving it to M9 would put a ranking-and-labelling rule in the transport layer, where the demotion label has no
access to the reason it exists.

**Invariants:** **18 and 20.** **19 is not this milestone's** — it constrains the set of
`consolidation_group` rows one planning pass writes, a table M5 neither reads nor writes, so it moves to **M7**
with the planner that can violate it. The 18–20 grouping here was the residual after M2 (1, 3, 11), M3 (4–10),
M4 (2) and M7 (12–17), which is bookkeeping rather than analysis. What M5 owes invariant 18 is narrower than
what M9 owes it: normalization is the service's (`architecture.md` §"Resolution is a preamble"), so M5's share
is that every `event` row the read path writes carries the label it was handed, in both the returned-rows and
the nothing-eligible cases.

**Done when:** the eligibility predicate has one implementation used by all five
consumers (a test asserts no consumer adds a filter outside the documented table); a superseded row surfaces
demoted and ordered behind its replacement; `dense_stop_reason` distinguishes exhausted from cut on a fixture
sized to each case; one memory never occupies two of five slots.

**Fence:** no write verbs, no consolidation. Read path only. The read path's *internal-query* half
(`retrieval.md` §"Two kinds of query") is in scope and its consumers are not: M5 builds the query construction
and the composable retrieval core that dedup, anchoring and orphan edges will call, and calls none of them.

---

## M6 — Write path and dedup

Normative: `design/architecture.md` §"MCP tool surface", §"Validation precedence"; `design/schema.md` §Bounds.

`remember` / `amend` / `retire` core logic; D15's dedup search-then-hand-back with `dedup_max` and
`dedup_threshold`; `gist_max_tokens` as the one bound that rejects an agent write; the conflict payload that
returns the current record and mints a receipt.

**Done when:** a dedup hand-back returns candidates without blocking the write; a conflict returns the full
record and its receipt in one round trip; every rejection path emits the events the signals require and no
others.

**Fence:** no consolidation verbs.

---

## M7 — Consolidation

**Shipped and reviewed to `APPROVED`** (`reviews/m7-consolidation-review.md`), as
`zikaron/core/consolidation/`: `context`, `runs`, `groups`, `rowstate`, `grouping`, `planning`,
`payload`, `candidates`, `serving`, `authorization`, `verbs`. Ten items the design left to be inferred
were settled in `design/` before coding rather than only in code — group order, an anchored group's
absent cohesion pass, the anchor scan versus a rank-1 gate, the gist join, `n_gists_used = 0`, absorb
distinctness, `promote` in-place's event size fields, `remaining_groups`, the `pending`-group answer,
and invariant 14's `run_id` carve-out. `shard_count` was **not** found redundant (see the standing note
below): the payload has to carry `of` after a restart, and recomputing it would mean replanning a group
whose membership is frozen.

Normative: `design/consolidation.md` in full; `design/architecture.md` §"Consolidation lifecycle",
§"Consolidator tool surface"; `design/schema.md` invariants 12–17 and 19.

Anchor-by-retrieval, mutual top-K with the cosine floor, the complete-linkage cohesion pass, deterministic
sharding; the run and group state machine with every transition's named cause; leases with `(session_id, pid)`
ownership — expiry-only implicit takeover through `next_group`, plus unconditional explicit takeover through
`plan_groups`; the four verbs; serve-time vacating; the never-lose closure property.

**Invariants:** 12–17, **and 19** — shard identity, moved here from M5 because the planner is the only thing
that writes `consolidation_group.shard_index`/`shard_count` and so the only thing that can violate the
set-level condition; M5 neither reads nor writes that table. **Done when:** each has a test; the A~B/B~C/A≁C
chain case is explicitly tested and does
**not** over-merge; group ordering is deterministic across runs; a run abandoned mid-way loses no journal row; a
second worker in the same session with a different pid gets `{busy: true}` **from `next_group`**,
while an explicit `plan_groups` takes the run over and records it `taken_over`.

**Fence:** this is the largest milestone. If it needs splitting, split at the state machine — grouping first,
then the verbs — but keep the invariant tests with whichever half owns them.

---

## M8 — The six signals, as SQL

Normative: `design/schema.md` §"D30's six signals, as queries", §"`signal_horizon_days`";
`design/write-policy.md` §3.

Each signal as executable, tested SQL. The horizon deadline semantics with the `pending` class; the dedup
four-state machine with early close on `A ∧ R`; the `(session_id, memory_uuid)` pair unit; linked-session
restriction and link coverage.

**Done when:** each signal runs against a fixture whose expected value is computed by hand in the test; a
follow-up after the deadline provably does **not** change a matured classification; a rate can never exceed 1.

**Fence:** no reporting UI. SQL plus tests.

---

## M9 — Service

Normative: `design/architecture.md` §RPC, §"Resolution is a preamble", §Lifecycle, §"Service RPC surface".

asyncio UDS server; newline-delimited JSON-RPC 2.0; the resolution preamble including required `pid`; the
two-rung label ladder and derived `label_source`; `health()` with store identity; idle self-stop with in-flight
protection and inode-drift self-stop (M11's own round-3 review added this second exit condition after
`zikaron-hook`'s own identity check was found unable to detect a same-path store replacement on its own);
socket cleanup; the log.

**Done when:** integration tests cover start-if-absent under two racing clients, the connect-as-server-exits
race with one client retry, a stale socket file, a foreign-store handshake being refused, and a `memory.db`
deleted and recreated at the identical path while the service still holds the old one open causing the
service to self-stop within one idle-poll cycle.

---

## M10 — MCP client

Five primary tools, four consolidator tools, gated to separate agent configs. Thin: translate, call, return.

**The consolidator client calls `plan_groups`**, with its own `(session_id, pid)`, **lazily — immediately
before the first `next_group` it forwards, never when the client starts, and at most once *successfully* per
process** — and a **successful** response is a
prerequisite of that serve reaching the service (`architecture.md` §"Consolidation lifecycle"). That call *is*
the takeover a human retry performs, and without it the takeover path is unreachable, since a fresh
consolidator's first tool call is `next_group` and that refuses a live foreign run. Lazily, because the MCP
handshake is eager and a startup-wired call would take the consolidation lock before the model had been asked
anything — a spawn that then does nothing would displace a live worker for nothing. One boolean in a per-spawn
process is the whole mechanism. Both premises are **measured**, not assumed — one client process per spawn,
and an eager handshake preceding the first tool call: `research/kiro-mcp-lifecycle-probe.md`.

**Done when:** tool descriptions carry the mechanics the write policy deliberately omits (version precondition,
dedup payload, retire semantics); a consolidator config provably cannot reach `search` or `fetch`; the client
provably makes **no** service call until the model calls a tool, so a spawn that does nothing takes no lock;
the first `next_group` provably completes a successful `plan_groups` before any serve reaches the service, at
most **once successfully** per process; and the three-state machine is tested at its awkward transition — a
first `plan_groups` answering `store_busy` leaves the client `unplanned` so the retry plans and serves, with no
`next_group` having reached the service in between and exactly one takeover committed.

---

## M11 — Hook client

Normative: `design/architecture.md` §"Degraded modes", §"Subagent sessions"; `design/write-policy.md`.

`agentSpawn`: print the policy — unconditionally, since holding a string constant cannot itself fail — and
best-effort spawn a detached warm helper; a failure to spawn it changes nothing about the policy print, which
always happens either way. `userPromptSubmit`: subagent
suppression by comparing payload `session_id` against `KIRO_SESSION_ID`, then RPC, then — on any failure —
one line appended to its own `hook.log` naming the failure, via a direct `open`/`write`, **not**
`import logging` — `logging` costs ~15 ms of interpreter startup on this machine, measured against the same
argument that keeps this client stdlib-thin, and a process writing one line per invocation has no log
lifecycle for it to manage — **and** a short, model-facing relay instruction printed to stdout, naming the
same failure and pointing at `hook.log` for the exact detail. No fallback query, no direct store access under
any circumstance. Always exit 0, never stderr — a live spike against a real kiro session (`design/
architecture.md` §"Degraded modes") measured that a non-zero exit suppresses the confirmed-working stdout
channel entirely and that stderr does not visibly surface on this build, which is why the relay instruction
rides stdout on exit 0 rather than either of those. Internal deadline well under `timeout_ms`.

**Done when:** a test asserts stdlib-only imports **and specifically that `logging` is not among them**; every
failure mode exits 0, writes nothing to stderr, and touches no store of any kind — stdout carries a
model-facing relay instruction rather than staying empty, per the measured result in `architecture.md`
§"Degraded modes"; a subagent payload produces no output at all (not even a relay instruction — it is not a
failure); each of the failure kinds named in `architecture.md` §"Degraded modes" (transport, `bad_config`,
`reindexing`, `store_busy`, an identity mismatch) is exercised with the service down or unhealthy and produces
exactly one `hook.log` line naming it, with no read attempted, alongside the stdout relay.

---

## M12 — Distribution

Normative: `design/architecture.md` §"Distribution artefacts", §"Two hook formats", §"The consolidator's
model is a shipped config field", §"The install contract"; `design/consolidation.md` §"Consolidator identity
and model"; `design/write-policy.md`.

Six shipped artefacts and one program. `[project.scripts]` gives `zikaron-hook` and `zikaron-mcp` console
entry points, because a hook `command` and an `mcpServers` command need one absolute path whose shebang pins
the interpreter Zikaron is installed into — the same interpreter start-if-absent will spawn the service with.
*(M30 added a third, `zikaron`, for the commands a person types. It is named in no config file, which is
why this paragraph's argument does not reach it: `design/distribution.md` §"The front door".)*
`.kiro/agents/zikaron-consolidator.json` carries the explicit `model`, the four consolidation tools and
nothing else, all pre-approved, and no `hooks`. `.kiro/skills/zikaron-consolidate/SKILL.md` is D10's trigger,
and it is also the only place a user is told that re-invoking it **takes over** a stuck run. The `hooks` and
`mcpServers` entries ship in both formats the harness accepts, with `timeout_ms` and `max_output_size` stated
rather than inherited. D30's policy text stays a constant with an optional `.zikaron/write-policy.md`
override. `python -m zikaron.install` writes all of it, validates the model id against
`kiro-cli chat --list-models -f json` — measured: `kiro-cli agent validate` does **not** check model ids —
and merges into an existing agent config only after backing it up.

**Done when:** a clean install on a fresh directory produces a working push, pull, write and consolidation
run, driven through the **real shipped commands** rather than in-process equivalents: the installed
`zikaron-hook` as a subprocess for both triggers, and the installed `zikaron-mcp` as a stdio subprocess for
both modes — **and** an end-to-end takeover: hold a run from one worker, invoke the skill's own path again
through a real consolidator client, and observe the first run closed `taken_over` while the second serves the
replanned groups. A drift guard reads the consolidator config's `model` against the design table rather than
against a second copy of it, and another asserts the shipped entries' `max_output_size` bounds both the write
policy's real byte length and a worst-case five-row push block. No test leaves a service process behind.

**Scope fence:** the harness's own reading of these files is not testable from here — kiro is not driven by
the suite. Everything installed is verified by exercising the same commands kiro would exercise, and the one
claim that needs a live session (that kiro loads the config and fires the hooks) is the dogfooding
checkpoint, not a test.

---

## M13 — Claude Code support: the design delta

Normative to **write**: `design/harness.md` (new). Normative to **amend**: `design/overview.md` (D32, and a
new D34); `design/architecture.md` §"Both clients resolve the same label", §"Subagent sessions",
§"Two hook formats", §"The consolidator's model is a shipped config field", §"The install contract";
`design/schema.md` §"Linked sessions". **No schema change, no new RPC method and no migration** — an earlier
draft of this brief required all three, and the measurement in the model paragraph below deleted them along
with the milestone that was going to build them. Evidence: `research/claude-code-harness-probe.md` (measured) and
`research/claude-code-harness-contract.md` (documentation reading, weaker).

**One codebase, two harnesses — harness differences are data, not code paths.** D34 states the rule and the
table: for each harness, its marker variable, its session variable, its trigger names, **its output channel
per event**, its injection budget, and where its artefacts live. Detection is the marker (`CLAUDECODE` ⇒
Claude Code, else kiro — measured present in both hook processes and both MCP server starts, probe §1) and nothing
cleverer; the residual is nesting — a session of one harness launched from a shell inside the other inherits
a stale session variable — and it is **accepted as a known limit that link coverage cannot detect.**
*(**Superseded by the artifact this brief produced**, 2026-08-16: `design/harness.md` §"The nesting limit"
is normative. It corrects this paragraph's symmetry — the Claude-Code-inner direction is measured **safe**,
probe §1 — and scopes the tripwire below, which as stated here shares the kiro subagent-suppression
predicate and would fire on every subagent turn. M14's done-when carries the corrected, binding text.)* An
earlier draft of this brief claimed the shortfall would surface it; that is wrong, and wrong in the main
case: both clients read the environment by construction, so both read the *same* stale variable, they
**agree**, coverage reads ~1.0, and the nested session's pushes, writes and searches are silently attributed
to a different, live session's instruments. Agreement-by-construction is exactly what prevents the shortfall.
One cheap tripwire is therefore specified instead: the hook alone holds both the payload's `session_id` and
the resolved environment value, so it writes **one `hook.log` line when they diverge** — no RPC, no
behaviour change, and one client's worth of evidence that a nested session is contaminating another's
numbers. The seam is the only new module; everything downstream of it stays single-implementation.

What the probe settled, each item changing a settled statement rather than adding a new one:

- **The session-label ladder ports as a rename.** `CLAUDE_CODE_SESSION_ID` is exported into every process
  Claude Code spawns — both hooks, the MCP stdio server, and a subagent's subprocesses — and equals the hook
  payload's `session_id`. §"Both clients resolve the same label" holds verbatim with one more variable name in
  it. Linked sessions, link coverage, both cross-client D30 signals and the per-session recall instrument all
  survive. `CLAUDE_PID` is **not** overridden for children and must never be read.
- **D32 splits, and only one half ports.** Subagent frontmatter `tools:` genuinely restricts MCP tools, so the
  consolidator still gets the four verbs and **no `search` or `fetch`** — the half that carries D7's
  enforcement is mechanical here as it was under kiro. The other half is not reproducible: a server must be
  registered session-wide to be reachable by any subagent, `permissions.deny` is global and unregisters the
  tool for the subagent too, and per-subagent MCP registration does not exist. So "the primary agent cannot
  fire the expensive path on a whim" becomes **prompt-only** under Claude Code. D32's row must say so — and
  must state the exposure at its true size, which an earlier draft of this brief understated as "a wasted
  expensive call". It is larger: the primary agent holds the four verbs *and* `search` and `fetch`, and
  because ownership is `(session_id, pid)` over a **shared** server process it presents the same pair a real
  consolidator in that session would, so it triggers the lazy `plan_groups` or inherits a live lease and is
  served groups **as the owner**. The honest consequence is therefore *an unauthorized consolidation
  performed by a model with broad retrieval in hand* — wasted tokens, and possibly a poorly-judged merge
  written to the long-term tier, which is the "manufactures a false record" failure `consolidation.md`
  names. Never-lose, the receipts, row-level completion and the journal are untouched; long-term **content**
  is not. Under kiro this was mechanically impossible.
- **The push-suppression rule is inert here rather than ported.** `UserPromptSubmit` does not fire for
  subagents at all, so the door D32 guards is closed by the harness. The rule stays in the code for kiro and
  is documented as a no-op under Claude Code.
- **The write policy reaches subagents, precisely — through the *other* output channel.** `SessionStart`
  fires once, so a subagent would otherwise inherit Zikaron's tools having never seen D30's policy.
  `SubagentStart` carries `agent_type`, so the policy can be injected for every subagent **except
  `zikaron-consolidator`** — the exact rule §"Subagent sessions" wanted and could not express under kiro,
  where the payload carried no agent identity. **The mechanism is not the one the rest of this design uses,
  and an earlier draft of this brief asserted it without measuring.** Plain exit-0 stdout from a
  `SubagentStart` hook reaches **nobody** — not the subagent, not the parent (probe §7b). The policy arrives
  only via `{"hookSpecificOutput":{"hookEventName":"SubagentStart","additionalContext":…}}`, which the
  subagent then quotes verbatim while the parent still cannot see it — the isolation this delivery wants. So
  **this harness has two output channels and they are not interchangeable per event**, which is a normative
  fact for the harness table and a change `hook/main.py` cannot avoid, since it writes plain stdout for
  everything today. Whether `additionalContext` shares the 10,000 cap is **unmeasured**.
- **The injection budget is one shared conservative bound of 10,000 — and the unit is *characters*.**
  Bisected on ASCII: 9,503 arrives intact, 10,502 does not. The unit was then pinned separately, because
  the ASCII bisection could not distinguish bytes from characters and this corpus has been burned by exactly
  that conflation: 9,016 characters of `漢` — **27,016 bytes** — arrived whole (probe §7a). Claude Code has
  no `max_output_size` field, so 65536 has no analogue and cannot be raised. Overrun is **loud** — an
  explicit notice, a 2 KB preview and a path to the full text — strictly better than kiro's silent
  truncation, but the preview is small enough that the bound does the real work and the file is a backstop.
  The margin protecting open question 11 narrows 6.5×, which is what promotes it out of "deferred" — and the
  bound `gist` needs is a **character** bound, since it is *tokens* that bound neither characters nor bytes.
- **Consolidation ownership loses its discriminator, and the limit is accepted rather than repaired.** Claude
  Code runs **one or more** MCP server processes per session — **two were observed in one probe session**,
  with the second serving the call, and why two start or whether either restarts mid-session is **unmeasured**
  (probe §4). No process is spawned per subagent, so `(session_id, pid)` cannot tell two consolidators in one
  session apart. Two consequences, and the second is the one an earlier draft of this brief omitted by
  flattening "two observed" into "one per session":
  - `_PlanBridge`'s "at most one successful `plan_groups` per client process" becomes per session, so two
    consolidators launched from one session are served the same run rather than told busy.
  - The guard is **per process**, so a second or restarted consolidator-server process gets a **fresh** one,
    and its first forwarded `next_group` lazily fires `plan_groups` — **a spurious takeover of the session's
    own live run with no human invocation behind it.** This is precisely the residual open question 10 left
    open under kiro, now with measured evidence that multiple processes do occur.
  **Operator decision: accept both.** The lease still lapses, so crash recovery works, and the cost is
  bounded: a spurious self-takeover costs one worker's in-flight reasoning and a replan, never a journal row
  — never-lose and row-level completion hold. Cross-session mutual exclusion, the case the lease was built
  for, is untouched. Recorded as a stated limitation, with a run-token design named and *not* built. One
  cheap probe would tighten it: watch whether the second process ever serves calls after the first has.

**The consolidator's model becomes an alias plus a measurement plus a protocol — and it needs all three.**
Claude Code offers no `--list-models` analogue (traceable only to the documentation reading,
`contract` §9, **not** to the probe), so the shipped value is the `sonnet` alias. That alias is a **moving
target**, which is the same failure D29's no-silent-fallback rule exists to prevent — one vendor upgrade
makes two runs incomparable while both look healthy.

**Measured, and it removes the problem instead of managing it: Claude Code refuses an unknown model id
loudly.** A subagent whose frontmatter named `claude-not-a-real-model-xyz` was terminated **before any turn
executed**, with `[claude-code:unrecognized_model]` and an explicit error (probe §7d). That is the exact
opposite of kiro, whose documented behaviour is to fall back to its default — and kiro's fallback is the
*sole* reason the install-time `--list-models` check exists at all. **So under Claude Code the harness itself
enforces no-silent-fallback, at spawn, and no install-time validation is needed.**

**So the shipped default is the `sonnet` alias, and experiments pin.** Two drafts of this brief got this
wrong in opposite directions and the correction is worth keeping, because the mistake was reading a
constraint into the design that is not there. `architecture.md` requires the field to be **present
explicitly** and to be **an id the harness accepts** — an alias satisfies both, so "no silent inheritance"
holds (the field is written, not omitted) and "no silent fallback" holds (the harness serves exactly what
was asked for). The rule the second draft enforced — *the value must be stable over time* — is nowhere in
the design; it was inferred from D29's comparability goal and then treated as binding.

The division of labour that follows:

- **The shipped default is an alias**, because a pinned default **rots**: an install a year from now would
  ship last year's model, and once that id is retired the consolidator fails at spawn — breaking the
  product, which is worse than blurring an experiment. Aliases are measured to work in subagent frontmatter.
- **An experiment pins.** The A/B `consolidation.md` calls for sets the model deliberately on each arm, so a
  moving default never interferes with it: during the comparison the value is concrete by construction.
- **What the alias costs is narrow and stated**: you cannot say retrospectively which concrete model ran a
  past consolidation. That bites only when comparing runs across a vendor upgrade — which is exactly when
  you would have pinned. If a specific past run's model is ever wanted, the harness's own subagent transcript
  still records it on disk (probe §7c); it simply is not copied into the store, and the store needs no column
  to make that true.

**Neither arrangement needs install-time validation under Claude Code**, because §7d's spawn-time refusal
does that job — which is the finding that deleted a per-run recording path, a new RPC method, a schema
column, a version bump and an entire migration milestone from an earlier draft of this plan.

**Done when:** `design/harness.md` and every amendment above converge through the `self-review` skill; every
normative claim is traceable to a numbered section of the probe note or explicitly marked unmeasured; D32's
and D34's rows carry the weakened guarantee in their own text rather than only here; the consolidator's
`model` field states an alias as the shipped default with pinning named as the experiment's job, and
§"The consolidator's model is a shipped config field" says which of its rules an alias does and does not
satisfy rather than leaving it inferable; and FINDINGS' refuted migration-note claims are withdrawn **in place** per the
house rule rather than deleted.

**Scope fence:** no code. D10 stays manually invoked and `PreCompact` stays untouched — changing the
consolidation trigger and the harness at once would make the next consolidation result uninterpretable, and
that result is the phase's first priority. Open question 2 (fusion) is not opened.

---

## M14 — The harness seam, both clients, and the gist character bound

Normative: `design/harness.md`; `design/schema.md` §Bounds; `design/architecture.md` §"Degraded modes",
§"Subagent sessions".

`zikaron/harness/` answers four questions for both thin clients — which harness spawned me, what is my session
id, what internal event is this trigger name, what is my injection budget — and **nothing else**. It is
stdlib-only and import-cheap, and that is a measured constraint rather than a style preference:
`hook/envelope.py` records that importing `zikaron.core.events` costs 28 ms against a ~48 ms whole-process
hook floor, which is why that module keeps its own guarded copy of the envelope rather than importing one. A
seam that pulls in anything heavier silently triples the per-turn tax on the push path.

Trigger names normalize many-to-two: `agentSpawn`/`SessionStart` ⇒ spawn, `userPromptSubmit`/`UserPromptSubmit`
⇒ prompt, plus one Claude-Code-only arrival — `SubagentStart` ⇒ the policy-only path with its `agent_type`
exclusion. `SubagentStop` is **not** in this vocabulary: the draft that put it here existed to record the
consolidator's model, and M13's measurement (the harness refuses an unknown id at spawn, so the id can simply be trusted) deleted that whole path along with the RPC
method and the schema change behind it. The hook
therefore still has **no write path** — which is worth stating, because the `event` DDL's own comment
("pushes come from 'hook', writes from 'mcp'") stays true only as long as that holds. **The seam also owns
which output channel an event uses**, because they are not interchangeable: `SessionStart` and
`UserPromptSubmit` take plain exit-0 stdout, `SubagentStart` takes only
`hookSpecificOutput.additionalContext` (probe §7b). `main.py` writes stdout unconditionally today.

The **policy-only path is exactly that**, and it is worth saying so rather than leaving it to be guessed: it
does **not** spawn the warm helper — the session's own `SessionStart` already did, and a second spawn per
subagent would be pure cost — and it **does** honour the `.zikaron/write-policy.md` override through the same
best-effort reader, so an operator experimenting with the policy text sees it in both places. Kiro's array format
already accepts `SessionStart` as an alias for `agentSpawn`, so this is one vocabulary with synonyms, not two
languages. The prompt field is `prompt` under both harnesses and needs no change at all. Session resolution is
the marker-then-variable rule, with the reserved `zk-` namespace check applied to **whichever** variable wins,
so a harness cannot claim a service-minted label under either name.

**The gist bound lands here**, not in a later milestone, and it is a **character** bound: open question 11's
defect is that `gist_max_tokens` bounds tokens while a single `[UNK]` can be 4,000 characters, and the budget
it overflows just narrowed from 65,536 to 10,000 — measured to be counted in characters, not bytes
(probe §7a), which is the unit the bound must therefore be stated and asserted in.

**A character bound closes the question for *both* harnesses, and the derivation belongs in writing rather
than in the author's head.** *(Superseded during the build: the unit tightened to UTF-16 code units, and the
byte ceiling to ×3 per unit rather than ×4 per character — see the done-when annotation below and
`harness.md` §"Injection budgets". The paragraph stands as written, since the reasoning is right and only
the unit was wrong.)* Kiro's `max_output_size` counts **bytes**, so a character bound only helps there
if characters bound bytes — and they do: UTF-8 encodes any character in **at most 4 bytes**, so a five-row
block fitting 10,000 characters is at most ~40,000 bytes, comfortably inside the shipped 65,536. That ×4 is a
real ceiling from the encoding, and it is worth distinguishing in writing from the ×4 this corpus already
burned itself on — the invented "four bytes per token" factor in an earlier `tests/test_install_limits.py`,
which was not a ceiling at all but a guess, and which the review caught asserting the opposite of the truth.
Same number, entirely different standing.

**Done when:** the stdlib-only import test covers the new module and still names `logging` explicitly; a drift
guard reads the harness table in code against the design table rather than a second copy of it, in the shape
`tests/design_tables.py` already uses; both clients resolve an identical label under each harness's own
variable and both fall to `minted` when neither is present; the suppression rule is exercised under both
harnesses and is asserted inert under Claude Code; the `SubagentStart` path emits the policy **on the
`additionalContext` channel** for an ordinary `agent_type` and nothing at all for `zikaron-consolidator`; the
gist character bound is asserted at the write path, and a worst-case five-row push block is
asserted to fit 10,000 characters **and, at 3 bytes per UTF-16 code unit, to fit the shipped kiro
`max_output_size`** — so M12's byte assertion becomes provable rather than accidental. *(This clause
said "at 4 bytes per character" when the brief was written. Both halves tightened during the build:
the unit is UTF-16 code units, because the experiment that pinned the budget to characters used
Basic-Multilingual-Plane text and so could not separate code points from UTF-16 units; and the byte
ceiling is 3 per unit rather than 4 per character, since a 3-byte BMP character is one unit while a
4-byte astral character is two. The criterion is strictly stronger, not weaker.)* And the nesting
tripwire writes exactly one `session_env_mismatch` line to `hook.log` when payload and environment diverge
**and the detected harness is Claude Code**, while a kiro subagent turn — the same divergence, routinely —
writes **nothing**, since sharing the suppression rule's predicate unscoped would log on every subagent turn
and drown the signal.

**Scope fence:** no installer changes. The two kiro hook formats stay exactly as they are — dual support is
the decision, so the "code to delete" the migration note anticipated is not deleted.

---

## M15 — The installer adapter

Normative: `design/harness.md`; `design/architecture.md` §"The install contract", §"Distribution artefacts".

`main.py`'s flow, preflight order, collision policy and backup discipline stay as M12 built them. What varies
is serialization and merge, behind one `HarnessTarget` interface with two implementations. Kiro writes what it
writes today. Claude Code writes four artefacts — two JSON, two YAML-frontmatter Markdown: hook entries merged into
**`.claude/settings.local.json`** (decision (a) below), two servers in `.mcp.json`, the consolidator as `.claude/agents/zikaron-consolidator.md`
with YAML frontmatter and the prompt as its body, and the skill at `.claude/skills/zikaron-consolidate/SKILL.md`.
The shipped prose stays **one constant per artefact** with a harness-specific invocation snippet substituted —
the skill's spawn instruction is the only text that genuinely differs — asserted as a property rather than
duplicated, the way `tests/test_install_assets.py` already asserts the three shared prohibitions.

**Two decisions this brief makes rather than leaving to the implementer.** (a) The hook entries go in
**`.claude/settings.local.json`, not `settings.json`** — the installer writes absolute venv paths, which are
machine-local by construction for exactly the reason the install contract's console-script rule gives, and
`settings.json` is the shared, checked-in layer. Writing machine-local paths into a file the user commits
would break every other clone of the repository. (b) `.mcp.json` servers are **project-scoped and require
per-user approval before they load** *(documented only, unmeasured — `contract` §"Per-server pre-approval";
M16's end-to-end run verifies it implicitly, since no tool loads until approval)*, so a fresh install can
silently have no Zikaron tools at all until the
user approves them. The installer states the approval step in its output, the same way M12's already states
the `subagent`-tool requirement under kiro rather than editing the user's permissions for them.

New flag `--harness {auto,kiro,claude-code}`. Under Claude Code the model check is dropped in favour of M13's
per-run measurement, and the installer **reports the primary agent's exposure to the four consolidation
verbs** rather than letting the weaker guarantee pass silently — the same reflex M12 applied to the array
format's inherited `max_output_size`.

Folded in here because it is installer-shaped and already outstanding: **the installer has no notion of *same
install, older version*.** It asks only whether a shipped file names a *different* interpreter, so upgrading
Zikaron and re-running silently keeps a stale consolidator prompt unless `--force` is passed. The fix is to
compare shipped content.

**Done when:** a clean install on a fresh directory, for **each** harness, produces the artefacts that harness
reads, driven through the real shipped commands; a regression guard asserts the kiro artefacts are unchanged
from what M12 shipped; each Claude Code artefact parses in its own format (JSON, JSON, YAML frontmatter +
body, YAML frontmatter + body); re-running an install after a content change is detected and reported without
`--force`; the collision and backup behaviours are exercised identically against both targets, and
refuse-on-difference against each target's own predicate (`architecture.md` §"The install contract");
and the Claude Code install reports both the `.mcp.json` approval step and the primary agent's
exposure to the four consolidation verbs.

**Settled by the operator before any code, because each changes the shape of the work** *(added during
the build)*: (i) `--agent` is **kiro-only** and refused elsewhere, with the print-a-fragment path promoted
to an explicit `--print-only` on both harnesses rather than remaining an accident of omitting `--agent`;
(ii) `--harness auto` **refuses when there is no positive evidence** rather than inheriting
`harness.detect`'s kiro fallback — that fallback is right for the *hook*, where kiro exports no marker, and
wrong for an installer, where it would write kiro artefacts into a Claude Code project and exit 0;
(iii) the consolidator's model default becomes a **`HarnessSpec` field** with a drift-guard row, since it
is a *value* and only shapes belong in the adapter; (iv) **the shipped prose has more than one substitution
point** — this brief's "the skill's spawn instruction is the only text that genuinely differs" is wrong.

**Four things the build found that this brief did not anticipate.**
- **A Claude Code install writes *three* hook entries, not two.** M14 built the `SubagentStart` →
  write-policy path; registering only kiro's two triggers leaves it dead with nothing failing.
- **`timeout` is seconds and the `UserPromptSubmit` default is 30 s, not 600.** Measured
  (`research/claude-code-installer-probe.md` §2–3). Kiro ships `timeout_ms: 10000`; copying that integer
  into a seconds field installs a **10,000-second** budget. `hook/limits.py` now holds one canonical
  `HOOK_TIMEOUT_SECONDS` and each format converts at its own edge, so no constant anywhere carries the
  number that makes the mistake possible.
- **The consolidator's grant is a whole-server wildcard**, `mcp__zikaron-consolidator`, measured to
  exclude the primary server's tools (§7). Safer than four explicit names, because an unrecognised name
  in frontmatter refuses the spawn outright.
- **Two merge defects, both found by re-reading the new code against rules this corpus already had,
  and neither by a failing test.** The first version of the settings merge assigned each trigger key
  wholesale, which would have **deleted a user's own `SessionStart` hook** — and refused the install
  first, on the grounds that it "differed". It now replaces only Zikaron's own group, matched by
  command *basename* so another install's hook is still recognised. The second was treating a
  wrong-shaped `hooks` or `enabledMcpjsonServers` value as absent and writing over it, which is
  precisely the "defensive filtering on a write path is data loss with a reassuring shape" rule
  `writer.py` already states for kiro. Both are worth recording because the tests were green
  throughout: the new-code tests asserted what the new code did.
- **Content comparison is a *trade*, not a strict improvement, and the brief did not say so.** It fixes
  the upgrade case it was folded in for, and it reverses M12's deliberate rule that an operator's edit to
  a shipped file survives a re-run: content is the only evidence available, and "an older Zikaron wrote
  this" and "a human edited this" are indistinguishable by it. Decided toward refreshing — a stale prompt
  is silent, routine and misleading, while a clobbered edit is loud, backed up first, and reported —
  with the residual recorded: `.bak` is first-wins, so a *second* hand edit is not preserved.

**What review round 1 changed** *(`reviews/m15-installer-adapter-review.md`; two blockers, ten
improvements, three nitpicks)*. Recorded because three of them are the *same* defect class arriving in
three places, which is the useful thing to carry forward rather than the individual fixes.
- **Two blockers, both "the new code did not hold itself to a rule the old code documents two functions
  away."** The Claude planners skipped the backup-path preflight `plan_kiro_merge` runs — so a blocked
  `.bak` refused the install *after* four writes, breaking `_install`'s own "nothing has been written
  when one is raised". And they silently dropped malformed user data, which had been independently
  fixed hours earlier by re-reading against `writer.py`'s own `TestShapesThatWouldBeSilentlyDropped`;
  two readers finding one defect from opposite directions is worth noting about the rule, not the bug.
- **`--force` replaced a shipped file with no backup at all.** The content-comparison trade above
  rests on "nothing is replaced without `<name>.bak` existing first", and that sentence was false on
  the one path where it matters most — `--force` is the flag the merge-conflict refusals *instruct*
  users to pass, so it arrives alongside an unrelated conflict rather than only when someone means
  "discard my edits".
- **`enabledMcpjsonServers` is not `permissions.allow`.** The install conflated "does the server
  load" with "is each call approved", so the default Claude Code install left every
  `zikaron_memory_remember` behind a prompt — the per-write friction the design calls worse than not asking.
  Now both are written, with the consolidator's server allowed **unconditionally**: a subagent has
  nobody to answer a prompt, which is the same argument kiro's `allowedTools` already makes.
- **Harness *values* were re-spelled outside the seam** — both kiro trigger names, all three Claude
  trigger names, and the marker variable — with no guard tying them back. Exactly intent 1's own
  defect class, in the milestone whose subject is the seam. All now derived from `HarnessSpec`.
- **`--model` was interpolated into YAML frontmatter unvalidated**, so `--model "a: b"` silently
  changed what the agent file *means*. Now shape-checked.
- **The "byte-for-byte" kiro guard compared parsed dicts**, so a change to the indent or the trailing
  newline would have shipped different bytes to every install and passed. The fixture now carries the
  exact serialized string.
- **Rejected, with the reason:** that the shipped frontmatter `tools:` block-list form was unmeasured.
  It is what the probe ran (`spikes/claude-code-installer/zk-gated.md`); the *note* paraphrased it
  inline and misled the reviewer. The note now quotes the fixture — the lesson is about paraphrasing
  evidence, and it is the second time in this milestone that a research note's prose diverged from
  what was executed.

**What review round 2 changed, and the one finding worth carrying past this milestone.** Thirteen of
round 1's fifteen items verified as resolved; two rejections upheld (`--print-only` keeping the
missing-commands refusal hard, and the block-form frontmatter, confirmed from the fixture). What
round 2 caught:
- **A blocker that is this corpus's own lesson, committed while fixing a review finding.** Round 1's
  `--model` fix landed as a *docstring* over an unchanged method body: the regex constant was
  compiled and never referenced, the docstring asserted a refusal, and the body was still
  `del model`. **The gate stayed green** — neither `ruff` nor `mypy --strict` flags an unused
  module-level `Final`, and no test exercised it — so the artefact affirmatively documented a guard
  that did not exist, which is worse than the state before the fix. M14's retrospective named
  exactly this shape ("the gate was green while something material was wrong three separate times");
  the practice that catches it is the one M14 also named: **watch the guard fail**. Every
  round-1 fix now has a test that would fail if the fix were reverted
  (`TestTheFixesFromReviewRoundOneAreWatchedFailing`), which is where the remaining round-2 items
  went.
- **Notes that asserted the opposite of the file.** A `--no-trust-tools` re-run over a previously
  trusting install printed "was **not** written" about grants still sitting in the file, since the
  merge never removes one. Both notes are now conditioned on genuine absence, the way
  `plan_kiro_merge` already conditioned its equivalent.
- **`--model ""` silently became the harness default**, because the value was selected with `or`
  rather than `is None`. Found by the test written for the *shape* check rather than by the check
  itself, which never saw the value.

**Scope fence:** **do not reach for `permissions.deny` to restore the primary agent's tool gating.** It is
the obvious move and it is measured to fail destructively: deny is global and *unregisters* the tool, so the
consolidator subagent whose frontmatter names it is then refused at spawn with "zero tools" (probe §6). The
weaker guarantee is M13's accepted decision, not a gap to be closed here. No run-token build either — also
M13's decision, restated here because this is the milestone whose author would be tempted.

---

## M16 — Dogfooding checkpoint under Claude Code

Normative: `design/harness.md`; `design/write-policy.md`; `design/schema.md` §"Linked sessions".

M12's scope fence said the harness's own reading of the installed files "is not testable from here — kiro is
not driven by the suite." **That is false for Claude Code**, measured: a headless `claude -p` run in a
throwaway project proved the hooks fire, that exit-0 stdout reaches the model, and that an MCP tool is
reachable — the full loop M12 could only defer to a dogfooding checkpoint. So this milestone adds a genuine
end-to-end test that the harness loads what we installed. It needs a live model call, so it is an **opt-in
tier outside `check.sh`**, never part of the coverage-ratcheted gate.

Then the instruments are read fresh. **The recall baseline resets at this boundary**: the pre-migration
numbers were taken under a different harness, a different model, a different injection position and a
different write-policy delivery, and they are recorded as a different-harness baseline that is **not** to be
compared against. FINDINGS' existing warning — "do not quietly compare across the boundary" — becomes the
decision rather than the caution.

**Done when:** push, pull, write and one consolidation run are observed in a real Claude Code session, against
**this repository's own seeded store or a throwaway** — see the fence; link coverage is read and is ~1.0,
confirming both clients resolved one label; the recall instrument is read and recorded as a new baseline with
the harness named beside the number; the injected block is confirmed to arrive intact and under budget; the
checkpoint consolidation runs under the model the config names rather than a substituted one — spawn refuses
an unknown id loudly, so this is observed rather than trusted; and a subagent is
observed to have actually **received** the write policy, rather than only our side being observed to emit it.

**Two observations from M15 that are this milestone's to act on or decline, recorded so they are not
re-derived.**
- **The e2e suite's external dependency is mostly incidental, and could be parameterized away.** Six
  tests need a live `kiro-cli`, but only **one** — `test_the_real_validator_does_not_check_model_ids`
  — genuinely requires the binary as the *point* of the test: it asserts the measurement the whole
  install-time model check rests on, and would fail loudly if a future kiro started rejecting unknown
  ids. The other five want a working *install*, and depend on kiro only because `_install()` calls
  `main()`, which runs the model check on the way past. **Claude Code performs no model check at
  all**, so the same install → hook → MCP → consolidation path could be exercised hermetically on
  that arm. Parameterizing the e2e tests across harnesses would give the gate a fully offline arm
  while keeping the one assertion that is genuinely about kiro's binary. Real scope; M16's call.
- **`pytest.skip` guards the wrong predicate there.** Those three tests skip when `kiro-cli` is
  *absent* — and they **failed** rather than skipped when its auth had expired, because the binary
  was present and answered with an authentication error. "Installed" and "usable" are different
  properties and only the first is checked. Whether to widen the skip is a judgement with a real
  hazard on the other side: a skip that swallows a genuinely broken harness is the silent pass this
  corpus keeps finding, so *failing* on an unusable binary may well be the right behaviour and the
  fix may be nothing more than the message saying which of the two it hit.

**Scope fence:** no cross-harness comparison of any instrument, in either direction. **And the checkpoint
consolidation does not run against `~/Memory`.** That store's next consolidation is reserved for designing and
testing the positive merge criterion on a journal grown by real work (FINDINGS priority 1) — a one-shot
experiment, since the corpus cannot be regrown, and one this checkpoint would confound twice over by running
under a changed harness *and* a changed model. A future session executing this brief literally will reach for
`~/Memory`, which `FINDINGS.md` then called the primary real-work store; that is the mistake this sentence
exists to prevent.

## M17 — The cold start loses the race it was given, and the encoder is why

Normative: `design/architecture.md` §Lifecycle and §"Filesystem security"; `design/schema.md`
§"Creating the dense index". Evidence: `FINDINGS.md` priority item 6, which carries the negative
result and most of the numbers below — one range differs, and the note under the table says so.

**The defect, observed in production twice before it was understood.** The first user message after
any gap longer than `idle_timeout` (default 30 min) loses its injected memories, silently. The store's
own logs give the whole chain, and it was only diagnosable because the idle-stop record added on
2026-08-18 exists:

```
03:34:53  service.log  stopping: reason=idle store=/home/nathan/Trading/LeibaTrader/.zikaron idle_for=1810.5s
15:57:09  service.log  a new service starts — spawned by the hook's own start-if-absent
15:57:10  hook.log     transport            ← the hook gave up roughly one second later
```

The service was never broken; it was not *ready*. `zikaron-hook` gives a freshly spawned service
`HEALTH_POLL_DEADLINE_SECONDS` — **1.2 s** — to answer `health()`, and a real cold start needs
**1177–1257 ms merely to bind its socket**, before `health()` can be answered at all. So the deadline
expires on a service that is working correctly and has simply not finished starting.

**Why the deadline is not the thing to change.** Its own comment says a cold spawn racing it and
losing "is exactly the case that must degrade (log to `hook.log`, relay on stdout) rather than make
the user wait", and `test_hook_connect_integration.py` covers that degradation against a fake service
that binds 5 s after spawn. Losing is a *specified* outcome. What is not specified is that it should
happen every morning. **Do not raise the constant to make this go away** — that converts a lost push
into a slower one for every user, and on a heavily loaded machine it would produce a longer wait
*and* still lose. The commit "Stop asserting a race the design says may be lost" (2026-08-19) already
separated the test question from the product question; this milestone is the product question.

**Why the warm helper does not already cover it.** The helper is spawned by the `SessionStart` hook,
so it protects the first message of a *session*. It does nothing when the service idles out *within*
one, which is the observed case: both failures are ~20:57 UTC a day apart — the first message after
an overnight break, which is also the message most likely to need memory. The loss is bounded and
self-healing (the service the losing attempt spawned stays up, so the next message is warm), but it
is one push per idle gap, indefinitely.

### What was already tried, measured, and reverted — read this before designing

**Attempt (2026-08-19): defer `FastEmbedEncoder.load()` to a background thread so the socket binds
first.** A `BackgroundLoadedEncoder` satisfying the sync `Encoder` protocol, started on a daemon
thread at construction, every protocol member blocking on a `threading.Event`;
`ServiceContext.assemble` split so the **open** path used it and the **create** path stayed eager.
It works in
isolation — construction returns in 0.2 ms against 1059 ms, first access blocks ~985 ms, subsequent
calls ~4 ms — and `assemble` itself drops from **~1100 ms to 245 ms** on the open path.

**It changed socket-ready latency not at all: 1224 ms deferred versus 1216 ms eager, three runs
each.** Reverted.

**The cause, and it is the trap this brief exists to keep the next session out of.**
`IndexingContext.__post_init__` (`core/indexing/writes.py:83–97`) reads `encoder.model_name` and
`encoder.dim` to validate them against the store's recorded identity, so assembly blocks on the load
whenever it was started. Reading `IndexingContext.for_store`'s *body* is what produced the wrong
conclusion — the body only stores the reference and takes its dimensions from `store.meta`; the eager
read is in `__post_init__`, one frame further in. **Verify what touches the encoder by experiment,
not by reading a constructor**: disabling the load thread entirely made the service hang, and a
`traceback.print_stack` in the accessor named the caller in one run.

The guard itself is good and must survive: *"an encoder that disagrees would write vectors labelled
with a model that did not produce them."*

### Measurements to design against, all taken 2026-08-19 on a machine at load ~6

| Quantity | Value |
|---|---|
| socket-ready, cold, open path | **1177–1257 ms** (deadline 1200 ms) — see the note below |
| `FastEmbedEncoder.load()` | **1059 ms** |
| `import zikaron.service.main` | ~360 ms — and it therefore does **not** import `fastembed` eagerly |
| `import fastembed` | **640 ms**, paid inside `load()` |
| `TextEmbedding.list_supported_models()`, marginal | **0.4 ms**, and it reports `dim=384` with no weights loaded |
| `assemble`, open path, encoder deferred | **245 ms** |
| `assemble`, create path (eager, required) | ~847 ms |
| first `embed()` once loaded | 4–7 ms |

**One number in that table is unreconciled, and it is left that way deliberately.** `FINDINGS.md`
priority item 6 records socket-ready as **1184-1235 ms** where the table says **1177-1257 ms**; the
two were captured in separate sittings and no record survives of which runs fed which, so picking
one would be inventing a provenance. Both say the same thing — a cold bind straddles the 1200 ms
deadline — and the done-when's idle-machine A/B supersedes both. Do not quote either as *the*
figure.

The arithmetic that matters: ~360 ms of imports plus ~245 ms of deferred assembly is ~600 ms, which
is comfortably inside the deadline. The remaining ~600 ms in the failed attempt was the model load
being pulled back onto the critical path by the guard.

### Four facts established after this brief was first written, which move the option set

Read out of the code rather than measured, so each costs nothing to re-check.

1. **`FastEmbedEncoder.model_name` is the string it was constructed with, not a fact read off the
   artifact.** `load` sets `ArtifactFacts.model_name=model_name` from its own argument, while `dim`
   comes from one real embedding. This is load-bearing twice below: it is why a deferred wrapper can
   answer `model_name` immediately without waiting for weights, and it is why today's guard cannot
   fire on the open path at all. **It is not an argument that dropping the guard is free** — an
   earlier revision of this brief drew that conclusion, and it holds only while `assemble` passes the
   config string to `load`, which is to say only while the programming error the guard exists to
   catch has not happened.
2. **The hook's binding constraint is the 1.2 s *connect* deadline, not its 2.0 s total.**
   `push.py`'s `_DEADLINE_SECONDS = 2.0` budgets connect *plus* the `surface` request, handing
   whatever is left to the request as a socket timeout. A service that binds at ~600 ms can
   therefore finish a background model load inside the `surface` call and still answer. Deferring
   the load does not merely move the wait — it moves it across the boundary that decides whether the
   push is delivered at all. **The corollary is a new risk to size:** the whole sequence must now fit
   2.0 s rather than the bind alone fitting 1.2 s, so the margin has to be measured end to end, not
   at the socket. The arithmetic, since a fresh session will otherwise size the margin from a guess:
   a load thread starting at assemble (~360 ms after spawn) and costing ~1059 ms completes
   ~1.42-1.56 s after spawn, so a `surface` arriving at ~700 ms on the hook's clock blocks
   ~700-900 ms *inside* the call and answers ~1.5-1.6 s into the 2.0 s budget. It fits, with roughly
   400-500 ms to spare — comfortably, but not so comfortably that the end-to-end measurement can be
   skipped.
3. **Every encoder access on the read path is already off the event loop.**
   `retrieval/reads.py::_prepare` runs `query.external_query` — all of the tokenizer work — through
   `asyncio.to_thread`, and `indexing/vectors.py` embeds through it too. A deferred encoder whose
   accessors block on a `threading.Event` blocks a worker thread there, which is exactly the
   acceptable case the invariants below name.
4. **One access is *not* off the loop, and it is the one to handle explicitly.**
   `indexing/writes.py::prepare` calls `chunking.plan_chunks` directly in a coroutine, and that
   uses `count_tokens`/`token_char_spans`. Today it is free because the model is already loaded;
   under any deferral it can block the event loop once, for whatever is left of the load. Bounded
   and terminating, so it is inside the invariant — but it must be stated, and wrapping that one
   call in `asyncio.to_thread` is the cheap remedy if the block is judged too long.

### What is actually at stake in the option choice, which is narrower than it looks

**Every option below presupposes re-landing the reverted `BackgroundLoadedEncoder` deferral.** None
of them moves socket-ready latency on its own; each is a *guard-side enabler* that decides how
`IndexingContext.__post_init__` stops dragging the load back onto the critical path. An
implementation that changes the guard and leaves the eager `FastEmbedEncoder.load` at
`context.py:150` improves nothing, and the done-when would eventually say so — but a sentence here
is cheaper than a discovered dead end.

**Three things are therefore common cost, and none of them is any option's marginal price:** the
wrapper itself; a *latched-failure channel*, because `FastEmbedEncoder.load` fails after the bind
for reasons that have nothing to do with identity — `encoder._artifact_failure`'s two `BAD_CONFIG`
artifact failures, plus download and disk failures on a cold fastembed cache — and that exception
must be caught in the thread and re-raised on access; and the *self-stop*, because the
resident-zombie state that follows a latched failure is identical under every option. What the
options actually buy or decline is only the identity handoff and one comparison in the loader.

**A latched failure must end the process, not sit in it.** `health()` never touches the encoder, so
a latched service would answer `ready=true` indefinitely while rejecting every real call — and
start-if-absent never replaces a live socket, so an operator's corrected config would not take
effect until idle-stop fired, up to 30 minutes later. Worse, each rejected message refreshes
`ActivityTracker`, so a user retrying keeps the broken service alive. On a latched failure the
service drains in-flight requests through the existing shutdown path, writes `log_self_stop` with a
new reason, unlinks and exits — **initiated by the loader thread the moment it latches, not by the
first access that raises**, so a mismatched service with no traffic does not sit resident until
idle-stop. Note that invariant 1's test cannot tell those two wirings apart, since observing
`-32023` requires sending a request either way. Exiting restores today's recovery loop exactly: the
next message spawns a fresh process against the corrected config. There is a genuine improvement
over today buried here, worth stating: the in-flight caller's hook normally receives `-32023` and relays
`bad_config (-32023)` to the model, where today's startup-failure path gives it only a poll-deadline
`transport`.

**`Store.open` already performs the config-vs-store comparison, on every open, with no encoder in
hand.** `Store.open` compares `config.get_str("embed_model")` and
`config.get_int("embed_dim")` against `meta` and raises `BAD_CONFIG` — invariant 11, named in
`open`'s own docstring. It runs before the socket exists and before `IndexingContext` is ever
constructed. So the **operator-error** case — someone editing `embed_model` against an existing
store — fails at startup under every option below, unchanged, and is not what any of them is about.

What the options decide is solely the fate of the **artifact-vs-store** check in
`IndexingContext.__post_init__`: the one that catches an encoder *object* whose measured facts
disagree with what the store recorded. Note what that guard is really for. On today's open path it
cannot fire — `assemble` passes the config string to `load`, and `Store.open` has already proved
config equals meta — so it is defence against **future code drift**, not against anything a user can
do. That is worth knowing before deciding how much machinery to spend on it.

### Three candidate designs, and the trade each makes

**Chosen: (d), operator decision 2026-08-19, after two review rounds
(`reviews/m17-cold-start-review.md`).** The case that decided it is not that (d) is safest — it is
that (d) is barely more expensive than the alternatives once the bookkeeping is honest. The wrapper,
the latched-failure channel and the self-stop are common cost, so (d)'s entire premium over the
cheapest (b) is two constructor arguments, two immediate properties and one `dim` comparison in the
loader: roughly fifteen lines. Against that, (b) would have to delete a shipped invariant test,
rewrite `IndexingContext`'s "Self-validating" docstring, and record an accepted silent-corruption
channel. **(b) and (c) are kept below with their trades intact** rather than deleted, because the
reasoning that ranked them is the part worth having if this is ever revisited — and because the one
serious argument against (d), that a test is the normal defence against our own programming errors,
deserves to be findable next to the reason it lost: a test pins the call sites its author enumerated,
and the drift this guards against is by definition a call site nobody has written yet.

**(b) Delete the `IndexingContext` check and rely on what already ships.** Not something to build:
`Store.open`'s comparison above is (b), already in the product. **The trade, stated at its real
shape:** the `dim` half stays *loud* — a wrong-width vector is refused at first embed by
`vectors.py:65` (`INDEX_FAILED`) and a wrong-width query fails against `vec0`, later and
worse-labelled than a startup `BAD_CONFIG` but never silent. The silence lives in the **name half at
equal width**: a different-model, same-dim encoder object reaching the write path writes vectors
labelled `identity.embed_model` that a different model produced, and nothing downstream fires. That
is exactly the `vec0` mislabelling `__post_init__`'s docstring names and D20 exists to prevent. If
this is ever chosen, the record cannot go in the guard's own comment, because the guard is gone: it
belongs in `IndexingContext`'s class docstring, whose "Self-validating, so every write inward may
assume the encoder matches the index it is writing into" (`writes.py:67-71`) becomes false under
(b) and has to be rewritten regardless. Record the weakening *and* the accepted silent channel
there, rather than letting either be discovered later.

**(c) Keep the check exactly as it is, and perform it lazily at first encoder use.** Nothing about
the comparison changes; only its moment does. **The trade is smaller than it first reads**, because
the config-vs-store mismatch still fails inside `Store.open` before bind: the only class that moves
to first-use is the narrow artifact-disagreement one — a registry serving different weights under an
unchanged name, or call-site drift. A per-first-use check must remember its verdict, so (c) needs
the same latch (d) does; the difference between them is *when* the verdict is computed, not how much
machinery it takes.

**(d) Load in a background thread, and validate inside that thread the moment the load finishes,
latching the failure.** The loader compares the freshly loaded artifact's measured `dim` against the
store's recorded identity — the artifact's `model_name` is an echo of `load`'s own argument (fact 1),
so `dim` is that comparison's entire content — and stores either the encoder or the `ZikaronError`,
which every blocking member then raises. **What it preserves:** the same artifact-derived `dim`
comparison, the same `BAD_CONFIG` payload, and no window in which a mismatched encoder is usable —
the validation stays eager *relative to the load*, which is the only ordering the guard's rationale
actually requires.

**How `__post_init__` is satisfied without blocking, which the implementation must get right or it
re-enters the reverted trap.** A wrapper whose every accessor waits on a `threading.Event` still
blocks assembly, because `__post_init__` reads `model_name` and `dim` during it — that is the
measured 1224-vs-1216 ms failure, arrived at from a different direction. The wrapper must therefore
answer those two properties *immediately*, from the expected identity: `model_name` from config
(byte-identical to what the artifact will report, since `load` sets `ArtifactFacts.model_name` from
its own argument) and `dim` from `store.meta.embed_dim`, which is itself an artifact-derived
measurement cached at create time rather than a transcribed constant.

**What that does and does not make vacuous, stated precisely, because the loose version of this
sentence is itself a defect.** An earlier revision of this brief mandated a comment saying
`__post_init__` "structurally cannot fail" for the wrapper. That comment would be false, and a
false reassurance in the opposite direction is no better than the thing it warns about. Taken half
by half: the **name** comparison keeps *exactly* the strength it has today, because per fact 1
today's check already compares a declared string — `load`'s echoed argument, sourced from config —
against `meta`, and the wrapper's expected `model_name` comes from the same config key with the same
provenance. Nothing weakens. The **dim** comparison is the only half that goes vacuous for the
wrapper, becoming meta against meta; its real content, the *measured* width, moves into the loader's
latched comparison rather than disappearing. And the check as a whole still fires for a wrapper
seeded from one store's config and wired into another's `IndexingContext` — the cross-wiring case,
which is the concrete shape of the future drift §"What is actually at stake" says this guard exists
for. That is the comment the code should carry. One parenthetical for the implementer: since the
wrapper calls `load(expected.model_name)`, the loader's *name* comparison is an echo and vacuous by
fact 1, so `dim` is that comparison's entire content — do not write a name assertion there and
believe it tests something.

The check stays fully eager on the create path and for every direct construction, including
`FakeEncoder` and the tests. **No protocol change is needed and `FakeEncoder` is untouched**, which
is worth stating rather than leaving to be re-checked: `Embedder`'s own docstring already licenses
declared identity — "this protocol says nothing about *how* `dim` is produced; only that it is
available without embedding anything" (`embedder.py:21`) — and `FakeEmbedder` is shipped precedent.
The wrapper conforms by the protocol's charter, not by a loophole in it.

**One ordering consequence, and it is not a free choice.** The wrapper needs `store.meta.embed_dim`,
which only exists after `Store.open`. So either the load thread starts after the open — losing
~140 ms of overlap — or it starts at the top of `assemble` and waits on a set-once identity event
satisfied ~140 ms in. **Start early is the default**, on this brief's own numbers: starting after
the open pushes load completion to ~1.56-1.70 s, so a `surface` arriving at ~700 ms answers
~1.65-1.75 s into the 2.0 s budget — a margin of ~250-350 ms, straddling the ~300 ms threshold below
which the shelved split-deadline lever would have to be pulled. It spends roughly a third of fact
2's margin to avoid one event. The event costs nothing at runtime in exchange: it gates only
*validation*, and by the time `load` returns at ~1.4 s the identity has been set for over a second,
so the loader thread never actually waits on it. The milestone must still record which it chose.

**Rejected, recorded so none is re-proposed:**
- **Answering `dim` from `TextEmbedding.list_supported_models()` (the brief's original option (a)).**
  Two independent reasons, either sufficient. Its critical path is ~360 ms of service imports plus
  the ~640 ms `fastembed` import that call requires plus ~245 ms of assembly — **~1.25 s against a
  1.2 s deadline**, so it fails this brief's own done-when on this brief's own numbers, and running
  the load concurrently does not help because both threads serialize on the same module import lock.
  And it does not keep the guard as strong: `list_supported_models()` reports the registry's
  *claimed* dimension for a name, not the artifact's measured width, which is a transcribed constant
  outsourced one shelf over — the same character of thing as the model→dim table below.
- **A Zikaron-owned model→dim constant table.** Makes the lookup free by reintroducing exactly the
  transcribed-from-a-model-card constant D20 forbids and `FastEmbedEncoder.load`'s docstring
  disclaims.
- **Raising `HEALTH_POLL_DEADLINE_SECONDS`** (see above).
- **Re-triggering the warm helper on a cold start** — the service is *already* spawned by
  start-if-absent, so this changes nothing.
- **Binding the socket before assembling the store**, which `main.py`'s own docstring rules out —
  "rather than binding a socket for a store it could not open" — and which this milestone must not
  quietly reinterpret. That argument is about the **store**; it has never been about the encoder,
  and that distinction is the whole opening this milestone works in.

**One lever deliberately left on the shelf, named so it is not mistaken for an oversight.** The
1.2 s deadline is shared between two unlike situations: connecting to a service that already exists
and might be wedged, and waiting for one this very process just spawned. Splitting it — a short
deadline for the former, a longer one for the latter — is *not* the same move as raising the
constant, because only the case where we know a service is coming would wait. It is still refused
here: it makes the user wait rather than making the service ready, and the 2.0 s total would have to
move with it. Keep it as the fallback if the measured end-to-end margin turns out thin — under
~300 ms is the threshold worth acting on.

**Fix in passing:** `zikaron/hook/connect.py::_poll_until_reachable`'s docstring breaks off
mid-sentence at "…well before `ServiceContext.assemble()`'s model load" (connect.py:264-266), and
under any deferral its premise inverts — assemble no longer contains the model load, and `health()`
becomes true before the encoder is ready. M17's implementer edits exactly that behaviour story. The
same correction is owed to `health`'s own docstring (`dispatch.py:85-89`), whose justification — "a
service that can answer at all has, by construction, already opened its store" — stays true of the
*store* but stops covering the encoder: after M17 an encoder failure latches post-bind, so
`ready=true` no longer implies a working encoder, and a reader of that docstring would draw exactly
the conclusion the self-stop exists to prevent.

### Invariants to cover

- A **dimension** whose measured value disagrees with the store's recorded identity is still
  **refused** with `BAD_CONFIG` and the same payload — asserted **where a client sees it**, not at an
  internal latch: the blocking member raises the latched error, the in-flight RPC answers `-32023`,
  and the service self-stops with the new reason. Assert it by *breaking* it — hand the loader an
  artifact whose measured `dim` disagrees with the store's — rather than by unit-testing the
  comparison function alone or by asserting the happy path. **A disagreeing model *name* cannot
  reach the latch at all**, because the artifact echoes `load`'s argument (fact 1), and chasing it
  through this chain would mean writing a stub that misrepresents the real loader. It is still
  refused exactly where it always was: config-vs-meta at `Store.open`, before the bind, and
  `__post_init__` on a cross-wired wrapper — both startup-shaped, and unchanged by this milestone.
  **Under (b) this invariant could not have been met at all** and its test would have been deleted:
  the construction-time guard is gone there, a disagreeing `dim` surfaces later and differently as
  `INDEX_FAILED` at first embed (`vectors.py:65`), and a disagreeing name at equal width surfaces
  never. That was part of (b)'s price, and it is why this invariant in its original form would have
  silently decided an option choice the brief was presenting as open.
- The **create** path is unchanged: a first-ever run still loads the model before `Store.create`,
  because sizing the dense index needs `.dim`/`.model_name` before any table exists.
- Nothing blocks the event loop in a way that cannot terminate. A wait on work being done by another
  thread is acceptable and must be *stated*; a wait on work that needs the loop is the `busy_timeout`
  deadlock class `architecture.md` names and is not.
- The `Encoder` protocol does not change under (d). `FakeEncoder` (`tests/fake_encoder.py`) stays
  untouched and the whole hermetic tier keeps running on it; a change here would be evidence the
  design has drifted, not a step in implementing it.

**DONE 2026-08-25** — measurements and both arms in `research/m17-cold-start-ab.md`; the defect was
reproduced under synthetic load (old: 0/5 clean pushes, a `transport` line every run) and removed
(new: 5/5 at higher load). One thing the brief did not anticipate, worth carrying: **the defect is
load-dependent, so the idle machine this done-when asked for cannot demonstrate it** — at idle the
old code wins the race 3/3. The idle numbers are the clean timing comparison; the *outcome* needed
load.

**Done when:** socket-ready on the **open** path is measured below the hook's deadline with margin,
by the same A/B shape used above — three runs each of the old and new code on a pre-existing store,
numbers recorded — and the identity guard is shown still failing on a deliberate mismatch. The
create path's timing is explicitly *not* a target. `./check.sh` exits 0.

**And assert the defect's absence directly, not only its instruments.** The defect is "the push is
silently lost", so the outcome-level observable is the one that has to be shown gone: against a
genuinely cold service, the hook's stdout is the surface block rather than a degrade relay, and
`hook.log` gains no `transport` line — three of three runs, idle machine, load recorded.
Socket-ready-with-margin and the whole-sequence timing are the right instruments, but neither of them
*is* the defect.

**Measure the whole hook sequence, not only the bind, and record the machine's load beside every
number.** Fact 2 above moves the binding constraint from the 1.2 s connect deadline to the 2.0 s
total, so a bind that fits with margin proves nothing on its own; the end-to-end push has to be
timed against a genuinely cold service. And every number in the table above was taken at load ~6,
which is why they are stated with a range rather than a figure: this project's earlier benchmarks
were taken on a near-idle machine, and a loaded one is fine for deciding *whether* something works
but is not a source of truth for *how fast*. Take the deciding A/B on an idle machine, and say in
the note which it was.

**Scope fence:** do not change `HEALTH_POLL_DEADLINE_SECONDS`, do not change the socket-before-store
ordering, and do not weaken the identity guard without saying so where the guard's own contract is
stated — its comment under (d), and `IndexingContext`'s class docstring under (b), which is where
that claim would live once the guard itself is gone. The idle timeout is not the subject either: a
service idling out after 30 minutes is correct, and making it linger would trade a bounded,
self-healing loss for a permanent resident process per project.

---


## M18 — A group too big to deliver, and a file the consolidator can actually read

Normative: `design/architecture.md` §Components and §"Filesystem security"; `design/harness.md`
§"The table"; `design/consolidation.md` §"What `candidates` actually is". Evidence:
`research/claude-code-mcp-result-truncation.md` for every harness measurement, and
`research/consolidation-payload-sizes.md` for how large a group actually gets in a real store —
including what the rejected trimming alternative would have cost.

**The defect, observed in production before it was understood.** A consolidation run against
`~/Trading/LeibaTrader` stalled: `zikaron_memory_next_group` returned a group the harness refused to
deliver. Re-running appeared to fix it, which is the misleading part — the first run had merged
part of the journal, so the second run's groups were smaller and fit. The fault is not
intermittent; it is a function of how much prose a group happens to carry, and it returns whenever
a group is large again.

**What the harness does, measured.** Claude Code caps a tool result in *tokens*, replaces it
entirely with `Error: result (N characters) exceeds maximum allowed tokens.`, and writes the full
result to `…/tool-results/mcp-<server>-<tool>-<epoch-ms>.txt`. The threshold is content-dependent
and was never stated numerically by the harness; it is bracketed, not known.

**Why the obvious fix does not work, and this is the trap to avoid.** Granting the consolidator
`Read` so it can open that spill file fails, for a reason that is structural rather than
incidental: the harness writes the tool's JSON on **one line**, and `Read` says outright that such
a file "cannot be paginated by line". Measured: 31,247 of 104,179 characters returned, and
`offset=1, limit=1` refused outright. An earlier attempt shipped exactly this, with prompt text
telling the consolidator the file "is still your payload" — which is false.

**What makes the fix possible.** The `Read` cap applies **per read, not per file**. A
206,719-character, 2,002-line file was read to its end in three calls, the tail recovered by a
targeted `offset`, with an over-long offset degrading to an advisory naming the true line count
rather than an error. So an over-large payload is fully recoverable if — and only if — whoever
wrote the file made it line-paginable. The harness does not. Zikaron can.

### The design

**`zikaron-mcp` spills; the service does not.** The client is what hands a result to a harness and
the only component that knows which harness it is. The service keeps returning whole payloads over
the socket, unchanged, so nothing about the store, the serve path or kiro moves.

**Spill at the client's shared result-translation seam, so every tool result is covered.**
`next_group` is the observed offender, but it is not the only large shape: a `merge`/`promote`/
`discard` **conflict** response carries `current: [...]` with the full prose of every conflicting
row, and a dozen large rows is plausibly over any conservative threshold. Gating on the verb would
leave that shape to be discovered the same way this one was.

**Scoped to the consolidator client mode, though, and that qualifier is load-bearing.**
`response_to_tool_result` is shared with the primary client, so spilling at the seam unqualified
would hand a primary agent a pointer too — and everything that makes a pointer intelligible is
consolidator-only: the prompt sentence, the `Read` grant, and the pointer-shape invariant, which
discriminates against a served group rather than against a `fetch` result. A primary agent handed a
pointer would have been told nothing, anywhere, about what it means. Whether the primary client can
overrun the same cap is **unmeasured and out of scope**; mode is already a `build_server` parameter,
so the scoping costs nothing.

**What the file must satisfy, measured rather than assumed.** The requirement is *not* "short
lines". `Read` never clips a line as a line: lines of 2,000, 8,000 and 20,000 characters came back
complete, and a 60,000-character line cut from a whole-file read was recovered **intact, with no
truncation notice**, by a targeted `offset`. What bit was the per-read token cap on the whole file.

So the rule is: **no single line may exceed the per-read cap**, because a line is the smallest unit
`Read` can address and there is no sub-line pagination to fall back on. Pretty-printing is how that
is achieved, but the reason is narrower than it first appears — indentation splits JSON *structure*,
not *strings*, so a record's `content` remains exactly one line however the document is indented.
The longest line in a spill file is therefore the longest single string value it contains, and that
is the quantity to bound and to assert.

**That bound is `SPILL_MAX_LINE_BYTES`, a fixed constant of 24,000, counted in UTF-8 bytes of the
serialized line** — and the unit is the whole point. A character count would need a
characters-per-token ratio to bound anything, and that ratio is content-dependent: `json.dumps`
with `ensure_ascii=True` inflates a CJK character to six characters while it tokenizes to about
one, and with `ensure_ascii=False` the same character counts as one while still tokenizing to one,
so the two escapings differ by up to 6× and only one of them makes a ratio argument hold.

**Bytes need no ratio, because a token spans at least one byte.** Tokens are therefore bounded by
bytes for any content whatsoever — emoji, CJK, minified code, anything — **for any counter that
does not expand its input before counting**, which byte-level BPE cannot and which no measurement
here contradicts. That qualifier is the assumption, stated rather than buried: a counter that
Unicode-normalized first could expand one compatibility character into many tokens and break the
bound. A violation would surface as the loud refusal below, never as silent loss. So a 24,000-byte
line is at most 24,000 tokens, strictly under `Read`'s measured 25,000-token cap. Both measured
pairs are consistent (104,179 characters measured 70,848 tokens; 94,328 measured 31,183 — both
ASCII, so characters and bytes coincide there). It also clears the longest `content` in the observed store,
**17,275 bytes**, by 1.39×. A consequence worth having: the spill file may then be written with
`ensure_ascii=False`, which keeps non-ASCII prose readable to the consolidator, because the bound
no longer depends on the escaping.

**A record whose serialized line would exceed it is refused, loudly, when the client serializes the
spill file.** That is *client serialization* time, not `remember` time: the scope fence forbids
bounding `content`, and nothing here constrains what a user may record. The refusal is a tool error
naming the offending record's uuid and its escaped line length, because unlike the threshold there
is **no key an operator can lower** to make a single over-long record deliverable — the remedy is
amending or retiring that record, and the error is the only thing that can say which one it is.

**The response that replaces the payload is a pointer**: small, fixed in shape, naming the path and
saying plainly that the file is the payload. It must be unmistakable for a served group — a
consolidator that read a pointer as content would decide a merge from a filename — which is an
assertion about its shape, not a hope: it carries no `journal_entries` key.

**Location: the runtime directory**, beside the socket — already `0700`, already per-user, already
tmpfs, so it never enters the project tree. `architecture.md` §"Filesystem security" governs the
mode. The store directory is deliberately not used.

**Lifetime.** Between reboots the runtime directory is RAM, and a spilled serve is a verbatim copy
of record prose living outside the store. Filenames are unique per serve, so a re-serve can never
overwrite a file a `Read` is midway through. Cleanup is **two mechanisms, neither of which depends
on this process exiting**:

- **Release on `next_group`.** Safe for a narrower reason than it looks: *not* that the previous
  group becomes unreachable — authorization is rewritten per group rather than globally, a failed
  request rewrites nothing, and an unfinished group is deliberately re-served before the run
  advances — but because **every route back passes through a fresh serve, which spills a fresh
  copy**, so a released file is never the last copy of anything reachable. The trigger is a new
  *group*, not a new *file*. Runs before anything in the call that can fail, so a planning failure
  does not skip cleanup, and bounds the live set to one group's files.
- **Sweep at start.** A consolidator, before serving anything, unlinks this store's spill files
  whose pid is no longer running. A run that ends properly leaves nothing — the consolidator learns
  it is over by asking for a group and receiving `{done: true}`, and that call releases the last
  group first — so what the sweep reaches is the run that **stops without asking again**: a killed
  process, or a consolidator that quits after the final `group_complete`. One window it cannot
  close: the pid is the MCP server's, not the reader's, so a server that dies mid-session has its
  files swept by its replacement, possibly one the session is partway through reading. That fails
  loudly with a missing file and recovers on one re-serve, and it is also why the primary client
  must not sweep.

**Corrected after the end-to-end run, which is the reason there are two.** The design said "the
client unlinks what it wrote when it exits", implemented as an `atexit` handler, and a real
consolidation **left four spill files behind** — 217 KB of record prose in tmpfs. The harness runs
one MCP server per session and *terminates* it when the session ends; a terminated process runs no
`atexit` handler, and a killed one could not. The hermetic test passed because its subprocess exits
normally, so it asserted a lifecycle the production process never has. `atexit` is kept for the
clean-exit case and is explicitly **not** the mechanism. Evidence, including the transcripts copied
out of the harness's pruning window: `research/m18-spill-end-to-end.md`.

**Also withdrawn, earlier and for a different reason: "the client unlinks its previous spill when
writing the next."** It would delete a payload still in use — a conflict response spills through the
same path, so writing one would remove the group's file while the consolidator is still
dispositioning that group from it. Note how narrowly that differs from what ships: the trigger is
a new *group*, not a new *file*. `write-policy.md`'s operator erasure procedure gains one line naming the
runtime directory, because a secret erased from the store could otherwise survive in a spill file
until reboot — a fourth surface that procedure does not currently enumerate. That directory is
shared by every store this user has, so the filename must lead with the same hash the socket is
named for; without it the procedure instructs an operator to find "this store's" files among files
that do not say which store they came from.

**The threshold is a config key.** `consolidation.spill_threshold`, default **27,000**, unit
**UTF-8 bytes of the serialized result** — the bytes the client would otherwise return, not prose
characters, and the distinction matters because the *prose* figures in
`research/consolidation-payload-sizes.md` are floors; the byte pass in that same note is what the
58% below reads from.

**The default is a proof rather than a margin, and that is what makes it future-proof.** The
harness states character counts and never token counts, so its token bracket is **derived**: a
payload of 44,000 characters was delivered and one of 50,012 refused, which at the only token
accounting the harness exposes (0.68006 tokens per character) is ≈29,923 delivered and ≈34,011
refused — the arithmetic is in `research/claude-code-mcp-result-truncation.md` §"The cap in tokens,
derived". Since a token spans at least one byte, a payload of 27,000 bytes is at most 27,000
tokens, **≈2,900 tokens (9.8%) under the largest payload the harness was observed to deliver**. No
characters-per-token ratio appears in that argument, so the emoji, CJK and minified-code cases that
defeat a character threshold are bounded by construction.

**What that costs, stated because it is the visible consequence:** 67 of the observed store's 116
groups — 58% — exceed 27,000 serialized bytes and would spill. That is a large share, and it is the
right trade because of the asymmetry this whole design rests on: a spill costs one `Read`
round-trip, and the alternative costs the group.

**How much of that is the bracket being loose was checked rather than assumed.** A second
bisection tightened the delivered floor from 40,000 to 44,000 characters, which raises the largest
*provable* threshold to ~29,900 bytes — 54 of 116, 47% — or 51% at a more prudent 29,000. So a
tighter bracket does buy points, and a third could buy more: the note's table shows 37% at 32,000,
which becomes provable if ~47,000 characters ever delivers, and nothing recorded rules that out.

**The argument against chasing it is the margin, not the bracket.** Every one of those thresholds
buys spill points by hugging the measured floor — at 29,900 the margin is 0.1% — and the margin is
the whole reason this default is future-proof: it is what absorbs the harness changing its cap
between versions. Trading 9.8% protection for eleven points of round-trips inverts the property the
section is named for. That is why a third bisection is not the remedy, and it is also why the
store's median payload sitting within 3% of the proven floor matters: spilling is simply the normal
path on a mature store, which is an argument *for* the done-when exercising it end to end rather
than a defect.

**And the failure mode — if the harness ever lowers its cap below 27,000 tokens, or its counter
ever assigns a payload more tokens than it has bytes — is the honest part:**
a payload refused inline is the original loud stall, never silent loss, and the operator's remedy is
lowering the key. That is what keeps "does not need revisiting" a claim this brief can defend — the
threshold is recoverable by configuration in both directions, without a code change, and at the
default it depends on nothing about the content.

**`Read` is granted to the consolidator on Claude Code only, and spill eligibility is
`HarnessSpec` data, not a branch.** CLAUDE.md forbids a harness difference living downstream of
detection, so "kiro returns over-threshold payloads inline" must be a field the client reads, not an
`if harness is KIRO:`. `design/harness.md` states that every harness-varying value is a `HarnessSpec`
field **with a D34 table row**, and a drift test enforces it, so M18 adds rows for: the MCP-result
cap and its overrun behaviour (the table has neither today), the consolidator's `Read` capability,
and spill applicability.

The `Read` grant widens D32, which withholds retrieval so that D7's "code picks the candidates" is
enforced mechanically rather than by prose. The widening is real and is bounded by prose alone: this
harness has no per-subagent path rule, so `Read` is grantable but not scopable. Operator decision,
taken with that stated.

**One gate was unresolved, and the end-to-end run settled it: it prompts, and that is left alone.**
Measured in an operator-driven session in default permission mode — the consolidator's first `Read`
of a spilled payload raises a permission request, and the harness offers to allow reading from that
directory **for the session**. Every earlier run missed it by running with the gate pre-answered.

**A `permissions.allow` entry for the runtime directory was considered and rejected.** The argument
for one was that repeated prompts would push operators into auto-accept mode, which grants
everything and is strictly worse than a narrow entry — but the harness's own option is per-directory
and per-session, so one prompt covers a whole consolidation and that pressure does not arise.
Against an entry: `Read` is grantable but not scopable in subagent frontmatter, so this prompt is
the single point at which D32's widening becomes a check an operator *answers* rather than prose;
the session-scoped grant is narrower than anything an installed settings entry could express; D10
makes consolidation operator-invoked, so there is no unattended flow to stall; and on a mature store
spilling is the **majority** path, so a permanent entry would have the widened grant exercised
silently on essentially every consolidation forever, where the prompt costs one answer per session.
Its recurrence per session is therefore periodic re-visibility of the one widening D32 cannot
enforce, rather than friction to apologise for. What the install does owe is warning: a third note
tells the operator the prompt is coming and which option to pick.

**The Claude Code consolidator prompt gains one truthful sentence.** The pointer is, by shape, tool
output telling the reader to go and act — the same shape as the harness's own spill notice, which
both models in the probe correctly flagged as untrusted and declined to follow. A consolidator
applying that stance to *our* pointer would balk or improvise. So the prompt states plainly that an
over-large group arrives as a pointer naming a file in Zikaron's own runtime directory, that the
file is the payload, and that it is to be read to its end before anything is decided. Unlike the
reverted attempt's text, this is true.

**kiro gets none of this, deliberately.** Its consolidator has no file-reading tool, and what kiro
does with an over-large MCP result is **unmeasured** — an earlier attempt asserted it "truncates in
silence with no path", and there is no evidence for that. Recording it as unmeasured is better than
inventing a remedy for behaviour nobody has observed.

### Rejected, recorded so none is re-proposed

- **Reading the harness's own spill file.** Single-line JSON; measured unreadable. This is the
  attempt that motivated the milestone.
- **Trimming candidates to a size budget.** Works — 18 of the 20 oversized groups in the observed
  store fit once low-ranked candidates are dropped — but it *loses* data, so its threshold must be
  right, which means fitting it to one store's distribution and revisiting it as corpora grow.
  Modelled over that store, a budget low enough to fit reliably — 35,000 or below, since 40,000 prose
  characters at the maximum measured framing overhead (1.165×) reaches ≈46,600 serialized, inside
  the 44,000–50,012 spill bracket — drops 12–33% of all candidates, and
  each dropped candidate is a merge the consolidator was never offered
  (`research/consolidation-payload-sizes.md`). The spill keeps every one of them.
- **Serving candidates as gists only.** Rejected by the operator on the ground that a gist is never
  sufficient to decide from — and independently unsafe: `verbs.py` permits a merge target to be
  "its anchor or one of its candidates", and `merge` rewrites the target's whole prose, so a merge
  decided from a candidate's gist would destroy prose nobody read.
- **Bounding `content` at write time**, so the payload becomes provable by arithmetic. Attractive
  and closest to M14's gist bound, but it constrains what a user may record in order to satisfy a
  consumer's undocumented limit — the tail wagging the dog — and it cannot be applied retroactively
  to stores that already hold long records.

### Invariants to cover

- **No line in the spill file exceeds `SPILL_MAX_LINE_BYTES`**, counted in UTF-8 bytes of the
  serialized line. This is the property recovery depends on, since a line is the smallest unit
  `Read` can address. Assert the longest line, not the line count — a compact-JSON regression and
  an unsegmented over-long string must each fail it.
- **A record too long to serialize within `SPILL_MAX_LINE_BYTES` is refused loudly at client
  serialization time**, rather than written into a file whose tail cannot be reached.
- An **under-threshold** payload is returned inline and unchanged, so the spill path is reached only
  when it is needed. Note that on a mature store the majority case is *over* threshold, so this is
  not "the ordinary case pays nothing" — it is "a payload that fits is not touched".
- The pointer response **names a file that exists and is readable**, at `0600`, inside the runtime
  directory and nowhere else — and **carries no `journal_entries` key**, so it cannot be read as a
  served group.
- **Round-trip fidelity**: what the file holds parses back to exactly the payload that would have
  been returned inline. Assert by comparing the two, not by inspecting the file's shape.
- **Under a kiro-detected client an over-threshold payload is returned inline**, and this follows
  from `HarnessSpec` data rather than from a branch on the detected harness.
- **Under the primary client mode an over-threshold payload is returned inline and unchanged** —
  spilling is a property of the consolidator mode, asserted against `build_server`'s mode
  parameter. Without this, an implementation that spills at the shared seam satisfies every other
  invariant here while handing a primary agent a pointer nothing has ever explained to it.
- Nothing about the **service or the store** changes. Kiro's consolidator config gains no tool, and
  its prompt gains no truncation text.

**Done when:** a consolidation completes against a store holding a group over the threshold, driven
end to end through a real Claude Code session rather than asserted from a unit test, with the
harness refusing no result and the consolidator shown reading the spill file **to its end**. The
store used must contain **at least one record whose serialized line is 17,275 bytes or longer** —
the longest observed in a real store — otherwise "readable to its end" passes on short-lined fixtures
while every real store fails.

**The end-to-end run demonstrates one-call spill-and-read, and multi-call pagination is accepted on
the probe's evidence.** That is a decision rather than an oversight: no group in the observed store
produces a spill file over `Read`'s per-read cap — the largest serializes to 73,184 bytes, which at
prose densities measured in M14 (≥3.89 characters per token, embedding tokenizer) is about 18,800 tokens against a 25,000
cap — so an end-to-end run against a realistic store
cannot exercise the targeted-`offset` continuation however it is arranged. Manufacturing a store
that could would be testing the fixture. The continuation path is measured in
`research/claude-code-mcp-result-truncation.md` and covered in the unit tier; if a corpus ever
produces a spill file over the cap, this is the clause to revisit. The run also
settles whether `Read` of the runtime directory prompts for approval — **it does**, and the answer
is `harness.md`'s "Reading a spilled payload" row. The `permissions.allow` entry this clause
originally promised was **considered and rejected** once the prompt's shape was measured; the
reasoning is in §"The design" above.
`./check.sh` exits 0.

**Scope fence:** do not bound `content`, do not change the sharding rule, do not add a consolidator
verb, and do not invent kiro behaviour that has not been measured. The groups in the observed
store whose anchor and members alone exceed **40,000 prose characters** — two of them, sizes in
`research/consolidation-payload-sizes.md`, and that is the bound they were measured at rather than
the threshold — need no special handling here, and neither does any smaller group the byte
threshold now also spills, because **the spill delivers them all whole**; whether such a group ought to be *split* for the consolidator's benefit
is the size-aware sharding question, which needs its own brief and its own evidence.

---

## Knowledge index — M19 to M25

**Normative for all of these: `design/knowledge-index.md`.** It is APPROVED and carries no operator
sign-off. This preamble used to add *"it becomes normative when the first of these milestones lands"*
— **that trigger has now fired**, since M19 is complete, and the conditional is withdrawn rather than
silently satisfied: M19 is a spike that wrote no product code, and sign-off is not something a
milestone can supply. **Whether the document is now normative is an operator call still owed**;
`FINDINGS.md` carries the argument. Until it is made, `design/overview.md` remains the authority for
anything the two disagree on. Section references below are to `knowledge-index.md`.

**The through-line: every milestone leaves a working, shippable codebase**, and the capability grows
monotonically — you can create knowledge bases before you can index them, index them before you can
search them, search them lexically before the dense arm exists. No milestone leaves a half-wired
surface that a later one repairs.

**Why the order is what it is.** The risk is front-loaded into M19 because three of this design's
mechanisms rest on behaviour nobody here has measured, and each would force a redesign rather than a
patch if it turns out otherwise. Everything after M19 is construction against measured ground.

---

## M19 — Spikes: the three mechanisms that could force a redesign

Normative: §3.2, §4.1, §5.2, §5.6, §7.2, §8.4.

**Landed 2026-09-15 without a pre-landing review gate, on operator direction — a research spike's
output is measurement plus a design amendment. It was then reviewed post-landing** on the operator's
subsequent instruction, the results having turned out substantial enough to warrant it: **four rounds,
APPROVED 2026-09-15**, trail `reviews/m19-spikes-review.md`, which corrected a blocker and four
overstated or unmeasured claims.
All three mechanisms **held**; nothing forced a redesign. What
the probes bought is **fourteen corrections**, enumerated in the three notes' own "What changes in the
design" sections (5 + 6 + 3) and all folded into `design/knowledge-index.md`. **One of the fourteen was
found by reading rather than by probing** — §7.2 called cosine ordering "blind" while §8.3 three
sections away gives exactly such a chunk an explicit `chunks_vec` lookup — and it is counted inside
spike C's three, not added to them. Notes:
`research/knowledge-index-vec0-fts5-probe.md`, `research/knowledge-index-git-shapes.md`,
`research/knowledge-index-group-ordering.md`; harnesses `spikes/spike_vec0_fts5_ddl.py`,
`spikes/spike_git_shapes.py`, `spikes/spike_group_ordering.py`, all re-runnable.
**`design/knowledge-index.md` §16 open question 2 is closed by spike C** and question 11 is opened by
spike B (directory-level `check-ignore` pruning, throughput only, deferred to M21).

**Throwaway probes under `spikes/`, results to `research/`. No product code.** Each answers a question
the design currently *assumes*, and this project's own history is the argument for asking first:
`research/kiro-mcp-lifecycle-probe.md` exists because a documented shape turned out not to hold, and
this design's §5.2 was rewritten mid-review because a probe found `ls-files -s` lists sparse-checkout
files that are not on disk.

**Spike A — `vec0` drop-and-recreate inside one transaction, and external-content FTS5 delete/reinsert.**
§8.4's encoder-mismatch repair drops `chunks`, `chunks_fts` and `chunks_vec` and recreates the vector
table **at a new dimension in a single transaction**; §3.2 and §5.5 rest on external-content FTS5 not
observing content-table deletes, so rows must be removed explicitly. Both are asserted from
documentation. Probe: does DDL on a `vec0` table inside a transaction roll back cleanly on failure; what
does an external-content FTS5 query return when content rows are gone; does a dimension change survive
a reopen. **If any of this does not hold, §8.4's repair and §3.2's no-cascade reasoning both change.**

**Spike B — git plumbing on real repository shapes.** `git check-ignore --stdin -z` and
`check-attr --stdin -z` in batch, `ls-files -s` plus `status --porcelain -z -uall`, against: a submodule,
a sparse checkout, a linked worktree, a `safe.directory`-refusing clone, a case-insensitive mount if one
is available, and paths with spaces and newlines. §4.1, §5.2 and §5.6 are written against measured
behaviour for `ls-files`/`status` and **inferred** behaviour for `check-ignore`/`check-attr`. Extends
`spikes/spike_hash_timings.py`, which already exercises this ground.

**Spike C — group ordering on a real multi-KB corpus.** §7.2 orders groups by best dense cosine and
records (open question 2) that this is blind to a lexical-only hit, which is exactly the
code-knowledge case. Build three small KBs, run identifier-shaped and prose-shaped queries, and compare
cosine ordering against a fused-contribution ordering. **This one is a code-shape question, not a
parameter question** — the fusion parameters are `meta` keys and can be swept later, but *which
quantity orders the groups* is a branch in the ranking path.

**Invariants:** none — no product code. **Done when:** three notes under `research/`, each naming the
question, the method and whether the design's assumption survived; every re-runnable harness committed
under `spikes/`; and any assumption the probes refute is corrected in `design/knowledge-index.md`
**before M20 starts**.

**Fence:** no product code, no schema changes. Throughput measurement is deliberately *not* here — it
sizes K8's argument but cannot change the design, so it rides along in M21.

---

## M20 — The registry, and knowledge-base lifecycle without indexing

Normative: §3.1, §3.1a, §3.2, §8.4, §8.6, §9, §11; invariants 11, 14, 15.

`knowledge_bases` lands in `memory.db` — **and `design/schema.md` gains its section, closing the
deliberate deferral in §3.1a.** KB databases are created at `knowledge/<uuid4>.db` with the full §3.2
schema including `chunks_vec` and `chunks_fts`, and `meta` seeded from configuration.

**The first decision of this milestone is a compatibility one, and it is not obvious.**
`design/schema.md` §"`meta.schema_version`" supported **exactly `schema_version = 1`** when this brief was
written, and *"a newer `schema_version` is not [tolerated]"* — an unknown value is refused with
`−32024 schema_incompatible`. (It supports a range since M31; §"Migration posture" is normative, and the
additive-table rule this milestone wrote is unchanged by that.) So adding a table to `memory.db` forks:
- **Bump to 2** and every older Zikaron **refuses to open the store** — correct by the stated contract,
  and a breaking change for anyone running two versions against one project.
- **Do not bump**, on the grounds that the table is purely additive and no older code path queries it —
  which requires `schema.md` to say so explicitly, because silence plus a stated exact-match rule reads
  as the first option.

Decide it in the brief, write it into `schema.md`, and **do not let the first migration this project has
ever performed be settled by whichever line of code gets written first.**

**Decided: do not bump.** `schema.md` §"Additive tables and the version gate" now carries the rule and
its reasoning; the one-line version is that the version gates *compatibility*, and a table no older code
path reads or writes leaves every older read and write exactly as correct as it was. What the decision
obliges is that `knowledge_bases` has exactly **one** creation site and that site is idempotent: the
registry's own open runs `CREATE TABLE IF NOT EXISTS`, and the table is deliberately **not** in
`ddl.FIXED_STATEMENTS`. A second creation path for fresh stores would buy nothing — the registry needs
the idempotent one regardless, for every store predating the table — and would give the two copies room
to disagree. It is also what makes the final done-when clause below true by construction rather than by
test: the memory store's open path is not touched at all.

**No encoder dependency, which is why this milestone can precede M23.** `embed_dim` is already a
configuration key (`embedding.embed_dim`, resolved through `EffectiveConfig`), so seeding `meta` and
creating `chunks_vec` at a fixed width needs no model load and no `fastembed` import — the cost M17
measured at 1,059 ms and moved off the critical path.

~~The CLI ships as a **console script**, matching the existing pattern and for the reason
`pyproject.toml` already records: a console script's shebang pins the interpreter Zikaron is installed
into.~~ **Withdrawn, on the grounds it cites.** The reason `pyproject.toml` records for its two console
scripts is that *a config file has to name the command by one absolute path* — a hook entry's `command`
and an `mcpServers` entry's `command`. Nothing names this CLI in a config file. It is run by a person,
which is `zikaron.install`'s own recorded argument for **not** being a console script: `python -m` names
the interpreter whose Zikaron owns the store, and an ambient name on `PATH` obscures exactly that. §9,
which is normative here, already spells `python -m zikaron.knowledge`, and that is what ships.
*(**Overturned at M30, by a premise this argument did not have.** "An ambient name on `PATH` obscures
which interpreter owns the store" is still true — but under `uv tool install`, the recommended
acquisition since M28, **no interpreter is on `PATH` at all**, so the `python -m` form is the one a
user cannot reach. Both now work: `zikaron knowledge` is the front door, and `python -m` remains for
the several-virtualenvs case this paragraph was written about.)*

CLI only: `add`, `list`, `remove`, `rename`, `status`. Registry-first ordering for both `add` and
`remove`, with the interrupted states §8.4 specifies. Name lower-casing and uniqueness. `add`'s path
validation (§8.6) including the `rev-parse` probe for `git_mode_effective`. Orphan and absent-database
reporting.

**Every knowledge base reports `state: reindex_required` at the end of this milestone**, because nothing
indexes yet. That is a coherent state the design already specifies, not a placeholder.

**Invariants:** 11, 14, 15. **Done when:** a KB survives create → rename → list → remove with the file
appearing and disappearing; `remove(name="../memory")` is impossible to express, verified by a test that
tries; an interrupted `add` (kill between registry commit and file creation) leaves a KB that `list`
shows as `reindex_required`; an interrupted `remove` leaves an orphan that `status` reports and search
never opens; two KBs differing only in case collide on the `UNIQUE` constraint; a store predating the
migration opens and answers normally.

**Also lands here:** `design/knowledge-index.md` becomes **normative**, and `CLAUDE.md`'s design-document
table gains its row. **Both done, on operator sign-off.** The split of authority that follows, since two
documents now describe one file: `design/schema.md` owns `memory.db`'s tables including the registry,
`design/overview.md` owns every memory-store decision, and `knowledge-index.md` owns the rest of the
index. **D1 was amended in the same sign-off** — the separate system it delegated to is now Zikaron's
own, and what `remember` accepts is unchanged.

**Fence:** no walking, no chunking, no search. Creating and tracking corpora only.

---

## M21 — Discovery, filtering, and change detection

Normative: §4.1, §4.2, §5.1–§5.6, §6.2, §6.3, §6.4, §7.5 (the `pending` half), §8.5's skip breakdown.

The walk: directory pruning before descent, symlink refusal, `.gitignore` via batched `check-ignore`
under `all`, globs, size cap, and text detection **at first read** rather than at walk time. The
`files` table with `content_hash`, `git_blob_hash` and `size`. The two-phase scan: walk phase computes
the changed set and replaces `pending` wholesale, writing `last_walk_completed_at`; index phase disposes
of each path by one of the three disposals. Per-KB advisory lock, taken even though the indexer still
runs in the foreground of the CLI invocation — **with same-host pid reclamation, which belongs here
rather than with the rest of the lock machinery**: the lock exists from this milestone, so a process
killed mid-scan would otherwise leave a knowledge base with no way back until M23 lands. Cross-host
reporting and `--force-unlock` stay in **M23**, where the state machinery they report through exists.

**The indexer is a separate entry point from the first line of code** — invoked synchronously here,
detached in **M23**. Same module, different invocation; M23 adds spawning and progress, not a rewrite.

**Throughput is measured here and recorded**, sizing K8's separate-process argument against the ~124 s
modelled in §6.1: wall time, peak RSS, the binary-with-unknown-extension fraction that decides
§16 item 9, and — added by M19 spike B — **the fraction of a real repository that sits under a
`.gitignore`d directory which §4.1 step 1's fixed prune list does not already name**, which is the
number §16 item 11 needs to decide whether `check-ignore` should prune directories during the walk.
Three deferred questions, one walk; a session working this brief must take all three numbers, because
each item defers its decision to *this* measurement and none of them can be answered later without
re-walking.

**Invariants:** 1, 2, 4, 5, 12. **Done when:** a scan over a fixture repo produces the expected `files`
rows with no `.git` contents and no pruned directories; a submodule, a sparse checkout and a linked
worktree all behave as §5.6 states; a file that grows past the cap is deleted from the index on the next
scan; killing the indexer mid-scan leaves `pending` non-empty and the next scan completes; every skip
reason in §8.5 is reachable and counted; the git fast path and `git_mode = off` agree on a clean tree.

**Fence:** no chunking, no embedding, no search. The `files` table and its maintenance only.

**Landed 2026-09-15, APPROVED after five review rounds** (`reviews/m21-scan-review.md`), the last
closing with no findings at any tag level. Every done-when clause is covered by a test. The two
throughput questions this brief deferred to the measurement are **closed negative** in
`research/m21-scan-throughput.md` — the remembered-skip memo is not built (1 binary-with-unknown-
name file in 2,491) and directory-level `check-ignore` pruning is not adopted (4.81% and 0.00%,
with the larger repository's `.gitignore` naming directories the fixed prune list already carries).
Its timings are upper bounds taken on a loaded machine and are owed a re-run; `FINDINGS.md` carries
that as an explicit OWED item.

---

## M22 — Chunking, both index arms, and search

**COMPLETE 2026-09-15**, APPROVED after seven review rounds; trail
`reviews/m22-knowledge-search-review.md`. Not committed, per the standing rule in `CLAUDE.md`.

Normative: §4.3, §4.5, §4.6, §7.1–§7.4, §7.6, §8.1, §8.3, §8.7, §10; invariants 3, 6, 7, 9, 10, 13, 16.

Paragraph-greedy chunking with line ranges, the budget enforced against the assembled sequence, and the
path prefix applied **at embed time only** so `chunks.text` stays verbatim file content. Both index arms
written in the same per-file transaction (§4.6), with its `pending` delete: `chunks_fts` populated, and
`chunks_vec` populated by the `BackgroundLoadedEncoder` M17 already built, batched at
`knowledge_embed_batch` with **mask-aware pooling**.

Retrieval: RRF over both arms within a KB, results grouped by KB and ordered by whichever quantity M19's
spike C settled, empty groups reported with their state, the per-file chunk cap, the response byte cap
with whole-group dropping and stubs. Snippet assembly with invariant 16's governing property and the
`truncated` flag. Service RPC plus the `zikaron_knowledge_search` MCP tool in primary mode only, with the
tool description §8.3 specifies.

**Both arms land together deliberately, and the reason is invariant 3**: every `chunks` row must have
exactly one `chunks_fts` row *and* one `chunks_vec` row. A lexical-only milestone would ship a store that
violates a normative invariant and an invariant test that cannot pass — so "index the text" and "index
the vectors" are one deliverable, not two. This is the largest milestone here, and splitting it would buy
a smaller diff at the cost of a knowingly-inconsistent store.

**This is the first milestone that ships the capability the operator asked for**: search over indexed
documents that grep cannot reach.

**It inherits an obligation from M21 that nothing else will surface, because the store it produces
is internally consistent.** M21's scan writes `files` rows with `chunk_count = 0` — honestly, since
it has no chunker — and change detection reindexes on a content hash, so a knowledge base built
before this milestone would keep every one of those rows and never gain a chunk. Neither the
encoder-identity check nor any invariant can see it: the encoder matches, `chunk_count` agrees with
the zero chunks present, and `state` reports `ok`. **The lever is the per-KB `meta.schema_version`,
bumped here and given a rule this build does not yet have**: today's open path refuses only a
version *newer* than it supports, so a further `reindex_required` cause — a recorded version older
than the supported one — is what converts the bump into a rebuild. Both halves are this
milestone's, and neither is optional: the bump without the rule changes nothing, and the rule
without the bump fires on nobody.

**Withdrawn on operator ruling, before any of this milestone's code: neither half is built here.**
Nothing is deployed anywhere, so the only knowledge bases in this state are a developer's own, and the
remedy for one is `remove` followed by `add` rather than a migration lever built for a population of
one. Building the lever now would also make its first real exercise the *second* time it is needed,
which is the worse of the two orders to learn a migration path in. **What is owed instead is stated
rather than closed:** the open path still refuses only a version newer than it supports, so the first
schema change made after this build ships is the one that has to carry both halves — the bump and the
older-recorded-version `reindex_required` cause — and it inherits this paragraph's argument for why.
The reasoning above stands as written; only its conclusion moved.

**The §12 counters are not written here either, and that is M24's brief rather than an omission.**
`searches`, `searches_empty`, `results_returned` and `results_stale` are seeded at creation and
reported by `status` already; the best-effort writes that advance them, and the `SQLITE_BUSY`
behaviour they require, belong with the milestone that holds §12.

**Invariants:** 3, 6, 7, 9, 10, 13, 16. **Done when:** `Read(path, start_line, end_line)` returns a
result's snippet byte-for-byte including the no-trailing-newline case, as a property test over a fixture
corpus; a chunk over the snippet cap truncates at a line boundary and flags it; a chunk embedded alone
and in a 32-wide batch produce identical vectors; a killed reindex leaves no partial chunk, FTS or vector
state; a group with no matches appears with its state; a response over the byte cap drops whole groups
and sets `groups_dropped`; the consolidator mode cannot name the search tool.

**Fence:** no management tools over MCP, no detached indexing, and **no fusion tuning** — `rrf_k`,
`fusion_depth` and arm weighting are `meta` keys belonging to M25. Do not sweep here.

---

## M23 — The detached indexer, progress, and the repair paths

Normative: §6.1–§6.4, §8.4's repair rules, §8.5's state machinery, §11 in full, §9's `--force-unlock`;
invariants 8, 12.

The indexer detaches and outlives its invoker. Progress to `meta` after each file transaction;
`files_remaining` from `COUNT(pending)` under the `last_walk_completed_at` rule; the full `state` enum
with its precedence; search serving committed state with `state: "indexing"` while a build runs. Crash
recovery with `pending` surviving deliberately.

**The encoder-mismatch repair belongs here rather than with the dense arm**, because it is a recovery
path and shares this milestone's machinery: the state-based trigger, the one-transaction drop and
recreate at the new dimension — which records the identity about to fill the corpus as it goes, so
`meta` never describes vectors other than the ones stored — and the
`refresh full=true` semantics that are an ordinary scan with change detection bypassed rather than a
discard and rebuild.

Cross-host lock reporting and `--force-unlock` with its same-host-live refusal; the remaining §11 rows —
orphans, absent and unreadable databases, an unreadable registry.

**Invariants:** 8, 12. **Done when:** a search during a build returns committed files and reports
`indexing` with a falling `files_remaining`; `files_remaining` is `null` during the walk phase and a count
after it; a killed indexer leaves a reclaimable lock and surviving `pending` rows served as stale;
changing `embed_model` puts the KB into `reindex_required` and it refuses to serve until a refresh
completes; killing that repair leaves it still refusing and the next scan completes it; a foreign-host
lock is never auto-reclaimed and `--force-unlock` clears it while refusing a live same-host one.

**Fence:** no new retrieval behaviour. Lifecycle, state and recovery only.

---

## M24 — The MCP management surface

Normative: §8.2, §8.4, §8.5, §12.

`add`, `remove`, `rename`, `refresh`, `list`, `status` as MCP tools alongside `search` — twelve tools
total on the primary server. Tool descriptions written to the occasions standard §8.3 sets, which is this
project's measured position rather than a style preference: Amazon Q ships a 25-word description stating
what its tool *is* and never when to reach for it, and its own documentation makes the human the trigger.
The four §12 counters, written best-effort and abandoned on `SQLITE_BUSY`.

**Probe before building:** twelve tools on one server is new here, and M16 measured that tools arrive
deferred under Claude Code. Confirm the tool list is delivered whole and the descriptions are not
truncated, before writing six more.

**Three things this milestone inherits, all deliberately deferred rather than forgotten.** The search
tool's description was shipped *without* §8.3's sentence pointing at `zikaron_knowledge_list`, because
a description that names a tool the server does not register is the defect §8.4 records in a
comparable product; restoring that sentence belongs to the change that makes it true, which is this
one. The README still documents no way to create a corpus, which is why it does not mention one —
the management tools and the `knowledge/` directory they produce are documented here, in the
milestone that makes a corpus reachable without leaving the harness. And **`refresh` still requires a
name, in both surfaces**: §8.4's `refresh(name=None)` — every knowledge base, each one's lock checked
on its own and `already_indexing` reported per corpus rather than failing the call — belongs to §8.4,
which is normative here and was not in M23. §9's CLI block already spells the optional form, so this
milestone makes the CLI match it as well as adding the tool.

**Invariants:** none new. **Done when:** an agent creates, fills, searches, renames and removes a KB
without leaving the harness; `remove` without `confirm` fails and says what would be destroyed; `refresh`
under a held lock reports `already_indexing` rather than queueing; `refresh` with no name reaches every
knowledge base and reports per corpus; the consolidator mode registers none of
the twelve; counters advance, and a `SQLITE_BUSY` during a counter write does not delay a query.

**Fence:** `--force-unlock` stays CLI-only, per §8.2's stated exception.

---

## M25 — Dogfooding, and the parameters this design deliberately did not tune

Normative: `FINDINGS.md` open questions 1–3 and §16 items 1–3 of the design.

Install into a real corpus — the operator's own mirror-tree `.md` knowledge is the intended first
subject — and use it. Then run the sweep the design has been deferring since it was written:
`rrf_k`, `fusion_depth` and arm weighting against ~22,800 chunks rather than the 187-record benchmark
they were chosen on, with the identifier-versus-prose split that FINDINGS open question 8 measures at
0.194–0.233 and AWS's own guidance corroborates.

**The measurement discipline is this project's, not a new one**: name the quantity before quoting a
number, preregister the decision thresholds, and record what did not replicate.

**`limit_per_kb`'s default is one of the parameters in scope, and its crossing point is already
measured** — start from the number rather than re-deriving it. Over five real trees at the shipped
defaults, a search across three corpora fits (19,764 payload bytes of 24,000) and the **fourth**
corpus is where the response cap begins dropping whole groups; one result serializes to roughly
950–1,374 bytes on prose. Harness, re-runnable in one command: `experiments/m22_response_cap.py`.
An earlier figure putting that crossing at the third corpus was taken while the cap double-counted
the transport's two copies, and is withdrawn in place in `FINDINGS.md` — do not tune against it.

**The tool descriptions are in scope as a budget, and the measurement that decides it is the
operator's.** The primary server's `tools/list` answer is **18,594 bytes over twelve tools** —
14,971 of it descriptions, mean 1,248, and skewed: `zikaron_knowledge_search` 2,498,
`zikaron_knowledge_status` 1,982, `zikaron_knowledge_add` 1,891, against 457 for the smallest.
Harness, re-runnable in one command: `experiments/m24_tool_list_size.py`.
**What that does not establish is the cost**, which is why the number above is a size and not a
verdict: what a description costs is context-window occupancy on every turn of every session, and
that is read with a context inspector against a real session rather than computed from bytes. The
operator takes that reading; this milestone starts from it.

**The seam to cut on, if the reading says cut: *when to call and what to pass* stays, *how to read
what came back* goes.** Measured on the three largest, the second category is 1,210 of 2,498 bytes
in `search` (empty-group semantics, the five `state` values, `snippet`/`truncated`/`stale`/
`groups_dropped`), 1,252 of 1,982 in `status` (a field glossary — `files_seen` against
`files_indexed` against `files_skipped`, partials-versus-totals, `lock.live`, `orphans`), and 365
of 1,891 in `add`, whose bulk is *input* semantics and belongs where it is. That is ~2,827 bytes,
roughly 15% of the whole tool list, describing fields the model cannot see yet — a permanent cost
for information useful in exactly the turn after a call returns, when the result itself could carry
it. A tool result delivers ~29,923 tokens before truncation
(`research/claude-code-mcp-result-truncation.md`), so the transient channel is not the scarce one.

**Two things are not to be cut on size alone, and this is the half a byte count gets wrong.** The
*occasions* paragraphs are the one part of a description this corpus has evidence **for**:
`research/amazon-q-knowledge-integration.md` found the nearest comparable product ships a 25-word
description with no trigger guidance, and the consequence is that a human is the trigger — the
agent never reaches for it unprompted — while the neighbouring `todo_list` spends 78 words on
triggers. Our own recall moved 10 → 188 searches after a prose change, with that entry's stated
attribution caveats. And `zikaron_knowledge_search`'s 188-byte untrusted-reference paragraph is the
poisoning boundary. Cutting either is the change most likely to read as a clean win and quietly
stop the tools being used.
**Unmeasured, and named as such so it is not quoted as a finding:** whether a model choosing among
twelve tools chooses *worse* when each carries 2,500 bytes. That is an attention argument, nothing
in this corpus measures it, and it should not be used to justify the cut on its own.

**Invariants:** none new. **Done when:** a research note reports search-per-session use on a real
corpus, the empty-group rate from the §12 counters, and the swept parameters with the evidence for
each; any parameter moved is moved in `meta` with a stated reason; §16's open questions are each
either closed with a measurement or restated with what is still missing; and the description budget
is either cut against a context reading, or left with the reading recorded as the reason.

**Fence:** no new capability. Measurement and tuning only — and a description cut is prose, so it
moves in lockstep with the design's block quotes and the parity tests that compare them.

---

## M26 — Rerank the pull path, because retrieval finds the document and picks the wrong passage

Normative: `design/retrieval.md` §"Reranking" and **D23**, whose rejection is scoped to the *push*
path and which says in terms that the pull path is **not** rejected. Knowledge search is the pull
path. `knowledge-index.md` §7.2 (within-KB ranking) and §16 items 1 and 7.

### Why this, and why it is not more measurement

M25 measured the shipped configuration on 150 mechanically-labelled conceptual queries against
2,720 chunks of CockroachDB RFCs, and **no configuration of `rrf_k`, `fusion_depth` or an arm weight
beat it by enough to move** (`research/m25-fusion-sweep.md`). What it also measured is that the
absolute quality is poor, and **where** it is poor:

| outcome on the shipped config, post-cap top 5 | share |
|---|---|
| right section returned | **39%** |
| **right file, wrong section** | **28%** |
| right file not retrieved at all | **33%** |

**The 28% is a ranking failure inside a document retrieval already found, and a cross-encoder is the
standard fix for exactly that shape.** The 33% is an embedding or query-construction problem and is
**not** this milestone. Tuning cannot reach either: M25 showed the fusion parameters are flat on
this family, and the two query classes want opposite arm weights, so no constant serves both.

**No new dependency.** `fastembed 0.8.0` already ships `fastembed.rerank.cross_encoder.TextCrossEncoder`;
`Xenova/ms-marco-MiniLM-L-6-v2` is 80 MB, with `jinaai/jina-reranker-v1-turbo-en` (150 MB) and
`BAAI/bge-reranker-base` (1.04 GB) as alternatives. Verify the list with
`TextCrossEncoder.list_supported_models()` rather than trusting this line.

### What ships

A reranking stage in `core/knowledge/search.py`, applied to the fused candidate pool **before**
§7.3's per-file cap — the cap must act on the final order, not on an order the reranker then
rewrites. One new configuration key, **off by default until the bar below is cleared**, declared in
`schema.md`'s table like every other key.

### Decisions to settle before any code, and record with reasons

1. **Where the model is loaded, and by whom.** D22 forbids the hook loading an embedding model and
   §6.1 protects the search path's latency. A cross-encoder is heavier than the encoder. It belongs
   to the service, loaded once; a per-search load is disqualifying and must be shown not to happen.
2. **Whether the key is per-KB `meta` or read from configuration at search time.** M25 recorded
   that §10's own stated criterion — *does it describe how the index was built?* — puts search-time
   keys in the second group, and that `rrf_k`/`fusion_depth` are in the first by an argument that
   does not apply to them. **A reranker model changes no stored bytes.** Do not repeat that mistake:
   this is a search-time key.
3. **How many candidates are reranked**, and what happens when the pool is smaller.
4. **Degraded mode.** A missing or unloadable reranker model must degrade to today's ranking with a
   line in the log, never fail the search. §11 is the pattern.

### Done when — preregister before the first run, in the M25 pattern

`research/m26-rerank-preregistration.md`, written before any number exists, fixing the metric, the
query set and these thresholds. **The bar is deliberately 2.5× M25's 0.02**, because a model load
and hundreds of milliseconds must buy something *visible*, not something *detectable*:

1. **hit@5 on the `heading` family improves by ≥ 0.05 absolute** over the shipped configuration,
   with a 95% paired-bootstrap CI excluding zero.
2. **Added latency ≤ 250 ms at p50** for a five-corpus search, measured on the machine and reported
   with its load average, not asserted.
3. **No family regresses** by more than 0.01 — the span families included, since a reranker that
   improves conceptual queries by wrecking exact-phrase lookup is not an improvement.

**Miss any of the three and it does not ship**: the key is not added, §16 gains the negative result,
and the note says so. That is an acceptable outcome and naming it here is deliberate.

### The instrument already exists — this is a re-run, not a project

Everything M25 built is reusable and is the reason this is a day rather than a milestone-sized dig:

```
# 1. corpus  (~6 min; identical to M25's — same commit, same command, same 20 non-markdown chunks)
git clone --depth 1 --filter=blob:none --sparse https://github.com/cockroachdb/cockroach <c>
cd <c> && git checkout 13cb3eb27674b4a981e5c526d04c2387e81efd0b && git sparse-checkout set docs/RFCS
.venv/bin/python experiments/m25_build_sweep_corpus.py <c>/docs/RFCS <store> cockroach_rfcs
# 2. oracle + baseline: m25_fusion_sweep.py's build_queries(), heading family, 150 queries, seed 20260918
.venv/bin/python experiments/m25_fusion_sweep.py <store> cockroach_rfcs 150
```

`experiments/m25_fusion_sweep.py` carries the query builder, the filtered-ranking exclusions, the
paired bootstrap and the per-file cap mirror. `experiments/m25_verify_note_figures.py` checks every
published figure against the committed run — **extend its `SOURCES` to M26's note**, or it silently
covers only M25's.

### Traps M25 paid for, listed so M26 does not pay again

- **Preregister the *quantity*, not only the threshold.** M25 fixed 0.02 on a pooled metric later
  measured invalid; 48 cells cleared the bar as written. Fix what the number is a number *of*, and
  fix what makes a query family admissible, before the families exist.
- **Measure the instrument before measuring with it.** Seven harness corrections were needed, each
  with a symptom already visible in the harness's own output.
- **A mislabelled output field is a false claim with a number attached** — one sent a review round
  into a wrong blocker.
- **`heading` scoring requires the exclusions** M25 built (the holding chunk, and same-titled
  sections' heading chunks). A reranker will rank the holding chunk first on every query if it is
  not excluded, because it contains the query verbatim.

### Fence

Reranking only. **Not** the 33% — no embedder change, no query rewriting, no chunking change; each
is its own milestone and each has a measured share of the failure now. No change to `rrf_k`,
`fusion_depth` or arm weighting: M25 closed those.

---

## M27 — Widen the supported Python range, behind a version seam

**Every `file:line` below was read against the tree as it stood before this milestone, and the
milestone's own edits move many of them.** Locate by the name beside each number, which is why both
are given. **The `main.py` citations moved twice** — once when its docstring grew, then again when
the startup log line was reordered — so the numbers there were stale, corrected, and stale again
within the hour. Where that happened the number has simply been dropped in favour of the name. This
note is not an apology; it is the argument against citing a line into code the same change edits.

Normative: `design/coding-standards.md` §1 (structure), §6 (dependencies) and §9 (the check gate) —
**§6 and §9 are this milestone's normative output and it writes both**; `design/architecture.md`
§"Idle self-stop", which owns the socket-unlink sentence this changes the meaning of.
Measurements: `research/python-portability-probes.md`. Prior art:
`research/python-distribution-portability.md`, `research/python-313-314-porting-audit.md`.

`requires-python = "==3.12.*"` becomes `>=3.12`. The **floor** is real and stays — the package uses
PEP 695 syntax at **18 sites across 10 modules**. The **cap** had no recorded rationale anywhere in
the corpus, and D19 only ever said "latest stable versions", so it was development convenience that
hardened into a distribution constraint. **It was also hiding two defects, both found within an hour
of lifting it**, and that is this milestone's justification. Not reach, and **not** cheapness:
supporting a range is the *expensive* choice, since it buys a seam, a matrix and a porting audit
every October, where shipping a single managed interpreter would buy none of them and pin SQLite for
free. It is worth paying because a cap is a way of never finding out.

**The two differences, and why they are unequal.** `asyncio.Server._active_count` became a
`_clients` set in 3.13; `RunningServer.close_all_connections` read it in three places — its loop
condition and both `ShutdownTimeoutError` messages — and 18 tests go red. That one is **loud**,
and the existing gate finds it the moment the cap lifts. 3.13 also added `cleanup_socket` to
`create_unix_server`, **defaulting to `True`**, so a Unix server now unlinks its own socket file on
close; `serve`'s `start_unix_server` call passed no such argument and took the new default. That one
is **silent** — it
passed 2,847 tests — and it is the one that says the gate alone is not a sufficient instrument here.

**And the silent one was already written down, which is the more useful half of that story.**
`tests/test_service_main.py:555–558` states the 3.13 default, what it would do to the assertion
beneath it, and that *"`pyproject.toml` pins `==3.12.*`, so the guard holds as long as that pin
does"* — a correct, dated prediction of exactly this milestone, sitting in a test comment that no
sweep would surface because nothing reads test comments looking for the consequences of a pin.
Knowing a thing and having it *reachable* are different properties, and only the second survives a
session boundary.

### What "supported" means, and what §6 says

**§6 gains these five propositions.** They are the milestone's normative output, so they are stated
here rather than delegated:

1. **Floor `3.12`, no cap.** PEP 695 syntax at 18 sites across 10 modules is the floor's reason.
   `research/python-distribution-portability.md` §4 carries the argument against reintroducing a cap:
   a cap makes a resolver backsolve to older, possibly-broken releases instead of failing
   informatively.
2. **"Supported" means "tested", and "tested" means the minors `check-matrix.sh` runs** — today
   3.12, 3.13, 3.14. There is no second, looser sense of the word **as applied to a Python version**;
   D34 and `design/harness.md` use "supported" of *harnesses*, which is an unrelated sense.
3. **Every stdlib difference between tested minors lives in `zikaron/service/asyncio_compat.py`, as
   one row per *behaviour change*, keyed by the minor that introduced it** — not one row per
   supported minor. Lookup is the greatest key less than or equal to the running version. So today
   the table has two keys, `(3, 12)` and `(3, 13)`, and 3.14 resolves to the `(3, 13)` row rather
   than duplicating it. **The key set is a function of CPython's history, not of what we test**,
   which is why no drift test ties it to the matrix list: a minor that changed nothing gets no row,
   and that is the correct data model rather than an omission. **Nothing else under `zikaron/` — nor
   under `tests/` — reads the running version**, which done-when 3's scan covers and which this
   proposition must say, since as §6 text it is what a reader will believe. A difference in a stdlib
   module *other* than `asyncio` is a recorded decision about where the seam widens, not a second
   compat module appearing by itself.
4. **A minor newer than the matrix is installable and untested.** `>=3.12` means pip will install on
   3.15 the day it ships, and the brief chooses this behaviour deliberately: the seam applies its
   **newest row**, so a further private-API move fails loudly at the first shutdown rather than
   being masked by a fallback. A startup refusal was rejected — it is the cap this milestone removes,
   wearing a different hat. Adding a minor to `check-matrix.sh` is what makes it supported.
5. **Deprecations are errors in the matrix only**, never in `pyproject.toml` and so never in
   `check.sh`. **The reason is the interpreter, not the dependencies.** *(As built, narrower than this
   first read: the pin is on **direct** dependencies only, and §6 now states that limit — a transitive's
   release reaches any virtualenv on its next build, pin bump or not. The interpreter reason stands on
   its own and is the one that ships.)* What makes the local gate the wrong home is that it runs
   **one** interpreter: a
   deprecation raised only on a newer minor is invisible there whatever the filter says, and
   error-on-deprecation belongs where the interpreter varies. *(The decision was taken on the weaker
   "a dependency release must not redden the gate" framing. That framing is wrong for two reasons, not
   one: the pin covers only direct dependencies, so a transitive release does reach a virtualenv on its
   next build. The decision stands on the interpreter reason alone.)*

### The seam

**One stdlib-only module, `zikaron/service/asyncio_compat.py`, holding each difference as data.**
This is the discipline `CLAUDE.md` already states for `zikaron/harness/`, where the words are *"the
one seam, stdlib-only, where a harness difference is allowed to live"* and *"Add a harness difference
**there**, as data, never as a branch downstream of it"* — the same rule, applied to a second axis.
The shape is **a table keyed on `sys.version_info[:2]`**, consulted by two functions:

| function | 3.12 | 3.13, 3.14 |
|---|---|---|
| `attached_connection_count(server)` | `server._active_count` | `len(server._clients)` |
| `unix_server_kwargs()` | `{}` | `{"cleanup_socket": False}` |

`unix_server_kwargs()` must be a **function returning a fresh mapping**, never a shared module-level
dict a caller could mutate; and its 3.12 row is `{}` rather than `{"cleanup_socket": False}`, because
the parameter does not exist there and passing it raises `TypeError`. *(`FINDINGS.md` once stated that
value unconditionally and now carries the correction with a withdrawal note.)*

**"As data, not as a branch" is mechanical here, not stylistic, and it was measured in this
repository.** `pyproject.toml` fixes `python_version = "3.12"` for mypy, and mypy evaluates
`sys.version_info` comparisons against that value during semantic analysis, skipping the losing block
**without** a `warn_unreachable` report. A probe with a deliberate type error in each position, under
`strict` plus `warn_unreachable`:

| construct | mypy, `python_version = 3.12` |
|---|---|
| error inside `if sys.version_info >= (3, 13):` | **not reported** |
| error inside the matching `else:` | reported |
| errors in **both** rows of a keyed table | **both reported** |

So a version *branch* would ship the 3.13+ row un-typechecked on all three matrix interpreters, and
an unused `type: ignore` inside it would go unreported too. **No version branches inside the seam
either** — the table is the mechanism. `[tool.ruff] target-version` and mypy's `python_version` both
**stay at the floor**, `py312`/`3.12`, so the strictest row keeps being checked.

**Named for `asyncio`, deliberately.** §1 forbids `utils.py`, `helpers.py` and `common.py` because
such names attract whatever has no home, and a module called `compat` is the same trap with a
technical-sounding name.

**`cleanup_socket=False`.** The alternative — accept the new default — leaves the Python minor a live
variable in the socket lifecycle, which is the one thing this milestone exists to remove. It also
forces a rewrite of `main.py`'s *"the socket is unlinked exactly once — by whichever self-stopping
task fired"* into a version-dependent claim, and three neighbouring comments reason from that
sentence. `False` keeps it true.

### The contract nobody pinned

Today's tests assert `not sock_path.exists()` **after** shutdown — `test_service_lifecycle.py:60,98,147`,
`test_service_main.py:92,203,559,723`, `test_service_encoder_failure_stop.py:56,76`,
`test_service_lifecycle_integration.py:851` — an end state that is **identical on 3.12 and 3.13
whoever performed the unlink**, which is precisely how the change walked through 2,847 passing tests.
The new test asserts the **mechanism**: a server started through **`server.serve`, the product's own
path**, and closed through `shut_down()` **leaves its socket file on disk**, on every minor the matrix
runs. Through `serve` rather than by calling `asyncio.start_unix_server(**unix_server_kwargs())`
itself, because the latter passes with `serve`'s own call unchanged and so guards nothing. It fails on
3.13+ without the seam, and that is what makes it worth writing.

**Verify both guards by mutation before trusting either** — M14's practice, whose measured
justification is that the gate was green while something material was wrong three separate times.
The oracle for `attached_connection_count` already exists and can be named rather than designed:
`tests/test_service_server.py::test_shut_down_survives_a_connection_accepted_but_not_yet_self_registered`.
**The mutation is of the seam row to a constant `0`, and where it fails depends on this
milestone's own other edit.** Once `:148`'s precondition poll goes through the seam — which done-when 3
requires, since it reads the private counter directly today — a zero row makes the `for … else` at
`:147–152` exhaust its turns and raise *"the server side never attached the accepted transport"*
**before `shut_down_task` is created at `:174`**. So the failure to expect is an `AssertionError` there,
**not** a `ShutdownTimeoutError`. The other valid form — mutating the **caller** in
`close_all_connections` to `len(self._connections)` — passes the poll on a correct row and fails later:
the loop at `server.py:322` never enters, nothing is cancelled, and `shut_down`'s bounded
`wait_closed()` raises `ShutdownTimeoutError` at its 5 s deadline. Both fail the same test, which is
why it is the oracle for both. **Reading the outcomes**: a green run means the mutation did not take;
a *timeout* rather than an `AssertionError` under the **row** mutation means `:148` is still reading
the private counter directly — the poll passed on the real count and handed the zero row to
`close_all_connections`, which is the pre-milestone mechanism — so done-when 3's edit to that line has
not landed. An `AssertionError` at `:152` under the **caller** mutation means the row was mutated
instead of the caller. *Which* timeout the caller mutation surfaces is not a signal: `shut_down`'s own
5 s deadline and the test's own final `wait_for` start within microseconds of each other, and the
measured run here was won by the test's, producing a bare `TimeoutError`.
**The poll goes through the seam rather than being re-targeted at something seam-free**
(`handler_started`, set inside the same window at `:128`, would also work): through the seam it
exercises the row against a raw `asyncio.Server`, which is the exact shape production hands it.
*(Not "mutate it to `len(running._connections)`": `attached_connection_count` receives an
`asyncio.Server` and cannot see the `RunningServer`'s own set, so that mutation is not expressible in
the function it would test.)*

### The matrix, and its contract

`./check.sh` keeps its **default-invocation** behaviour byte-identical and gains **one behavioural
change** — its
hard-coded `venv=.venv/bin` becomes `venv="${ZIKARON_VENV:-.venv}/bin"` — plus the two header-comment
sentences done-when 11 names, which change no behaviour. That is what lets the matrix reuse the
one gate instead of copying it — and copying it is the trap, since `tests/test_check_gate.py` polices
`check.sh`'s `--cov` package list and a second script would put that list in two places, which is the
two-sites failure this corpus keeps recording.

`check-matrix.sh` then:

- iterates the minors **3.12 3.13 3.14**, fixed in the script rather than read from the environment,
  resolving each as
  `python3.<minor>` on `PATH` — `uv python install` puts exactly such shims there, which is how "names
  interpreters rather than requiring uv" and "uv in practice" reconcile. *(As built, three sources in
  order: the override, then `uv python find --managed-python --no-project`, then `python3.<minor>` on
  `PATH` as a last resort. `uv python install --no-bin` deliberately puts **nothing** on `PATH` — the
  shim this bullet expected is exactly what pointed every matrix virtualenv into a `/tmp` session
  directory, so the reconciliation it describes was the hazard.)* **A per-minor override
  `ZIKARON_PYTHON_3_13=/path/to/python` names a path only; nothing in the environment can add or drop
  a minor**, or done-when 9's drift test would be parsing a list the environment could silently
  change;
- creates `.venv-matrix/<minor>` with `-m venv` and `pip install -e '.[dev]'` when absent, and reuses
  it while a stamp of `pyproject.toml`'s hash **and the base interpreter's `realpath`**, written only
  after a successful install, still matches
  — rebuilding rather than installing over when it does not, since `pip install -e` never removes a
  dependency the file has stopped declaring *(as built; the brief originally reasoned from exact
  pinning, which covers upstream arrivals and not our own changes failing to arrive. The interpreter
  half was added at code-review round 10: without it, repointing `ZIKARON_PYTHON_<minor>` at a
  different build of the same minor kept the existing venv and reported green for an interpreter that
  never ran — and SQLite, which no seam can absorb, comes with the interpreter)*;
- runs, per minor, `ZIKARON_VENV=.venv-matrix/<minor>` with `PYTEST_ADDOPTS` and `PYTHONWARNINGS`
  both set to error on deprecations, invoking `./check.sh` — pytest reads `PYTEST_ADDOPTS` natively,
  so the filter needs no second copy of the gate; **`PYTHONWARNINGS` is there because the pytest
  filter is applied in-process and does not reach the service, hook and MCP processes the integration
  tier spawns** *(added as built, after a review round; measured not to disturb `mypy --strict` or
  those spawning tests)*;
- fails on the first red minor, naming which — and **no interpreter from any of the three sources is a
  red minor, never a skip**, or a machine carrying only 3.12 would satisfy the milestone rule with one
  interpreter, which is the hole `conftest.pytest_runtest_makereport` already closes for the integration
  tiers;
- **checks that `.venv-matrix/<minor>/bin/python` reports the minor it is labelled with, before anything
  is installed into it**, and refuses naming the remedy otherwise *(as built, after a review round: a
  wrong override or a stray shim would otherwise run one version under another's name and report green
  for a version that never ran)*;
- **takes `--parallel`, which runs every tested version concurrently** *(as built, on operator
  request: ~3.5 minutes warm against roughly nine sequential)*. Each version gets its own coverage
  file and tool caches through `ZIKARON_CACHE_SUFFIX`, which `check.sh` reads and which defaults to
  empty so a plain `./check.sh` writes exactly the paths it always did; `.gitignore` gained trailing
  wildcards, without which those per-version paths are untracked-but-not-ignored and every parallel
  run fails on its own tree-identity guard. Virtualenv preparation stays sequential, since an
  editable install writes one `zikaron.egg-info/` that concurrent installs would race;
- **stops every process it started on `INT`, `TERM` or `HUP`** *(as built, after three review rounds)*.
  Bash starts `&` jobs with SIGINT **ignored**, so a Ctrl-C would otherwise leave every gate running,
  and the next run would merge an orphan's coverage into its own. Processes are found by a token in
  their environment rather than by walking parent links: a group-delivered `TERM` or `HUP` kills the
  intermediate shells first, after which `timeout` and `pytest` have no ancestry to walk — measured,
  six orphans survived a descendant walk and none survives the token. The handler kills before it
  prints anything, which is not cosmetic: a hangup is generated *by* the terminal going away, so the
  first write to stderr fails, and under `set -e` a handler that announced itself first exited
  having killed nothing — measured with `/dev/full` standing in for the hung-up pty, nine surviving
  processes against zero. `check.sh` additionally erases `${COVERAGE_FILE}.*` fragments before its
  gate whenever the suffix is set, so a run killed outside the trap cannot lend its data to the next;
- **prints a tree identity on its last line** — `HEAD`'s short hash alone when the tree is clean,
  otherwise `HEAD+<12 hex>` over every difference from `HEAD` plus the content of every untracked,
  non-ignored file — **samples it before and after the loop and refuses if they differ** *(as built;
  §9 makes matching identities the condition for per-version runs to count as a milestone gate, since
  three subset runs on three trees are indistinguishable from three on one)*.

**When it runs, stated once here; every site that must say it carries the phrase `additionally
required before a milestone lands`, so one grep returns them all.** *`./check.sh`
is the per-edit gate and remains the definition of done for a change; `./check-matrix.sh` is
additionally required before a milestone lands.* No conditional list — "whenever `pyproject.toml` or
the seam changes" reads tighter but turns a mechanical rule into a judgement call, and the judgement
would be made by whoever least wants to spend the seven minutes. Without this sentence §6
proposition 2 quietly voids itself: "supported means tested" would be true only on the day M27 lands
and never verified again.
**The residual, stated so it is a chosen gap rather than a discovered one**: a commit that is not a
milestone — `89a1e00` is the shape, a fix landed between milestones — is never matrix-gated. Accepted,
because the alternative is the conditional rule above, and because the next milestone to land catches
it before anything ships.

**What the deprecation filter is known to surface, and what it is not.** Measured on 3.14: **14
`asyncio.get_event_loop_policy()` call sites, all in `tests/test_service_main.py`, none in the
shipped package**, deprecated with removal in 3.16 — and **nothing else**, under an all-origins
filter. They are replaced here rather than left to redden the new script on its first run. All 14 sit
inside `async def test_…` bodies, so a running loop exists at each and `type(asyncio.get_running_loop())`
is the drop-in; `asyncio.SelectorEventLoop` is platform-shaped and `DefaultEventLoopPolicy` is itself
deprecated. ~~**3.12 and 3.13 were not run under the filter**, so a third-party deprecation there is
the one way this can still surprise on first execution.~~ *(As built: all three have since run green
under both filters — the in-process one and the exported one that reaches spawned children — and
nothing further surfaced.)*

**Coverage, stated so it is not discovered.** The `(3, 12)` row is unexecuted on 3.13 and 3.14 and the
`(3, 13)` row on 3.12, so `show_missing` lists whatever lines those bodies occupy **on their own** —
none if the rows are lambdas inside the table literal, one or more if they are `def`s — and the matrix
produces three coverage measurements against one `fail_under = 95`. **Accepted, with no pragma**
whichever shape the rows take: a row or two is far inside the measured 96.85–98.12% spread, and a
`# pragma: no cover` would suppress exactly the signal worth having if the seam ever grows a row
nothing exercises.

**Cost, likewise.** Three venvs at roughly 200 MB each — `onnxruntime` dominates — and at least
3 × ~150 s of tests, plus a first-run install per minor. That is the price of the range, and it is
the reason the matrix is not in the inner loop.

**Three interpreters have to come from somewhere**, and `uv` is how this was measured — **one
measured `uv python install`, 1.44 s**, probably cache-warm, and its python-build-standalone builds
were verified here to carry FTS5 and `enable_load_extension` with a real `vec0` query. A `pyenv` or
distro-packaged set works equally, but **uv becomes a development dependency in practice** — worth
stating plainly, because shipping a managed interpreter to *users* was considered and not chosen, and
this brings a piece of that machinery in for *developers* through the back door.

### The definition of done is stated in nine places (seven when this was written)

`CLAUDE.md`, `README.md`, this file's own header, `.claude/agents/memory-researcher.md`,
`design/coding-standards.md` §9 (~~which defines the gate without using the phrase~~ — **false; it
carries the phrase verbatim, which is what this same section's "the grep returns seven" requires
and `tests/test_definition_of_done_sites.py` now pins**), **`check.sh`'s own
header** — *"The check gate. Nothing is done until this exits 0."* — and, once it existed,
**`check-matrix.sh`'s header**, which states the same rule about itself. The brief's own rule is that
a silently incomplete rule is worse than an inconvenient one, so **all seven change**, and the sweep
is over the *claim* — not over the filename. *(Six until `check-matrix.sh` was written; the seventh
is the file the rule is about, which is the easiest one to forget.)* ~~A grep for the phrase returns
nine lines, the seven sites plus this section and done-when 11 — expected, and said here so the next
person counting does not re-derive it.~~ **— no line count is written here; run the grep, and say
which grep you ran.** *Two exist and they are not the same quantity: `additionally required before
a milestone lands` returns the sites that carry the phrase, which is what done-when 3 nominates as
the count; `definition of done` returns a much larger set including every discussion of the rule,
this section among them. Both move with every edit to this corpus.*
*~~The struck sentence was wrong in every part: the phrase returns 29 lines, 19 outside `reviews/`;
it does not occur inside this section's heading; and the second extra `build-plan.md` hit is
done-when 3.~~ **— that correction was itself wrong in all three parts, which is the finding.** It
silently switched to the *other* grep to get its totals; the heading it says lacks the phrase is
"The definition of done is stated in nine places"; and the hit it reassigns is the one in done-when
**11**, exactly where the original put it. *That clause first carried a line number, which was
stale within the same session — the correction's own insertions had already moved the line it
named. **Fourth generation**, and the first three were counts. A line number is a count of lines;
writing one into the paragraph whose subject is that hand-maintained numbers decay is the defect
rather than an instance of it.* **A stale count was replaced by a wrong one,
inside the paragraph whose subject is that hand-maintained counts decay — the third generation of
one defect.** The numbers are gone rather than corrected a third time.* **Three traps in
that grep, each of which costs or adds a site if unstated**: `build-plan.md:5` writes it as
`definition of "done"` **with quotation marks**, so a search for the bare phrase misses it;
`check.sh:2` states the claim in *different words entirely* and no phrase-grep returns it, which is
CLAUDE.md's own find-by-meaning-not-by-match lesson landing on this very sweep.
~~And the grep does return `FINDINGS-archive.md:773`, which **stays as written**, the archive's rule
being that it records what was believed and when.~~ **— struck: the archive carries no occurrence of
the phrase, in the tree or at `HEAD`, and `:773` is a section heading.** Trap three described a hit
that has never existed, while `tests/test_definition_of_done_sites.py` says in as many words that
the archive "currently filters nothing". *Of the two, the guard is the one that ran.*
*Withdrawn in place rather than renumbered, because this brief has landed and because the way it
went stale is the finding. **It is nine sites since M28**, which added `design/distribution.md` §4
and `.github/workflows/check.yml`'s header, neither existing when the seven were counted.
~~both stating the rule in the same words~~ **— backwards, and it matters because done-when 3
nominates a phrase-grep as the authoritative count.** Neither M28 site carries
`additionally required before a milestone lands`: `distribution.md` §4 writes "required before a
milestone lands" without the adverb, and `check.yml`'s header says "`check-matrix.sh` is what a
milestone needs locally". **So the two are different quantities**: the grep returns the sites
carrying the phrase, pinned by name in `tests/test_definition_of_done_sites.py::PHRASE_SITES`,
while the larger set is the sites *stating the rule in any words* — those plus
`design/distribution.md` §4 and `.github/workflows/check.yml`. Name which one you mean before
quoting either, and **write neither number**: they read *seven* and *nine* here until the kiro
mirror gained the gate rule and made them eight and ten, which is the fifth generation of one
count. Reconciling the two sets means adding the phrase to the two M28 sites or accepting that the
grep under-counts by them, and neither has been done. **And trap two is now refuted by the file it is about**:
`check.sh:2` reads "the per-edit gate and the definition of done for a change", so a phrase-grep
does return it. The paragraph warning that a hand-maintained count decays was itself a
hand-maintained count, and both halves decayed within one milestone.*

Two things travel with that edit. **The hermeticity claim becomes false by omission, in two files**:
`CLAUDE.md` §"The check gate" and `check.sh`'s own hermeticity comment carry it near-verbatim — the gate is hermetic and *"nothing is
covered only there"* — and after M27 the 3.13/3.14 rows are exercised only in the matrix, which needs
three interpreters, i.e. machine state, precisely what those paragraphs promise the gate does not
depend on. **Both** gain a sentence naming the matrix as the deliberate exception: what it needs, what
it alone covers, and that `check.sh` itself stays hermetic — **naming the set by reference, *"the
minors `check-matrix.sh` runs"*, never by listing it**, or this milestone's own edit would falsify
done-when 9's "three places". Fixing one file and not the other is this corpus's two-sites
failure committed inside the edit that exists to prevent it.
And **§9 is already drifted, independently of this milestone**: it prints `mypy --strict zikaron`
against `check.sh`'s `zikaron tests`, and `pytest --cov=zikaron/core` against seven `--cov` flags.
Leaving a known-false command line beside a new sentence is the neighbour contradiction this project
keeps paying for, so §9's block is corrected in the same pass and gains `check-matrix.sh` — when it
runs and what it adds.

### Sites that reason from the pin or from the private read

Enumerated by grepping **`3.12.3`** under `zikaron/` and `tests/` only — the same string appears
twenty-odd times in `research/`, `reviews/`, `experiments/` and at `design/schema.md:5`, none of which
is in this count. That grep catches both phrasings the corpus used, *"pinned"* and *"installed"*, where
either word alone misses sites: `zikaron/service/lifecycle.py:75`, `zikaron/service/main.py:326`,
`zikaron/service/server.py:231` and `:270`, `tests/test_service_main.py:556`,
`tests/test_service_server.py:48`. **Six sites, five files.** Every one records a measurement that
stays true, so **only the four saying "pinned" need anything** — the two saying "installed"
(`main.py:326`, `server.py:270`) already name the minor they were measured on, which is exactly what
is wanted, and they change nothing. A measurement offered as universal that was taken on one minor is
the confidently-stale claim this corpus exists to avoid.

Separately, `server.py:254–291` carries **three** docstring paragraphs reasoning about reading
`_active_count` *"directly, once per pass"* with *"`type: ignore[attr-defined]` at every read
below"*, and `tests/test_service_server.py:92–109` repeats that reasoning on the test side. Both are
false once the seam owns the read. And `tests/test_service_server.py:148` reads
`bare_server._active_count` in *code*, so the guard below must cover `tests/` too.

**Invariants:** none new in `schema.md`'s numbered sense. The new guards are ordinary tests.

**Done when:**
1. `requires-python = ">=3.12"`, no upper bound. `[tool.ruff] target-version` and mypy's
   `python_version` stay at the floor.
2. `zikaron/service/asyncio_compat.py` exists, holding both differences as a table keyed by the minor
   that introduced each, with no version branch anywhere inside it, and exposing
   `attached_connection_count(server)`, `unix_server_kwargs()` **returning a fresh mapping** — never a
   shared module-level dict a caller could mutate — and the interpreter version string done-when 10 logs.
   **The row lookup takes the version tuple as an explicit argument**, defaulting to the running one
   *inside* the seam — because proposition 4's "newest row applies" fires only on a minor the matrix
   does not run, and done-when 3 forbids any test from reading `sys.version_info`, so without an
   argument the rule is unfalsifiable. A test then asserts with literal tuples that `(3,12)→(3,12)`,
   `(3,13)→(3,13)`, `(3,14)→(3,13)` and `(3,99)→(3,13)`: no version read, no private name, no third
   allowlisted file.
   **The row *bodies* get no unit test of their own**, and that is deliberate rather than an omission:
   a stub naming `_active_count` or `_clients` would itself trip done-when 3's scan. They are verified
   by the matrix alone, through done-when 4 and 5.
3. **A source-scanning test asserts the seam is the only site.** The mechanism is
   `tests/test_check_gate.py`'s — a regex over file *text*, not `tests/test_hook_stdlib_only.py`'s
   `sys.modules` diff, which sees *imports* and would be blind to an attribute read on a module every
   file already imports. Scope: `zikaron/**/*.py` **and** `tests/**/*.py`. Spellings covered:
   `sys.version_info`, `sys.hexversion`, `sys.version`, `platform.python_version`,
   `from sys import version_info` — and `_active_count` / `_clients`, which the porting audit asks for
   by name and which `tests/test_service_server.py:148` currently violates.
   **Each is a word-bounded pattern — `\b_clients\b`, `\b_active_count\b` — never a substring.** Six
   sites under `tests/` contain `_clients` and read nothing — **four** distinct test names,
   `test_two_clients_racing…` and three `…both_clients…`, two of them quoted a second time in a
   docstring — and `_` being a word character is exactly what excludes them while keeping a
   backticked `_clients` in a docstring *in* scope. Measured: the bare substring matches those six; the
   word-bounded form matches **nothing in the tree today**, since `_clients` only enters with the seam.
   **Being textual has three consequences, all deliberate.** Prose counts, and that is the point: a
   docstring that still explains the private counter by name outside the seam is exactly the drift being
   guarded against, so the rewrites in done-when 7 say *"the private counter"* rather than the
   attribute name. `tests/test_service_server.py:189`'s assertion *message* names `_active_count` and
   is reworded. And **the scanner necessarily contains every spelling it forbids**, so it assembles its
   patterns from fragments rather than literals and exempts itself — the allowlist is
   `asyncio_compat.py` **plus the scanning test**, which is two files, not one.
4. **`tests/test_service_server.py:148` polls `attached_connection_count(bare_server)`** — the decision
   §"The contract nobody pinned" argues for, carried here so it is checkable — and
   `attached_connection_count` returns the same quantity on all three minors, verified two ways before
   the guard is trusted. **By mutating each row** to a constant `0` under an interpreter that selects it
   — the `(3, 12)` row on 3.12, the `(3, 13)` row on 3.13 or 3.14 — and confirming
   `test_shut_down_survives_a_connection_accepted_but_not_yet_self_registered` fails **at `:152`** each
   time. **And by mutating the caller** in `close_all_connections` to `len(self._connections)` once, on
   any minor, confirming the same test fails: the row mutation, now caught at
   the poll, **never reaches the product's seam call**, so this second mutation is the only one that shows
   that call is load-bearing.
   ~~confirming the same test fails with `ShutdownTimeoutError`~~ — **withdrawn on measurement,
   2026-09-20.** It fails, which is what the guard needs, but *which* exception surfaces is a race
   between two 5-second deadlines that start within microseconds of each other: `shut_down`'s own,
   begun when the task first runs during the `:185` await, and the test's `wait_for(shut_down_task,
   5.0)` at the end of the test body. Run here, the **test's** deadline won and the failure was a
   bare `TimeoutError`
   from `asyncio/timeouts.py`, not `ShutdownTimeoutError`. Naming one of them would send an executor
   hunting for a difference that is scheduling noise. **Require only that the test fails**, and
   expect either. **Mutating only the `(3, 12)` row on `.venv` proves the test is sensitive to a
   wrong 3.12 row and says nothing about the row this milestone actually writes** — M14's "universal
   claim proven only by its best-case fixture", the same lesson §"The contract nobody pinned" cites for
   verifying both guards by mutation.
5. **A server started through `server.serve`** — the product's own path, so that what the test proves is
   `serve`'s own `start_unix_server` call passing `**unix_server_kwargs()` — and closed through
   `shut_down()` **leaves its
   socket file on disk**, on every minor the matrix runs. Verified by mutating the `(3, 13)` row to `{}`
   under 3.13 or 3.14 and confirming it fails. **On 3.12 no row can make it fail, so that run is not
   evidence** — and a test that called `asyncio.start_unix_server(**unix_server_kwargs())` itself would
   pass with `serve`'s own call unchanged and guard nothing.
6. `main.run`'s docstring claim that the socket is "unlinked exactly once" **stays true on every minor
   and says the seam is why** — it
   is true today on 3.12 and false only on 3.13+ without the seam, so this is a claim being made
   durable, not repaired. And `tests/test_service_main.py:555–558`'s comment is rewritten to say that
   `cleanup_socket=False` is what keeps `:559` distinguishing `run()`'s unlink from asyncio's, on every
   minor — rather than the pin, which by then is gone.
7. The four `3.12.3` sites that say "pinned" no longer claim one (the two saying "installed" need
   nothing), `server.py:254–291`'s three paragraphs and
   `tests/test_service_server.py:92–109` no longer describe a direct private read, and
   `design/architecture.md` §"Idle self-stop" states the mechanism the design previously left to a
   docstring: the socket is unlinked by this process alone, because the listener is opened with
   `cleanup_socket=False` through the seam, so asyncio's own 3.13+ unlink-on-close never runs.
8. The 14 `get_event_loop_policy()` sites are `type(asyncio.get_running_loop())`.
9. `./check.sh` green unchanged in default invocation; `./check-matrix.sh` green on 3.12, 3.13 and
   3.14 with deprecations as errors; and a test in `tests/test_check_gate.py`'s style asserts the
   minors named in `check-matrix.sh` are exactly the set §6 states, so those two cannot drift.
   **The set is written out in three places and drift-tested in all three**: §6 proposition 2
   (canonical), `check-matrix.sh`, and `README.md:65`. *As built there is a fourth, written after
   this brief: the `uv python install --no-bin 3.12 3.13 3.14` line in `CLAUDE.md` §"Setting up a
   development environment". It is not drift-tested and does not need to be — a stale copy installs
   a subset, and `check-matrix.sh` then refuses the missing version and prints the install command
   regenerated from `minors`, so the failure names its own remedy.*
   `test_check_gate.py` already parses prose by
   fixed sentence (`_STATED_FLOOR`), so extending it to both prose sites is the existing mechanism, not
   a new one. **`.venv-matrix/` is in `.gitignore`**, which today covers only `.venv/` and `venv/`. **§9 does not restate the set** — it says "the minors `check-matrix.sh` runs" — because a
   fourth copy buys nothing a reference does not. **The seam's key set is deliberately tied to none of
   them**: it is keyed by behaviour change, not by supported minor (§6 proposition 3).
10. The service logs its linked `sqlite3.sqlite_version` **and** its own interpreter version at
    startup, on one line **beside** the configuration dump `service/log.py` already writes, not inside
    it — that dump's documented shape is each non-default value *with the layer it came from*, and
    neither value has a layer. The version string is read **through the seam**, so done-when 3's
    allowlist gains no third file — it stays the seam plus the scanner. Both values are logged because
    this milestone is what makes both vary: Ubuntu's 3.12.3 links SQLite **3.45.1** and a uv-managed
    3.13/3.14 links **3.53.1**, `design/schema.md`'s opening line verifies exactly one of those,
    nothing in the package reads the value at all, and the minor is what selects the seam row.
11. **`coding-standards.md` §6 opens with the five propositions of §"What 'supported' means"** — each
    bold lead sentence and its reason, the interpreter being the first dependency, §6 today saying only
    *"`venv`, latest stable, pinned exactly"*, which says nothing about it. Without this item a verifier
    can pass every other one while §6 still carries none of the standing rules a later session is bound
    by, `coding-standards.md` being binding per `CLAUDE.md`.
    **In that wording except the brief-relative clauses, which are rewritten in §6's own voice** — a
    normative document cannot refer to this one, and one of these sentences becomes *false* on being
    pasted: proposition 1's count is **dated** — "measured at 18 sites across 10 modules when the floor
    was set, 2026-09-20" — or dropped, "PEP 695 syntax is the floor's reason" being sufficient as a rule,
    since no test counts those sites either and the brief's own treatment of the `3.12.3` sites is the
    model; proposition 3's *"which done-when 3's scan covers and which this proposition must say, since as
    §6 text it is what a reader will believe"* — the whole clause, the second half being an instruction to
    the writer rather than a rule — becomes "which a source-scanning test over `zikaron/` and `tests/`
    enforces", and its *"today the table has two keys…"* sentence — a count every added row
    falsifies, guarded by no drift test by this brief's own design, which is the M13-hash rule — becomes
    "the module's table is the record of which minors changed what"; proposition 4's *"the brief chooses
    this behaviour deliberately"* and *"the cap this milestone removes"* become plain statements;
    proposition 5's *"§6's own first rule pins every dependency exactly"* becomes "the pinning rule
    below", since pasted as §6's opening it would point at itself and be false, the pinning rule having
    become the sixth. Its withdrawal parenthetical stays here and in `FINDINGS.md` rather than entering a
    normative document — the operator's rule that a design document states what we are doing, with the
    history in the trail. Proposition 2's sentence is the one done-when 9's drift test parses, so it is
    written together with the regex.
    Then: every definition-of-done site pinned in `tests/test_definition_of_done_sites.py::PHRASE_SITES` ~~carry the two-script sentence from §"The matrix"
    **verbatim**~~ — **withdrawn as built**: every site adapts the wording to its own context and none
    is verbatim. What was wanted is what shipped: each carries the claim with the phrase
    **`additionally required before a milestone lands`** intact, so one grep for that phrase returns
    every site. `check.sh:2` included — and **not** `FINDINGS-archive.md:773`, struck in §"The
    definition of done…" above: the archive carries no occurrence of the phrase, in the tree or at
    `HEAD`, and `:773` is a section heading. *The sentence contradicted itself inside one clause —
    "one grep for that phrase returns every site" and then a site that grep has never returned — and
    the claim had already been struck 187 lines earlier in this same brief.* **Both** hermeticity
    paragraphs — `CLAUDE.md` §"The check gate" and `check.sh`'s hermeticity comment — name the matrix as the deliberate exception;
    `coding-standards.md` §9's command block is corrected to match `check.sh` and names
    `check-matrix.sh` and when it runs; the root `README.md`, under Requirements, states Python 3.12
    or newer with 3.12, 3.13 and 3.14 as the tested set, and its install command is
    `python3 -m venv .venv`.
    *(Both line numbers had rotted — 65 and 84 now land on the knowledge paragraph and the indexer
    table row. Every proposition still holds; only the navigation was wrong, and this brief's own
    done-when 3 already prescribes naming the passage instead.)*
12. `FINDINGS.md` §"Current state — resume here" records the outcome and the review trail, and its
    status line moves off "briefed". **Its four internal contradictions were fixed when this brief landed rather
    than deferred into the milestone** — it had said *"Nothing is decided"* sixty lines above
    *"Decisions taken with the operator"*, prescribed `filterwarnings = error` (a `pyproject.toml`
    setting, which is the outcome the matrix decision exists to avoid), and written
    `unix_server_kwargs()`'s value as `{"cleanup_socket": False}` unconditionally, which is the 3.12
    `TypeError`; and it had kept an *"**Open decision**: pass `cleanup_socket=False` … or accept the
    default"* paragraph forty lines above the one settling it. An always-loaded file that states a
    wrong plan is a defect now, not a milestone task. **The count stays four**: FINDINGS also carried
    the refuted "a `fastembed` release must not redden the gate" reason, fixed in the same pass, but
    that was a disagreement with *this brief* rather than a fifth contradiction internal to FINDINGS —
    said here so the next reader counting them arrives at four rather than five.

**Fence.** This milestone widens the *supported range*; it does not change **how Zikaron is
obtained**. No `uv tool install`, no PyPI publication, no change to the install flow — shipping a
managed interpreter and publishing a package are each their own milestone. (Done-when 1 does edit
`pyproject.toml` metadata; that is the range itself, not packaging.) **No macOS work**: the missing
`onnxruntime` x86_64 wheel, the 104-byte `sun_path` limit and the absent `$XDG_RUNTIME_DIR` are real
and are not touched here. **No SQLite pinning and no minimum-SQLite check** beyond logging the value —
pinning the library means pinning a statically-linked interpreter or vendoring the library, either
of which is the packaging milestone this one deliberately is not. *(The adjective was added at
code-review round 12: a distribution interpreter loads the system `libsqlite3.so`, so pinning it
pins nothing here — which is why §"Still open" names a **managed** interpreter as the remedy, and
always did. The vendoring alternative is round 14's.)*

**And the shutdown perturbation walk is deliberately dropped, by operator decision, recorded here as
a debt rather than as a nothing.** Those cells are socket-lifecycle questions that predate any version
work and that `cleanup_socket=False` leaves exactly as they were. The sharpest one, stated concretely
so it can be read cold: `main.run`'s `except BaseException` path calls `shut_down()` **before**
its own `sock_path.unlink`, so between `server.close()` and that unlink the socket file exists and
refuses connections; a client then takes `hook/connect.py`'s `_vet_and_clear_stale_socket` and spawns a
successor; and the old process's own unlink, running after the close, can then remove the
**successor's** live socket.
**That unlink is a bare `sock_path.unlink(missing_ok=True)` with no vet at all** — as are the four
other bare ones: `main.run`'s signal path (per its own comment) and its force-exit helper, and
the two self-stop paths, `lifecycle.py`'s `idle_self_stop` and `stop_on_encoder_failure`, which are the
*"self-stopping tasks"* `main.run`'s docstring names. Of the **seven** socket-path unlinks under
`zikaron/service/` and `zikaron/hook/`, only two vet anything —
`service/lifecycle.py`'s and `hook/connect.py`'s `_vet_and_clear_stale_socket` — identically named
in both — each of which calls `security.vet_socket_for_unlink` immediately before its `unlink()`. So the hazard is one step worse than
"unguarded against inode identity": even the client-side vet that does exist checks ownership and type
and **not** inode identity, while asyncio's own 3.13+ cleanup — the thing we are switching off — is the
only unlink in the system that checks the inode.
`research/python-portability-probes.md` §5b item 3 records that asymmetry. `CLAUDE.md`'s rule is
triggered by *editing* lifecycle code, which the seam does, so this is a decision to skip a required
step rather than an absence of one.

---

## M28 — Publication: a licence, a sweep, and a continuous instrument

Normative: creates **`design/distribution.md`**, which becomes normative for supported platforms, how
Zikaron is obtained, and what CI asserts — at least §"Platforms" (which M29's Normative line already
points at), §"Acquisition", §"The version scheme" and §"What CI asserts". Amends `design/overview.md`
§4 with **D35** (supported platforms) and **D36** (distribution and acquisition).
`design/coding-standards.md` §9 gains a CI row beside `check.sh` and `check-matrix.sh`, **stating what
CI is rather than adding a third thing to run** — done-when 3 carries the exact distinction, and the
risk this row exists to avoid is a site that merely appends "and CI" and so makes the drift worse.
Prior art: `research/python-distribution-portability.md` §§2a, 3. Measurements:
`research/python-portability-probes.md` §§4, 6, 7.

This milestone publishes the repository and builds the instrument the next one needs. **It ships no
product code.** The ordering is the operator's decision of 2026-09-21 — *publish, then macOS, then
polish* — on the argument that nothing platform-coupled should be fixed by reasoning when a runner
could check it. The cost of that order is stated rather than hidden: the first public commits are
packaging chores, and the corpus goes public with sections mid-argument.

### The decisions this milestone writes down

Settled with the operator 2026-09-21. **Recorded here because `design/distribution.md` does not exist
yet**; once it does, the document wins wherever the two disagree. **Deliberately not counted in this
heading** — a numbered list under a heading that states its own length is an enumeration with no test
behind it, which is the drift this corpus keeps recording; the list below is the count.

**Each decision carries what was rejected, and that is load-bearing rather than decorative.** The
operator's rule is that a design document states what we are doing *with rejected alternatives at the
end*, and `distribution.md` will be written from this brief — so a rejection recorded only in
`FINDINGS.md`'s index, which is explicitly not normative, would not survive into the document that is.

1. **Platforms: Linux and macOS arm64.** ~~Intel Macs are out and it is not ours to fix — `onnxruntime`
   stopped publishing macOS x86_64 wheels (reported at 1.23.2; verify against PyPI's release history
   before quoting the number).~~ **— verified 2026-09-21, and the number survives while the reasoning
   does not** (`research/onnxruntime-macos-wheels.md`). 1.23.2 (2025-10-22) is indeed the last release
   carrying a `macosx_13_0_x86_64` wheel, dropped at 1.24.1 with its own release note saying so, and no
   universal2 wheel exists near it. **But the stack still installs on an Intel Mac for two of the three
   interpreters we support**: `fastembed==0.8.0` excludes only specific broken point releases rather
   than everything below 1.24.2, so a resolver backtracks to 1.23.2 on cp312 and cp313. Only **cp314**
   forces `>=1.24.2` and so fails outright. **The decision is unchanged and its justification is
   restated**: Intel Macs are out because supporting them means supporting a year-stale pinned
   `onnxruntime` on two of three interpreters and a hard failure on the third — not because no wheel
   exists. *(The instructive part is that this brief told its executor to verify the number, and the
   number was the half that held; what was wrong was the sentence beside it that nobody flagged.)*
   Windows is out **by transport**: AF_UNIX plus asyncio's POSIX-only Unix
   transports, so supporting it means a second transport behind the RPC seam and is its own milestone,
   not a flag.
2. **`uv` is the recommended acquisition path and host Python stays supported.** Install-time uv only
   — `uv run`/`uvx` at call time costs **+20 ms** on a process that runs once per user message (probe
   note §7), which is the one budget this design has repeatedly paid to protect.
   **Rejected: requiring `uv` outright**, which is tempting because macOS is exactly where a host
   interpreter fails the `enable_load_extension` test, but reach matters more than a clean single path;
   and **shipping our own python-build-standalone build**, which would pin SQLite for free and remove
   the host question entirely, but reimplements what `uv` already does correctly. The second is kept as
   a later option rather than refuted — see §"Still open" in `FINDINGS.md`.
3. **MIT.** Every runtime dependency is permissive — `aiosqlite` MIT, `sqlite-vec` MIT/Apache-2.0
   dual, `fastembed` and `fastmcp` Apache-2.0 — *and, since M30, `huggingface_hub` Apache-2.0,
   direct rather than transitive (D19 as amended)* — so nothing in the tree constrains the choice.
   **Rejected: Apache-2.0**, whose patent grant and NOTICE mechanism corporate review prefers and which
   half the dependency tree uses, on the grounds that for a SQLite-and-ONNX CLI the grant buys little
   against MIT's shorter, more widely-recognised terms; and **AGPL-3.0**, which would keep the design
   out of a closed product but which most companies' policies forbid installing at all, so for a
   locally-run developer tool it mainly blocks the intended users — and would not bind a harness vendor
   reimplementing the ideas from the public design documents anyway.
4. **Public repository now, PyPI in M30.** Public repo ≠ published package: `uv tool install zikaron`
   before M30's front door exists would ship a release whose installer is unreachable (see M30
   §"The front door"). Until then the documented path is `uv tool install --managed-python git+…`; probe note §6
   measured that artefact shape on a **local tree copy**, and the `git+` form differs only in where the
   source comes from, so the absolute-path shebangs the install contract needs are established for it
   by inference rather than directly.
   **Rejected: a private repository plus PyPI only**, which keeps the working corpus private but gives
   up the free macOS runner — the only instrument available for the platform this work commits to; and
   **a public-code / private-corpus split**, which would get both, at the cost of a maintained
   duplication whose second site is the one nobody edits. That last failure mode is this project's own,
   recorded repeatedly in `FINDINGS.md`.
5. **Model files are fetched and never redistributed** — operator's constraint, stricter than the
   licence requires. ~~`bge-small-en-v1.5` is recorded as MIT in
   `research/embedding-models-technical-prose.md`, which is our own note rather than a primary
   reading; M30 re-verifies it against the model card before shipping a fetcher.~~ **Re-verified at
   M30 against both model cards, and the recorded licence was the wrong repository's**: MIT is
   `BAAI/bge-small-en-v1.5`, the upstream weights, while the quantized ONNX artefact actually
   fetched — `qdrant/bge-small-en-v1.5-onnx-q` — states `apache-2.0`. Both permissive.
   `research/m30-name-and-licence.md`. The constraint
   forecloses vendoring the weights in a wheel, which was the option that would have removed the
   network from first run.
6. **CI is the only macOS instrument.** No Apple hardware is available. What that buys and what it
   does not is §"What CI can and cannot prove" below.
7. **And the order: publish → macOS → polish.** So nothing platform-coupled is fixed by reasoning when
   a runner could check it. **Rejected: local work first**, which would land the front door and the
   model fixes against today's green gate but ship the macOS milestone on reasoning alone, with
   publication then re-opening it; and **paying for private macOS runner minutes** at the 10×
   multiplier, which would keep publication a deliberate act rather than a prerequisite, at the cost of
   money and of an instrument only the operator can see.

### The sweep, and why it is first

Publication exposes the working corpus, so the sweep gates everything else here. **Measured
2026-09-21 over tracked files at `HEAD`:**

| pattern | files | hits |
|---|---|---|
| `/home/nathan` | 19 | 76 |
| `LeibaTrader` | 7 | 60 |
| `~/Trading` | 7 | 22 |
| `zk-dogfood` | 6 | 11 |
| `zk-m26-cockroach` | 4 | 6 |
| the operator's email address | **0** | 0 |

**`zikaron/` itself is clean.** Every `/home/nathan` hit is in `reviews/` (6), `experiments/` (5),
`spikes/` (2), `research/` (2), `.kiro/` (2), `design/` (1) and `FINDINGS.md` (1). So the shipped
package needs no redaction and the question is entirely about the evidence directories.

**Use `git grep`, not a ripgrep-family tool, and the difference is not cosmetic.** Two of the tracked
files below are `.log`, which `.gitignore`'s `*.log` hides from every tool that honours ignore files —
so `rg` reports **17 files / 61 hits** where `git grep` reports 19 / 76. **The files it drops are
exactly the ones carrying the credentials below**, which is as adverse as a tool difference gets. A
future sweep run with the wrong tool will silently under-count and will look clean.

**The table above is necessary and was not sufficient, which review round 1 established and which is
this milestone's most important correction.** It sweeps five path strings and an address — none of
which is a secret — and an earlier draft concluded from it that history could be accepted as it stands.
**It never ran a pattern for a credential.** Measured:

| tracked file | carries |
|---|---|
| `spikes/claude-code-harness/hook.log` | `CLAUDE_CODE_MESSAGING_TOKEN` (32 hex), `CLAUDE_CODE_SESSION_ID` |
| `spikes/claude-code-harness/mcp.log` | the same |
| `research/kiro-mcp-lifecycle-probe.jsonl` | a `kiro_env` object **with values**, on all 21 lines: `KIRO_USER_ID`, `KIRO_TELEMETRY_CLIENT_ID`, `KIRO_TUI_READY_TOKEN`, `KIRO_SESSION_ID` |
| `research/kiro-session-id-probe.jsonl` | **key *names* only** — an `env_kiro_keys` list — plus one value, `env_KIRO_SESSION_ID` (a uuid4) |

**Three are per-process environment dumps** — the `/proc/<pid>/environ` reads D31's own history
describes — and **the fourth is a key listing**, whose only live-capable content is a session uuid.
~~A session-scoped messaging token is plausibly long dead and a telemetry client id is an identifier
rather than a credential, **but this brief cannot say either, because nothing looked.**~~ **— looked,
2026-09-21, on operator challenge: none of it is a risk.** `CLAUDE_CODE_MESSAGING_TOKEN` pairs with
`CLAUDE_CODE_MESSAGING_SOCKET=/run/user/1000/cc-socks/<pid>` — **a Unix socket named by pid, on tmpfs,
under a 0700 directory**. Gone at process exit, wiped at reboot, and even live reachable only by that uid
on that machine, who needs no token to use it. The session ids and `KIRO_TUI_READY_TOKEN` are uuid4s and
local handshake values naming local files. **Two are genuinely not ephemeral** — `KIRO_USER_ID` (`d-…`,
a stable AWS Builder ID directory user) and `KIRO_TELEMETRY_CLIENT_ID` (a stable per-install id) — but
neither authenticates anything, and both disclose less than the committer metadata every commit in a
public repository carries.
**So: no redaction and no history rewrite.** What survives of the finding is narrow and still correct:
*accept history* had been decided **without the relevant class on the table**, which made it uninformed
rather than wrong. It is now decided with looking, and the sweep's job is to record *"looked, nothing
live"* rather than to find something.
**The over-weighting is its own lesson, and the cheaper half was available throughout: a 32-hex string
beside the word TOKEN reads alarming, and the ten seconds of reading that dissolve it cost far less than
the escalation that skips them.** Both the reviewer and I escalated first.

**The fourth row is also a warning about the sweep's own instrument, and it caught both the reviewer
and me.** Round 1 called all four "environ dumps" and I confirmed it with a grep for variable *names* —
which matches a name inside a list exactly as well as a name in an assignment, so it could not have
told the two apart, and I nonetheless wrote "verified independently". **A name-grep cannot establish
that a value is present.** Family 1's `"[A-Z][A-Z0-9_]+":` pattern inherits the same blind spot from
the other side: in this file the JSON key is `"env_KIRO_SESSION_ID":`, lowercase-led, and the list
items are followed by `,` or `]` and never `:` — so the family as written reports **nothing** in a file
this table names. **Decided: widen it to `"[A-Z][A-Z0-9_]+"`** — any quoted upper-snake string, whatever
follows. Family 1 is a *signature* family whose job is to flag a file for a human to read, so
over-matching costs a count while the colon form costs a miss in a file this very table names. *(An
earlier draft of this paragraph said "but decide" and then did not, which is the same defect one level
up.)* The other half of the family is right as written: the token assignments in both `.log` files begin
at column 0, so `^\s*[A-Z][A-Z0-9_]+=` reports them.

**So the sweep gains three pattern families, and the accept-history decision is re-taken on their
output with the operator:**

1. **Environment-dump signatures** in tracked `.log`/`.jsonl` — `^\s*[A-Z][A-Z0-9_]+=` and
   `"[A-Z][A-Z0-9_]+"` (the quoted form **without** a trailing colon, per the decision above) — because
   the unit of exposure here is a dump, not a string.
2. **Credential-shaped names** — `TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL|CLIENT_ID|USER_ID`.
3. **Credential-shaped values** — 32/40/64-character hex runs, and `-----BEGIN`.

For every hit, record **whether the value is live**, which is the fact that decides between redaction
and a note. `.gitignore` already names `*.pem`, `*.key` and `.env*`, and `.claude/settings.json`
carries a deny list, so the project knows this class exists — the sweep simply never ran it.

**Three further things the sweep must not get wrong.**

- **`git grep` reads the working tree, not history.** Every hit above also sits in committed history at
  whatever revision introduced it, and publishing a repository publishes its history. ~~**This brief's
  position: accept the history as it stands, redact nothing retroactively, and fix the working tree
  only where a path is load-bearing.**~~ **— withdrawn as premature, then reinstated once the liveness
  check was actually run.** The position was never wrong; it was **unsupported**, because nothing had
  looked at the credential class. Looked 2026-09-21: nothing live, nothing authenticating (see the
  paragraph above the table). **So accept the history as it stands, redact nothing retroactively, and
  fix the working tree only where a path is load-bearing** — now on evidence rather than by default.
  The ordering rule still binds anything *new* the sweep turns up: removing a live token from the
  working tree while leaving it in history removes nothing, so establish liveness before deciding, and
  the decision is the operator's, the only remedy being a history rewrite — destructive in exactly the
  way `CLAUDE.md` forbids an agent to attempt unasked. A home-directory path remains not a secret.
- **The committer email is in every commit's metadata** and no sweep of file *contents* will find it.
  Ordinary for an open-source repository, and named here only so it is a choice rather than a
  discovery.
- **`LeibaTrader` is a different class from a home-directory path.** It names a private project of the
  operator's, and several findings quote its store's contents. Redacting the *name* while keeping the
  quoted material discloses the same thing, so the decision is per-passage and belongs to the
  operator, not to a grep.

### What CI can and cannot prove

`check.sh` is hermetic — the two harness tiers are excluded because they need a third-party binary
and somebody else's credential state — so a runner can execute the whole default suite with nothing
installed but Python, the dependencies, **`git`, GNU `timeout`, and network access to Hugging Face for
the first model fetch**. That is what makes CI possible here at all, and the three additions are not
pedantry: `timeout` is not on macOS (done-when 4 guarantees it; M29 owns only the residual class of the
same kind), and a runner with no network reaches the model download
and stops.

**CI is strictly stronger than `check-matrix.sh` on one axis and strictly weaker on another.**

- **Stronger: tree identity comes free.** The matrix script had to build a fingerprint over `HEAD`
  plus every staged, unstaged and untracked difference, and sample it twice, because a local tree
  moves while the run is in flight — it caught its own author editing `CLAUDE.md` mid-run. A CI job
  checks out one commit, so *every version saw the same tree* is guaranteed by the SHA rather than
  asserted by a guard.
- **Weaker: it cannot dogfood.** No live harness, so `integration_claude` and `integration_kiro` stay
  local-only and nothing in CI exercises a real session pushing and searching. On macOS that is the
  residual M29 cannot close.

**The Gatekeeper question is answered by CI, which is worth stating because this project's own first
framing said otherwise.** The `integration` tier — real fastembed, real sqlite-vec, real sockets,
real subprocesses — is *in* the default run, so a macOS job performs the full
pip-install-then-`load_extension` sequence on a real Apple machine. If a pip-extracted `.dylib` were
quarantined, that job fails. Caveat: a runner's security context is not a desktop's, so this is
strong evidence and not proof.

**CI must carry the matrix's deprecation filter or it is a second, looser definition of done.**
`check-matrix.sh` sets `PYTEST_ADDOPTS="-W error::DeprecationWarning -W
error::PendingDeprecationWarning"` and the matching `PYTHONWARNINGS`; a job that omits them is green
on a tree the matrix would redden. **One job per version rather than `check-matrix.sh --parallel`**,
because per-version jobs give clearer failure attribution and CI already supplies the tree identity
that script's parallel mode exists to provide — but then the env vars are per-job and have to be
asserted rather than remembered.

**The model download is a per-job cost, and caching it takes one deliberate choice.** The embedder is
64 MB and, left to fastembed's default, lands under `tempfile.gettempdir()` — which on the macOS runner
is a per-session path `actions/cache` cannot name at authoring time. So done-when 6 sets
`FASTEMBED_CACHE_PATH` and caches *that* directory, keyed on the model name and the `fastembed` pin;
M30's revision pin then joins the key. Named here because a setup that silently pulls 64 MB per job per
version is the kind of cost nobody measures until it is a bill.

**Done when:**

1. `LICENSE` at the repository root, MIT, with the copyright holder as the operator names himself.
   **`pyproject.toml` carries `license = "MIT"` — an SPDX expression — plus
   `license-files = ["LICENSE"]`, and *no* `License :: OSI Approved :: MIT License` classifier**, which
   setuptools ≥ 77 deprecates when a licence expression is present (this project pins
   `setuptools==84.0.0`, so PEP 639 is the live shape). Stated exactly because "the classifiers a
   publishable package needs" was the earlier wording and would have sent the executor to the
   deprecated combination. Add `readme = "README.md"` and `[project.urls]` in the same pass — both are
   absent today, and without them the PyPI page is blank.
2. `version` moves off `0.0.0` to `0.1.0`, and `design/distribution.md` states the scheme: semver,
   `0.x` while the install contract may still change, and the one rule that matters — **a release
   whose installed artefacts differ in *shape* from the previous one is a minor bump, never a patch**,
   because those paths are written into harness config an upgrade must be able to refresh.
3. `design/distribution.md` exists and is normative for the decisions above, with **D35** and
   **D36** added to `design/overview.md` §4 and one-line rows in `FINDINGS.md`'s index. `CLAUDE.md`'s
   design table gains its row.
   **And every site stating the definition of done says what CI is and is not**, because CI makes a
   **third** gate and those sites currently name two. **The count is the grep, never a number written
   here**, and **the set is now pinned by name in `tests/test_definition_of_done_sites.py::PHRASE_SITES`**
   — read it there rather than re-deriving, because an addition reddens that guard and reddens
   nothing here. The grep it corresponds to is
   `grep -rn "additionally required before a milestone lands" --include=*.md --include=*.sh
   --include=*.json .`.
   ~~today spanning `check.sh`, `check-matrix.sh`, `CLAUDE.md`, `design/coding-standards.md` §9,
   `design/build-plan.md`'s own header, `README.md` and `.claude/agents/memory-researcher.md`.~~
   **— seven names, and there are eight**: `.kiro/agents/memory-researcher.json` joined the set when
   the gate rule was carried into the kiro mirror, deliberately and with the reason recorded in the
   guard, **and the `--include` list here could not have seen it** — no `*.json`. *A count-is-the-grep
   discipline enforced by a grep blind to one of its own sites, with the enumeration beside it short
   by the same one.* **The grep returns more lines than there are sites, and the
   difference is not drift**: lines inside `reviews/` are quotations of the claim, and lines inside
   this file's own briefs are briefs *about* the claim. Reconcile against `PHRASE_SITES` rather
   than against the line count. **The claim each must carry is the distinction, not the
   third name**: `check.sh` stays the per-edit gate, `check-matrix.sh` stays what a milestone needs
   locally, and **CI asserts the *matrix's* claim — every supported version green on one tree —
   against a commit rather than a working tree, by running `check.sh` once per version rather than by
   running `check-matrix.sh` at all** (done-when 4). So it is not a third thing to run; it is the same
   claim with the tree identity supplied by the SHA instead of by a fingerprint. A site that merely
   appends "and CI" has made the drift worse. **M27's own review trail is
   the evidence for doing this deliberately**: it found an enumeration of these very sites drifting
   across four consecutive rounds.
4. A GitHub Actions workflow runs `check.sh` on Linux for 3.12, 3.13 and 3.14, and on the arm64 macOS
   runner — **the label verified, not assumed** — for **3.12**, the floor, ~~chosen on wheel-availability
   grounds since `onnxruntime` cp314 arm64 wheels are unverified in this corpus~~ **— that reason is
   dead, 2026-09-21: cp314 macOS arm64 wheels have existed since 1.24.1 in February 2026, alongside
   cp314 Linux x86_64** (`research/onnxruntime-macos-wheels.md`). The version choice is now open rather
   than forced, and two facts bear on it that the original reason did not: public-repository macOS
   minutes are **free** on the standard runners, so a second version costs nothing but queue time, and
   3.12 remains the likeliest *host* interpreter on a Mac, which is the case M29 exists to make work.
   **Settled with the operator 2026-09-21: it stays 3.12, on that second ground.** The floor is the
   interpreter a macOS user is likeliest to already have, so it is the version M29's work will be
   judged on; and three advisory-red jobs on a platform already known broken is noise rather than
   instrument in the one milestone whose purpose is to *build* the instrument. The reason is now the
   host-interpreter argument and not a wheel-availability one, and a later milestone widening the
   macOS matrix is free to do so — the wheels are there.
   **The label is settled**: `macos-15`, named explicitly — `macos-latest` migrated to macOS 26
   mid-2026 and `macos-13` is sunset, so the floating label is a moving target
   (`research/github-actions-macos-runners.md`). Every job exports both
   deprecation env vars, and **the drift test asserts that per job** rather than asserting the version
   list alone — the brief's own argument for per-version jobs is that those vars are per-job and must
   be asserted rather than remembered, and a test that checks only the list leaves the thing the
   argument was about unchecked. The version list is tied to `check-matrix.sh`'s by the same test.
   **Each job's interpreter comes from `uv`, by the recipe `CLAUDE.md` §"Setting up a development
   environment" already gives**: `astral-sh/setup-uv` → `uv python install --no-bin <minor>` →
   `uv venv --seed --python <minor> .venv` → `.venv/bin/pip install -e '.[dev]'`. **This is not a
   detail.** `enable_load_extension` is compile-time, `actions/setup-python`'s builds are unverified in
   this corpus, and probe note §4 verified the flag on exactly the python-build-standalone builds `uv`
   fetches — which are also what a `uv tool install` user gets. So the recipe is what makes the
   Gatekeeper and `load_extension` evidence above evidence *about the binary users will run*. It also
   mirrors `check-matrix.sh`'s own first resolution source.
   **A macOS-only step must guarantee GNU `timeout`** (`brew install coreutils` plus its gnubin on
   `PATH`, or equivalent), because `check.sh` wraps pytest in it and macOS ships no such binary.
   Without it the advisory job dies in the shell script before one test runs, and M28 lands reporting
   "advisory red, as expected" having built nothing. Workflow-only, so inside the fence.
   **Confirmed 2026-09-21 and the "or equivalent" is not optional**: the runner image's own readme has
   zero matches for `coreutils`, `timeout` and `gtimeout` alike, so no Homebrew package provides it,
   and macOS ships BSD userland with no `timeout(1)` — *(that readme lists installed **packages**
   rather than `/usr/bin`, so the second half is the documented shape of BSD userland rather than a
   reading of the file; the job's "prove `timeout` is the GNU one" step settles it on the runner,
   since under `bash -eo pipefail` a BSD `timeout` has no `--version` and fails there)* — and
   Homebrew's coreutils installs the GNU tools **`g`-prefixed**, `gtimeout` rather than `timeout`. So both
   halves are required, `brew install coreutils` **and**
   `echo "$(brew --prefix coreutils)/libexec/gnubin" >> "$GITHUB_PATH"`, and a workflow that runs only
   the first fails exactly as if it had run neither.
5. The macOS job is advisory, and **"visible" is operationalised rather than asserted**: an
   `if: always()` step writes the job's outcome and the word *advisory* to `$GITHUB_STEP_SUMMARY`, and
   the drift test asserts that step exists. Whether `continue-on-error` still renders the job red in
   the checks UI is exactly the class done-when 10 admits is untestable before the first push, so the
   first real run records in `design/distribution.md` what the UI actually showed. **Name the
   alternative that needs no setting at all**: a plainly failing job that is simply not a required
   check — there is no branch protection today, so nothing blocks on it either way.
6. The model cache is cached in the workflow, ~~**and the job sets
   `FASTEMBED_CACHE_PATH: ${{ runner.temp }}/fastembed_cache` to make that possible**~~ **— that
   prescribes a form the build then had to reject, corrected 2026-09-22.** The `runner` context is
   available only at *step* level, not in workflow-level `env:` and not in `jobs.<id>.env:`, so a
   `job sets FASTEMBED_CACHE_PATH: ${{ runner.temp }}/…` is a reference to a context outside its
   availability and the job would not start. The built form exports it from `$RUNNER_TEMP` inside a
   `run:` step, through `$GITHUB_ENV`, which reaches every later step including `./check.sh`. The
   *reason* below is untouched and still correct — `runner.temp`
   rather than `github.workspace`, so 64 MB of untracked model does not land inside the checkout where
   `test_version_seam.py`'s tree scan and ruff both walk; `actions/cache` names either at authoring time
   equally well, and this one needs no `.gitignore` change. The
   default is `tempfile.gettempdir()/fastembed_cache`, which on the macOS runner is a per-session
   `/var/folders/…` path that `actions/cache` cannot name at authoring time — it works on Linux only
   by accident. fastembed already honours the variable, so this is workflow-only and inside the fence.
   Key it on the model name **and the `fastembed` pin — until M30 pins a revision, which then joins the
   key** (M30 done-when 7, and the reason is there: `actions/cache` saves only on a key miss, so a key
   that does not name the revision goes stale permanently rather than refreshing).
7. The sweep is run — **all four families: the path strings, and the three credential families above** —
   its per-pattern counts recorded in `FINDINGS.md`, and every decision written down with its reason.
   **Two blocker classes, not one**: any hit inside `zikaron/`, and **any live credential anywhere** —
   the second being a standing guard rather than an expectation, since the four known files were read
   2026-09-21 and hold nothing live.
   There are no `zikaron/` hits today and a test asserting that is cheaper than a habit — but **assemble
   its patterns from fragments**, as M27's version-seam scanner does, or the test file becomes a
   `/home/nathan` hit in every later sweep and the count drifts by one forever.
   **State each pattern, because two of them do not reproduce otherwise.** The email row means *the
   operator's address*: a naive `@` regex returns six hits, all `@example.invalid` placeholders in
   `spikes/spike_git_shapes.py` and two knowledge-git test files, so the pattern must exclude
   `.invalid`/`.example` or name the address directly.
   **And the table's counts are already stale by this brief's own hand.** Writing these sections put
   `/home/nathan` into `design/build-plan.md` several more times and into `FINDINGS.md` once more, and
   the other rows moved the same way, because a document that quotes the strings it counts becomes a
   site. The table is marked *"at `HEAD`"* and is true there. **Reconcile the `design/` and
   `FINDINGS.md` rows against the quoting rather than reading their growth as new exposure** — the same
   reason the test above assembles its patterns from fragments.
8. `README.md`'s install section documents the two supported paths — `uv tool install --managed-python git+…` as
   recommended, a source checkout plus a host `python3 -m venv` as the alternative — and says plainly
   that macOS is untested until M29. **The `git+` URL is not knowable until the remote exists**
   (done-when 10), so README carries the recommended path with the URL as the one placeholder the
   publishing commit fills in; everything around it is written now.
9. `./check.sh` and `./check-matrix.sh --parallel` both green on one tree identity.
   **Expect the first CI run's coverage to sit lower than a local one and do not touch the floor for
   it.** `fail_under` is 95 against a locally measured 96.85–98.12% spread that moves with load,
   because the socket-and-timing branches take error paths or not depending on how a race lands; a
   runner's core count and load differ from this machine's. A red first run on coverage is a fact about the runner, not a
   regression, and neither raising nor lowering the floor is licensed by one CI reading.
10. **The repository is prepared for publication; the operator sets the remote and pushes when it is
    time.** (Operator, 2026-09-21, on an earlier draft that made more of this than it is.) So the
    **session** brings the tree to a publishable state and stops — the *milestone* closes on a green
    push, per (b). Two consequences that do matter.
    **(a) The workflow must name the branch that exists, which is `main`.** ~~The branch name is a
    decision. The working branch is `master` while this repository's stated main branch is `main`, and a
    public repository should not carry that disagreement.~~ **— withdrawn 2026-09-21 on operator
    challenge, and there was no disagreement to withdraw.** "Stated" came from the *harness's* opening
    git-context line, which is Claude Code's own default guess; checked against the repository, there is
    **no `main` branch, no `init.defaultBranch` set locally or globally, and no remote**. ~~GitHub takes
    whatever branch is pushed first as the default, so `master` costs nothing.~~ What remains is the one
    concrete coupling: `on: push: branches:` names the branch, and a workflow keyed to the other one
    would simply never fire.
    **— and the withdrawal was itself refuted the next day, which makes this passage a three-layer
    record of one fact nobody checked.** On 2026-09-22 the operator reported that **the repository
    already exists**: `git@github.com:nathan-shapiro/Zikaron.git`, created through GitHub's own UI with
    an MIT `LICENSE`. Read with `git ls-remote` — which needs no remote configured and writes nothing —
    it has **one branch, `main`, at commit `67088208`, with `HEAD` pointing at it and no `master` at
    all**. So "GitHub takes whatever branch is pushed first" never applied: the default was set at
    creation, before any of this was written. **Local `master` was renamed to `main`** on the operator's
    decision, `git branch -m`, which moves no commit and discards nothing.
    *(The instructive part is now the shape of the error rather than the error. Layer one invented a
    fact from a harness status line. Layer two corrected it by reading the local repository — correctly,
    and it was still wrong, because the question was never local. Layer three read the remote. **Each
    layer checked one more thing than the last and each stopped at the boundary of what it thought the
    question was about.** The brief's own §M28 opening says publication is the subject; the repository's
    own existence was inside that subject and outside every check.)*
    **One consequence the milestone must hand over rather than solve**: local `main` and remote `main`
    share no history, so an ordinary push is refused. Reconciling them — force-push, or merge with
    `--allow-unrelated-histories` — rewrites or merges published history and is **the operator's, not a
    session's**, per `CLAUDE.md`'s standing rule. The remote `LICENSE` and this tree's `LICENSE` are the
    same licence and will resolve to one file either way.
    **The backup refs are a non-issue and the count here was wrong too.** There are **five** —
    `backup-pre-m15-recommit`, `backup-pre-rebase`, `-2`, `-3`, `-4` — not the two an earlier draft
    named, and `git push origin main` sends none of them. Only `--all` would.
    **(b) The workflow cannot be exercised before the first push, and the push is the operator's.**
    Every done-when item above except 5's first-run UI record is verifiable locally; these two are not,
    and a workflow file is notoriously a thing that looks correct and fails on its first real run.
    **So the session brings every locally-verifiable item to green, lands the files, and stops — and
    the milestone is not closed until the operator's push has produced a green run**, which the session
    then records in `design/distribution.md` per done-when 5. An instrument that has never run is not
    yet one, and **M29 does not start on a workflow that has not gone green.**
    *(This item said "stops" and "not complete until green" in two paragraphs that restated each other,
    one of which read as forbidding what the other required — the duplicate arose from trimming the
    item after the operator's instruction and is exactly the fresh-prose defect this trail keeps
    finding. Reconciled at review round 2: the **session** stops; the **milestone** closes on green.)*

**Fence.** No product code. No `zikaron` console script, no model-cache change, no SHA pinning, no
PyPI upload, no macOS fix — each is M29's or M30's, and this milestone's whole value is building the
instrument *before* the fixes rather than after. **The sweep does not rewrite history**, and no git
operation that discards work is performed. **`.kiro/` is not edited** even though it carries two of
the `/home/nathan` hits, per the standing rule.

---

## M29 — macOS green

Normative: `design/architecture.md` §Paths — the `sun_path` sentence and the `$XDG_RUNTIME_DIR`
fallback. `design/distribution.md` §"Platforms" records what the runner established.

**The macOS job goes from advisory to required.** Everything below was believed to be the work, and
**measurement retired the largest item on the branch macOS takes while exposing a small product change
on the branch it does not** — which is why this brief leads both with what is *not* here and with the
one thing that is.

### The `sun_path` limit: a comment defect on the branch macOS takes, an unbounded input on the other

macOS caps `sun_path` at 104 bytes against Linux's 108, both including the terminating NUL, and
`service/paths.py`'s comment on `_HASH_HEX_CHARS` sizes the hash against *"the ~108-byte `sun_path`
limit"*. **Measured 2026-09-21 against the real functions:**

| branch | socket path | length |
|---|---|---|
| `$XDG_RUNTIME_DIR=/run/user/1000` | `/run/user/1000/zikaron/<32 hex>.sock` | 60 B |
| no `$XDG_RUNTIME_DIR` (**the macOS branch**) | `/tmp/zikaron-1000/<32 hex>.sock` | 55 B |

Against macOS's 103 usable bytes (104 with the NUL) that is **48 bytes of headroom on the fallback
branch**. The only input that moves it is the uid's width: uid `501`, macOS's first user, gives 54 B
and 49 spare; a ten-digit uid gives 61 B and 42. *(This figure read **45** in three documents until
review round 1 subtracted it: 103 − 55 = 48, and no subtraction of 55 or 60 from 103 or 104 yields 45.
An arithmetic slip, propagated by copying rather than re-deriving, inside the pair of documents whose
argument is that a number you did not produce is somebody's recollection.)*

**The lock path is not a consumer of this bound**, and an earlier draft implied it was by adding its
five bytes to the figure. `lock_path` is an ordinary file opened for `flock`; `sun_path` bounds only
what is passed to `bind()`. So the test below covers the socket path, and if it covers the lock path
too that is tidiness, not a constraint.

**What is safe by construction is the *store* path's contribution, and that is narrower than "the
design is safe".** The store path is *hashed to 32 hex characters*, never embedded, so no project
nesting depth can move the number — which answers
`research/python-distribution-portability.md` §5's request to check the bound *"for deeply-nested
project directories"*. **But the runtime directory is prepended verbatim, and on the XDG branch that
input is unbounded and user-controlled.** Worked through at review round 1: the very convention §5
found in the wild for macOS, `$TMPDIR/runtime-$UID`, gives
`/var/folders/zz/<~30 chars>/T/runtime-501/zikaron/<32 hex>.sock` ≈ **106 bytes**, over the limit, so
any user who exports `XDG_RUNTIME_DIR` that way gets `OSError: AF_UNIX path too long` at bind. The
earlier draft of this brief noted that convention *"would be longer"* and then reasoned only about the
branch where nobody sets the variable — the exact shape of oversight it accuses `FINDINGS.md` of two
paragraphs later.

**So the decision is taken here rather than left for the milestone to stop on: an over-length socket
path is refused, never repaired.** That is `design/architecture.md` §"Filesystem security"'s own rule
for the runtime directory, and silently falling back to `/tmp/zikaron-<uid>` when the user asked for
somewhere else would be repair. The refusal is a `bad_config`-class error naming `XDG_RUNTIME_DIR`, the
computed length and the limit.

**Two specifics, because leaving either open lets an executor build the wrong thing.**

**(a) The check goes in the pure function — and the diagnosis cannot reach every caller, which the
first draft of this paragraph got wrong.** `socket_path` is reached from `hook/connect.py` and
`mcp/connection.py`; the service takes its `sock_path` from argv and never computes one. A refusal "at
bind" would fire *after* a client had already run start-if-absent and spawned a service, so the client
would see a spawn failure instead. In the pure function it cannot be bypassed and all three callers get
the same answer. **But "an error naming `XDG_RUNTIME_DIR`, the computed length and the limit" cannot be
delivered by the hook**: `hook/push.py` funnels every failure into `record_failure`, and `hook.log`'s
contract — `architecture.md` §"Filesystem security", restated in `failure.py` and `write_policy.py` —
is *"a fixed failure-kind label and an error code, never prompt or memory content, so neither can hold
a leaked secret"*. So:
- ~~the refusal is **a new exception defined in `service/paths.py` itself**, which must stay stdlib-only,
  since `hook/connect.py` imports that module directly for exactly that reason — it therefore cannot
  import the store's error types, and "`bad_config`" above names an RPC code the *service* returns, not
  this;~~
- ~~`push.py` maps it to one new **fixed** `hook.log` kind, `socket_path_too_long`, and that label is the
  whole of what that log may carry;~~
- **— both withdrawn, and the premise under them was false.** `zikaron/core/errors.py` is pure stdlib
  (verified by measuring `sys.modules` after importing it alongside `paths` and `security`: no
  non-stdlib module added), and `service/security.py` — already in the hook's own import set — raises
  `ZikaronError(BAD_CONFIG, source=DERIVED, key="runtime_dir")` from `ensure_runtime_dir` for the
  same class of failure. So the stdlib argument forbids nothing, and a bespoke type would have been a second
  error vocabulary for one class, against `coding-standards.md` §7's "one `IntEnum` … every raise site
  references the enum". **`paths.socket_path` raises that same existing error**, and `push.py` needs no
  change at all: its `_classify_failure` already maps any `ZikaronError` to `(wire_name, code)`, so
  `hook.log` gets the fixed label `bad_config` and `-32023` and nothing else — which is what the
  withdrawn bullet was trying to arrange.
- the variable name, length and limit reach **stderr** through the MCP server's start-up failure —
  where each harness puts that line is unmeasured, and is a row in `design/harness.md`'s table —
  and reach the user through `zikaron doctor` once M30 lands, which M30's `doctor` table carries
  as a check;
- `hook/spawn_warm.py` suppresses it, as it suppresses everything, deliberately.

**(b) The limit is per platform, held as data — and four details decide whether the guard is real.**
CPython refuses `len >= sizeof sun_path`, so usable is **103 on macOS and 107 on Linux**. M27's
"identical on every version" instinct would pick a single 103, which *tightens Linux by four bytes* and
would make this milestone's fence false for a path that binds today. So a two-row table
`{darwin: 104, linux: 108}`, **taking the platform as a parameter so both rows are tested on Linux** —
and:
1. **The comparison is `>=` against the sizeof**, which is CPython's own predicate. A `>` against 104
   admits a 104-byte path that `bind()` then refuses.
2. **The unit is bytes, not characters**: CPython measures the *encoded* path, and `$XDG_RUNTIME_DIR` is
   user-controlled and may be non-ASCII. `len(os.fsencode(path))`, never `len(str(path))`.
3. **The boundary is tested at the boundary.** Done-when 2's two cells sit 42 and 3 bytes from the edge
   and pin neither of the above; removing the check passes an off-by-one. Add exactly 103 accepted /
   104 refused under `darwin`, 107 / 108 under `linux`, and one non-ASCII runtime directory whose *byte*
   length crosses the bound while its character length does not.
4. **Exact match on `sys.platform`, and the table lives in `paths.py`** beside `_HASH_HEX_CHARS` — *not*
   in `asyncio_compat`, whose lookup is greatest-key-≤ over an ordered version tuple (platform strings
   have no order) and whose docstring reserves it for version differences. **An unknown platform takes
   the smaller row**: it can only refuse what another platform might have accepted, never pass what the
   kernel will reject, and D35 promises nothing beyond the two named.

**This is a product change and it touches Linux too** — where the same over-length export produces the
same bare `OSError` today — so it is called out against this milestone's own fence below. The fence's
"no Linux user is likely to have set this" holds **only** under (b); a single 103 would break paths that
work.

The rest of the work is to correct the comment from "~108" to 104 and put the bound in
`architecture.md` §Paths where a test can hold it.

### The absent `$XDG_RUNTIME_DIR` already has a fallback

macOS sets no such variable, so `runtime_dir` takes its `/tmp/zikaron-<uid>` branch — which exists, is
the branch `security.py` already vets as hostile-by-default, and is *shorter* than the XDG one. The
convention the research note found in the wild, `$TMPDIR/runtime-$UID`, would be **longer**
(`/var/folders/…` is deep), so **as a default it buys nothing** — which is a different claim from
"nothing about that branch needs attention", the inference the section above withdraws. **This brief's
position: keep `/tmp/zikaron-<uid>` on macOS and say so in `architecture.md` §Paths, rather than adding
a platform branch for the *default*; the *bound* on a user-exported value is a separate matter and is
decided above.**

~~**What needs verifying on the runner rather than reasoned about: that `security.py`'s vetting passes
on macOS's `/tmp`**, which is a symlink to `/private/tmp` — exactly the shape a hostile-directory
check is built to be suspicious of. **This is the one real risk in the milestone and it is a plausible
blocker**: if the vet refuses, every store on macOS fails to start, and the fix is a decision about
what the vet is defending against, not a tweak.~~

**— mis-sized, and answerable by reading, which review round 1 did.** `ensure_runtime_dir` calls
`path.lstat()` on **the leaf** — `/tmp/zikaron-<uid>` — and refuses only if *that* entry is a symlink.
`/tmp` is a parent component, which `lstat` traverses exactly as `stat` would. **So the vet is
expected to pass on macOS**, and the runner's job is to confirm it rather than to discover it. Kept in
place because the error is instructive: this brief called it *"the one real risk"* one paragraph after
criticising `FINDINGS.md` for *"a plausible worry restated across documents until its size was
assumed"* — and the two risks that were genuinely unread, the unbounded XDG branch above and the
gate script's own portability below, are the ones it did not name. **A brief is not exempt from the
rule it is citing.**

### Everything else is "run it and see" — with one item that was readable all along

Which is the point of the ordering. But *"run it and see"* is only honest about what reading cannot
reach, and one item here could have been read: **the gate script's own portability.** `check.sh` wraps
pytest in GNU `timeout`, which macOS does not ship. If the runner image lacks it, the advisory macOS
job dies in the shell script before a single test runs — and M28 would land reporting that job
"advisory red, as expected" while having built no instrument at all. M28's workflow guarantees
`timeout`; this milestone owns whatever else of the same class turns up (`bash` version, `rm -f`
globbing, anything assuming GNU coreutils flags).

Candidates genuinely needing the runner, none of them assumed: `onnxruntime`'s minimum macOS version
against the image; `fastembed`'s download path under a different `TMPDIR`; file-mode assertions where
macOS's default `umask` or ACLs differ; anything in the suite that assumes `/proc`.

**Done when:**

1. Every platform-coupled fact the runner exposes is fixed in the product, or recorded as a supported
   difference in `design/distribution.md` — never worked around in a test.
2. `service/paths.py`'s comment says 104, and `architecture.md` §Paths carries the bound, the reason
   the *store* path's contribution is safe by construction, and the fact that the runtime directory's
   is not. **The refusal is built as (a) and (b) above specify** — ~~a stdlib-only exception from
   `paths.py`, a fixed `hook.log` kind~~ **`paths.py` raising the same `BAD_CONFIG`/`runtime_dir`
   `ZikaronError` that `security.py` already raises for this class, which `push.py` already degrades on
   as a fixed label** — the detail surfacing through the MCP server and, from M30, `doctor`, and a
   per-platform byte bound compared with `>=`. Tests: the fallback branch fits with a ten-digit uid; an
   over-length `xdg_runtime_dir` is refused rather than left to `bind()`'s bare `OSError` and never
   silently redirected to the fallback; **plus (b)3's boundary cells** — 103 accepted / 104 refused under
   `darwin`, 107 / 108 under `linux`, and a non-ASCII runtime directory whose byte length crosses the
   bound while its character length does not. The function already takes `xdg_runtime_dir` as a
   parameter, so every test states the environment rather than mutating the process's.
   **Mutation-verify the refusal** — and note that the two original cells, 42 and 3 bytes from the edge,
   would pass an off-by-one, which is what (b)3 exists to catch. ~~The hook's own test asserts its
   `hook.log` line carries the fixed `socket_path_too_long` kind **and nothing else**.~~ **— the kind
   is `bad_config`, per the withdrawal in (a); the existing `test_hook_push.py` coverage of that label
   is what this asks for and it already holds.**
   **`tests/test_hook_connect.py`'s too-long-path test stays reachable**: it hands a 300-character
   path straight to `_try_connect`, *below* `paths.socket_path`. ~~is read and left … Add one clause
   saying it bypasses the new refusal deliberately~~ **— its docstring was rewritten instead, to name
   no number at all and to state the bypass, so there is nothing left for a sweep to "fix".**
   ~~**That is the third "~108" site**;
   the other two are `paths.py`'s comment and `architecture.md` §Paths.~~ **— `grep -rn 'sun_path'
   zikaron/ tests/ design/` is the enumeration; there were more sites than this named.**
3. `runtime_dir`'s macOS behaviour is stated in `architecture.md` §Paths, and the `security.py`
   vetting question is **confirmed** on the runner — expected to pass by reading, since `lstat` vets
   the leaf and not its parents, so a runner disagreement is the interesting outcome rather than the
   expected one.
4. The macOS job loses `continue-on-error`, and M28's workflow comment naming M29 goes in the same
   commit.
5. `README.md` stops saying macOS is untested and says exactly what *is* tested: the hermetic gate on
   arm64, with the live-session wiring named as the residual.
6. `./check.sh` and `./check-matrix.sh --parallel` green on Linux; the macOS job green on the same
   commit.

**Fence.** ~~**One deliberate exception**~~ **Two deliberate exceptions, named because the fence
would otherwise forbid them:** the
over-length-path refusal in done-when 2 **does** change Linux behaviour, replacing a bare `OSError` at
bind with a named `bad_config` error on an input no Linux user is likely to have set. It is in scope
because the macOS work is what discovered it and because splitting a two-line guard across milestones
would leave the platform it was found on unprotected.
**And the `zikaron-mcp` entry point's handler**, which prints any `ZikaronError` `build_server`
raises as one line on stderr and exits 1 rather than leaving a traceback — so the consolidator's
config-file refusal on Linux gains that line too. Done-when 2 requires the refusal's detail to
surface through the MCP server, and the exception's own string carries none of it; narrowing the
handler to one payload key would special-case an entry point on a field to preserve a traceback
nobody wants, and the exit status does not move either way.
Nothing else Linux-visible moves; a fix that
alters ordinary Linux behaviour is a different milestone.
**No Intel-Mac work** — no `onnxruntime` pin gymnastics, no alternate embedder; the platform is arm64
and the wheel gap is upstream's. **No front-door or model work**, which is M30. If the `security.py`
vet does refuse on the runner — contrary to the reading above — that is a design decision about what
the vet defends against, and it is raised and stopped on rather than resolved here.

---

## M30 — The front door, the model on disk, and the release

Normative: `design/distribution.md` gains §"The front door" and §"Model acquisition";
`design/architecture.md` §"The install contract" is re-read to confirm nothing here changes the
installed command strings, together with `design/harness.md` §"The installer's two targets".
*(An earlier draft cited that first section as living in `harness.md`, which has no such heading —
`harness.md` refers to it by name and it is `architecture.md`'s. A pointer a fresh session cannot
resolve, found at review round 1.)*
`design/overview.md` D19/D20 are amended withdraw-style for the pinned artefacts.

Three things, all of which a stranger's first ten minutes depend on.

### The front door

**Two user-facing CLIs are currently reachable only as `python -m`.** `zikaron.install` and
`zikaron.knowledge` each have a `__main__.py` and no console script; the shipped scripts are
`zikaron-hook` and `zikaron-mcp` alone. Under `uv tool install` the tool venv's interpreter is not on
`PATH`, so **the installer and the knowledge CLI are unreachable** without the user finding
`~/.local/share/uv/tools/zikaron/bin/python`. For a feature that took six milestones to build, that is
the defect to fix first.
**Two, not three: `zikaron/knowledge/indexer/__main__.py` is the third `__main__.py` in the tree and is
deliberately not a console script** — it is machine-spawned through `sys.executable -m`, the same shape
as the service, so it wants no entry on anyone's `PATH`. Said here so the next reader counting
`__main__.py` files arrives at the right answer instead of re-deriving the number as three.

**One `zikaron` umbrella** with `install`, `knowledge` and `doctor`. **`zikaron-hook` and `zikaron-mcp`
are not touched**, deliberately: they are machine-facing, their absolute paths are written into
harness config, and `design/harness.md` treats the install contract as normative — folding them in
would change every installed config for a cosmetic gain on two surfaces no human types.
`python -m zikaron.install` keeps working.
**While that surface is open:** `knowledge/scope.py`'s `execute` prints a `ZikaronError`'s payload
as ~~`mappingproxy({…})`, enum reprs and all~~ — **read at M30 against the running code, it is
`{'source': <BadConfigSource.FILE: 'file'>, …}`: quoted keys and enum reprs, but a plain dict, since
an f-string calls `str` and `MappingProxyType` defines only `__repr__`. The defect is what the
sentence says; its name was wrong** — render it the way `mcp/main.py` does — `name=value` per
field, one line. Left alone by M29 because it is an ordinary-Linux-behaviour change on a surface
that milestone had no reason to open.

**`doctor` exists because the interpreter decision supports two acquisition paths**, and it names each
failure **by remedy rather than by symptom**. **The pass/fail checks and one report of the table
below, and the distinction matters because done-when 2 sets an exit code:**

| | check | fails when |
|---|---|---|
| 1 | `enable_load_extension` present | the interpreter was built without it — the python.org-macOS and conda case the research note predicts, which otherwise arrives as a bare `AttributeError` |
| 2 | FTS5 available | the linked SQLite lacks it |
| 3 | `sqlite-vec` loads a real `vec0` table | importing succeeds but loading does not — the probe note's own distinction, and the reason a bare import is not the test |
| 4 | the model cache is **present at the pinned revision and hash-verified** | a file is there *at that revision* and does not match its pinned hash. A cache holding only some *other* revision is the **absent** case below, not a mismatch |
| 5 | the socket path fits `sun_path` on this platform | `paths.socket_path` refuses the runtime directory `paths.runtime_dir` resolves — the over-long `$XDG_RUNTIME_DIR` case M29 turns away at MCP start-up, on a channel no probe has measured. The remedy line is that refusal's own `expected`. **M29's done-when 2 names `doctor` as the second channel for it; this row is where that promise is kept** |
| — | the linked SQLite version beside the interpreter's | *never* — a report, not a check: this is the axis no seam can absorb (3.45.1 against 3.53.1 between two builds on one machine), and there is no correct value to compare against |

**Check 4's absent case is exit 0, not a failure, and getting this wrong ships a red first run.** With
no install-time prefetch (this milestone's fence), a stranger's very first `zikaron doctor` finds no
model at all — so *absent* reports **"not yet fetched; fetched on first service start"** and passes,
while *present and mismatched* fails. Unstated, the executor picks, and the likely pick greets every
new user with a non-zero exit before anything is wrong.
*(**Sharpened in the build**: a snapshot directory that is present fails if any pinned file is
**missing** as well as if one mismatches, each with its own remedy — only a directory that is not
there at all is the passing absent case. "Present and mismatched" names one of the two failures.)*

### The model on disk

**The 64 MB embedder is cached in a temporary directory and is lost on reboot.**
`core/indexing/encoder.py` calls `TextEmbedding(model_name=model_name)` with no `cache_dir`, and
`fastembed/common/utils.py`'s `define_cache_dir` defaults to `tempfile.gettempdir()/fastembed_cache`,
overridable only by that argument or `$FASTEMBED_CACHE_PATH`. Measured 2026-09-21:
`/tmp/fastembed_cache/models--qdrant--bge-small-en-v1.5-onnx-q` is **64 MB**, and 340 MB total once
M26's spike models are counted. **On macOS it is worse rather than better** — `TMPDIR` is a
per-session `/var/folders/…` path.

This is a product defect independent of packaging, and **M17's cold-start work never covered it**:
everything that milestone measured was the cost of loading a model already on disk.

**Fix: an explicit cache directory under the user's cache home.** Per-user, never per-store — a
per-store cache would duplicate 64 MB per project.

**And `$FASTEMBED_CACHE_PATH` becomes Zikaron's to honour — but fastembed does not stop reading it, and
an earlier draft of this paragraph said it did.** `OnnxTextEmbedding.__init__` runs
`self.cache_dir = str(define_cache_dir(cache_dir))` **before** the `download_model` call that returns
`specific_model_path` early, and `define_cache_dir` reads the variable when `cache_dir is None` **and
`mkdir`s the result**. So passing `specific_model_path` alone would still create an empty
`tempfile.gettempdir()/fastembed_cache` — the very `/var/folders/…` directory this section objects to —
on every service start.
**So pass Zikaron's resolved directory as `cache_dir` *as well as* `specific_model_path`**: the stray
`mkdir` then lands in the durable directory and `define_cache_dir` never consults the variable at all.
Our own resolver reads `$FASTEMBED_CACHE_PATH`, for continuity with anyone who already set it.
**The layout under it is `huggingface_hub`'s** — `models--<org>--<name>/snapshots/<sha>/` — byte-for-byte
what fastembed's own path writes today, which is the premise that makes M28's CI cache reusable across
this change at all.

### The pinned artefacts

The **SHA256 allowlist** `FINDINGS` has carried as unbuilt since the Amazon Q teardown: one pinned
hash per model file **including `tokenizer.json`**, verified before use. ~~the file deleted on mismatch
so the next run re-downloads rather than failing forever. ~20 lines.~~

**— that remedy is wrong against how `fastembed` actually acquires files, and the "~20 lines" with it.**
Read at review round 1 against the installed library: `download_files_from_huggingface` resolves
`model_info(<repo>).sha` — **the repository's current head** — and snapshot-downloads *that*, and
`TextEmbedding` forwards no `revision`. So a hash allowlist with no pinned revision has a second
mismatch cause that is not local corruption: **the first time `qdrant/bge-small-en-v1.5-onnx-q` pushes
any commit, every install deletes 64 MB, re-fetches the same non-matching bytes, and does it again on
the next service start — forever.** That is precisely the *"failing forever"* the sentence claimed to
avoid, with a 64 MB download attached to each attempt. Delete-and-retry is correct for a corrupt local
copy and only for that.

**So Zikaron owns the acquisition, and the pin is a revision *and* a hash set.**
`huggingface_hub.snapshot_download(repo_id, revision=<sha>, allow_patterns=[…], cache_dir=<durable>)`,
then verify the allowlist, then hand fastembed the directory through
`TextEmbedding(model_name, specific_model_path=<dir>)`, which 0.8.0 supports.

**Four mechanics, each read off the installed library rather than assumed.**

**(i) `huggingface_hub` becomes a *direct* dependency and must be pinned.** It is present transitively
today — `fastembed` imports it — and that settles availability, not policy:
`coding-standards.md` pins every **direct** dependency exactly and explicitly does not pin transitives,
which drift between virtualenvs built on different days. Product code calling `snapshot_download` makes
it direct, and `pyproject.toml` names no `huggingface_hub` at all. It joins `dependencies` with an exact
pin — **1.26.0** is what this tree resolves today.

**(ii) The revision must be the full 40-character commit sha, never a tag or a short form — and the warm
call passes `local_files_only=True` first.** `REGEX_COMMIT_HASH` is `^[0-9a-f]{40}$`, and only a
`revision` matching it **skips `repo_info` entirely**. A tag or short sha costs an HTTPS round-trip on
*every service start*; with the network **down** that stalls on the 10 s request timeout before the
`refs/` fallback, while under `HF_HUB_OFFLINE=1` it fails over at once. That lands on the cold-start path
M17 fought for, once per session.
**But "zero network calls" does not follow from the sha alone**, and the first draft here implied it
did: on the *online* path the file listing comes from the on-disk tree cache and, **if
`trees/<sha>.json` is absent, from one `list_repo_tree` API call** — whose presence is an artefact of
whichever `huggingface_hub` populated the cache. **With `local_files_only=True` and a commit hash,
`_raise_if_incomplete_snapshot` simply returns when the tree cache is missing: no API object is touched
and no request is possible.** That is also the sequence fastembed's own `download_model` uses. So: warm
call `snapshot_download(revision=<sha>, local_files_only=True)`; on `LocalEntryNotFoundError` or
`IncompleteSnapshotError`, the online call; the allowlist verifies whichever returned. **This is what
makes the offline assertion hold by construction rather than by cache state** — and it removes the only
reason the `huggingface_hub` pin would have had to join M28's cache key.

**(iii) The one re-fetch is `force_download=True`, and nothing of ours deletes anything.** *(The online
call; the warm call of (ii) stays `local_files_only=True`.)* The cache
stores content at `blobs/<etag>` with `snapshots/<sha>/<file>` as a symlink to it, and **when the blob
exists and the pointer does not it re-links without downloading**. So "delete the file and call
`snapshot_download` again" deletes the symlink, re-links the same corrupt blob, mismatches again, and
reports *upstream differs* to a user whose **disk** is bad — the two causes' diagnoses swapped. Only
`force_download` re-downloads an existing destination.
*(**Narrowed in the build**: "the one re-fetch" is right for a file that is present and wrong, and
wrong for one that is **absent**. An interrupted first fetch leaves a partial snapshot which the warm
call *returns* rather than refuses — with a commit hash and no tree cache,
`_raise_if_incomplete_snapshot` does not check — and forcing there re-downloads every pinned file
instead of the missing one. Absent and wrong are therefore repaired differently:
`design/distribution.md` §"Model acquisition".)*

*(**Narrowed in the build, on a measurement.** Verifying on **every** start — which (iii) and (iv)
assume — costs 331-396 ms under load and pushed the cold-start sequence past
`push._DEADLINE_SECONDS`, reintroducing M17's defect at 0-1 runs in 5 inside the budget against 5/5
without it. Digests are now checked on the acquisition paths only; a warm start checks presence. A
snapshot proved wrong is discarded before *and* after the forced re-fetch, so no complete-but-wrong
snapshot exists at any instant. **And (iv)'s *never another download* holds for bytes, not
requests**: after the discard, a second call in one process falls through to one plain online call
that re-links the existing blobs and transfers nothing. `design/distribution.md` §"Model
acquisition"; `research/m30-verify-cost.md`.)*

**(iv) Re-fetch is bounded to one per process**, and a second mismatch is a named failure carrying its
remedy (*"artefact at revision X differs from the pinned hash — upgrade zikaron"*), never another
download.

**It buys two distinct things and only one is supply chain.** A public package makes an unverified
64 MB fetch a real exposure. But pinning `tokenizer.json` is also what makes the tokenizer-dependent
bounds **provable** rather than assumed — `chunk_max_tokens`, the gist character bound and the
512-token window arithmetic all rest on a tokenizer nobody pinned. **And that is the second reason the
revision has to be pinned too**: a hash without one proves only that the fetch will eventually fail,
not that the artefact the bounds were computed against is the artefact in use.

**The operator's constraint is fetch, never redistribute**, so the weights stay a download and only
the revision and the hashes travel with the package. Re-verify `bge-small-en-v1.5`'s licence against
the model card first; the corpus records MIT from its own research note rather than from a primary
reading.

### The release

PyPI, once the front door exists. The name appears available — the operator reports another project
used it and renamed — which is worth confirming rather than trusting, since a name claimed between
now and then changes the install command in every document above.

**Done when:**

1. A `zikaron` console script with `install`, `knowledge` and `doctor`; `zikaron-hook` and
   `zikaron-mcp` unchanged in behaviour **and in the strings the installer writes**, asserted by a
   test over the install artefacts rather than by inspection. And `zikaron knowledge`'s refusal line
   renders a `ZikaronError` as `name=value` per field, one line, as `zikaron-mcp` does — asserted by
   a test through `execute`'s `printer`.
2. `doctor` runs **every check and the one report** of the table above, exits non-zero when any check
   fails, and every failure names a remedy. **An absent model cache is exit 0**, per that table.
   **Verified by mutation**: a stubbed-absent `enable_load_extension` produces the remedy line, not a
   traceback; and the over-long `$XDG_RUNTIME_DIR` that `tests/test_mcp_main.py` already uses
   produces the socket-path check's remedy line and a non-zero exit.
3. The model cache resolves to a durable per-user directory through **Zikaron's own resolver**, which
   honours `$FASTEMBED_CACHE_PATH` itself (fastembed never reads it once `specific_model_path` is
   passed), and a test over that resolver asserts the resolved path is not under
   `tempfile.gettempdir()`, **and that constructing the encoder creates nothing under it** — which is the
   stronger property, since fastembed's `define_cache_dir` would otherwise `mkdir` there. **State the
   mutation rather than saying "must fail against today's code"**: today there is no resolver, so such a
   test fails by `ImportError` and proves nothing. The mutation is *the resolver returning
   `define_cache_dir(None)`*.
4. **The revision (full 40-hex sha) and the hash set are both pinned; `huggingface_hub` joins
   `[project] dependencies` with an exact pin; and the two mismatch branches are proved *distinguishable*
   rather than merely both present.**
   **Expect `tests/test_publication_hygiene.py` to go red the moment those pins land, and do not read
   it as a planted secret.** M28's publication guard forbids 40- and 64-hex runs anywhere under
   `zikaron/`, which is exactly the shape of a pinned revision and a SHA256 set; its assertion text
   names "credential-shaped value", so the failure will describe the pin as one. **Choosing the
   exemption is this milestone's job and was deliberately left here**, because its shape depends on
   where the pins live — one module, a data file, one constant or several — which M28 could not know.
   Pick a per-line marker or a single-file allowlist once the tree exists, and say in the guard's
   docstring which and why. Branch one: a corrupt local copy — corrupted through the snapshot
   path, so the write reaches the blob — triggers exactly **one** `force_download` re-fetch and then
   passes. Branch two: a **source** serving wrong bytes twice (a monkeypatched `hf_hub_download`, or a
   local `HF_ENDPOINT`) fails once, loudly, with its remedy, and downloads nothing further. A test that
   exercises only the first branch is the defect this item exists to prevent — and an executor who
   implements the re-fetch as a delete will fail branch one and may "fix" it by relaxing the test.
   **Plus: a warm start makes no network call**, asserted with `HF_HUB_OFFLINE=1`, which turns any call
   into `OfflineModeIsEnabled` — so the test proves the online fallback was **not reached**. That is the
   assertion protecting M17's cold-start budget, and it holds by construction only because (ii)'s warm
   call passes `local_files_only=True` with a 40-hex sha; the sha alone leaves one `list_repo_tree` call
   possible whenever the tree cache is absent.
5. `design/distribution.md` carries both new sections; D19/D20 amended withdraw-style.
6. `README.md`'s recommended path becomes `uv tool install zikaron`, the git-URL path stays documented,
   and the distribution is **built and verified locally** — `python -m build`, then an assertion over
   the sdist and wheel that **no `research/`, `reviews/`, `experiments/`, `.kiro/` or `FINDINGS*.md`
   content ships**. setuptools' defaults should already exclude them; a test proves it, because this is
   the one place the publication sweep's conclusions could be quietly undone.
   **Uploading is the operator's act**, under the same rule as the push: it needs a PyPI credential.
   Name the mechanism rather than leaving it — trusted publishing from a release workflow, or
   `uv publish` from the operator's shell.
7. **The CI cache key gains the pinned revision — `(model name, revision)`.** The `fastembed` pin may
   leave the key, the on-disk layout under the cache directory being `huggingface_hub`'s rather than
   fastembed's. **The path does not move**: it stays `$FASTEMBED_CACHE_PATH` as M28 sets it.
   *(This item read "a no-op by construction — confirm, do not change" for one round, on review round
   1's finding 8, which review round 2 withdrew as its own defect: that finding predated the revision
   pin and the two do not compose. **`actions/cache` saves only on a key miss**, so a cache populated at
   upstream head `H` keeps hitting a key that does not mention the revision, `snapshots/<R>/` is absent,
   64 MB downloads on every job of every run, and nothing is ever saved back — the exact "cost nobody
   measures until it is a bill" M28's own paragraph names. **The lesson is the corpus's own and it has
   now cost a round twice in one trail: a correction arriving inside a review finding is still a claim,
   and must be re-derived like any other.** I applied this one as given.)*
8. `./check.sh` and `./check-matrix.sh --parallel` green; the macOS job green.

**Fence.** **No install-time model prefetch and no lexical-only degraded mode** — both were considered
and deliberately dropped: the first makes the installer need the network, which today it does not; the
second is a second retrieval configuration to test and document. No vendored weights, which the
fetch-never-redistribute constraint forecloses anyway. No change to the installed command strings. No
Windows, no Intel Macs.

---

## M31 — The knowledge CLI stops opening the store, and the schema learns to move

Normative: `design/knowledge-index.md` §9 and its account of who spawns an indexer;
`design/architecture.md` §Components' indexer row; `design/schema.md` §"Migration posture", which
gains the supported range and the migration contract that section says the first such change must
write; `design/overview.md` D31.

**Invariant 18** — every v0 event is emitted inside a client call — is the one this milestone can
break, because it is what licenses `event.client_kind` to be a closed set at all. A fourth member
that no client call ever writes would make the column's `CHECK` a claim about nothing.

**The knowledge CLI is the only human-facing surface that bypasses the service.**
`zikaron/knowledge/main.py` opens `memory.db` through `knowledge/scope.py:open_store` for all six
verbs, while `service/dispatch_knowledge.py` serves every one of those verbs over RPC already and
`zikaron-mcp` is already a thin client over them. That is two writers against one registry, two
implementations of each verb, and a CLI that cannot create a store at all, because `Store.open` is
`existing_only` and `Store.create` needs the embedding artifact for the vector width. *That last one
is fixed by `zikaron init` (item 9), not by giving the verbs the power: a verb able to start a
service is a verb able to build a second store in whatever directory it was typed in.*

**Operator rule: the CLI is a thin client, and `doctor` is the single exemption.** `doctor` reports
on an installation that may be broken in exactly the way that stops the service starting, so any
store check it grows opens the store directly. It opens none today; the exemption is standing
permission, not a description.

**The indexer keeps its direct open.** It *is* the build, it holds the model for the duration, and
it is spawned rather than typed. What this milestone splits is `scope.open_store`'s two callers: the
CLI's open goes, the indexer's stays.

### The six verbs

| Verb | Method | What the port costs beyond argument marshalling |
|---|---|---|
| `status` | `knowledge_status` | nothing; the result already carries reports and orphans |
| `rename` | `knowledge_rename` | nothing |
| `list` | `knowledge_list` | `KnowledgeListResult` carries no `orphans`, and the CLI prints them for both verbs. Widen the result rather than making `list` call `status`, so the two RPC methods keep answering the questions their names state |
| `add` | `knowledge_add` | the result carries neither the created database's path nor the spawn argv, and **`--path` means different things on the two sides**: the CLI's is relative to the shell, `_corpus_root`'s is relative to the project root. The CLI resolves to absolute before sending |
| `remove` | `knowledge_remove` | `--yes` keeps its spelling and becomes the `confirm` parameter, and the unconfirmed preview arrives as a raised `KNOWLEDGE_CONFIRM_REQUIRED` carrying `{name, state, files_indexed, chunks}` rather than as a result — so the CLI's preview is rendered from an error rather than printed on the way to exit 1 |
| `refresh` | `knowledge_refresh` | `--force-unlock` has no method at all, and the per-corpus refusal text does not survive serialization |

**`--path`'s two meanings is the one silent failure in the table.** A relative `--path` sent
unresolved creates a corpus over a directory the caller did not name, reports `ok`, and answers
searches from it — wrong, permanent and unreported, since the stored root is absolute and looks
deliberate. `_corpus_root`'s docstring already states the rule it applies; the CLI's own help already
states the other. The resolution belongs on the CLI side, where the shell's working directory is.

### What the RPC surface owes the CLI

**`knowledge_unlock(knowledge_base) -> {cleared}`.** `lifecycle.unlock` returns `LockHolder | None`
and both cases are structural: the holder's pid, host and start time, or nothing to clear. A method
rather than a parameter on `knowledge_refresh`, because clearing a lock and building an index are
different acts with different failure modes — a refusal to clear must not read as a refusal to
build — and because `knowledge_refresh` takes an optional name while clearing a lock requires one.

**The spawn argv, per corpus, in `KnowledgeBuildResult`.** The CLI prints a `foreground` line that
reproduces a detached build, and it prints *the argv the spawn reported* rather than a second
construction of it — `_start_build`'s docstring is explicit that the two must not be able to differ.
Once the service owns the spawn, that argv has to come back on the wire or the guarantee is lost.

**A code for a failure that came from outside Zikaron.** `scope.execute` today prints
`failed: <the driver's own error>` for a full disk, a revoked permission or a database that will not
open. Over RPC an `aiosqlite.Error` or `OSError` escaping a handler reaches `server.py`'s
`except Exception` and becomes `INTERNAL_ERROR` / `"internal error handling this request"` with no
payload, and the reason goes only to the service log — which is not a file the person at the shell is
reading. **`STORE_UNAVAILABLE` `{operation, cause}`** carries it: `operation` is the method, `cause`
is the foreign text.

**The rule that admits it, stated in `core/errors.py`: a caller branches on the code, never on
wording.** That is what makes a field safe to fill with a sentence a person reads —
`KNOWLEDGE_BASE_BUSY.holder` already is one. What is forbidden is the inverse: a distinction a
caller must *act* on reaching it only as prose, so that rewording silently changes behaviour. Every
such distinction gets its own code, or a declared field with a closed set of values.

**The rule governs result fields as well as error payloads**, since the same question arises there:
`KnowledgeBuildResult.reason` is a sentence beside `outcome`, and `outcome` is the closed set
anything automated keys on. `store_unavailable.cause` is the one field whose text comes from
outside Zikaron at all.

**`PlannedBuild.refusal` needs nothing.** It is an `Exception`, and `BuildObstacle` is a closed
four-member enum already serialized as `outcome`. Three members — `already_indexing`, `no_database`,
`root_missing` — are fully determined by the enum plus the corpus's status, so the CLI renders its own
sentence. The fourth, `unreadable`, is the driver's own exception, and it is `STORE_UNAVAILABLE`'s
`cause`.

**`scope.execute`'s two prefixes have to be rebuilt from codes.** It branches on Python exception
type today — `KnowledgeError` and `ZikaronError` print `refused`, an `aiosqlite.Error` or `OSError`
prints `failed` — and over RPC every one of them arrives as a wire error. The distinction is worth
keeping and is not cosmetic, and `_report_obstacle`'s docstring already states it: **`refused` is
this system declining something it understood and naming what to do instead; `failed` is a condition
nothing the caller can send differently.** `STORE_UNAVAILABLE`, `SCHEMA_INCOMPATIBLE` and
`STORE_IDENTITY` are on the second side; `BAD_CONFIG`, `STORE_BUSY` and `REINDEXING` are on the
first, each naming an action.

**Which side a code falls on belongs in `ErrorSpec`, not in a table the CLI keeps.** Every surface
that renders a rejection needs the same answer, and a second copy of it is how two surfaces come to
disagree about whether a caller can do anything. A field on the spec makes a new code state its own
side at the point it is declared, where the question is answerable.

### `cli` is a client kind, and that makes this the first schema move

The CLI sends an envelope, and `ClientKind` names only the clients that existed before it. Sending
`mcp` would be inert today — no knowledge handler records an event — and a lie that becomes
load-bearing the first time one does. So **`ClientKind` gains `CLI = "cli"`**, which widens
`_KNOWN_CLIENT_KINDS` by derivation, and `event.client_kind`'s `CHECK` has to widen with it.

**SQLite cannot alter a constraint in place.** Measured on 3.45.1: `ALTER TABLE ... DROP CONSTRAINT`,
`ADD CONSTRAINT` and `ALTER COLUMN` are all parse errors; `ALTER TABLE` supports RENAME TABLE, RENAME
COLUMN, ADD COLUMN and DROP COLUMN, and a `CHECK` lives inside the table's `CREATE TABLE` text. The
two routes that do work, timed against `~/Trading/LeibaTrader` (25,836 events, the largest store in
existence) on a `VACUUM INTO` snapshot:

| Route | Cost | Verified |
|---|---|---|
| the 12-step rebuild — new table, copy, drop, rename, recreate the five indexes | **~530 ms** | `integrity_check ok`, 25,836 rows |
| `PRAGMA writable_schema` rewrite of `sqlite_schema.sql` plus a `schema_version` pragma bump | **~2 ms** | `integrity_check ok` |

Both accept `cli` and still refuse a bogus value. Re-derive with
`.venv/bin/python spikes/m31_check_widening.py`.

**Take the 12-step.** The fast route buys half a second once per store by bypassing every validation
SQLite has — a malformed `sql` string leaves a schema nothing checks until the next open — and half a
second is affordable where it lands. The migration runs before the socket binds, and
`hook/connect.py:HEALTH_POLL_DEADLINE_SECONDS` is 1.2 s against a cold context build measured at
3.74 s, so a cold start is already past the hook's budget and the hook already degrades. It is paid
once, on the first service start after the upgrade, and is invisible to every surface that was not
going to wait anyway.

**`meta.schema_version` becomes a range, which is what `schema.md` says the first such change gets.**
That section reads *"The first version that needs to open more than one schema gets an explicit
supported range plus a migration or capability contract, written then"* — this is that change.
Version 2 is the widened `CHECK`. The contract:

- **Only the service migrates.** `service/context.py` is the one opener that holds the store at
  startup with write intent, so `Store.open` grows a parameter and only that call site passes it.
- **Every other opener accepts the range read-only.** `knowledge/scope.py` for the indexer and
  `mcp/connection.py` for the identity read open a store at either version and migrate neither. A
  store at 1 reached by the indexer is a store the service created and has not yet reopened; the
  indexer writes no events, so the narrow `CHECK` constrains nothing it does.
- **Above the range still refuses** with `SCHEMA_INCOMPATIBLE` `{found, supported}`, whose
  `supported` field stops being the constant `1`.
- **Downgrade is not offered.** A store at 2 meeting a binary that supports only 1 is refused, which
  is the gate working. `0.1.0` is one day old and has one user; the alternative — leaving the range at
  1 and converging by introspection on every start — trades a recorded fact for a re-derived one.

### Waiting, and the container case

**`refresh --wait` polls `knowledge_status` until the build is over.** No new method, no new
parameter on `knowledge_refresh`, and nothing spawned by the CLI: the build detaches exactly as it
does today and the CLI stops returning early. The embedder never enters the CLI's process because
nothing about this runs there.

**The predicate is not "while the state is `indexing`".** `state.PRECEDENCE` puts `REINDEX_REQUIRED`
ahead of `INDEXING`, so a corpus being rebuilt after an encoder mismatch reports `reindex_required`
for the whole build, and a wait keyed on `indexing` would return before it started. The build is over
when **its lock is gone** — `status`'s `details.lock`, absent or reclaimable. And "gone" alone is not
enough either, because a lock is taken shortly *after* the spawn, so a fast first poll sees no lock
and calls a build that never began finished. **`last_scan_started_at` closes that race**: the indexer
writes it when it starts, so the wait ends when that value has advanced past what it was before the
refresh *and* the lock is gone. The terminal `KnowledgeState` then decides the exit status — `ok` is
0, everything else is not.

**That is the whole CI answer, and the lock lease is deliberately not part of it.** A build lock
records a pid and a host, and `lock.probe` returns `None` — *this machine cannot say* — whenever the
recorded host is not this one. A container gets a fresh hostname per run, so an indexer killed at
step end strands a lock the next container can never reclaim without `--force-unlock`. Same-host CI
self-heals: the pid is probed, found gone, and the lock reclaimed. **`--wait` removes the
mid-flight kill** rather than the stranding, which is enough: the remaining path to a stranded lock is
a step that times out, which is a failure either way. An age-based lease would trade a stranded lock
for a stolen one — a build genuinely running on another host, cut off mid-write — and the case that
needs it, one `.zikaron` shared live across hosts, is not a case this design supports.

**A waiting CLI holds the service open, and that is the point.** `idle_timeout` counts from the last
touch and a poll is one, so the service outlives the build rather than expiring under it.

**The build still detaches under `--wait`, and a CLI that dies mid-wait leaves it running.** That is
the same situation as an agent calling `zikaron_knowledge_refresh` over MCP and then ending its
session, which is already how this works and is correct: the caller asked for a corpus to be built,
not for a process to be supervised. `--wait` adds a caller that chooses to stay.

**Done when:**

1. `zikaron knowledge`'s six verbs reach the store only through `ServiceConnection`, and the indexer
   is `knowledge/scope.py`'s only remaining caller. **Verified by a test that runs every verb against
   a project with no service running** and asserts each one starts it and succeeds — against a
   project `zikaron init` has created a store in, which item 9 makes the precondition for all six.
   Creating a store in a project that never had one is the case the direct open could not serve and
   the reason for the change; item 9 is where it ended up.
   `ErrorSpec` carries which side of refused/failed a code falls on, and `scope.execute` renders from
   that rather than from an exception type.
2. `knowledge_unlock` exists, `KnowledgeListResult` carries `orphans`, and `KnowledgeBuildResult`
   carries the created database path and the per-corpus spawn argv. **The argv is asserted equal to
   what `detach.spawn` reports**, not merely present, since a second construction is the defect the
   `foreground` line exists to avoid.
3. `STORE_UNAVAILABLE` `{operation, cause}` is raised where a knowledge handler meets an
   `aiosqlite.Error` that is not contention, or an `OSError`, and the CLI renders it as
   `failed: <cause>`. **Verified by
   mutation**: with the raise site removed the same scenario reaches `INTERNAL_ERROR` and the CLI
   prints nothing actionable. `core/errors.py` states the prose rule.
4. `ClientKind.CLI` exists, `event.client_kind`'s `CHECK` lists it, and the CLI's envelope carries
   `kind: "cli"`. **A test writes an event under each of the four kinds against a store created by
   this build and against one migrated from version 1**, since those are two different tables. It
   writes at the store layer rather than through a verb: no knowledge method records an event, which
   is exactly why the widened `CHECK` has no other coverage — and why invariant 18 is worth re-reading
   before adding a member that no call site produces.
5. `meta.schema_version` supports `{1, 2}`; the service migrates 1 → 2 at open and no other opener
   does; `> 2` refuses with `SCHEMA_INCOMPATIBLE` naming the range. **Verified on a store built at
   version 1**, migrated, and then read by every opener — not on a fresh store, which never exercises
   the step. Migration is idempotent: a second open at 2 does nothing and costs nothing.
6. `refresh --wait` returns when the build is over and exits on the terminal `KnowledgeState`;
   without it the behaviour is unchanged. **Verified against a build that never takes its lock** —
   the spawn race above — which must not report success, and against one that fails, which must not
   report it either.
7. Every document that states the direct open or its rationale is corrected:
   `knowledge/scope.py`'s module docstring, `knowledge/main.py`'s,
   `design/architecture.md`'s indexer row — **reworded, not deleted**, since the indexer's own entry
   point is still shell-started and still direct — `design/overview.md` D31, and
   `design/knowledge-index.md` §9 together with its unreadable-`memory.db` row, whose two halves
   become one route once the CLI *is* the RPC path. `design/schema.md` §"Migration posture" carries
   the range and the migration contract, replacing the single-version table rather than appending to
   it.
   **Grep locates the candidates and does not decide coverage**: state each change as a before/after
   pair of propositions, write down what the old one licensed, and check each conclusion by meaning.
8. `_store_not_created`'s remedy is corrected rather than deleted. The condition does not go away: it
   is the `connect_failure` of every `Store.open`, and `python -m zikaron.knowledge.indexer` run by
   hand in a storeless project still reaches it. What stops existing is the CLI's route to it.
9. **`zikaron init` exists and is the only typed command that creates a store; every `knowledge` verb
   refuses a project that has none.** The predicate is `memory.db` rather than `.zikaron/`, since
   the service creates the directory for its log before it creates the store — **covered by the
   state a failed first start leaves**, where the directory test would report *already initialized*
   for a store that does not exist. The check runs before the connection rather than after a
   failure from it, since reaching the service is what creates a store — **verified by a test that
   asserts the refusal leaves no `.zikaron/` behind**, which a check placed after the connection
   would fail. `init` refuses a `--project` that is not a directory, since `ensure_store_dir` is
   `mkdir(parents=True)` and the verbs' own refusal ends by offering `init`. The refusal names which rung of D17's ladder resolved the directory, because a wrong
   `CLAUDE_PROJECT_DIR` is not repaired by changing directory. It may name a store found above it
   and must bind nothing — **covered by the monorepo shape**, where a sibling package's store is
   neither offered nor adopted. `init` is idempotent.

10. `./check.sh` and `./check-matrix.sh --parallel` green.

**Fence.** **No `search` verb on the CLI** — `knowledge_search` is served and the port would be
cheap, but it is a new human surface with its own output design, and this milestone is a move rather
than a widening. **No age-based lock lease**, for the reason above. **No store checks in `doctor`**:
the exemption is granted, nothing yet needs it. **No migration framework** — one ordered step and the
range that admits it, not a registry for steps nobody has written. **No change to the memory verbs or
their tools**, which never had a CLI.

## M32 — The injected prose, and the field that makes the next one measurable

Normative: `design/retrieval.md` §"Push output format"; `design/write-policy.md` §2, which becomes
two fences; `design/schema.md` §"The `event` log, per kind", whose `surface_call` row gains a field;
`design/architecture.md` §"MCP tool surface (the five memory verbs)", whose mechanics-versus-policy
split this milestone moves; `design/harness.md` §Subagents. The authored replacement text is
`reviews/injected-prose-review.md` §Round 2 and is the input to this milestone, not its output.

**The read path is not used and the prose is the first suspect.** Of `(session, uuid)` pairs
surfaced and then written to in the same session, excluding pairs D26 compelled a fetch for, the
agent read the record first in **1 of 363** before the current preamble landed and **0 of 47**
after (`experiments/read_path_baseline.py`). The instruction to fetch is present, twice, and that
is what it achieves. D13 designed the gist to point at a record the agent then reads; on this
evidence **the gist is the whole memory**.

### The field comes first, and the reason is a measurement that already failed once

`surface_call.detail` (`design/schema.md:658`) carries twelve fields about how retrieval ran and
**nothing about which preamble the push rendered**, which `design/retrieval.md` states outright. So
the only available comparison is by timestamp, and a timestamp split bundles the text change with
the store's growth, the week's tasks and the harness. That is not hypothetical: the first attempt at
the baseline pooled both periods and reported 2.49%, six to nine times the true rate, and finding
the boundary at all needed archaeology into a service-restart instant recorded in
`FINDINGS-archive.md`.

`surface_call` is the cheap row to stamp — one per push against `surface`'s one per memory, 4,072
against 20,290 on `~/Trading/LeibaTrader`. **Add one field naming the rendered variant.**
`tests/test_event_kinds.py` parses the design table and asserts `EVENT_SPECS` matches it, so the
table and the constant move together or the gate reddens.

**Stamp a digest of the rendered preamble, and keep exactly one constant.** The field is a short
hash computed from the text the service just rendered, not a hand-assigned id and not a selector
between variants. It cannot drift from the text it names, it needs no maintenance, and it deletes
the superseded prose on schedule like everything else here. A second constant kept alive to be the
old arm would be the one thing this corpus has a standing rule against: a copy nobody maintains,
which the next reader must rule out.

**A digest is opaque, so it needs a decoder: `research/injected-prose-log.md`.** Append-only, one
entry per version — the digest, the date it went live, the exact rendered bytes in a fence, and one
line on what changed. Without it the field says only that two rows saw different text, and
recovering *which* text means the git archaeology this milestone exists to stop. This does not
reopen the superseded-prose rule: the log is **data rather than belief**, read to decode a column
and never for instruction, and its entries are **frozen at write time**, so unlike maintained prose
there is nothing in it that can drift. The gate holds its head honest — the test that asserts the
digest tracks the constant also asserts the live constant has an entry whose bytes reproduce it, so
the log cannot fall silently behind the code.

**That gives up within-period alternation, which was never powered.** `~/Trading/LeibaTrader`
produced 47 eligible pairs in the four days after the last change, and alternating arms halves that.
Only a move from ~0.3% to roughly 10% — a factor of thirty — is detectable there inside a week, and
a move that large is not something the store's growth or a week's tasks produce, so a before/after
comparison carries it. Anything smaller is undetectable on this store either way, and the arms would
buy precision the sample cannot supply. What the digest does buy is the thing that actually broke
the first attempt: every row says which text it saw, so periods are bounded exactly and forever,
with no archaeology into service-restart instants.

### The three surfaces

| Surface | Shipped | New | Budget |
|---|---|---|---|
| Push block framing | 829 | 498 | — |
| `agentSpawn`, main agent | 6,569 | 2,929 | 66% → 29% |
| `agentSpawn`, subagent | 6,569 (identical) | 2,860 | 68% → 29% |

UTF-16 units, the unit `HarnessSpec.exceeds_injection_budget` counts. Four changes carry the
argument, and each is a claim this milestone is betting on:

- **A tag pair, not a Markdown heading.** `## Project memory — reference only` is the commonest
  shape of text a model reads and writes. The block also lands *after* the user's message on Claude
  Code and *before* it on kiro, so it needs bounding at both ends: `HEADER` becomes an opening tag
  and a new `FOOTER` closes it.
- **"headline", not "abstract".** An abstract is the one summary form convention treats as
  sufficient to cite, so the shipped text names the gist with the word for the behaviour it is
  trying to stop. "Title" was considered and rejected: `design/write-policy.md` demands claim-shaped
  gists, so a frame calling the line a label is contradicted by every line beneath it. A headline is
  claim-shaped and is understood not to be the article. **The write policy's instruction does not
  move; only its noun does.**
- **The trigger is read-time task relevance**, replacing *"before you state one as fact"*, which
  names an event the model does not detect. `block.py`'s rejection of a *resemblance* test stands —
  task relevance is not belief resemblance.
- **The write-time rules move to `zikaron_memory_remember` and `zikaron_memory_amend`.** The gist
  bound, expiry-in-gist, secrets, observations-not-orders and subject-not-quote all govern the text
  of an argument, and a tool description is in context exactly when that argument is being filled.
  **That premise was unverified when this milestone relied on it.** Claude Code defers MCP tools when
  the tool list is crowded, so a description then arrives only when the verb is loaded; the install now
  writes `alwaysLoad` to exempt both
  servers (`design/harness.md` §"MCP tools may arrive deferred"). Noted because a reader would otherwise
  take the delivery for granted, which is what this milestone did.
  It also costs no injection budget, being cached prefix rather than hook output. Q18 recorded two
  of three writes lost to the 64-token bound, at a call site whose description never mentioned it.

**Two spawn variants.** The shipped text tells subagents *"If you were spawned as a subagent,
nothing is injected for you at all"* — delivered, in full, to subagents. The code already knows the
addressee (`subagent_policy.run` is a separate path), so `resolved_policy_text` takes the event and
the second paragraph differs. Every other paragraph is shared.

### Invariants and what can break

Invariant 10 — events inside the transaction they describe — is untouched; this adds a field to an
existing row, not a row. The exposure is elsewhere. `design/write-policy.md` §2's fence must move
**byte-for-byte** with the constant (`tests/test_hook_write_policy.py`), and it is now two fences
under two sub-headings. `tests/test_install_assets.py` pins eleven phrases that currently live in
the spawn text and will live in a tool description; each must be present verbatim at its new home or
deliberately re-pinned. `tests/test_install_limits.py` reads a byte figure out of a comment in
`zikaron/hook/limits.py` and another out of a heading in `design/architecture.md`; both are restated
for two variants. The full list of code lines, design passages and tests is
`reviews/injected-prose-review.md` §Round 2 §4.

### Done when

`./check.sh` and `./check-matrix.sh --parallel` are green; the three surfaces carry the new text and
the gate's phrase pins name their new homes; `surface_call.detail` carries the preamble digest in
both the design table and `EVENT_SPECS`, and a test asserts the digest tracks the constant rather
than being written down beside it; `research/injected-prose-log.md` exists with its first entries,
and the gate refuses a live constant with no entry reproducing its bytes; the two spawn variants are
delivered by addressee and a test asserts the subagent envelope carries the subagent constant; the
superseded prose is deleted from the code rather than kept as an arm;
`experiments/read_path_baseline.py` splits on the digest rather than on `--cut`; and every figure
this milestone moves is re-measured rather than restated.

### Scope fence

**Not in this milestone:** any change to what push *selects* — `surface_min_score`, a relevance
floor, `rrf_k`, `fusion_depth` (Q2). The habituation finding is real and structural, and moving the
selection at the same time as the text would confound the one comparison this milestone exists to
make possible. **Not** the structural options in §Round 2 finding 12 — pull returning `content`
(amends D5), push injecting rank-1 `content` (amends D12) — both are design changes needing the
operator, and both are cheaper to judge once the rewritten prose has reported. **Not** the M32
evaluator candidate;
a `preToolUse` gate cannot see an assertion, and no tool is called at the moment a claim is written.
**Not** running the A/B: this milestone makes it possible and leaves it to a later one.

## M33 — Everything we care about is instrumented, or is deliberately not

Normative: `design/schema.md` §"The `event` log, per kind" and §"Migration posture";
`design/knowledge-index.md` §"8.4 Management tools"; `design/architecture.md` §"Service RPC surface".
`design/overview.md` D27 fixes provenance at `created_at`/`updated_at`/`session_id` and this
milestone does not touch it: what is added is *events about calls*, not fields on records.

**Half the product records nothing, and this was found by trying to read a result off the store.**
A session on `~/Trading/LeibaTrader` reported searching both stores; the event log showed no `search`
at all, and the conclusion drawn — that the agent had named a tool it did not call — was wrong,
because `zikaron_knowledge_search` emits nothing and cannot be contradicted. **An uninstrumented
surface does not read as absent, it reads as evidence against the user.** That is the failure this
milestone exists to remove, and it is worth more than the counts it will produce.

### Instrument the seam, not the verbs — every endpoint, by default

**Operator decision: every service endpoint records that it was called.** Not a judgement per verb
about whether that one is interesting. The reason is not the metric, it is where the instrumentation
lives: `server.py`'s `_METHODS` merges the three dispatch tables into **one** mapping, and a call
logged *there* covers every method by construction. A method added later is instrumented because it
is in the table, not because somebody remembered — which is precisely how the knowledge verbs became
dark. Per-verb instrumentation makes completeness a matter of discipline; seam instrumentation makes
it structural, and a test can assert the two are the same set.

**The surface is 19 endpoints and 8 of them emit nothing today** — every knowledge verb:

| Table | n | Emits an event today |
|---|---|---|
| `PRIMARY_METHODS` | 6 | `memory_remember`/`amend`/`retire`/`search`/`surface`/`fetch` all do, semantically |
| `CONSOLIDATOR_METHODS` | 5 | all do |
| `KNOWLEDGE_METHODS` | 8 | **none**. `dispatch_knowledge.py` contains no `log_event` |

**One new kind for the whole surface, not one per verb.** A `call` event naming the method, emitted
at the seam, its fields fixed by §"The call event's shape" below. That widens `event.kind` once
rather than once per verb, and it answers the question this milestone was scoped around — *was the
endpoint called* — for all 19 at once. A second kind, `knowledge_build`, covers the expensive
operation that is not an endpoint at all (§"What the seam does not reach"); the two ship in one
migration because the rebuild is what costs, not the kind.

**It also dissolves two questions that would otherwise need their own answers.** A `BOUNDS` rejection
becomes a `call` event naming `memory_remember` and that error code, with no bespoke `refused` kind
and no event naming a row that does not exist — Q18's "three calls recorded one" closes. And "what
does a knowledge event name?" stops being a question: a call event names a **method**, not a memory,
so `memory_uuid` stays null and nothing has to generalise.

**The existing kinds stay, and are a different thing.** They are semantic — *this memory was
amended* — and a call log is an access log. Both are wanted: the first says what happened to the
store, the second says what was asked of it, including everything that was asked and refused.

**Price the volume before committing to it.** A `call` row per `memory_surface` is one extra row per
user message; `~/Trading/LeibaTrader` has 4,079 `surface_call` rows, so the order of magnitude is
thousands per store per month, against 26,300 events today. Almost certainly fine, and worth
measuring rather than assuming — `schema.md` §"Retention" already carries a measured growth figure,
and it predates `call`, so **re-derive it on the migrated snapshot that spike uses**
rather than scaling the old one: the multiplier depends on a project's mix of calls.

### A production defect this milestone also fixes: the installer is silent about agents that cannot see it

**Found in `~/Dividends` on 2026-09-27.** An `opus` subagent with persistent state files — exactly
Zikaron's workload — reported that it could not call the memory tools. Everything Zikaron writes was
correct: schema 2, service warm, 10 `surface_call` events proving the hook pushed, the MCP server
exposing 12 tools against that scope, both `enabledMcpjsonServers` and `permissions.allow` present,
and the session started 26 seconds *after* the install so it read the config. The store held **zero
memories**.

The cause was in a file the installer does not write. `.claude/agents/income-quant.md` carries an
explicit `tools:` allowlist, authored before Zikaron existed, and **an explicit list overrides the
project-wide inheritance the Claude Code target relies on.** §"The installer's two targets" documents
all four artefacts and the two-key approval dance and says nothing about this case; it was never
modelled. kiro has no equivalent gap because its entries go *into* an agent config and `--agent`
makes the merge explicit.

**The fix is to report, not to edit.** A user's allowlist is a deliberate grant — the one here
excludes `Task` and every `mcp__*` — and an installer that widens it so its own tools are reachable
is making a security-adjacent decision on the user's behalf, which is the same reasoning Zikaron
applies in reverse when it keeps the consolidator's grant narrow. So: scan `.claude/agents/*.md` at
install time, and for each agent whose frontmatter sets `tools:` without a grant of Zikaron's own
server, print a line naming it — in the voice of the existing post-install notes, which already tell
the user what to check when tools are absent. One line of install output replaces the hour this took
to diagnose.

**The predicate has to be exact, because a prefix test fails silently in the expensive direction.**
The consolidator's server is `zikaron-consolidator` (`install/entries.py`), so `mcp__zikaron` is a
prefix of `mcp__zikaron-consolidator__…` — and an agent granted *only* consolidator tools would pass a
`startswith` check while still being unable to see a single memory verb. **An entry counts iff it is
`mcp__{MCP_SERVER_NAME}` exactly, or begins `mcp__{MCP_SERVER_NAME}__`**, both derived from the
constants the installer writes rather than typed as literals.

**And the scan skips the one agent the installer writes itself.** `install/targets.py` ships
`.claude/agents/{CONSOLIDATOR_AGENT_NAME}.md` with exactly the narrow grant D32 requires, so a scan
that did not skip it would name Zikaron's own artefact as unable to see Zikaron — on every install,
in the false-positive direction this paragraph calls one of the two that cost most. It is matched on
the filename derived from that constant. **Every *other* agent holding only the consolidator's grant
is still named**: that grant belongs to the consolidator alone. The scan runs after the installer's
own writes, so a first install and a re-install report the same set.

Fixtures prove each direction: `income-quant.md`'s own frontmatter (named), an agent listing only
`mcp__zikaron-consolidator__…` (named), one listing `mcp__zikaron` (not named), the installer's own
`consolidator_agent_markdown(...)` output (not named) — rendered through that function rather than
hand-typed, per `CLAUDE.md` §Harness — and the inline comma-separated spelling of each.

**The form the post-install line advises is already measured.**
`research/claude-code-installer-probe.md` §7 established that a whole-server wildcard in subagent
frontmatter grants that server's tools and excludes others, in the block form the installer ships;
`install/entries.py` cites it as the reason the consolidator's own frontmatter is written that way,
and `research/m30-docker-end-to-end.md` exercised it under a real subagent. The residual is only that
it was measured for `zikaron-consolidator` rather than `zikaron` — the same mechanism, a different
server name. So the line can say *add `mcp__zikaron`, the form the installer's own agent uses*.

**Scope note**: detection only, on the Claude Code target, over the **project's** `.claude/agents/`.
Nothing edits a user-authored agent, and `mcp__zikaron-consolidator` is never suggested — that grant
belongs to the consolidator alone. **Two cases are out of scope and deliberately so**: an agent with
no `tools:` list and
`disallowedTools: mcp__zikaron` is equally blind and will not be named, and neither will a
**user-level agent under `~/.claude/agents/`**, which takes the same frontmatter, is usable in any
project, and sits outside a scan of the project's directory. Said here so the next person to diagnose
either knows it was considered rather than missed.

**`zikaron doctor` runs the same scan, and that is where it earns most of its keep.** The install
sees the agents that exist on the day it runs; `income-quant.md` pre-dated its install, but the next
blind agent will be authored a week *after* one, and an install-time-only check never sees it. Doctor
already reports install health, so this is the same function behind a second caller rather than a
second implementation. It **runs when `<project>/.claude/agents/` exists** — a directory condition,
since `doctor` takes `--project` and no `--harness` — and reports **`REPORTED`, never `FAILED`**: an
allowlist that excludes every `mcp__*` on purpose must not make `doctor` exit non-zero forever.
**Two documents are normative and both are updated**: `design/harness.md` §"What the install reports
rather than enforces" for the predicate, the consolidator skip and the `disallowedTools:` exclusion,
and `design/distribution.md` §"The front door", whose ordered list of checks `doctor/checks.py`'s
`run_all` binds itself to. Adding a check without that entry is the omission this milestone is
already fixing one document over.

**This is the first thing the installer reads rather than writes, and the parsing rule is load-bearing.**
`install/assets.py` states that Zikaron emits frontmatter needing "no assumption about which YAML
features the harness's own frontmatter parser supports", and the package carries no YAML dependency
at all. Reading a third party's agent file inverts that, against files the harness accepts and a
strict parser does not: an agent's prose body follows the frontmatter and is not YAML, so **only the
block between the first `---` and the next `---` may be parsed**, never the file — **and only when the
file opens with one.** A file that does not has no frontmatter at all, so it sets no `tools:` and
inherits everything; parsing between two horizontal rules in its body would be reading prose as YAML.
Claude Code accepts
`tools:` as a block list and as a comma-separated inline string, so both forms have to resolve or the
scan reports the wrong agents. **A YAML flow sequence — `tools: [Read, mcp__zikaron]` — is a third
spelling**, and a scanner treating the inline value as comma-separated text yields `[Read` and
`mcp__zikaron]`, matches neither, and names an agent that is fine. Strip enclosing brackets from the
inline form. A mis-parse fails in the two directions that cost the most: naming an
agent that is fine, or staying silent about the one that is broken — which is the diagnosis this
scan exists to shorten.

### What the seam does not reach, and which of the two is instrumented

Two surfaces are not endpoints, and they are decided in opposite directions.

**The indexer is instrumented, and it costs more than one `log_event` call.** A corpus build is the
most expensive operation the product performs and nothing records that one happened. `scope.py`
already opens `memory.db` directly — the one thing in `zikaron/knowledge/` that does — so there is no
thin-client property in the way. What *is* in the way is that a build is not a client call, and
`schema.md` is written throughout on the assumption that every event is one.

- **`client_kind` gains `'indexer'`**, a second `CHECK` widening in the same migration. None of
  `'hook'`, `'mcp'`, `'consolidator'` or `'cli'` is true of a spawned build, and filing it under one
  of them would corrupt the linkage signals that read that column.
- **The build mints its own `session_id` and `op_id`**, as the service does for a bootstrap envelope.
  The alternative is a NULL `session_id`, which invariant 18 closes by saying nothing in v0 writes
  one; a minted label keeps that true and keeps every column `NOT NULL` that already is.
- **Every sentence asserting that an event comes from a client call stops being true**, and so does
  the note that `'cli'` records no event — `call` puts every typed `zikaron knowledge` verb into the
  log. That claim is in the DDL comment, in `core/events.py`'s `ClientKind` docstring, in
  **`ClientKind.CLI`'s own member comment** — *"It records no event today"*, a separate sentence an
  editor of the docstring will not see — and in the per-kind section's own preamble; all four are
  rewritten with the CHECK, and the done-when names the further sentences in `architecture.md` and
  `knowledge-index.md` that followed from it.

**The event is `knowledge_build`**, keyed by the registry **`id`** rather than the name — `knowledge_rename`
exists, and a cost history keyed by a renameable field breaks at the rename. It carries the outcome, the
duration, `files_indexed`, and **both `full` and `rebuilt`** — the flag asked for and whether the encoder
identity forced a whole-corpus reindex anyway, which happens at `full=false` and would otherwise file those
minutes under "incremental". `files_indexed` is the count in the base's own `meta` — and `ScanCounters`
resets per scan, so `meta` answers *what does this corpus look like now* while only the log can answer
*what has building it cost over time*, which is the question a build event exists for. `schema.md` pins
what each of the three work fields means, since each is ambiguous in the direction that flatters the
history.
It also carries **`spawned_by_op_id`**, the `op_id` of the verb that spawned it, **passed through the
environment rather than the argv** and null when none was set. Without that edge nothing joins a build's
cost to the requester, since the build mints a label of its own and only the spawning `call` row knows
whether an agent or a person asked. The channel is forced: `detach.spawn` returns the argv the child ran so
that what `knowledge-index.md` §8.4 prints *is* what ran, and a flag stripped from the printed form would
break that identity — while an attribution token is not an input that changes what a build does.
**`error_code` shares `call`'s vocabulary while the numeric codes stay at the boundary**: each
`KnowledgeError` gains a `wire_name` string in `core/knowledge/errors.py` and no code, which is what that
module's docstring already argues for and what keeps `dispatch_knowledge` *"the boundary that gives them
codes"*. A test asserts each class's `wire_name` equals that of the `ErrorCode` the boundary maps it to, so
one condition keeps one name mechanically. Moving a class → `ErrorCode` table into `core/` would make
agreement unbreakable rather than checked, and was rejected: it falsifies the stated rationale in two module
docstrings, and a design should not rewrite two arguments to save one test. `schema.md` §"What is
instrumented" has the per-class rule — a `KnowledgeError`'s own `wire_name`, a `ZikaronError`'s
`code.wire_name`, `build_failed` for the unnamed remainder — the disjointness test, and the
`IndexerBusyError` case — raised as the call's own `knowledge_base_busy` by `remove` and `unlock`, on
opposite readings of the pid, but a per-corpus outcome inside a *succeeding* `refresh`/`add` and so landing
in no event at all, an accepted gap, stated.

**`build()` binds the registry id itself** — `registry.ensure`, then `require`, outside the `try` that
guards the rest — so a refusal reaching no id writes no row and everything raised after it is written
under that id whatever its class; `schema.md` §"What is instrumented" has why that split is positional
rather than by class, and why `ensure` is not optional. **And the build decides by version**: it
attempts the row only if the store it opened is at 3 or above, read from the `schema_version`
`OpenStore` carries, rather than writing one and catching the `CHECK`.

**A payload spill stays silent — operator decision.** `mcp/spill.py` emits nothing and
`zikaron/mcp/` imports no logger *by design*; telling the service would be a new RPC on the one path
that exists to keep that client thin. What makes the silence affordable is that the failure it would
report is already observable from the store: a payload the consolidator cannot be served leaves the
group undispositioned, so it is re-served until `serve_count` reaches `max_group_serves` and the
group becomes `deferred`. `spill_threshold` is therefore judged by that terminal state rather than by
a spill event, and deferred groups are the query to run.

**Both decisions go into `schema.md`'s boundary note**, the silent one with its reason and its proxy.
A decision left unwritten is read as an oversight by the next person, which is the mistake this
milestone exists to stop making.

### The cost is a schema migration, and that is the whole shape of the work

`event.kind` is a SQL `CHECK` over a closed set (`schema.md`'s DDL), written once per store and then
resident on disk. SQLite cannot alter a constraint in place — `ALTER TABLE … DROP/ADD CONSTRAINT` and
`ALTER COLUMN` are parse errors on 3.45.1 — so any new kind is the 12-step table rebuild, measured at
**~530 ms** against a 25,836-event store, and a `schema_version` bump to **3**.
`core/store/migration.py`'s `_widen_event_client_kind` is the precedent: M31 did exactly this to
widen `client_kind`, in one transaction, and D37 fixes the posture — only the service migrates, and
nothing migrates back.

**So kinds are added once, together.** A milestone per event kind would pay the rebuild per kind and
strand every store at a different version; the reason to enumerate the whole surface first is that
the migration is the expensive part and it is amortised across everything added in it.

**The published `0.1.0` already refuses schema 2, so it will refuse 3 identically** — no new class of
breakage, and `~/Trading/LeibaTrader` is already past it. Say so in the release notes rather than
discovering it again.

### The call event's shape, and what it deliberately omits

`call` carries `{method, ok, error_code, duration_ms}` with `names_memory=False`. What follows fixes
every part of that, so none of it is left to the code.

**It carries a duration, measured across the handler alone.** The seam is the cheapest place this
project will ever have to record latency, and every budget here is a latency budget —
`push._DEADLINE_SECONDS`, the health poll, M30's cold-start arithmetic — each of which needed a
bespoke harness because the store could not answer it. Envelope resolution is excluded: it is paid by
every call alike, and folding it in makes the figure less comparable without making it more true. The
standing hazard is the one `CLAUDE.md` §"Measure before you assert" names, a duration quoted without
the load it was measured under; the answer is that this field is a population to compare against a
control, never a number to cite on its own.

**It carries no argument values.** A `knowledge_search` query and a `memory_remember` gist are user
prose, and `design/write-policy.md`'s secrets boundary exists because this store is plaintext on
disk. Sizes and counts only — `search` already records `query_chars` rather than the query.

**`error_code` is stored as the name, its reachable domain declared in `EVENT_SPECS` as strings, and
its call site typed across both enums.** `ErrorCode` holds the domain refusals and `rpc.ProtocolErrorCode` the
protocol ones; a handler that raises what neither anticipated is answered `INTERNAL_ERROR` from the
second, which is a call that reached a handler and crashed and precisely what an access log is for.
**The *reachable* domain is narrower than the type** — `ErrorCode.wire_name` plus `internal_error`
alone, since the exits enumerated below decide every other protocol code before dispatch — and `schema.md` says
so, because a query is written against what can occur rather than against what the signature admits.
What follows is fixed here rather than in the code:

- **The stored value is the snake_case name** — `bounds`, `internal_error` — not the wire integer.
  `search.detail` already stores readable values, and a signal query written against `-32005` is a
  number nobody can check. `ErrorCode` has `wire_name`; `ProtocolErrorCode` gains the same property.
- **`EVENT_SPECS` keeps a real closed set, because `DetailField.values` holds strings rather than
  enum members.** The layering rule blocks importing `ProtocolErrorCode` into `core/`, not naming the
  one string a dispatched call can produce: the field declares every `ErrorCode.wire_name` —
  importable there — plus the literal `internal_error`, and `nullable=True`. A test asserts that
  literal equals `ProtocolErrorCode.INTERNAL_ERROR.wire_name`, which a test may do because it sits
  above both layers. **One literal is not a restated enumeration.** The seam's converter stays typed
  `ErrorCode | ProtocolErrorCode -> str` so `mypy --strict` refuses a bare string at the call site.
  This field's runtime check is therefore as strong as every other detail field's, and `log_event`'s
  promise of one holds without exception.
- **And the drift guard has to learn how the table states that set, or no implementation of it can
  pass the gate.** `test_detail_value_sets_match_the_design_table` binds every declared `values` to
  what its table cell states and treats a silent cell as `()`, so the composed tuple above is red;
  spelling every `ErrorCode` member plus a literal into the cell is the restated-enumeration defect
  and then fails the enum-backed-sets guard. So `parse_payload`'s beside-the-group form gains a
  **marked reference** — `` `error_code ∈ @ErrorCode.wire_name \| internal_error` `` — **marked
  because a bare token in that form already means a literal**, as `architecture.md`'s error table has
  written since before this milestone and `test_design_tables.py` pins; `@` appears in no `∈` span
  this milestone did not write, so it collides with nothing pre-existing.
  `parse_payload` returns it **unresolved**, and what resolves it imports nothing from the package:
  every drift guard imports `design_tables.py`, so a resolver there importing the package would turn
  one broken import into a collection failure in each of them. A package-free
  `design_tables.resolve(fields, references)` raises `DesignTableError` on a name the mapping lacks, so
  a typo fails closed; the mapping — the one thing that must import `ErrorCode` and
  `BUILD_ONLY_WIRE_NAMES` — is built in `test_event_kinds.py` and passed in. The enum guard widens to
  *an enum, or a tuple composed from one*. **Both tests move, and `FINDINGS.md`'s note on why
  `test_event_kinds.py` is red names this as the second cause beside the `ClientKind` `CHECK`**,
  because a builder meeting two causes under one explanation fixes one and stops.

**It commits in its own transaction, after the handler returns**, and it cannot do otherwise: the
seam sees a handler only once that handler has committed or rolled back. Invariant 10 therefore gains
a stated clause for the access log, and `schema.md`'s own rejection of a one-per-call attempt event is
rewritten rather than left standing beside this one.

**The price of that placement is a divergence the store cannot rule out.** A mutation can commit
while its call event does not, so the two logs may disagree, and the semantic kinds remain the
authority on what happened to the store.

**And "best-effort" has to be built, or this milestone reintroduces M17.** `core/store/ddl.py` puts
`PRAGMA busy_timeout = 5000` on every connection, and `_compute_response_line` returns only after
everything ahead of its `return`. An access-log write inheriting that timeout would put **five
seconds** of a caller's latency behind a lock it has no stake in.

**Be exact about where that wait lands, because it decides what any test can prove — and it differs
by verb.** A **memory** verb already held the write lock for its own semantic event (`reads.surface`
emits `surface_call` inside its own transaction), so a continuously-held lock fails the handler itself
at `store_busy` with or without this milestone, and a test conditioned on that proves nothing. A
**knowledge** verb may not: `knowledge_list`, `status`, `search`, `refresh`'s plan and `unlock` leave
the registry unwritten, and `registry.ensure_table` **reads `sqlite_master` and issues nothing when the
table is there** — so the first knowledge verb on a fresh store, which does create it, sits with the
memory verbs for that one call.
For those five the `call` row is **the call's first and only
`memory.db` write** — which gives the isolation for free, with no seam and no stubbed handler.

*This premise was written as `CREATE TABLE IF NOT EXISTS` against an existing table taking no write
lock, which the milestone's own held-lock test falsified on the connection the service holds
(`research/m33-registry-ensure-takes-the-write-lock.md`). The conclusion survives and the reason
changed: those five verbs now write nothing rather than writing cheaply.*
**`add`, `remove` and `rename` write the registry** inside `in_one_transaction` and sit with the
memory verbs, so a test built on one of them proves nothing either.

**Two properties carry it, and both are mechanical.** The response line is **encoded before the row
is attempted**, so nothing the write does can reach the caller — which matters because the write
happens after the handler has committed, and a propagating failure there would report a durable
`memory_remember` as `internal_error` and earn a retry and a duplicate. And the row goes on a
**private connection opened at `busy_timeout = 0`** rather than a toggle on the shared one, which
would leave it at zero under whatever other handler's statement ran in that window. What is borrowed
from `core/knowledge/counters.py` is its `is_contention` swallow, not its toggle — that caller owns
its connection and this one would not. Losing an audit row is a measurement gap; corrupting a
caller's answer is not.

`schema.md` §"`call` is an access log" is normative for the rest: where the connection is opened and
closed, that a `finalize`-closed connection stops the log rather than reopening it, and that it sets
**`PRAGMA synchronous = NORMAL`** where the shared connection keeps `FULL` — so the row is a WAL
append rather than an `fsync` on every response path, giving up only the last few access-log rows
after a power loss, which "best-effort" already concedes. The costs that remain are a private
connection competing for the write lock with the service's own writes and, since any foreign commit
invalidates the shared connection's page cache, a per-call re-read inside the **next** handler
(`schema.md` §"`call` is an access log"); the A/B reports the idle delta that every push pays and which
side of the seam it sits on.

### The classes of call the log does not cover

The seam is `_METHODS` dispatch, and the exits below precede it in `_compute_response_line`. Each is
excluded for its own reason, and the done-when's test drives calls rather than reading the table — so
this list is complete as of that test's inputs rather than by construction.

- **`health`.** The liveness probe, which a client's own start-if-absent sequence polls repeatedly
  while waiting for the service to become ready. An access log recording it would be mostly that.
- **An unparseable line.** `parse_request`'s three codes, or a line that is not UTF-8 — which answers
  `PARSE_ERROR` before `parse_request` runs — all raised in `_handle_line` before `_dispatch_request`
  is entered. Mechanically unloggable: there is no `RpcRequest` to attribute.
- **A malformed envelope.** Mechanically unloggable one rung later: `_resolved_envelope` raised, so no
  `session_id`, `client_kind` or `op_id` exists, and `log_event` requires a `CallParams` carrying
  those among its fields. It carries `max_depth` too, which the seam has no value for — so the access
  log takes a narrower type than `CallParams` rather than inventing a policy value it has no business
  holding.
- **An unknown method.** Loggable in principle, since a `ResolvedEnvelope` is in hand, but the name is
  not in `_METHODS` — nothing was dispatched — and the wire already answers `METHOD_NOT_FOUND`. It
  reports a client defect rather than anything about a Zikaron surface. (`method` carries no `values`
  in `EVENT_SPECS`: `core/` cannot import `_METHODS`, and it is closed by construction at the one site
  that writes it, this exit having already run.)

**A consequence worth stating before somebody writes a query against it**: because the **second and
fourth** exits take four of `ProtocolErrorCode`'s five members — `health` answers a *result* and no
error at all, and a malformed envelope answers a `ZikaronError` whose code is a domain `ErrorCode` —
**`internal_error` is the only one a `call` row can ever hold.** The converter's type stays the
union, which is what makes `mypy` the check; the
reachable domain is narrower and `schema.md` says so.

### Two prose changes this milestone carries, and the test that admitted them

**Both are facts the agent lacks, not instructions it is ignoring — that is the whole admission
test.** On 2026-09-25 an agent cited three memories from headlines without fetching and, challenged,
answered *"I quoted both from headlines without fetching them, which is exactly the thing the store's
own instructions say not to do"*. It **quoted the rule it had just broken**. Adding a fourth copy of
that instruction is the category `CLAUDE.md` measures as losing; what corrected it was a challenge.
So: **prose earns its place where the agent does not know something, and does not where it knows and
does not act.** The second case needs a boundary or a trigger, which is M32's unfinished business and
not solvable by wording.

Two additions pass that test. A third candidate does not and is named here so it is not re-proposed:
nothing about the corpus reading as *grief* or *word salad* belongs in a tool description — that is
169 records already written, and it is consolidation work.

**Operator decision: `memory-reviewer` writes the final text for both, not this agent.** M32
established it by comparison rather than preference — the shipped preamble and the author's own
merge of it both kept the hedged, self-explaining register they were meant to escape, and Round 2's
authored replacement was the one that did not. The drafts below are the *specification* of what each
sentence must carry; they are not the wording to ship. Brief the reviewer with the gap, the evidence,
and the constraint that this is information the agent lacks rather than an instruction to press
harder, and take its prose.

### A record may get shorter

`zikaron_memory_amend`'s description, because that is where the decision is made. The gap is real and
the agent diagnosed it itself: *"amendment here has been append-only… nothing ever gets shorter, so
records grow monotonically into archives"* — `13a7549f` reached ~1,900 words holding three
confirmations, a correction of a correction and a scope note, and a record that cannot be held in
working memory is cited rather than read. `remember` bounds the gist and **nothing bounds `content`**;
D16's never-lose posture makes cutting feel like deletion when splitting loses nothing.

```
Amending replaces the record; it is not an append. If a record has accumulated confirmations,
corrections and scope notes until it is an archive, cut it back to the finding and its instruction
and record the separable lessons as their own memories — nothing is lost, and a record too long to
hold in working memory gets cited rather than read.
```

### The other: a uuid is not a citation

**Operator decision, 2026-09-25: the citation rule lands here.** An agent cites memories by id in
durable project documents, and on `~/Trading/LeibaTrader` **none of six ids cited in that project's
`STATE.md`/`FINDINGS.md` is live** — two resolve to no record at all, four to superseded rows, two of
those into records amended the same day (Q20). The defect is semantic rather than mechanical: **a
uuid looks like a stable identifier and is not.** It is an internal handle that consolidation moves
the claim away from, meaningful only inside the session that read it.

**What exists already, and what is actually missing.** `design/write-policy.md` §"Why a record points
at another by subject rather than by gist — or by uuid" **already rejects uuid citation**, on grounds
that are not Q20's: a uuid is opaque to a human in a store meant to be auditable, a hallucinated one
is undetectable where a hallucinated description is obviously wrong, and — the sentence Q20 has to be
reconciled with — *"D16's never-`DELETE` rule makes a retired record still resolvable."*

That reconciles cleanly, and the reconciliation is the finding. **A uuid that ever existed always
resolves — to the row, never to the claim.** Consolidation moves the claim to another uuid and leaves
the absorbed row fetchable but demoted, so the citation resolves to a husk (D16, D25). And two of the
six ids measured on `~/Trading/LeibaTrader` resolve to *nothing*, which is that section's hallucination point
now observed rather than predicted.

**The agent-facing text is where the gap is.** `zikaron/mcp/primary.py` tells it *"Point at another
record by its subject ("the record about the deploy rollback"), never by quoting its headline, which
is rewritten on every amend"* — a **memory→memory** rule whose stated reason is gist rewriting, so an
id written into a *document* reads as outside it. M33 adds two things: the agent-facing sentence in
`zikaron_memory_remember`'s description — the uuid is a handle for this session's tool calls, not a
reference anything durable may hold — and one line extending that section's rule from gists to
documents.

**Do not instead teach `memory_fetch` to accept the 8-character prefixes those documents use.** It
would make the citations checkable and the practice permanent, and `design/retrieval.md` already
argues a prefix is not a handle — which is why the block prints uuids whole.

**Why it is admissible here despite the fence below.** M32's arm measures the **read** path and its
digest covers the block's framing; this is a **write**-side rule in a tool description, so it moves
no digest and no surfaced text. It is still a text change while an arm accumulates, and it is taken
deliberately rather than because it looked harmless: a live memory (`b04a458f`) instructs re-checking
those citations, cannot be executed against whole-uuid `fetch`, and costs a turn on every surfacing.

### Done when

**A test asserts that the set of methods in `server.py`'s `_METHODS` and the set the call log covers
are the same set** — that is the property the whole design is for, and without it this is per-verb
instrumentation wearing a seam's clothes. **It drives calls rather than reading the table**, and what
it asserts is stated rather than implied:
for every method in `_METHODS`, one well-formed call and one refused call each produce exactly one
`call` row; every exit ahead of dispatch produces none. **A parameterless method has no domain
refusal** — `knowledge_list` takes no arguments — so its refused arm is an injected driver failure,
stated here so "every method" is not quietly weakened to "every method that has a refusal". That makes the
exclusion list complete **as of that test's inputs**, not by construction — an exit added ahead of
dispatch that fires on some other input, a size or rate limit say, is invisible to it, and claiming
otherwise would be the overclaim this milestone exists to stop making.

The `call` event's shape is in `schema.md`'s per-kind table and in `EVENT_SPECS` as **`CallDetail`**,
with **`KnowledgeBuildDetail`** beside it — `log_event` takes an `EventDetail`, and a kind cannot be
logged until its type exists — and `CallDetail`'s construction is where the
`ErrorCode | ProtocolErrorCode -> str` converter lives, so "typed at the call site" has a site. **Its
`error_code` field is `str | None` holding that converter's output and never an enum member**:
`ErrorCode` is an `IntEnum` and `EventSpec.validate` tests `str(value)`, which for a member is
`'-32005'` rather than `'bounds'` — so a member would be refused inside the guarded write and dropped,
leaving an access log that holds no refusal at all. The `call` spec's `error_code` is declared in
`EVENT_SPECS` with `values` holding every `ErrorCode.wire_name` plus the literal `internal_error` and
`nullable=True`, that literal pinned to `ProtocolErrorCode.INTERNAL_ERROR.wire_name` by a test, and the
seam's converter typed `ErrorCode | ProtocolErrorCode -> str`; the migration to schema 3 runs in one
transaction; the 2→3 step is covered **hermetically** by `test_store_migration.py`'s synthetic store,
and exercised once against a `VACUUM INTO` snapshot of `~/Trading/LeibaTrader` by a re-run of
`spikes/m31_check_widening.py` extended to 3 — a spike, since the gate is hermetic and no test may
open a store under the operator's home — with its `integrity_check` and timing recorded in
`research/`; **`test_design_tables.py` gains two cases, driving `resolve` with a fake mapping** —
a resolved `@`
reference and an unknown one refused; the bare literal beside the group is already
`test_a_set_stated_beside_the_group_is_read_too`. A fake mapping keeps the unknown-name case a
hermetic literal rather than a typo in `schema.md`, which is that module's own rule: test a malformed
input without putting a malformed document on disk; **`knowledge_build` is exercised as follows** —
a schema-2 store attempts no write
and raises nothing; a child refused inside `builds.prepare` or `scan.run` writes `ok=false`, that
class's `wire_name` and a null `files_indexed`, while a refusal raised **before an id is bound**, with
or without a connection, writes no row at all —
that fixture runs on a store no knowledge verb has touched **and asserts the refusal is
`UnknownKnowledgeBaseError`**, rendered `refused:` rather than `failed: no such table`, which is what
makes it red when `registry.ensure` is missing ahead of `require`: the no-row half alone is satisfied
by the crash too; two spawns from one service, the second passing no token, leave the
second's `spawned_by_op_id` null and the service's own `os.environ` without the variable after both;
a row attempted under a held lock lands once the lock releases, inside `BUSY_TIMEOUT_MS`; a row write
raising a non-contention error after a completed scan leaves the printed report intact, the exit
status 0 **and one line on stderr naming the failure**, so a silent swallow does not pass; its
failure-path twin leaves a refused build's refusal as the printed outcome — the *original* exception
re-raised rather than the row's, so `scope.execute` still renders `refused:` — writes **no** row at
all, and prints that same one line on stderr; **a test imports every module under `zikaron/` but the
`__main__` entry points**, with `walk_packages`' `onerror` set to raise, and then walks
`KnowledgeError.__subclasses__()`
*transitively* — that call returns direct subclasses alone and sees only what is imported — holding
every concrete one's `wire_name` inside `knowledge_build.error_code`'s `values`; three `__main__`
modules run the program at import and `walk_packages` swallows `ImportError` unless told not to, so a
naive walk both crashes and hides what it missed; so a class
the boundary does not map and the export forgot is red rather than a stderr line on the build that
needed it; and every
`KnowledgeError` the boundary maps carries its `ErrorCode`'s `wire_name`, with the build-only names
disjoint from every `ErrorCode.wire_name`; **a build ending on `index_failed` — the embed stage,
forced with a stub encoder — writes `ok=false`, `error_code='index_failed'` and a null
`files_indexed`**, which is the case whose omission would have crashed a build inside the write that
records its failure; `test_doctor.py` asserts the scan row's three states —
absent when no `.claude/agents/` exists, `none` when it names nobody, the names otherwise, `REPORTED`
in both present cases; `SUPPORTED_SCHEMA_VERSIONS` covers 1–3; invariant 10 carries its access-log
clause and `schema.md`'s rejection of a one-per-call attempt event has been rewritten rather than
left to contradict it; the indexer emits `knowledge_build` under a `client_kind` the same migration
widens to admit it, with invariant 18, the DDL comments, **`core/events.py`'s `ClientKind`
docstring** — which carries the same "every v0 event is emitted inside a client call" claim outside
the DDL, **and misattributes the `CHECK` assertion to `test_ddl.py` when it is
`test_event_kinds.py::test_client_kinds_match_the_event_table_check_constraint`, corrected in the same
edit rather than left as a second stale sentence in a paragraph being fixed** — and **`ClientKind.CLI`'s
member comment**, a separate sentence saying it records no event, all corrected rather than left
standing; **a test sends `client.kind = "indexer"` and asserts `bounds`
with a `limit` that does not list it**, since the wire's accepted set is the enum minus that member;
and `dispatch_knowledge.py`'s `# noqa: ARG001` reasons narrowed
to "records no *semantic* event" on the six handlers that keep them — **`knowledge_add` and
`knowledge_refresh` lose the marker outright**, since `_spawn` now passes `envelope.op_id` to
`detach.spawn` and the argument stops being unused; **`core/events.py`'s** docstring gains the clause
that the vocabulary *imports* one layer's declared names rather than restating them, which is its own
"beside the error contract" rule read from the other side; **`_compute_response_line`'s** loses
"every branch can simply answer", which the three post-dispatch branches stop doing once they assign
a line and share one write-then-return; **`core/knowledge/errors.py`'s
and `dispatch_knowledge.py`'s module docstrings are re-read against the `wire_name` addition and left
true**, which they are only because the numeric codes stay at the boundary — the first gains one
clause saying what a `wire_name` *is* (the name the build log records, held equal by test to the code
the boundary maps it to, and not itself a code), since a reader meeting
`wire_name = "knowledge_base_busy"` under a docstring about having no wire shape will otherwise ask;
**`doctor/checks.py`'s module docstring and `run_all`'s** lose their "one row reports rather than
checks" count for *two rows report rather than check — the SQLite version, which has no correct value,
and the agent scan, whose finding is a grant the user made on purpose*; **`detach.py`'s** gains the
clause saying the shared constant is why the child may import the spawner, the reverse of the
direction that module otherwise forbids; the three normative sentences
that followed from those claims are corrected too — `architecture.md` §"What a rejected call does and
does not change" and §"Service RPC surface", and `knowledge-index.md` §6.1's "indexing never touches
`memory.db`"; the spill is named in `schema.md` as deliberately silent, with
its reason and the deferred-group proxy that replaces it; the refusal rate of a bounded write and the
per-method call volume are each answerable by query on a fresh store, with the queries in
`experiments/`; §"Retention"'s growth figure is re-derived with `call` included, on the migrated
snapshot that spike uses; **three tests isolate the access log's cost, one claim
each** — (i) the access-log writer alone,
attempted while a second connection holds the write lock, returns well inside `BUSY_TIMEOUT_MS` and
writes no row, on `tests/test_knowledge_counters.py`'s fixture and its `BUSY_TIMEOUT_MS / 5_000`
bound; (ii) a dispatched **`knowledge_list`** under that same held-lock fixture answers with the
**byte-identical** line an unlogged call would return, inside the same bound, and leaves no `call` row
— it needs no seam and no stub, because `knowledge_list` takes no write lock of its own and the row is
the call's first `memory.db` write. **That holds on a store whose `knowledge_bases` table already
exists**, so one knowledge verb runs before the lock is taken: `registry.ensure_table` reads
`sqlite_master` and issues nothing when the table is there, and takes the write lock only on the one
call that creates it — the opposite precondition to the no-id fixture above, and sharing
one store between them gets one of the two wrong; (iii) the same byte-identical property when the write raises a
non-contention error — a closed private connection, a raised `OSError`. **For a *memory* verb a
held-lock test proves nothing**, since that handler's own event write fails first and answers
`store_busy` with or without this milestone — as it would for `knowledge_add`, `remove` or `rename`,
which write the registry. That is why (ii) names `knowledge_list` specifically rather than "a
knowledge verb". The drop rate is a
query over **distinct `op_id`s** — those with a semantic row and no `call` row, over those with a
semantic row — since counting rows would let one dropped push weigh six times a dropped `remember`;
bounded as §"`call` is an access log" requires; the
added write's cost is measured against a control **idle and under a writer interleaving short
transactions at a stated rate**, the idle delta being what every push pays, recorded in `research/`,
and **against a bar preregistered before the run** on M26's precedent: an idle per-call delta at p50
and p95 that a WAL append with no `fsync` should not exceed, in milliseconds for the machine it runs
on; and under the writer, `memory_surface`'s p95 inside `push._DEADLINE_SECONDS` wherever the
control's is, with N stated. ~~**A miss moves the write after `writer.drain()` — *inside* an activity
bracket widened to cover the drain, or idle self-stop could fire between response and row — or reopens
the private connection's pragmas**, so the number decides something rather than being written down.~~
**Withdrawn 2026-09-28, operator decision: the p95 was missed and the cost is accepted as measured.**
The clause was disproportionate to what it gated — a per-call delta of about 1 ms against a
`push._DEADLINE_SECONDS` of 2,000 ms — and **a gate, once written into a done-when, is serviced by every
review round that follows it**, which is what four of this milestone's eight rounds went on. Struck in
place rather than deleted, because a reader meeting only the accepted outcome would re-propose the move.
The bar itself stays as written and is written into the `research/` note **above the results, with its
date**, since "preregistered" is only checkable if it is prior on the page;
the Claude Code install **and `zikaron doctor`** both name any agent whose `tools:` allowlist omits
`mcp__zikaron`, through one function, and edit none of them, with `design/harness.md` §"What the
install reports rather than enforces" carrying the predicate and both exclusions and
`design/distribution.md` §"The front door" carrying the new check in its ordered list, its directory
condition and its `REPORTED` outcome; **both** prose additions are in place — the citation rule in
`zikaron_memory_remember`'s
description with `design/write-policy.md` saying the subject rule covers documents as well as gists,
and the shortening rule in `zikaron_memory_amend`'s — each pinned by a phrase in
`tests/test_mcp_tool_descriptions.py` so neither can be dropped silently; `./check.sh` and
`./check-matrix.sh --parallel` are green.

### Scope fence

**Not** a change to D27's provenance fields, and **not** an actor or occasion column on a record.
**Not** the reranker, the relevance floor, or anything about what push selects. **Not** a change to
the injected block's framing: M32's arm accumulates against `d46f68677668`, and touching that text
puts a new digest on the only post-change sample there is — which is why the citation rule above is
scoped to a tool description and nothing else. **Not** repairing the six dead citations in another
project's documents; that is work in that repository, and this milestone stops the next one being
written. **Not** the harness transcript — Q16's external answer is Claude Code's and decays with
`cleanupPeriodDays`; this milestone makes the *store* answer what the store can.

## M34 — A headline carries no verdict

Normative: `design/write-policy.md` §1 "Why this text is shaped the way it is", which carries the
symptom-first rule; `design/consolidation.md` §"Consolidator identity and model";
`design/harness.md` §"Tool descriptions are capped". `FINDINGS.md` Q22 is the problem statement and
Q21 the instrument; read both before this.

**Gists are verdicts, and the verdict is what gets quoted instead of the record being read.** 93 of
169 live long-term gists on `~/Trading/LeibaTrader` carry a conclusion marker by `VERDICT_MARKER` in
`experiments/m34_gist_replay.py` — a screen that over-counts causal clauses, so reading decides — and
the common shape is *symptom, so verdict*. The write policy asks for the symptom **first**, and that instruction is obeyed; nothing
has ever said the verdict should be **absent**. That makes this missing information rather than an
ignored instruction, which is the one case where prose has been measured to bind. The target, in the
operator's wording: **a headline carries no verdict, and sparks the curiosity to read the record when
it looks relevant.** The concrete rule is *keep the symptom, drop the `so` clause*, which keeps D13's
triage intact.

### The surfaces, and why each

**The consolidator, at merge and promote — as the gatekeeper of the form, not as a repair pass.** It
already rewrites gists there, so giving it the rule makes it the one point where a verdict is checked
and corrected on everything that passes through. It is the only enforcement point the system has: D2
bars a gate on the write path, and a tool description is advisory. Its text lives in
`zikaron/install/assets.py` §"Authoring gists and content".

**`zikaron_memory_remember`'s description, because D10 makes consolidation manual and rare**, so a
record lives as a verdict for a long time before any consolidator sees it, and one that never groups
is never checked. It is also the **only** write-time carrier of headline rules: both `agentSpawn`
policies in `zikaron/hook/write_policy.py` defer to it (*"Headline and content rules are in
zikaron_memory_remember's description"*), so there is no third surface to keep in step.
`zikaron_memory_amend` inherits the rule through its own *"Both follow the rules in
`zikaron_memory_remember`"*, and names it in its summary, because an amend is where a verdict gets
corrected into another verdict.

**`remember`'s description sits at the edge of `DESCRIPTION_BUDGET`** (1,894 of 1,900 characters
after this milestone), so the rule displaced text rather than extending it: the weakest parts of
the length sentence, one of two expiry examples, and a restated mechanism. The `3e1f6c7a` exemplar
sat well inside the length bound while still being a verdict, so length is not the lever. **Kept**:
the uuid-citation paragraph, the one write-side sentence with evidence of changing behaviour, and
the `Returns` block, which truncation ate before. Re-derive the length with the command in
`design/harness.md` §"Tool descriptions are capped".

**`zikaron_memory_promote`'s description, because in-place promotion writes no prose.** The mechanism
is unchanged: a row's tier flips only when the gist and content are byte-identical, as it always has.
But that form carries the entry's own gist to long-term with no authoring rule applied, and the
replay measured it as the one path verdicts leaked through (`research/m34-gist-form-replay.md`). So
the description, and the skill's promote paragraph, say the in-place form fits only an entry that
already satisfies every rule; any other is promoted as a new record, its entry retired against it —
a new uuid, which the citation rule already tells agents not to hold.

**`memory-reviewer` writes the shipped text for every surface, verbatim** — operator decision, as in
M32 and M33. This brief specifies what each must carry; it is not the wording.

### The instrument: replay the real journal through the real consolidator

**No synthetic rewriter and no separate judge harness.** Seed a fresh store from
`~/Trading/LeibaTrader` and run the ordinary consolidation skill over it with the form rule
installed.

**The journal as written is not fully recoverable, and the seed says so.** Events carry no prose, and
amend, merge and promote rewrite rows in place. Of the 284 rows `remember` created, 100 still carry
their author's prose unamended — 79 retired journal rows and 21 live ones; the rest have been
rewritten since. So the seed is **every one of the 284 rows' current prose, re-inserted as journal
entries in `created_at` order**. That is not a historical replay; it is a realistic journal, verdicts
included.

**The seed is the baseline, so there is no control run by default.** Each seed row *is* the store's
current text, which is what the rule is judged against: whether the rewrite kept the row's facts,
conditions and severity is a comparison of output against input, and a re-run under the old prompt
would only interpose a second rewrite. What a control arm alone could show is whether plain
re-consolidation, with no rule, moves a gist the same way — merging rewrites gists on its own. **Run
one only if a bar fails and the failure could be regrouping rather than the rule**, from the same
snapshot, installed from the tree as it stood before the consolidator text changed.

**Read the source by `Connection.backup()` or `VACUUM INTO`, never by copying `memory.db`**, and
never write to it. The replay runs in a scratch project directory outside the repository, with
Zikaron installed under `--harness claude-code` (D17 scopes a store to its project directory), seeded
from the snapshot through the service's own `remember` so chunks, vectors and events are what a real
write produces. **The operator invokes the consolidation skill there by hand.**

**Planning outlasted the client, and M34 carries the fix** because the replay cannot run without it.
A 284-row journal plans in 12.2 s against the consolidator's 10 s request timeout, and the plan bridge
treats the lost response as terminal for the process. `memory_plan_groups` and `memory_next_group`,
which plans inline, now wait `_PLANNING_TIMEOUT_SECONDS`; the other consolidator verbs keep the
default.

**The comparison is row by row**: the script follows each seed row to the long-term record that
absorbed it and prints the seed prose beside the record's.

**The bars are set here, by judgement, and the outputs are read against them** — each names what
would be done on either side of it:

- **Verdicts removed.** ~~The output's long-term gists carry a conclusion marker at under a quarter
  of the seed's rate, counted by the same marker regex and confirmed by reading.~~ **Amended after
  the first run, by reading:** no order survives in any gist, and at most one gist in ten carries a
  verdict, pooled over every output gist whether the consolidator wrote it or kept it, each residual
  quoted in the research note — M34 passed at 7 in 105 (3 of 72 rewritten; 4 of 33 kept, three of
  them promoted before the promote condition existed). The regex
  selects what to read for verdicts — it matches no imperative, so the no-order clause is read over
  every output gist; its ratio is not the test, because it counts causal clauses as verdicts on
  both sides (`research/m34-gist-form-replay.md` gives both ratios). Short of the reading test, the
  wording goes back to `memory-reviewer`.
- **Severity kept.** No output gist or record understates the seed rows it absorbed — *"silently
  corrupts"* read as *"may affect"*. Any unexplained instance sends the wording back; this is the
  failure that would make the gatekeeper worse than nothing.
- **Facts and conditions kept.** The output drops no error string, identifier, expiry or scope
  condition its seed rows carry. Same consequence.
- **Triage kept.** Each output gist still says what its record is about, judged by reading. A gist
  that became a teaser with no subject fails D13 and sends the wording back.

**The write-side sentence is not measured by the replay**, which exercises the consolidator only. Its
evidence arrives after release, as the marker rate among new `remember` writes on the real stores.

### Done when

The replay script is in `experiments/` and re-runnable from a named source store, whole or by
`--rows`; the replay has run, and so has the targeted re-run of the rows the first one leaked;
`research/m34-gist-form-replay.md` holds the per-bar result and the gists that decided it. The
consolidator prompt and the `remember`, `amend` and `promote` descriptions carry `memory-reviewer`'s
wording; the golden `.kiro/agents/zikaron-consolidator.json` and the two consolidator entries of
`tests/fixtures/kiro_artefacts.json` are **re-rendered** through the installer, not hand-edited;
every description stays inside `DESCRIPTION_BUDGET`; `design/write-policy.md` states the
rule where it states the symptom-first rule. `./check.sh` is green.

### Scope fence

**Not** repairing the existing corpus: the form rule lands first, or a repair pass rewrites 169
verdicts into 169 fresh ones and reports success. **Not** Q21's tone pass, which the replay could
test but this milestone does not ship. **Not** the injected block or anything push selects — M32's
arm accumulates against its digest. **Not** a change to promote-in-place's mechanism — only to what
its description tells the caller. **Not** the embedder:
`granite-embedding-30m-english` is evaluated separately (operator decision 2026-09-29).

## M35 — One connection shared by every request, a plan that holds the writer, and a wedge nobody can see into

Normative after this milestone:
- `design/architecture.md`:
  - §"Lifecycle": the service's connections, and what a signal writes. §"Idle self-stop"'s sentence
    naming the signals left at their default disposition changes.
  - The list of clean-stop reasons (`reason=idle`, `reason=store_replaced`, `reason=encoder_failed`),
    under §"Validation: unknown keys per file, ranges on the effective config", gains
    `reason=sigterm` and `reason=sigint` (item 4).
  - §"Consolidation lifecycle": planning, including the row ceiling `_PLANNING_TIMEOUT_SECONDS`
    implies.
  - §"Errors": `store_busy`, and the new `deadline_passed` row (item 7).
  - §"Validation precedence — fixed, because the order is observable": `memory_surface`'s
    `deadline_at_ms` is validated whole by the dispatcher, before the lease and ahead of the rest of
    the parameter rung (item 7).
  - §"Service RPC surface": `memory_surface`'s optional `deadline_at_ms` (item 7).
  - §"Degraded modes — the hook must never block a user message, and it never reads the store
    itself": the hook sends `deadline_at_ms`, and its list of failure kinds gains `deadline_passed`
    (the service's refusal) and `unanswered` (a push sent and not answered by the deadline).
    `deadline_exceeded`, which the section today names only as *"the internal deadline"*, is spelled
    out as the pre-send case (item 7).
- `design/retrieval.md` §"One read is one transaction": it
  gains the one server-side retry of item 2 and its `IMMEDIATE` mode, the read's single wait budget
  with `surface`'s taken from its caller's deadline (item 7), and the connection a read runs on. Its
  cost bullet names the committed case "by another process" only; it now names the held lock too,
  and the in-process writer.
- `design/schema.md` §"Additive tables and the version gate" and §"`call` is an access log, and every
  other kind is a semantic one", and `design/knowledge-index.md` §"3.1a The registry lives in
  `memory.db`": when the registry table is created (item 2). The access-log section's bullet on its
  own connection changes too. Its stated reason — a toggle on the shared connection would leak to
  other handlers' statements — becomes: the row would otherwise queue behind the writer's lock on the
  response path. A toggle under that lock is safe, and item 1 relies on it. Its sentence on
  checkpoints changes too — *"the shared connection keeps the default, so the WAL is checkpointed at
  whichever of its commits …"* — because after M35 those commits are the writer's and every pool
  connection's, a read's `IMMEDIATE` retry included. So does its sentence that a store held
  continuously by another writer fails a memory verb's handler *"at `store_busy`"*: a `surface`
  carrying a deadline fails at `deadline_passed` (item 7).
- `design/schema.md`'s DDL comment on `surface_call`, *"push path fired; EXISTS EVEN AT ZERO
  RESULTS"*: the first clause becomes *"push answered within its deadline"*. The DDL guard strips
  comments, so the change does not touch it. The code's own statement of the rule is the
  `surface_call` payload class's docstring in `core/events.py`, *"exactly one per push, including
  when nothing was returned"*, which is on the rewrite list in §"Done when".
- `design/schema.md`, for item 7: the per-kind event table's `surface_call` row; §"`call` is an access
  log, and every other kind is a semantic one"'s sentence *"Every push writes `surface_call`"*; and
  §"Linked sessions — what makes a cross-client signal computable"'s paragraph *"Honest limit on the
  session denominator"*. Item 7 gives the replacement wording for each.
- `design/schema.md` §"The `event` log, per kind", for item 7: *"The hook's degraded path emits no
  events at all on any failure, because it never reaches the service"* is no longer true of a
  `deadline_passed` push, which reaches the service and commits no semantic event by design. For
  item 2, the `call` row's *"`duration_ms` covers the handler alone"* becomes: it spans the lease
  wait and the `deadline_at_ms` parse too.
- `design/schema.md` §"Migration posture", for items 1 and 6: its account of the build row written
  as a fresh transaction so a stale snapshot cannot refuse it becomes moot under `IMMEDIATE`, and the
  row's position changes with item 6.
- `design/schema.md` §"When the version moves", for item 2: the registry table is created
  idempotently at the first *write* that needs it, not at first use.
- `design/write-policy.md` §"3. How we find out which way it errs", its first honest limit, for
  item 7. It restates the same denominator paragraph as normative text in the document that defines
  the signals, so it is the copy that matters most. Its uniformity claim — every failed push emits
  no `surface_call` because the hook never reaches the service — gains `deadline_passed` as the one
  failure the service *does* see and still records no `surface_call` for. Its closing condition
  gains *"and answering within the hook's deadline"*.
- `design/schema.md` §"What is instrumented, what is not, and why", for item 6. Its account of where
  `knowledge_build` is written — inside `build()`, and on success after the report and after the
  `try`/`except` — becomes: for every outcome reached after the lock was taken, the row is written
  by `scan.run`'s completion callback before the lock's release, on `Exception` only, its whole
  body guarded, once per build by a latch. `build()`'s own two sites write only when the callback
  never ran — a refusal before the lock — and are no-ops otherwise. The paragraph on what the old
  placement protected and how its mutation was caught goes with it. *"No row write is ever the
  reason a build reports failure"* stays true. The same section's paragraph on `build()` resolving
  the registry row changes too. It names `unlock` among the callers of `ensure`, and gives *no such
  table* as the reason `ensure` is not optional. After item 2, the indexer's `ensure` is the one
  creation site outside `knowledge_add`, and a registry read on a store without the table answers
  from `ensure_table`'s presence read, not from a driver error.
- `design/knowledge-index.md` §"9. CLI surface (parity, not the primary path)": its `refresh --wait`
  paragraph becomes *"returns once the build's lock is gone — and, since the row is attempted before
  the release, once its `knowledge_build` row has landed or been dropped as best-effort; the indexer
  process may still be exiting"*. Its sentence on a build that fails after detaching says the row
  now names the failure's wire name (item 6).

The evidence is `spikes/m34_service_staleness_probe.py`, `spikes/m35_busy_snapshot_probe.py`,
`spikes/m35_read_upgrade_probe.py` and `reviews/m35-brief-perturbation.md`.

### What is wrong

**Every request runs on one `aiosqlite` connection, and nothing serializes their transactions.**
`server.py` hands every handler `ctx.store.connection`. Two clients' requests interleave on it, so
while one request holds a transaction another's `BEGIN` fails *cannot start a transaction within a
transaction* and is answered `internal_error`. Normally the window is milliseconds. **A consolidation
plan widens it to the whole plan**: `plan_within_transaction` inserts the run row before
`grouping.plan` computes, so the write lock is held for the whole computation — 12.2 s for a 284-row
journal — and five of eight concurrent searches failed during one
(`spikes/m34_service_staleness_probe.py`). A failed rollback in `transactions.finalize` closes the
connection, after which every later request fails.

**Every write is a deferred transaction that reads before it writes**, so a commit from **another
connection** between the read and the write refuses it at once with `SQLITE_BUSY_SNAPSHOT`, which
`busy_timeout` never retries (`spikes/m35_busy_snapshot_probe.py`). That other connection can be the
detached indexer's build row, a second service, or an operator's shell. It is the CI failure of
`test_rename_and_remove_reach_a_real_service` (run 36657562917). **An in-process lock cannot fix this
class**, because the other writer is not in this process. `memory_fetch` and `memory_retire` open raw
`BEGIN`s with no failure map, so the same contention reaches them as `internal_error` rather than the
retryable `store_busy` the error table promises.

**Two builds that start together get the wrong refusal.** The corpus lock is acquired in a deferred
transaction, so both read *no holder*, and the loser answers the driver's `database is locked`
instead of `IndexerBusyError`. The outcome is right and the refusal is wrong; `scan.py`'s own note
says only an `IMMEDIATE` variant was missing.

**A push the agent never saw is recorded as shown.** The push hook abandons a `surface` at 2 s; the
service cannot see that and commits its `surface` rows anyway, and those rows are the denominator of
D30's repair signal. The pool this milestone adds would widen it, because a read's retry waits.

**A wedged service leaves no evidence.** The LeibaTrader service on 2026-09-29 answered a `remember`
and then nothing for eleven minutes: no event, no log line, and — since a `SIGTERM` exit writes
nothing where an idle one writes `reason=idle` — a kill and a wedge read alike. Its cause is unknown,
and the shared connection is the likeliest candidate, not a demonstrated one.

### What ships

**1. Transactions on one connection are serialized, and a write claims SQLite's write lock at
`BEGIN`.** The transaction primitive (`transactions.in_one_transaction`) takes a per-connection
`asyncio.Lock` for the transaction's whole span, so no two transactions ever nest on a connection,
whoever issues them. **It gains two arguments, `immediate` and `deadline`.** Absent, the mode is
the connection's and the deadline is entry plus `ddl.BUSY_TIMEOUT_MS`. A read passes the deadline
its lease started with, and `surface` passes `deadline_at_ms` less the margin. **Which mode a
transaction uses follows from its connection**, and the two exceptions below pass it explicitly:
- **Every transaction on the writer, and every one the indexer opens against `memory.db`, is `BEGIN
  IMMEDIATE`**, so contention from any process waits for the write lock within the budget rather
  than failing on a stale snapshot.
- **A transaction on a pool connection is deferred.** That covers a read's first attempt, events
  included, and item 3's planning snapshot. The one exception is a read's retry, which opens
  `IMMEDIATE` for the reasons item 2 gives.
- **Every other connection keeps its deferred `BEGIN`**: the access log's, and the corpus databases'.
  The one exception is item 5's lock acquisition after it has seen no holder.

Item 2's classification decides which connection a method gets.

**After M35 the only `BEGIN` issued on a service connection is the primitive's.**
- `memory_fetch`'s and `memory_retire`'s raw `BEGIN`s (`records/memory.py`) move onto it, which gives
  them its failure map and rollback ladder.
- The raw wrappers with no production caller, `create` and `amend` in the same module, are deleted
  or moved onto it.
- A drift-guard test fails on any `BEGIN` issued in `zikaron/` outside `transactions.py`, `store.py`
  and `migration.py` — through `execute`, `executescript` or an f-string alike. The last two run
  before the socket exists.

**Every statement a handler issues on the writer goes through the primitive**, reads included.
Between two handlers' transactions the writer is shared. A statement issued outside the primitive,
while another task's `BEGIN IMMEDIATE` is open on the same handle, runs *inside* that transaction
and reads its uncommitted rows: one connection has one transaction state, whatever the driver's
isolation mode. Three knowledge-write sites do this today:
- `knowledge_add`'s `builds.plan` after `lifecycle.add`'s transaction;
- `lifecycle.remove`'s `ensure` and `require` before its own;
- `_what_would_be_destroyed` reaching `reporting.status`.

Each moves into a primitive transaction on the writer, and `ensure` leaves `builds.plan`.
- **Being on the writer, these are `IMMEDIATE` though they only read.** On a serialized writer an
  `IMMEDIATE` read costs nothing, and the rule then needs no judgement per site.
- **The transaction covers the registry statements only** — `require`, `list_all`. `observe`,
  `_orphans` and every corpus open stay outside it, on the writer and the pool alike. So
  `builds.plan` and `reporting.status` read the registry in one transaction and do the corpus work
  after it. Otherwise the writer's lock, or a pool connection's read snapshot, would be held across
  N corpus opens, which is the long hold item 2's closing rule on waits exists to prevent.

The rule is stated and the known sites are fixed; it is not made structural. A wrapper that refuses an
unlocked `execute` would change the type every core function takes, for a class the review walk
found in exactly these places.

**The lock is taken at the transaction, not the handler**, so the embedding a write prepares before
its `BEGIN` holds nothing.

**Each service connection is held by one object that owns its lock, the task holding the lock, and
a closed mark.** The writer and every pool connection are held this way.
- **The primitive finds a connection's holder in a module-level registry keyed by the connection**, a
  `WeakKeyDictionary` or an attribute set on the handle, created on first use. So no signature
  moves: the access log and the corpus-database sites call the primitive with a bare handle, as
  today, and get a holder whose lock is never contended.
- When `finalize` closes a handle after a failed rollback, the primitive sets the mark. It has to be
  set, because `finalize` suppresses that close silently and a later `BEGIN` on the handle raises
  `ValueError`, not a driver error.
- **The pre-statement check of the mark runs on every holder**, and raises `WriterClosedError` on
  any closed handle. It is named for its commonest case, the writer's queued requests (below), and
  the dispatch sites answer it `store_busy` wherever it arises, a read's included. On the access log
  it lands in the same `except Exception` branch its comments name for `ValueError`, with the same
  outcome, a dropped row; those comments move to the new name.
- The pool and the writer's reopen consult the mark, through the same registry, before a
  connection is handed out.

**Every transaction on the writer has one wait budget, `ddl.BUSY_TIMEOUT_MS`, for the connection lock
and the write lock together.** That is the constant, not a connection's pragma, which is zero on every
serving connection once the store is open, as it always was on the access log's.
The primitive takes a deadline at entry and waits for the connection lock on what is left of it.
~~On the writer, it then sets `PRAGMA busy_timeout` to the remainder before `BEGIN IMMEDIATE`, as
`counters.py` already does per statement on a corpus connection; that is safe because the writer's
transactions are serialized behind the lock. **The pragma is set on exactly two holders: the
writer, and a pool connection under lease for a read's retry (item 2).** It is never set on a
holder created for a bare handle, whose pragma stays what it was opened with.~~ **Withdrawn on
measurement, and the withdrawal is load-bearing**: with the SQLite uv's managed Python ships,
SQLite's busy handler overran the pragma by 0.6 to 1 s at `BEGIN IMMEDIATE` on macOS
(`research/m35-implementation-evidence.md` §"SQLite's own wait on macOS"), so no value of the pragma
bounds the wait. The store's serving connections — the writer, every pool connection, a reopened
writer — run at `busy_timeout = 0` once the store is open (`ddl.SERVING_PRAGMA`), and the primitive
retries a refused `BEGIN IMMEDIATE` itself, pausing 1 ms doubling to 25 ms, until the deadline
(`architecture.md` §"The service's connections"). A holder created for a bare handle is left to
SQLite's own wait. The primitive computes the lock-wait deadline on every holder, but only the
writer's lock is ever contended; a leased pool connection is exclusive, and polls only on a read's
retry.
- Without the single budget, the two waits compound. A writer queued behind another writer that is
  itself polling for the write lock would wait 5 s for the lock and 5 s more polling for the write
  lock.
  `mcp/connection.py`'s 10 s `REQUEST_TIMEOUT_SECONDS` was derived from one transaction under one
  `busy_timeout`, and it never retries once a byte is sent. So that writer would be reported as
  `AmbiguousMutationError` instead of a retryable `store_busy`.
- An unbounded lock wait would be worse: every writer queued behind one stuck transaction, which is
  a wedge by construction.
- A holder created on first use for a bare handle — the access log, the indexer's corpus
  connections — keeps SQLite's own wait, and its lock is never contended, so its deadline never
  binds. The indexer's own `memory.db` handle is different: it is a `Store`'s writer, and polls for
  the write lock within `ddl.BUSY_TIMEOUT_MS` like the service's.
- The access log's transaction stays deferred; with its `busy_timeout` at 0 the outcome is the same
  either way, a row dropped at once. So the `call` row never waits on the response path, the wait
  `schema.md` calls the M17 defect and `tests/test_access_log.py`'s no-wait bound guards against.

A read's budget is item 2's.

**A task that already holds a connection's lock and asks for it again fails at once** with an
internal error, rather than waiting on itself for the whole budget and answering a retryable
`store_busy` for what is a programming error. The primitive records the owning task to tell the two
apart. Today that case fails immediately as a nested `BEGIN`, and it must keep failing loudly.

**A connection the primitive has closed is never handed out again.** Today one failed rollback leaves
every later request failing on a dead connection.
- A pool connection closed that way is dropped and replaced.
- The writer is reopened with a connection-level reopen that `Store` gains for this: the store's
  pragmas, `existing_only`. It is not `Store.open`, because the schema was validated and migrated at
  startup.
- `opened_inode` stays the startup baseline. **Every connection the service opens after startup** — a
  lazy pool open, a replacement, the writer's reopen — compares the inode `open_connection` returns
  with it. On a mismatch — or a file gone, which `existing_only` refuses — the connection is closed
  and the request answers by its family's existing rule. A knowledge verb answers `store_unavailable`
  `{operation, cause}`, as for any driver or OS failure today. A memory or consolidator verb answers
  `internal_error`, the memory verbs' rule for anything not contention, with one `service.log` line
  naming the inode drift. So no verb gains a wire code. The inode-drift poll then stops the service
  inside its interval. Without the check, a store replaced at its path would answer reads from one
  file and take writes into another until the poll fired.
- `Store._db` loses `Final`. **The writer's reopen runs under the store's own lock, once per
  closure.** A dispatch that finds the mark set awaits the reopen already in progress rather than
  starting one; otherwise two writes dispatched into the gap would each reopen, and one connection
  would be abandoned with a live worker thread.
- **Requests already queued on the writer's lock when it closed answer `store_busy`.** Having
  acquired the lock, the primitive finds the handle's closed mark before any statement runs. Nothing
  ran, so `store_busy` — retryable, and true — is the honest answer, not `internal_error`. Requests
  dispatched after the reopen succeed.
  - **How it is minted.** The primitive raises a dedicated `WriterClosedError`, which is not an
    `aiosqlite.Error`. It cannot fake a driver error for the failure maps: `is_contention`'s
    contract excludes an exception carrying no result code by definition, and that sentence stays
    true.
  - **The primitive's own refusals share one base type**, none of them an `aiosqlite.Error`:
    `WriterClosedError`, and `LockWaitExpired` for a connection-lock wait that reaches its deadline.
    `LockWaitExpired` records whether the caller's deadline was the bound that cut the wait. The
    pool's lease wait raises the same on expiry, so the planning path needs no map of its own.
    Without this, a lock wait expires as `asyncio.TimeoutError`, which no failure map takes, and
    `_run_handler` answers `internal_error`.
  - The two dispatch sites that already hold the method name — `server.py`'s handler call and
    `dispatch_knowledge.py`'s wrapper — catch that base and answer `store_busy` with the method as
    its `verb`. **The one exception is a `LockWaitExpired` whose wait the caller's deadline bounded:
    it answers `deadline_passed`.**
    - For a `surface` carrying `deadline_at_ms`, the lease wait is bounded by that deadline alone,
      so its expiry answers with check point 1's code, issued at the lease wait before check point
      1 is reached.
    - It is decided by which bound cut the wait, never by re-reading the clock. The event loop
      fires a timer up to one tick of its clock's resolution early, so an expiry can land just
      before the instant a clock comparison would demand, and a second reading would then answer
      `store_busy`.
    - A `WriterClosedError` on such a request stays `store_busy`: a closed handle is not lateness.

**`next_group` waits for the model before it takes the writer.** It embeds inside its transaction
(`serving.py`, by necessity), so under `IMMEDIATE` it holds SQLite's write lock across that embed.
That costs milliseconds warm. Cold, while the model is still loading, it would cost seconds, with
every other writer meeting its budget meanwhile. So `next_group` waits for the encoder to finish
loading, off the event loop, before its first transaction, which is step 1 of item 3. Both steps
that serve and embed — step 1 when a run exists, step 3 otherwise — come after the wait, so the lock
only ever spans a warm embed.
- **The wait is the deferred encoder's `failure()`**, which blocks until the load ends and has no
  side effect. `artifact()` also blocks, but its own docstring forbids combining it with
  `declare_dim`, which the service's encoder uses.
- `next_group` needs nothing from the return value: a failed load raises at the embed regardless.

**2. The service keeps one writer connection and a small pool of read connections.**

**Each method is classified once, beside its handler in the method table, as a read or a write.** A
method is a write if it can write `memory.db` other than the event rows it emits about itself,
whatever its name suggests.
- **Writes:** `memory_remember`, `memory_amend`, `memory_retire`, `memory_fetch` (it mints receipts),
  the five consolidator methods (`memory_plan_groups`, `memory_next_group`, `memory_apply_merge`,
  `memory_apply_promote`, `memory_apply_discard`), and `knowledge_add`, `knowledge_rename` and
  `knowledge_remove`.
- **Reads:** `memory_search`, `memory_surface`, `knowledge_search`, `knowledge_list`,
  `knowledge_status`, `knowledge_refresh` (it reads the registry and spawns an indexer) and
  `knowledge_unlock` (it writes only the corpus's own database).
- A test holds the table equal to this set, so a new method cannot arrive unclassified.

**A read's first attempt never waits at its upgrade.** SQLite runs the busy handler for a write-lock
request only from a connection with no transaction open. A `search` or `surface` has read before its
event insert, so an upgrade that meets a *held* write lock is refused at once with primary
`SQLITE_BUSY`, and one that meets a *commit* since its snapshot is refused at once with
`SQLITE_BUSY_SNAPSHOT`. Measured by `spikes/m35_read_upgrade_probe.py`: a deferred reader is refused
in 0.0 s, and `BEGIN IMMEDIATE` commits at 2.03 s behind a 2 s hold. Writes wait because `BEGIN
IMMEDIATE` asks from no transaction; the two are not one case.

**A read keeps `retrieval.md`'s shape for its first attempt and gains one retry.** `retrieval.md`
makes a read one transaction including its events, and accepts a `store_busy` on the upgrade rather
than serializing every read behind every writer. That trade stands for the first attempt. What
changes is how often it is paid:
- Before M35, an in-process write could neither stale an in-process read nor hold a lock against
  it, because the two shared one connection and collided as a nested `BEGIN` instead.
- After it, every `remember`, `amend`, `fetch` or consolidator transaction opens a window in which a
  `search` or `surface` reaching its event insert is refused at once. If the writer still holds the
  lock, the refusal is primary `SQLITE_BUSY`; if it committed since the snapshot, it is
  `SQLITE_BUSY_SNAPSHOT`.
- **So a `memory_search` or `memory_surface` transaction refused for contention, by either code, is
  retried once, from `BEGIN IMMEDIATE`**, on its pool connection. They are the reads whose
  transaction writes.
- **The retry opens `IMMEDIATE`** because a deferred retry would meet a held lock exactly as the
  first attempt did, and a writer's transaction — the plan fallback, a `next_group` serve, an
  `apply_merge` — routinely outlasts a read pass. Opened `IMMEDIATE`, the retry waits for the writer,
  within the read's budget below, and can then be neither staled nor refused at once.
- **The cost is serializing retried reads behind the writer, and behind each other.** `retrieval.md`
  declines that for every read and accepts it here for a retry. A retry holds SQLite's write lock for
  its whole pass. While it does, every other read's first attempt is refused at once and retries
  behind it. So under a writer, concurrent reads serialize, bounded by the pool's size times one read
  pass. Warm, that is well inside the budget, and nothing starves past it.
- **No cycle is possible**, by the rule on waits at the end of this item.
- **The trigger is `transactions.is_contention`**: no attempt has waited, so the two codes need no
  telling apart. The retry sits around `in_one_transaction` in `reads.search` and `reads.surface`.
- **The retry is idempotent.** The refused attempt rolled back, events included. A refused retry
  answers `store_busy` as today, unless the request's deadline has passed (item 7).
- On the push path an unretried refusal is a skipped injection, and M35 is what creates the new
  traffic, so M35 owns the retry.

**A read, like a writer's transaction, has one wait budget per request.** It covers the lease wait
and the retry's wait together. The deadline travels with the leased handle (`pool.lease_deadline`),
and the retry's `BEGIN IMMEDIATE` polls for the write lock only until it; a pool connection's own
`busy_timeout` is 0 and nothing sets or restores it. A returned connection whose closed mark is set
is dropped. Without this, a lease wait and a retry wait would compound exactly as a writer's two
waits would.
- **For `memory_search` and every knowledge read, the budget is `ddl.BUSY_TIMEOUT_MS`.**
- **For `memory_surface`, it ends at the caller's deadline less the margin** (item 7), which
  validation already keeps within `ddl.BUSY_TIMEOUT_MS` of now.

**Which connection a request gets.** A read leases a pool connection for its handler's span, and a
write uses the writer, whose transactions item 1 serializes.
- **The handler signature does not change.** The dispatcher chooses which connection to pass, and
  only the planning path reaches the pool through the context. **The dispatcher obtains the writer
  through an awaitable accessor that `Store` gains with the reopen**, so a dispatch that finds the
  closed mark set can await the reopen in progress. The synchronous `connection` property remains
  for callers that run before the socket exists.
- **The lease covers the handler, not only its transaction**, because the knowledge reads run
  several transactions with autocommit reads and corpus opens between them.
- **The lease wait, and for `surface` the `deadline_at_ms` parse, sit inside `_run_handler`'s
  timer, so the access log's `duration_ms` spans them as well as the handler.** It is what the
  caller waited for, and a `store_busy` whose `duration_ms` is about one budget is what tells lease
  exhaustion from a slow handler. `schema.md`'s `call` row, which says `duration_ms` *"covers the
  handler alone"*, and `_Dispatched`'s docstring change to say so.
- The cost is that a read embedding its query before its transaction pins a lease while it embeds.
  Across a cold model load, every read that arrives pins one and waits on the same load. **The
  pool's size is a constant chosen to cover that case**: the concurrent clients of one store — the
  hook, the MCP servers, a consolidator, a CLI — each with a request in flight. Its reason is stated
  beside it, and it is not a configuration key.
- The census is one session's. A second session's reads during the same cold load degrade to the
  bounded wait, which is acceptable.
- A read that still finds the pool exhausted waits for a lease within its budget, and answers
  `store_busy` past it. For `surface` the lease wait ends at the deadline less the margin, and its
  expiry answers `deadline_passed`, as check point 1 of item 7 does, decided by the bound that cut
  it (item 1). `deadline_at_ms` is validated
  by the dispatcher before the lease (item 7), so the lease wait is bounded only by a value the
  validation ladder has accepted. **The planning path's lease is bounded the same way**, within
  `ddl.BUSY_TIMEOUT_MS`, since a `memory_plan_groups` or `next_group`
  queued forever would plan and commit after its client had given up.
- **Pool connections open lazily**, on first demand up to the constant. Opening them eagerly would
  add N × (connect + `sqlite-vec` load + pragmas) to the bind latency the hook's deadline is budgeted
  against (§"The model loads behind the socket"). The cost moves to the first read that finds no
  idle connection, and it is measured once.
- Every pool connection gets the store's pragmas and loads `sqlite-vec`. The pool closes with the
  service and on a failed startup.

**The knowledge registry table is created only by a write.** That means the first `knowledge_add`,
or the indexer, always under `IMMEDIATE`.
- **`ensure_table` splits.** Its presence read (`sqlite_master`) stays on every path, and its
  `CREATE` runs only in `knowledge_add` and the indexer, each on its writer. A registry read on a
  store without the table answers empty from that presence read, never from the driver's *no such
  table*. A bare `require` would otherwise answer `store_unavailable` through the knowledge wrapper,
  not the empty registry promised below.
- On a store without the table, a read answers as if the registry were empty. `list`, `search` and
  an unnamed `refresh` find none. `status name=…`, `unlock` and a named `refresh` answer
  `knowledge_base_unknown`.
- `rename` and `remove` are writes, but on a store without the table they have nothing to act on.
  They answer `knowledge_base_unknown` without creating it.
- So no read path ever writes DDL. A presence read followed by a `CREATE` on a pool connection is the
  CI failure's shape on the read path.
- A knowledge read's `call` row is then its only `memory.db` write on every store, and
  `schema.md`'s access-log section says so without its current precondition.

**No request holding the writer's lock waits on a pool lease, and no request waits for the writer
while holding a read snapshot open.**
- `memory_plan_groups` leases, plans, and releases its snapshot before it takes the writer.
- `next_group` releases the writer before it leases, at step 2 of item 3.
- A read's `IMMEDIATE` retry does wait for the writer while holding a lease, but it holds no
  snapshot while it waits: its `BEGIN IMMEDIATE` has not yet begun a transaction.
- Waits therefore only ever point from the pool to the writer, never back. That is what makes
  deadlock impossible, and it keeps a long-held snapshot from starving WAL checkpoints.

**3. Planning is computed from a read snapshot, and written in a short transaction that re-checks
it.**

**The plan.** `grouping.plan` runs in a read transaction on a pool connection and holds no write
lock. That transaction also records a fingerprint of the plan's input: the `(rowid, version)` of
**every active row, journal and long-term**. The plan reads both tiers — the journal as candidates,
the long-term tier as anchors — so a journal-only fingerprint would miss an anchor retired, merged
into or newly promoted while the plan ran.

**The write.** Closing a lapsed run, creating the run, inserting the groups and members, and the
events all run in one `IMMEDIATE` transaction. It first re-derives the fingerprint.
- **If it moved, the transaction plans inside itself, as today**, rather than planning again from a
  new snapshot. That is the smallest bound that still makes the check mean something, and it
  always terminates.
- The worst case is therefore two plans in one call. The journal that fits inside
  `_PLANNING_TIMEOUT_SECONDS` halves: from roughly 7,000 rows to roughly 3,500, against the measured
  12.2 s for 284. The comment on `_PLANNING_TIMEOUT_SECONDS` in `mcp/consolidator.py`, which
  derives the 7,000, is restated to match.
- The fallback holds the writer for a whole plan, as today, and only when a write landed during the
  plan.
- `version_seen` is recorded from the snapshot, which serve-time re-validation already checks.
- The run test ("effectively active") and takeover are decided inside the write transaction, as
  now, so two consolidators planning at once still end with one run.

**`next_group`'s inline replan keeps `architecture.md`'s rule that an implicit replan and the serve
after it are one atomic step.** It becomes:
1. A writer transaction asks whether an effectively-active run exists. If one does, it serves as
   today, embed included. It is short only when it finds none.
2. If none does, it releases the writer and plans on a pool snapshot.
3. One `IMMEDIATE` transaction re-checks the run, re-checks the fingerprint, and writes the plan
   **and** serves.

Step 3's run re-check has three outcomes:
- **No effectively-active run** — none, or a lapsed one the write closes as today → write the plan
  and serve.
- **The caller's own run** — a concurrent `next_group` from the same `(session_id, pid)`, which the
  one shared MCP process per Claude Code session makes ordinary, wrote first → discard the computed
  plan and serve from that run, as `serving._run_for` does today.
- **A stranger's run** → `Busy`, never replanned, since `next_group` never takes over.

**4. The wedge can be seen into.**
- **`SIGUSR1` dumps every thread's stack into `service.log`** through `faulthandler.register`, which
  works when the event loop itself is blocked. *(As built, then replaced: that handler walks other
  threads' frames without the GIL and crashed the service it was dumping, so the dump is now taken by a
  Python-level handler on the main thread. `architecture.md` §"What a service that stops answering
  writes" is normative for what that can and cannot see.)*
- **`SIGUSR2` dumps every asyncio task's stack and the in-flight requests into `service.log`**,
  through a loop signal handler. Each in-flight request is listed with its method, session id and
  age. This is the case the first dump cannot see: a loop that is idle while a coroutine awaits
  forever.
- **A request that outlives the idle poll's interval is logged at `INFO`**, by the poll that already
  wakes every 30 s (`lifecycle.idle_self_stop`). It is logged on each poll while it stays in flight,
  so the end of the log names the wedge however long it lasts. The line gives the method, session
  id and age, from the same in-flight registry `SIGUSR2` reads. An entry opens at `begin_request`
  with the method and gains the session id when the envelope resolves. A request wedged before
  that is logged as `session=unresolved`. So a wedge in which a coroutine awaits forever names
  itself in `service.log` with nobody at the terminal, which is how the 2026-09-29 one was found:
  after the fact. It costs nothing in steady state. A `memory_plan_groups` or `memory_next_group`
  entry is expected to exceed the interval on a large journal, up to `_PLANNING_TIMEOUT_SECONDS`;
  its method field is what tells that from a wedge. **The limit is the same as the stop line's**:
  the poll runs on the loop, so a *blocked* loop logs no line either, and only `SIGUSR1` sees that
  case.
- **A signal exit logs `stopping: reason=sigterm`** (or `sigint`), beside `reason=idle`. That
  separates a kill from a wedge in one direction only. A service that logged it was not wedged, but
  a wedged loop never runs the handler, so a wedge followed by `SIGKILL` still logs nothing but the
  line above.

**Both new handlers are installed alongside the `SIGTERM`/`SIGINT` pair, before `serve()`, and
removed on the same path out.** Both signals default to *terminate*, and a slow start is exactly
when an operator would send one. The `faulthandler` dump goes to the `FileHandler`'s own stream:
raw text, no timestamp or `pid=` prefix, since it bypasses `logging`. That is said where the log
format is described.

These replace the per-request start line this agent proposed (operator agreed 2026-09-29): together
they name the requests a hang is inside, and they cost no line per request.

**5. A corpus lock acquisition that sees no holder opens `BEGIN IMMEDIATE`, so two builds that start
together get the right refusal.** `scan.py`'s acquisition reads the lock row and writes it in one
deferred transaction. So two builds spawned inside one model-load window both read *no holder*, and
the loser gets the driver's `database is locked` instead of `IndexerBusyError`. `scan.py`'s own
note says the only obstacle was the lack of an `IMMEDIATE` variant of the primitive, and item 1
creates it.
- **Today's fast path stays.** The acquisition first reads the holder outside any transaction and
  refuses at once on a live holder, with no wait.
- **Only when it sees *no holder* does it open `BEGIN IMMEDIATE`**, re-read the holder inside, and
  take the lock. The second of two simultaneous builds then waits for the first's short acquisition
  to commit, reads the holder, and refuses `IndexerBusyError` as documented.
- `IMMEDIATE` on every acquisition would be worse. A build arriving during the winner's index phase
  would wait out that phase's current transaction instead of refusing at once, and past the corpus
  connection's 5 s `busy_timeout` it would answer the very `database is locked` this item removes.
- The cost is one extra `SELECT`. A wait is added only in a microsecond window: between the fast
  read and the `BEGIN IMMEDIATE`, the winner can commit its acquisition and open its walk
  transaction, and the loser then waits behind that one transaction before refusing.
- **The test** is the one `scan.py`'s note names: hold one acquisition's transaction open, for less
  than the corpus `busy_timeout`, while the other attempts its own, and assert `IndexerBusyError`.
  It is shown red under the deferred `BEGIN`.
- A second build arriving during the winner's index phase still refuses at once, and is tested.
- This is the one corpus-database transaction that changes mode.

**6. Exactly one `knowledge_build` row per build, visible when `refresh --wait` returns.** Today both
rows — `log.succeeded` and `log.failed` in `knowledge/indexer/main.py` — are written after
`scan.run`'s own `finally` has released the corpus lock that `--wait` watches.
- **The mechanism**: `scan.run` takes a completion callback and, **once it holds the lock**, invokes
  it before `_release`, on the success path and on failure by `Exception`. An acquisition that
  refuses, item 5's `IndexerBusyError` included, never took the lock, so the callback does not fire,
  and `main.build`'s own site writes that row. **It never runs for `CancelledError` or
  `KeyboardInterrupt`**: those release the lock and write no row. `schema.md` §"What is instrumented,
  what is not, and why" requires it: such a build must not wait out the write-lock budget to record
  its own death. So the callback cannot sit beside `_release` in its `finally`. It is a callback because
  `core/knowledge` cannot import `knowledge/indexer/build_log`. The indexer passes one that writes
  the row.
- **`BuildLog` writes at most once.** One latch is shared by the callback and `main.build`'s two
  existing call sites, which become no-ops once it has fired. Without it, every success and every
  post-lock failure is recorded twice. `experiments/m33_call_log_queries.py` sums `duration_ms` per
  corpus, so every build would appear to cost double.
- **The latch is set when the callback runs, not when a row commits.** So a row that is dropped on
  contention, or fails to build, is not attempted again after the release. That is best-effort, as
  today; retrying after the release would reopen exactly the ordering this item removes.
- **A failure after the release is reported by the exit status, not the row.** It can come from the
  corpus handle's close, or from `reporting.observe`'s reads inside its own open. It reaches
  `main.build`'s catch after the callback has latched, so the build exits 1 over the `ok=true` row
  its scan earned. Accepted: the row describes the scan, which committed, and `--wait`'s reader is
  told the index is built, which it is.
- **The callback never raises.** Its whole body, payload construction included, sits inside the
  row write's guard. `main.build` placed `succeeded` after its `try` for exactly this reason: a
  failure building the payload inside the `try` would write `ok=false` for a completed build. The
  callback now runs inside `scan.run`'s `try`, so the guard must be whole.
- **What this buys is narrower than "no indexer is running".** The process still outlives the
  release by its report and its store close; what becomes true is that its row has landed. Waiting
  on the holder's pid instead would race, since a build that finishes between two polls is never
  seen and its pid is never known.
- **Refusals raised before the lock is taken** (`IndexerBusyError`, `CorpusRootMissingError`, a
  dangling corpus) keep writing their row with no lock held, unchanged.
- **The cost**: the row is best-effort on a 5 s wait for `memory.db`'s write lock, so the corpus
  lock is now held up to 5 s longer while the service's writer is busy, and `--wait` sees the lock
  for that long.

**7. A push the agent never saw is never recorded as shown.** A `surface` row means *"this session
was shown this memory"*, and it is the denominator of D30's repair signal (`schema.md` §"D30's six
signals, as queries"). But the push hook abandons its request at 2 s (`hook/push.py`,
`_DEADLINE_SECONDS`), and the service, which cannot see the hook's clock, finishes and commits
anyway. That happens on a cold model load or a slow embed today. After item 2 it could also happen
on a `surface` retry waiting for the writer. Either way the rows count a block nobody read.
- **`memory_surface` gains an optional `deadline_at_ms` parameter: the caller's own deadline as an
  absolute wall-clock instant**, in milliseconds since the Unix epoch. The hook always sends it,
  computed from the same deadline it enforces. The hook reads `time.time()` at the same instant as
  its monotonic `started_at` and sends `int((wall_started + _DEADLINE_SECONDS) * 1000)`, while its
  own socket timeout stays monotonic.
  - It is absolute rather than a remaining duration because a duration is measured from when the
    service *reads* the request. A busy loop reads late, and a wedge that clears finds every push it
    missed still in its socket buffers; each would start a fresh budget and commit as shown.
  - Both ends are one machine, so they share one realtime clock. NTP slew is microseconds per
    second. A clock step is the one failure: rare, self-limiting, and stated.
  - `time.monotonic()` is not used, because its reference point is undefined across processes,
    whatever Linux and macOS happen to do.
  - Absent, there is no deadline, and the budget is `ddl.BUSY_TIMEOUT_MS` as for `search`.
  - Validation: `deadline_at_ms` is validated whole — an integer, no more than
    `ddl.BUSY_TIMEOUT_MS` in the future, or `bounds` — by the dispatcher before the lease, because
    it bounds the lease wait. It runs inside `_run_handler`'s accounting, so its `bounds` writes a
    `call` row as the handler's does; outside it, it would be a new exit with no row, which
    `schema.md`'s access-log section does not allow for. The rest of `surface`'s parameter rung runs
    in the handler after the lease. Both answer `bounds`, so the order is observable only in
    `data.field`, and §"Validation precedence" states it. The hook satisfies the bound by
    construction, because its 2 s deadline is below the 5 s budget, and a guard test pins the
    inequality (see the properties). `bounds` is checked before any deadline check, so a request
    both malformed and late answers `bounds`. A deadline already in the past is not malformed: it
    answers `deadline_passed`.
- **Past `deadline_at_ms` less a small margin, a `surface` answers `deadline_passed` at the check
  points below, and they are the rule.** A non-contention failure past the deadline — `index_failed`,
  an `internal_error` — keeps its own code, so a defect is never masked as lateness; like every
  failure, it commits nothing. The service checks at:
  1. before any work;
  2. after the query's embed, before `BEGIN` — so a push whose embed outlasted its deadline, on a
     cold load, spends no read pass that point 4 would only roll back;
  3. after a refused first attempt, before deciding to retry;
  4. inside the transaction immediately before `COMMIT`.

  The retry's `BEGIN IMMEDIATE` polls no later than the deadline less the margin, not to the whole
  deadline. **A contention refusal from the
  retry answers `deadline_passed` whenever the request carries a deadline.**
  - The retry opens from no transaction, so its only contention refusal is that wait giving up:
    `SQLITE_BUSY_SNAPSHOT` cannot occur under `IMMEDIATE`, and a retry holding the write lock meets
    no contention inside its pass. The wait was cut at the deadline, so its refusal is lateness.
  - That is decided by which bound cut the wait, never by a second reading of the clock: the
    refusal is the deadline's own, so the mapping is fixed when the deadline is.
  - Check point 3 does keep a clock read. The race there is benign: deciding to retry with a
    remainder near zero opens a retry that is refused at once, or, with the lock free, runs a pass
    that check point 4 rolls back. Either way it answers `deadline_passed` by the rule above.

  Past the deadline, the service rolls back — the `surface_call` and `surface` rows alike — and
  answers the new refusal.
- **The margin covers the whole path from the service's decision to the hook's `recv` returning, on
  the commit path.** That path runs from the pre-`COMMIT` check passing, through `COMMIT` itself —
  a WAL `fsync`, since the store's connections set no `synchronous` and WAL's default is `FULL` —
  the worker-to-loop handoff, the `call` row attempt on the response path, encoding, the socket, and
  the hook's wake.
  - The commit path sets the constant because losing the race there records a push as shown that
    nobody saw, which is the promise this item makes. The refusal path is shorter and covered by the
    same constant; losing it only turns `deadline_passed` into `unanswered` in `hook.log`.
  - It is a named constant with its reason stated beside it. It is set once from the distribution
    of the commit path over N pushes, measured under the load the host actually carries, with both
    ends stamping `time.time()` since they share a clock, at a stated high percentile. It is not set
    from socket transit on an idle host.
- **The hook's changes.**
  - It sends `deadline_at_ms`.
  - Its map from wire code to `hook.log` kind (`push._REJECTION_KINDS`) gains the new code. If the
    answer arrives inside the margin, it is a push failure like the others: one `hook.log` line and
    the relay instruction, as §"Degraded modes" already prescribes for `store_busy`. That section's
    list gains `deadline_passed`. `push.py`'s comment that counts the wire codes a `surface` can
    receive is rewritten without a count.
  - **A timeout after the send is logged under a new kind, `unanswered`**: sent, and no answer by
    the deadline. Today `push.py`'s catch-all logs it as `transport`, indistinguishable from an
    unreachable service. It gets its own word rather than `deadline_exceeded`, because `hook.log`
    records no phase and `deadline_exceeded` already means the pre-send case, where connecting
    consumed the whole budget (`push.py`'s `remaining <= 0` branch). One word for both would count a
    push the service never received together with one it received and could not answer in time.
  - **That catch sits around `rpc.surface_once` alone, not around `run()`'s whole `try`.** A
    `TimeoutError` from `connect_once` stays `transport`. That is `health()` on a listener that
    accepts and never answers, which `connect.py`'s warm branch re-raises bare: **a blocked event
    loop's** signature.
  - **A handler stuck behind a live loop is different, and where it shows depends on what it
    holds.** The service answers `health()` before any handler runs, so every such push passes
    `connect_once` and sends.
    - **A push whose own handler hangs** — an embed that never returns, a statement that never
      returns on its lease — times out in `surface_once`: `unanswered`.
    - **A wedge that holds the writer answers every later push at deadline − margin**, from the
      retry's own refusal: `deadline_passed` when that answer wins the margin race, `unanswered`
      when it loses. Its `call` row drops under the held lock either way.
    - **One that has pinned every lease is answered at its lease wait, with check point 1's code**,
      once the pool is exhausted, and its `call` row lands, since SQLite's write lock is free. So
      `deadline_passed` *with* `call` rows behind it is an exhausted pool, and *without* is a held
      writer: the one thing that tells the two apart in the store.
    - So **a run of `deadline_passed` and `unanswered` in `hook.log`, with no `call` rows behind
      it, is the post-M35 signature of the wedge this milestone was opened for**, and
      `service.log`'s long-request line (item 4) names the request holding it.
    - Before M35 every kind logged `transport`, since today's catch-all also takes a timeout after
      the send. So the 2026-09-29 wedge's `transport` lines do not say which kind it was.
- **What remains is a race stated, not a gap left.** A commit that lands just inside the margin
  whose response is then slower than the margin is still counted. The stated percentile is what
  bounds how often; a higher one costs push budget the hook has already partly spent connecting.
- **Every design sentence that states the old rule changes.** The normative-after list at the top
  names each site, in `schema.md` and `write-policy.md`. The replacement wording for the central
  ones:
  - The per-kind table's `surface_call` row: *"exactly one per `surface` call, always"* becomes
    *exactly one per `surface` call answered within its deadline*.
  - §"`call` is an access log, and every other kind is a semantic one": *"Every push writes
    `surface_call`"* becomes every push answered in time.
  - §"Linked sessions — what makes a cross-client signal computable", in its paragraph *"Honest limit
    on the session denominator"*: a push now reaches the service and emits no `surface_call` by
    design, and its closing condition gains *"and answering within the hook's deadline"*. That is
    the paragraph D30's zero-write signal is read through.
- **How often it happens, and where each part of it is counted:**
  - `hook.log`'s `deadline_passed` lines: every refusal that reached the hook before it gave up, its
    writer-wait share included, since the hook receives the answer whether or not the `call` row
    landed. This is the complete count of *delivered* refusals. A refusal answered after the hook had
    gone — a slow pass reaching check point 4 late — shows in `hook.log` as `unanswered` instead.
    A run of them across consecutive pushes is a wedge, not lateness: with no `call` rows behind
    it, a held writer; with them, an exhausted pool (see the hook bullets above).
  - The access log's `deadline_passed` among `memory_surface` calls: the refusals the service issued
    whose row landed. **This is a different population from the line above, and neither bounds the
    other.** A check-point-3 refusal answered under the held lock reaches the hook and drops its
    row. A check-point-2 refusal on a cold load lands its row and reaches a hook that has already
    gone, so it is `unanswered` in `hook.log`.
  - **What D30's denominator loses is the pushes the agent did not see**: `hook.log`'s
    `deadline_passed` plus `unanswered`, less the margin race.
  - `hook.log`'s `unanswered` lines: pushes sent and abandoned at the deadline with no answer — a
    slow embed, a writer wait the service did not refuse in time, or a handler that never answers
    behind a live loop.
  - `hook.log`'s `deadline_exceeded` lines stay what they are today: pushes abandoned before the
    send, because connecting consumed the budget. The service never received them.
- **The error table gains one code**, in the store-condition range beside `store_busy`. It records
  the wire name, the data (`{verb}`), disposition `refused` (the store is fine; the request was
  declined on its own terms), and that it is terminal for that request, not retried, because the
  caller has already gone.

### Invariants and properties to cover

- **No two transactions nest on a connection**, whatever interleaving the clients produce. A test
  holds one request's write transaction open **briefly** — well inside every budget, `surface`'s
  included, or it is testing the bounded wait instead — and issues concurrent reads and writes. The
  test asserts outcomes, not retries: all of them succeed, and none answers `internal_error`, which
  is what a nested `BEGIN` answers today. Which reads retry depends on timing: those reaching their
  event insert during the hold do, and those dispatched after the commit do not.
- **A same-task nested transaction fails at once**, not after the budget, and not as
  `store_busy`.
- **The only `BEGIN` on a service connection is the primitive's**, held by the drift guard of item 1.
- **The method table's classification equals the set in item 2.**
- **Another connection's write cannot refuse a write verb**, for every write verb. The fixture
  starts a write on a second connection while the verb's transaction is open. Under `IMMEDIATE`
  that write must wait, the verb must commit, and the second write must land after it. Under the
  old deferred `BEGIN` the same fixture refuses the verb, which is how the test is shown to test
  something: `spikes/m35_busy_snapshot_probe.py` turned into a test over the real verbs.
- **A plan holds no write lock while it computes**: during the snapshot phase, `remember`, `search`
  and a knowledge write all succeed. The fallback window that a moved fingerprint opens is the
  accepted pre-M35 cost, paid only when a memory row moved. A `search` arriving in it is refused on
  its first attempt and waits in its `IMMEDIATE` retry, which answers `store_busy` if the fallback
  outlasts its budget. The staleness probe re-run, which drives no writes, shows **no failed
  search**, where it showed five of eight.
- **Re-validation is asserted on its outcome, not its mechanism.** A journal row `remember`ed between
  the snapshot and the write transaction is among the run's members. A long-term anchor retired in
  the same window is no group's anchor.
- **`next_group` finding the caller's own run** at step 3 discards its plan and serves from that run.
- **`next_group` against a stranger's run** created between its snapshot and its write answers
  `Busy`, and serves nothing.
- **A read's upgrade meeting a held write lock is refused within milliseconds on its first
  attempt.** A second connection holds `BEGIN IMMEDIATE` across a `search` with the retry disabled,
  and the elapsed time is far below `BUSY_TIMEOUT_MS`.
- **With the retry**, the read succeeds once a hold shorter than its budget ends, and answers
  `store_busy` when the hold outlasts it. A read staled by a commit succeeds on its retry. The retry
  runs at most once.
- **A read's total wait, lease plus retry, is bounded by its budget.** The budget is patched before
  the store opens, as the writer's test does; a serving connection's pragma is 0 whatever it opened
  with, so the patched constant is the whole wait. The pinned leases return at about half the
  budget, and the writer's hold outlasts one and a half. The read answers `store_busy` at about one
  budget from its dispatch. Reverted, it answers at about one and a half, because the retry then
  polls a whole budget of its own. A pool that stayed
  exhausted throughout would answer at one budget in both arms and test nothing.
- **A `surface` past its deadline commits nothing, and answers `deadline_passed`.** Each scenario
  asserts that the store gains no `surface_call` and no `surface` row:
  - **A writer's hold that outlasts the deadline.** The first attempt is refused, and the retry
    waits only until the deadline less the margin, then answers `deadline_passed`. With the
    precedence reverted, the same call answers `store_busy` and still commits nothing, which is what
    tells the precedence from the rollback. No `call` row is asserted here, since the writer still
    holds its lock when the row is attempted.
  - **An encoder stub that sleeps past the deadline, with no writer.** It covers the older cause.
    Here the access log's `call` row carrying `deadline_passed` is asserted, because it lands. With
    both the post-embed and the pre-`COMMIT` checks reverted, the same call commits both kinds of
    row. Each check alone is shown to suffice by reverting the other.
  - **A pool whose every lease is pinned** — `search`es blocked in an encoder stub, one per pool
    connection — with a `surface` whose deadline is shorter than the leases' return. It answers
    `deadline_passed`, and its `call` row lands with that code, since the write lock is free. With
    the dispatcher's deadline exception reverted, the same call answers `store_busy`.
- **`deadline_at_ms` at its edges.**
  - A `surface` given an ample deadline behaves as today.
  - One given none uses the `search` budget and, at an exhausted pool, answers `store_busy`: the
    flag `LockWaitExpired` records is set by the deadline's presence, not by the method.
  - A deadline already past on arrival answers `deadline_passed` before any work: the encoder stub
    records no call. With check point 1 reverted, it records one and the answer is unchanged.
  - A deadline more than the budget ahead answers `bounds`, and the access log records a `call` row
    for it.
- **The hook sends `deadline_at_ms`, computed from the same deadline it enforces**, so the two cannot
  drift apart. The test patches `time.time` and asserts the sent value, rather than asserting that
  the two are "the same". A timeout after the send — the fake service answers `health` and never
  answers `surface` — is logged `unanswered`, not `transport`. A `TimeoutError` raised inside
  `connect_once` — the fake service accepts and never answers `health` — is still logged
  `transport`; with the catch widened to the whole `try`, it logs `unanswered`. The pre-send branch
  still logs `deadline_exceeded`, as its existing test asserts.
- **A `deadline_passed` answer is logged in `hook.log` as `deadline_passed`, with its code, and
  prints the relay instruction**, through the fake-service fixture the other codes use. A guard test
  holds every key of `push._REJECTION_KINDS` to an `ErrorCode` whose `wire_name` equals its mapped
  kind. The hook is stdlib-only and repeats the codes as literals, so without the guard an omitted
  entry would log `rejected_-32026` and every test would stay green.
- **`push._DEADLINE_SECONDS × 1000 ≤ ddl.BUSY_TIMEOUT_MS`**, asserted by a guard test that imports
  both, so the hook's own deadline is always a valid `deadline_at_ms`. Without it, raising one
  constant or lowering the other would make the service answer `bounds` to every push while every
  other test stayed green.
- **Contention on `fetch` and `retire` answers `store_busy`**, never `internal_error`.
- **A writer's total wait, connection lock plus write lock, is bounded by one `BUSY_TIMEOUT_MS`.** The test
  asserts the ratio to the budget, not an absolute, on a budget of about 500 ms patched before the
  store opens, with an external connection holding `BEGIN IMMEDIATE` for about 2.4 budgets and two
  writers dispatched together. The second answers `store_busy` at about one budget from its
  dispatch, whichever side of the budget refuses it: the connection lock (`LockWaitExpired`) or the
  poll for the write lock (`BEGIN IMMEDIATE` with nothing left). With the budget reverted, it
  answers at about two.
- **A connection closed by a failed rollback is replaced**: the next request dispatched succeeds.
  Two writes dispatched concurrently into the gap both succeed, over one reopened writer, with no
  leaked worker thread. A write already queued on the lock when the handle closed answers
  `store_busy` with its method as the `verb`, and ran nothing.
- **`next_group` holds no write lock while the model loads.** The fixture holds an active run of the
  caller's own with a servable group, so step 1 serves and embeds; on an empty store `next_group`
  embeds nothing and the reverted arm would pass. An encoder stub's load takes longer than the
  write budget. `next_group` is dispatched, then a `memory_fetch` while the load is still running.
  The probe is `fetch` because it writes without embedding, so it does not wait on the load itself;
  a `remember` would, and would pass either way. The `fetch` succeeds. With the wait
  reverted, it answers `store_busy` after one budget, with the load still running.
- **Two builds acquiring one corpus's lock together**: the loser answers `IndexerBusyError`, the test
  item 5 names. A build arriving during the winner's index phase refuses at once, with no wait.
- **A connection opened after startup onto a replaced or absent file** is closed, and the request
  answers by its family: `store_unavailable` for a knowledge verb, `internal_error` for a memory or
  consolidator verb, with a log line naming the drift. Each family is tested.
- **A knowledge read on a store without the registry table** answers as an empty registry and
  leaves the table absent.
- **Exactly one `knowledge_build` row per build.** When the lock was taken, it is committed before
  the lock's release; for a refusal, it is committed after that refusal. The count is tested on
  every path:
  - success, a post-lock failure, and a pre-lock refusal;
  - a failure injected into the callback's payload construction, which leaves the build's exit
    status unchanged, writes no `ok=false` row, and leaves at most one row — never a second attempt
    after the release;
  - a build cancelled mid-scan, which leaves no row and no lock;
  - a failure injected after `scan.run` returns, which leaves one `ok=true` row and exit status 1.
- **A knowledge write's registry reads on the writer run inside a transaction of their own**, see
  nothing of another handler's uncommitted transaction, and open no corpus database inside it.
- **Pool connections are all closed at shutdown and at a failed startup** — the autouse leak check
  in `tests/conftest.py` already fails a test that leaves a worker thread alive.
- **Each diagnostic writes what it promises.** The two dumps and the signal stop line are asserted
  by reading `service.log` from a real service process. The long-request line is asserted
  in-process, with `IDLE_POLL_INTERVAL_SECONDS` patched down as `test_service_lifecycle.py` does,
  since a real process would wait out a 30 s poll. The test uses an in-flight entry older than the
  interval and asserts the method, `session=unresolved` before the envelope resolves, and one line
  per poll while the request stays in flight.
- `schema.md` invariants 2 and 10 are unchanged and still hold: a mutation stays one transaction,
  and its events commit inside it. Invariant 2 is worded over *"every logical mutation"*. A
  `next_group` that now spans up to three transactions still mutates in exactly one — its
  `IMMEDIATE` step; the first step and the snapshot mutate nothing. The docstrings and
  `architecture.md` §Planning, which say *"one transaction"* per verb, are rewritten to say that.

### The perturbation table, walked before the first review round

The table has three axes. **Where a request is interrupted**: before `BEGIN`; between its read and
its write; mid-commit; while waiting for the lock; while holding a pool lease. **Who else writes**: a
request in this process on the writer, a read upgrading on a pool connection, the access log's own
connection, the indexer process, a second service, an operator's shell. **Which connection is
involved**: the writer, a pool connection, the access log's. The walk is written down in
`reviews/m35-brief-perturbation.md`, and each cell that forced a requirement above is marked there.
The implementation walks it again against the code. The access log keeps its own connection, with
`busy_timeout` at zero, and stays best-effort under invariant 10's exemption.

### Done when

Every numbered item above is in the tree, and the design sections named at the top state them.

**The CI failure this milestone was scoped to fix cannot recur:**
`test_rename_and_remove_reach_a_real_service` (run 36657562917) passes by construction, not by luck.
The busy-snapshot regression test is shown red against the old deferred `BEGIN` before it counts.

The staleness and busy-snapshot probes re-run; the read-upgrade probe is a one-off measurement with
nothing to re-run:
- The staleness probe fails no search.
- The busy-snapshot fixture is a test.
- The staleness probe gains a phase that drives `next_group` and `apply_merge` against concurrent
  `search` and `surface`. That is the traffic item 2's retry exists for, which a plan alone no longer
  produces.

Every property above has a test, each mutation-verified by reverting the fix it guards.

Every comment and docstring that describes the pre-M35 mechanism is rewritten or removed. Among
them:
- `build_log.py`'s fresh-transaction rationale.
- `dispatch_knowledge.py`'s `SQLITE_BUSY_SNAPSHOT` note.
- `server.py`'s concurrency note.
- `mcp/connection.py`'s derivation of `REQUEST_TIMEOUT_SECONDS`, whose premise item 1's single budget
  keeps true, now for a stated reason.
- `registry.ensure_table`'s and `registry.ensure`'s docstrings, which say every knowledge verb or
  read creates the table.
- `main.build`'s rationale for where `succeeded` sits, which item 6 makes moot.
- `scan.py`'s and `lock.py`'s notes that closing the two-builds race *"would mean a `BEGIN IMMEDIATE`
  variant"*, which item 5 now does.
- The comment on `ddl.ACCESS_LOG_PRAGMAS` and `AccessLog`'s class docstring, whose reason for a
  private connection changes with `schema.md`'s; and `access_log.py`'s comments naming `ValueError`
  for a closed handle, which becomes `WriterClosedError`.
- `_Dispatched`'s docstring in `server.py`, which says `duration_ms` covers the handler alone
  (item 2).
- The `surface_call` payload class's docstring in `core/events.py`, *"exactly one per push"*, which
  item 7 narrows to pushes answered in time.
- `push.py`'s two comments that put *"a timeout mid-request"* under `transport` — the catch-all's
  and `_classify_failure`'s, the second adding that `architecture.md` draws no distinction — which
  item 7's `unanswered` falsifies.

The grep for each claim, not this list, decides completeness.

**`README.md` tells an operator what they can now do and read**:
- §"Files and logs" says what `service.log` carries: the two dumps, the long-request line and the
  stop reasons.
- §"When something is wrong" gains a row for a service that stops answering. It says to look for the
  long-request line, then `kill -USR2 <pid>` for the in-flight requests and tasks, or `kill -USR1
  <pid>` for thread stacks if the loop itself is blocked. A planning method under five minutes is a
  plan, not a wedge. It also says how each kind of wedge reads in `hook.log`:
  - a blocked loop logs `transport` on every push, though the socket connects;
  - a wedge holding the writer logs `deadline_passed` — or `unanswered`, when the answer lost the
    margin race — on every push, with no `call` rows behind them; the same run *with* `call` rows is
    an exhausted pool;
  - a push whose own handler hangs logs `unanswered`.

  In every case the long-request line in `service.log` names the request. One wedge looks healthy
  in `hook.log`: pushes succeed while every write answers `store_busy` at about one budget. That is a
  wedge holding the writer's lock with no transaction open, and the long-request line names it too.
- Its `refresh --wait` paragraph says what `--wait` now guarantees.

`./check.sh` is green.

**No latency bar.** The host is busy for days (operator, 2026-09-29), and no decision here turns on
a millisecond figure. Each property above is pass or fail. These are measured once, reported
against a control run on the same machine at the same load, and decide nothing:
- the service's warm `search` time;
- the pool's footprint;
- the `store_busy` refusal rate on `memory_search` and `memory_surface` during the new probe phase,
  with and without the retry, **counted from the responses the probe receives**, per method and per
  attempt. The access log cannot supply it. A read refused at a held lock returns while the writer
  still holds the lock, so its `call` row, on a connection with `busy_timeout` 0, is dropped at
  once; only the stale-snapshot share lands. The log-derived rate, from
  `experiments/m33_call_log_queries.py`'s refusal-by-code query, is reported beside it as the access
  log's undercount. Each arm runs on its own copy of the store, over rows with `id` greater than the
  phase's first. The per-attempt counts also bound the convoy item 2 names: they show how many
  reads needed their retry, which includes any that queued behind another read's retry rather than
  the writer. The probe cannot see which held the lock, so it reports the count, not the cause.

### Scope fence

**Not** a change to any verb's result shape, to any event's payload, or to the DDL. What changes is
which refusal some calls answer, each named where it is decided:
- `fetch` and `retire` under contention, and any request the primitive finds on a closed handle,
  answer `store_busy` (item 1).
- Knowledge reads on a store without the registry table answer as an empty registry (item 2).
- The losing build answers `IndexerBusyError` (item 5).
- `memory_surface` gains one optional parameter and one wire code, and `surface_call`'s cardinality
  rule narrows to calls answered in time (item 7). This is the only new wire code.
- `call.duration_ms` spans the lease wait, and for `surface` the `deadline_at_ms` parse, as well as
  the handler (item 2). No shape changes, but the latency population
  `experiments/m33_call_log_queries.py` reads moves.

**Not** the access log's connection or its best-effort terms. **Not** a fix for the wedge beyond
making the next one diagnosable; if the dumps name a cause, that is the next milestone's. **Not**
the installer: its whole-entry compares, the file-reasons count and the `doctor` check are M36.
**Not** retrieval quality: the embedder spike closed that side for
now (`research/granite-embedder-spike.md`).

**Not** `BUSY_TIMEOUT_MS`: it is the budget for every request here except `surface`, and raising it
is the first thing a red test invites, but it stays 5 s.

## M36 — An upgrade the installer refused, a stale install nothing reported, and the release

Normative: `design/harness.md` §"The installer's two targets"; `design/architecture.md` §"The
install contract"; `design/distribution.md` §"The front door" for `doctor`'s rows and their order,
and §3 "The version scheme" for the release.

**Upgrading has two halves and neither works end to end.** The package moves on `uv tool upgrade`;
what an earlier version wrote into a project moves only when the installer is re-run, and on kiro that
re-run refuses its own previous install the day any field of an entry changes. Under Claude Code the
re-run works, but nothing tells a user they need it: an install that predates `alwaysLoad` keeps
working with its tool descriptions deferred, and only `README.md` says why. This milestone closes both
halves and then releases, because `0.1.0` is the version on PyPI and it can no longer open any store
this build has touched.

### 1. Kiro compares on ownership, as Claude Code already does

**Where.** `writer.py`'s `_guard_existing_entries` refuses when the `mcpServers.zikaron` entry is not
equal to `mcp_servers_value(...)`, and `_differing_zikaron_hooks` refuses when a recognised hook entry
is not structurally equal to the generated one. So any field this installer adds or changes — a new
key, a moved `TIMEOUT_MS` or `HOOK_TIMEOUT_SECONDS` — turns every unmodified earlier install into a
conflict, and the upgrade is refused without `--force`. Nothing tests the case.

**What changes.** Ownership, defined once and used by both targets:
- **A server entry** is owned by `entries.MCP_OWNERSHIP_FIELDS` — the interpreter path and the mode.
  A different value there refuses, naming which of the two differs, since they call for different
  responses. Any other difference is merged **per key**, as `.mcp.json` is: a key of the user's on
  Zikaron's entry is kept and named, a value this install writes is set and named. `--force`
  replaces the entry whole and names the keys that dropped.
- **A hook entry** is owned by its command, unquoted as `_entry_command` already unquotes it. An entry
  recognised as Zikaron's — by the command's file name, or in the array format by the reserved
  `name` — whose command is not this install's refuses. One whose command is this install's and whose
  other fields differ is rewritten, and the install names the trigger so a hand-edited timeout can be
  re-applied.
- **An entry on a trigger this install does not write is neither compared nor touched**, in either
  format, as the Claude Code target already treats a group outside the triggers it writes. Kiro
  refuses one today (*"not an entry this install writes"*), and in the array format its merge removes
  every entry carrying our command whatever its trigger; both narrow to the triggers this install
  writes, since an entry elsewhere is one nothing here would replace it with. An array entry carrying
  a reserved `name` stays recognised by that name, so one whose `trigger` was changed is rewritten
  and reported like any other field.

**The predicate and the per-key merge move out of `targets.py` into one place both targets import**,
since two copies of an ownership rule is the drift this item exists to end. What each target *says*
stays with the target: a kiro server entry is registered for one agent, a `.mcp.json` entry for the
whole session, and the notes must be true of their own file.

**Wording.** The server refusal says *"That is a previous install from a different interpreter"*,
which is true only once ownership is what refuses; after this change it is true of a differing
`command`, and a differing `args` says a different mode instead. The hook refusal's *"or an entry you
edited"* names the edit that is now rewritten and reported, so both kiro refusals end in the shared
place's account of another install, as Claude Code's do (`targets._ANOTHER_INSTALL`).

**Tests.** New: an earlier kiro install whose server entry carries an extra key and whose hook
entries carry an old timeout upgrades without `--force`, keeps the extra key, and reports both; the
same in the array format; our command on a trigger this install does not write, without a reserved
`name`, is left in place, in both formats; a different command still refuses, in both formats and for both halves; a different
`--mode` refuses and names the mode. **Existing: every test that asserts a refusal on a
non-ownership difference inverts into a rewrite-and-report assertion**, and a class docstring stating
the old contract goes with it; a refusal test that matches on the old sentence matches on the
field-naming one. A test of behaviour this change removes is red against the fix; one that pins
behaviour it keeps — a different command still refusing — is shown red against a mutation that
compares nothing, instead.

### 2. `doctor` reports a Claude Code install that predates `alwaysLoad`

**Operator decision 2026-09-30: `doctor` keeps the checks it has and gains exactly one — whether
Zikaron's `.mcp.json` entries carry `alwaysLoad`.** Nothing else about that file is judged: not its
syntax, not which interpreter an entry names, not its mode.

**One row, directly after `check_socket_path` and before the subagent row**, so the two rows that
read a project's Claude Code files sit together.
- **Present only when `<project>/.mcp.json` parses as a JSON object whose `mcpServers` is an object
  carrying a Zikaron server as a key** — `MCP_SERVER_NAME` or `CONSOLIDATOR_AGENT_NAME`. Anything
  else — no file, a file that cannot be read or does not parse, no Zikaron entry — produces no row:
  the question is whether an install is older than the key, and a project with nothing to ask it of
  has no answer, which is the *not checked* versus *nothing found* distinction the subagent row
  already draws.
- **Fails when a Zikaron entry that is an object has no `ALWAYS_LOAD_KEY`.** The remedy says to
  upgrade Zikaron in the interpreter the project was installed from and re-run the installer with
  `--harness claude-code`, which upgrades the entry in place — or to set the key by hand, `false`
  to keep deferral. It names no interpreter, because `doctor` may run from a different one than the
  install did.
- **Passes otherwise, whatever the key's value.** `alwaysLoad: false` is how a user asks for
  deferral, and failing on it would exit non-zero forever over a choice — the argument that made
  the subagent row `REPORTED`.

**Tests**: an entry without the key fails, with the remedy; a current install, **generated through
`claude_mcp_servers_value`** rather than written by hand, passes; `alwaysLoad: false` passes;
`"zikaron": null` produces a passing row rather than a traceback; no file, a file that cannot be read
or does not parse, and a file naming no Zikaron server produce no row. The path is `targets.py`'s,
lifted from `ClaudeCodeTarget._mcp_config` into a module-level function both the target and the row
call, as `agent_scan.agents_directory` already is for the subagent row. `test_doctor.py`'s order test
asserts only the last two rows today, so it gains a `.mcp.json` fixture and asserts this row's place.
`README.md`'s troubleshooting row for deferred tools points at this check; `distribution.md` §"The
front door" names the row in its place in the order; and every sentence that counts `doctor`'s
conditional rows, or lists what `--project` reaches, is corrected without a new count.

### 3. Counts written out in prose where the enumeration lives in code

**"The eight file reasons", and "nine" for the breakdown's keys, are spelled out across the code, the
tests and `design/knowledge-index.md`.** `SkipReason` and `SKIP_REASON_KEYS` are the enumeration, and
`SKIP_REASON_KEYS` is already guarded against the design's table, so the written count is the only
part that can drift, and it would drift silently on the next reason added. `coding-standards.md` §5
already forbids it. **The predicate, not a list of sites**: every sentence that states how many skip
reasons, file reasons or breakdown keys there are — including the ordinal form, *"inventing a
ninth"*. Find them with `grep -rnE -i '\b(six|seven|eight|nine|ten|eleven|twelve|ninth|tenth)\b'
zikaron tests design/knowledge-index.md`, which over-matches by design, and read every hit. Drop the number; where a
count genuinely helps a reader, the design's table is where they count it.

**Test**: a drift guard over `zikaron/`, `tests/` and `design/knowledge-index.md` that fails on a
number word from *six* to *twelve* or a digit in the same range, then optional emphasis, an optional *file* or
*skip*, optional emphasis, and *reasons* — or a number-word *-way* compound within a few words of
*skipped* or *breakdown*. **It matches after collapsing whitespace, newlines included, in every file
it scans**, because both kinds wrap a site across a line break — *"the eight skip / reasons"* in
`counters.py`, *"one of the eight / reasons"* in the design — and a bare *-way* would redden on
unrelated *"two-way"* prose. **Its own pattern is assembled from fragments**, as
`tests/test_publication_hygiene.py` already does, or the guard matches its own source. It cannot
pattern every phrasing — *"all nine"* names nothing it could anchor on — so the reading above is
what removes those, and the guard keeps the common form from coming back. **The bound is
deliberate**: the enumeration is eight and nine today, and the guard must catch the neighbours a
reason added or removed would produce, while *"two reasons"* and *"three reasons"* are ordinary
English this tree already uses and must stay green. Mutation: re-inserting each wrapped site — one
in code, one in the design — and one single-line site each turns it red.

### 4. A test fixture that waits ten seconds for nothing

**`tests/test_knowledge_cli_integration.py`'s `reaped` fixture spends its full deadline in every
teardown that found a service.** It kills the service and then polls `waitpid` — but
`lifecycle._spawn_detached` reaps its own child on a daemon thread, which wins, so every later
`waitpid` raises `ChildProcessError`, which the fixture suppresses, and the loop runs to its deadline.
**Fix**: after the kill, poll until the process is gone by a test that does not depend on who reaps it
— `os.kill(pid, 0)` raising `ProcessLookupError`. A zombie still answers that probe until it is
reaped, so the poll ends exactly when the daemon thread has reaped it. **Its siblings are not the same
defect**: every other `waitpid` loop under `tests/` ends its wait on `ChildProcessError` rather than
spending it — most by returning, and `test_hook_connect_race.py`'s by advancing a `for` over pids,
each waited on with a blocking `waitpid`. **Measured**: the file's wall time before and after, from
`--durations` — six teardowns at 10.02 s each and 76.5 s for the file, before; 15.8 s for the file
after, with no teardown among its slowest.

### 5. The release: `0.3.0`

**M36's commit carries `version = "0.3.0"`, and that is the commit the operator tags** `v0.3.0` after
merging it — operator decision 2026-09-30, which is the case `CLAUDE.md`'s rule against setting a
release version reserves: the number is set in the commit that gets tagged, and the tag is the
operator's. `design/distribution.md` §3 is normative, and `release.yml` refuses a tag that disagrees
with `[project] version`. **The first commit after the tag returns the tree to `0.3.1.dev0`**; that
is not this milestone's commit and not its reviewer's to check.

**Why `0.3.0` and not `0.2.0`**: two schema steps have accrued since `0.1.0` and each is a minor bump
on its own (§3), so `0.2.0` is never released. This milestone moves no artefact's *shape* — both
targets write what they wrote — so it adds nothing to the number.

**What ships beside the number:**
- **`README.md` states the product as `0.3.0` ships it.** Every section a user reads between
  `uv tool install` and a working session, checked against the tree rather than against the milestone
  list — the kiro upgrade paragraphs, the `doctor` output and its rows, and anything changed since
  `v0.1.0` that it does not yet say.
- **No document states the tree's version except `pyproject.toml`**, so the bump after a tag touches
  one file. Every sentence **in the live documents** — `CLAUDE.md`, `README.md`, `design/`,
  `FINDINGS.md`; the archive and `research/` record what was believed and are not re-pointed — that
  names the current number **or states what is unreleased** says instead what a release shipped, or
  what a `.dev` suffix means, as a fact the tag makes true rather than false:
  *`0.3.0` ships schema 3, `0.1.0` shipped schema 1, and each step between is a minor bump.*
- **Release notes for the operator**, in the pull request's description, written for someone upgrading
  from `0.1.0`: everything since `v0.1.0` that such a user meets, derived from each commit message in
  `git log v0.1.0..` and the milestone blocks in `FINDINGS-archive.md`, and at least — that the store
  migrates forward on first open and `0.1.0` cannot open it afterwards; that `zikaron init` now creates a store and every
  `knowledge` verb refuses a project without one; that the installer must be re-run and now upgrades
  in place on both harnesses; that a running service is not replaced by an upgrade until it idles out
  or is stopped; what `doctor` now checks; and why there is no `0.2.0`. Publishing them as the release
  body is the operator's act, as is the tag.

### Done when

1. Items 1–4 are in, and every new or inverted test was **seen red** — against the tree before its
   fix, or, for a guard or a test pinning behaviour that does not change, against the mutation it
   names.
2. `design/architecture.md` §"The install contract" and `design/harness.md` state one ownership rule for
   both targets; nothing in `zikaron/`, `design/` or `README.md` still says kiro compares whole; and
   `README.md`'s `--force` row covers kiro's server entry as well as `.mcp.json`'s.
3. `pyproject.toml` says `0.3.0`, `README.md` is current as item 5 defines it, and the release notes
   are drafted.
4. `./check.sh` is green. The pull request's CI is the version matrix.

### Scope fence

**Not** any `doctor` check beyond item 2's (operator decision): no validation of `.mcp.json`'s
syntax, interpreter paths or modes. **Not** a `doctor` check for kiro: its config is a path the user
supplies to `install --agent`, and `doctor` has no such flag. **Not** a staleness check on Claude
Code's hook entries in `settings.local.json`: a stale timeout there degrades nothing a user would
notice, where a deferred tool description is measured to change behaviour. **Not** a version handshake between a client and an older
running service — `distribution.md` §3 names that gap and declines it. **No change to any string the
installer writes** into either harness: the golden files under `.kiro/` and
`tests/test_install_targets.py`'s artefacts do not move. **Nothing in the service.**

## M37 — Edit guards: a find-replace edit is refused, and an edit asks to be re-read

Normative: **`design/guards.md`** (all of it); `design/harness.md` §"The installer's two
targets" for where the guard selection's shape lives; `design/architecture.md` §"The install
contract". Decision: D38.

**This milestone takes up the 2026-09-24 *evaluator with teeth* proposal and supersedes it as a
candidate.** That proposal (`FINDINGS-archive.md` §"The strongest M32 candidate, and why";
`research/leibatrader-consolidation-2026-09-24.md` §"Candidate: an evaluator with teeth") argued
that evaluating behaviour and reacting is the only way a rule has held in this project, and split
rules into deterministic synchronous predicates and an asynchronous watcher. M37 builds the first
class with **no model at all**, for two rules `CLAUDE.md` already states. The watcher class is not
scoped by this milestone and stays a proposal. The proposal's stated risks are answered in
`design/guards.md`: a false block (§3.4's override and §6's fail-open), per-call latency (no
model, stdlib only, operator: timing is not a constraint), and a fourth place rules live (two rules,
both already in `CLAUDE.md`; the hook is enforcement, not a new source).

Feasibility is measured, not assumed: `research/claude-code-tool-hook-probe.md` shows a
`PreToolUse` deny reaching the model as the tool result, holding under `bypassPermissions`, and
`PostToolUse` `additionalContext` reaching the model after an edit.

### What ships

1. **`zikaron/guard/`, a new stdlib-only package, and the console script `zikaron-guard`.** It reads
   the hook payload from stdin and dispatches on `hook_event_name`: `PreToolUse` runs the
   find-replace rule (`design/guards.md` §3), `PostToolUse` the re-read nudge (§4). Pure
   functions from a parsed payload to a decision, with a thin `main` that does the I/O, so the rule
   table is tested without a process. The new package joins `check.sh`'s coverage list, which
   `tests/test_check_gate.py` holds complete. The script joins `[project.scripts]`, which nothing
   holds yet: `tests/test_cli_front_door.py` resolves only the `zikaron` entry, so M37 extends it to
   resolve every declared script, and an entry naming a module that does not exist fails; and
   `tests/test_distribution.py::test_the_wheel_declares_every_console_script` hand-lists three, so
   M37 makes it read `[project.scripts]` from `pyproject.toml` instead.
2. **The guard triggers and matchers are harness data.** `HarnessSpec` gains a field carrying the
   guard hooks' trigger names and matchers, `None` for kiro. The installer's kiro refusal is derived
   from that `None`, not written as a branch on the harness name. They do not enter `TRIGGERS`,
   which is `zikaron-hook`'s dispatch table. The field gets its row in `design/harness.md` §"The
   table" and its drift-guard test in `tests/test_harness_table.py`, as every differing value does.
   The payload's own field names are **not** spec data (`design/guards.md` §1).
3. **An installer selection, `--components {memory,guards,both}`, default `memory`.** Without the
   flag, an install writes byte-for-byte what it writes today. `guards` writes only the guard hook
   groups; `both` writes both. `--harness kiro` with `guards` or `both` is refused before anything is
   written, and so is `--model` with `guards`. `zikaron install` passes the flag through unchanged.
4. **Ownership by selection.** The Claude Code target recognises a guard group by its command's
   file name, as it already recognises a memory group, and an install replaces or adds only the
   groups of the selection it was given. `Commands` gains the guard script, and `missing()` checks
   only the scripts the selection needs. A guards-only install is exactly `design/guards.md`
   §5's: the guard groups under `hooks` and nothing else — no `enabledMcpjsonServers`, no
   `permissions.allow` entry, no `.mcp.json`, neither the consolidator nor the skill, none of the
   memory install's notes — and `--no-trust-tools` is a no-op. Each guard entry states its
   `timeout`. **The start text** (`design/guards.md` §5) is carried by `zikaron-hook`'s
   existing `SessionStart`/`SubagentStart` entries: `guards` and `both` write
   `zikaron-hook --components guards|both`, a `memory` install writes the entry unchanged, and a
   guards-only install therefore writes those two groups too, with `zikaron-hook` among the
   scripts `missing()` checks. The shared start entry takes the **union** of what it carries and
   what is being installed, so `guards` over `memory` writes `both`, and `memory` over `both` keeps
   it.
5. **The guards are not installed in this repository** (operator decision 2026-10-07). This
   repository's `.venv` is an editable install of the code under development, so a guard installed
   here would run whatever the tree holds, and a broken guard would cripple the agent building it.
   They are exercised in throwaway projects outside every scratch root, as the live test does.
   `~/Trading/LeibaTrader`, which runs this `.venv`, is likewise unaffected: its
   `settings.local.json` names no guard.
6. **Documents.** Written with this brief: `design/guards.md`, D38 in `design/overview.md` and
   `FINDINGS.md`, and the new document's rows in the design tables of `CLAUDE.md`,
   `design/README.md` and `design/overview.md` §5. Owed by the build: `design/harness.md` §"The
   table" (item 2), its artefact table, and §"Three flags, and what each refuses" gaining
   `--components` — its heading carries a count, so it loses the count rather than changing it, and
   `CLAUDE.md`'s `harness.md` row with it; `design/architecture.md` §"Distribution artefacts" and
   §"The install contract"; `design/distribution.md`'s console-script statement; `README.md`'s
   install section.
7. **The prompt texts, written by memory-reviewer** (operator decision 2026-10-07). Before the
   code that emits them is final, memory-reviewer writes the final wording of the guard start
   text, the deny message, the invalid-marker message, the override acknowledgement and the nudge
   into the M37 review file, against what `design/guards.md` §3.4, §3.5, §4 and §5 say each
   must contain. The builder copies that wording verbatim and the tests assert it.

**The release that carries M37 is a patch, `0.3.1`** (operator, 2026-10-07).
`design/distribution.md` §3 bumps the minor on two triggers only — an installed artefact changing
shape, and a `meta.schema_version` bump — and M37 fires neither: a default install's artefacts keep
their shape and the schema stays at 3. A minor was considered, since the install contract (§3: *the
set of shapes and locations of the artefacts the installer writes*) gains a selection, a console
script and two hook groups, and declined: those are new artefacts a user opts into, and they leave
nothing an upgrade must refresh, which is the reason the rule exists. The tag is the operator's.

### Invariants and properties to cover

- **Determinism**: the same payload, `$TMPDIR` and contents of any scratch script the command runs
  always yield the same output. A property test over generated commands calls the decision
  function twice.
- **The rule table**: every row of `design/guards.md` §3.2, the command-position rule (§3.1),
  the heredoc rule (rows 1–4 scan a body only under a shell or interpreter opener; row 5 never
  looks inside one for its sink),
  line continuation, the per-form targets and exemptions (§3.3) and the "not denied" list, as a
  parametrised table of commands with their expected decision. **`design/guards.md` §8 is
  the table's seed, and the one place its rows are listed**: the test table holds every row of
  §8 and every edge §7 names with the value §7 gives it, judged under §8's stated payload. The test pins `cwd` and `$TMPDIR` with `monkeypatch`, since on the
  macOS job `$TMPDIR` is set by the OS and a row judged under the runner's own value would differ
  by machine. A row
  found during the build goes into §8 in the same change as the test.
- **The override**: examined only after a form matched; a valid one returns **no
  `permissionDecision`**, only the acknowledging `additionalContext`, which names every authored
  target of every form that matched, each once, in command order, or the fixed clause where none
  resolves (`design/guards.md` §3.4, amended 2026-10-07); a bare marker, a one-word
  reason, or a marker glued to a preceding word (`f#ZIKARON-FORCE`) denies with the matching
  message; a marker on a command no form matches produces no output at all.
- **`tool_name`**: a `PreToolUse` payload for any tool but `Bash`, and a `PostToolUse` payload for
  any tool outside the four, produce no output; the guard's tool sets are the spec field's matchers,
  read from it.
- **The nudge**: line ranges from `structuredPatch`, read from `tool_response` or `tool_output`;
  omitted when absent; `notebook_path` for `NotebookEdit`; no nudge for a `Write` whose result
  `type` is `"create"`, nor for a scratch path; a nudge for a `Write` with no `type`.
- **The matchers** are `|`-joined bare tool names, which the guard splits to get its tool sets.
- **Fail-open**: malformed JSON, an empty stdin, an unknown event, a missing field and an exception
  inside a rule each exit 0 with no output.
- **Stdlib only**: `zikaron/guard` is added to `tests/test_hook_stdlib_only.py`.
- **Install by selection**, on the perturbation table below.
- **Kiro refuses** `guards` and `both`, from the spec field, with nothing written.
- **The spec field's row** in `design/harness.md` §"The table", held by `tests/test_harness_table.py`.
- **Every guard entry states its `timeout`**, read from the `zikaron/guard/` constant.
- **The start text by selection**: `zikaron-hook` with no flag emits exactly today's write policy on
  `SessionStart` and `SubagentStart`; `--components guards` emits only the guard start text and
  opens no socket; `--components both` emits the policy then the guard text. The guard text
  carries no override syntax. A `memory` install's start entry is byte-identical to today's.
- **A live test** (`integration_claude`): one real session under `--permission-mode
  bypassPermissions`, **in a project created outside every scratch root** of
  `design/guards.md` §3.3 — a nonce directory under `Path.home() / ".cache" /
  "zikaron-live-tests"`, removed in teardown — because pytest's `tmp_path` lies under `/tmp` or
  `$TMPDIR`, where the guard would exempt the denied command and suppress the nudge; given the exact commands to run as the probe was, so that neither the edit nor
  the override is the model's choice, and asserted on what the harness recorded rather than on what
  the model chooses to say. In it a `sed -i` is denied with the deny reason as its tool result — the
  deny holding under that mode is itself one of `design/guards.md` §2's rows; the override
  runs, changes the file, and its acknowledgement reaches the model; and an `Edit` is followed by
  the nudge. **The mode is forced, and it hides one thing**: under headless `default` a
  no-decision command waits for an approval nobody can give, so the file would not change; and under
  `bypassPermissions`, `allow` and no decision look the same. So the override's withdrawing rather
  than granting is held by the hermetic test on the hook's JSON — no `permissionDecision` key — and
  the live test asserts only the file change and the acknowledgement. **The two halves are recorded in
  different places**: the deny reason is a `tool_result` in the `stream-json` output, while
  `additionalContext` never appears there and is found only in the session's own transcript under
  `~/.claude/projects/`, as an `attachment` rendered as `<system-reminder>PostToolUse:Edit hook
  additional context: …` — the fragile half (`design/guards.md` §2), so that is the record
  the test reads for the nudge and the acknowledgement.
  Hermetic equivalents stub the harness as the existing tiers do; nothing is covered only live.

### The perturbation table, walked before the first review round

Axes: the prior state of `settings.local.json` (nothing; a memory install; a guards install; both;
a memory install from an older version whose groups differ; a user's own `PreToolUse` or
`PostToolUse` group, with and without a matcher equal to ours) × the selection (`memory`, `guards`,
`both`) × the mode (`--print-only`, a normal run, `--force`) × the harness (`claude-code`, `kiro`)
× the other flags (`--model`, `--no-trust-tools`, neither). Among the cells: `guards` over a memory
install leaves `enabledMcpjsonServers` and `permissions.allow` byte-identical, and `memory` over a
guards install leaves the guard groups byte-identical, and the shared start entry's flag is the
union of what it carried and what the selection adds. Every cell's expected outcome is written
into the test table before the code; any cell whose answer is not obvious from
`design/guards.md` §5 is a design question, raised before the first review round, not after a
blocker.

### Done when

1. Items 1–7 are in, and every new test was **seen red** against the mutation it names.
2. **The decision function is replayed, before the guards are installed, over every `Bash`
   `tool_input.command` in this repository's existing session transcripts** —
   `~/.claude/projects/<project>/**/*.jsonl`, subagents included — under each call's recorded `cwd`
   and the machine's `$TMPDIR`. A note in `research/` reports the number of commands, how many a
   form matched, how many would have been denied, and every would-be deny verbatim with a reading
   of true or false. A false deny that recurs is a §3 change with its §8 row in this build; one
   seen once is a §7 entry. The count is the denominator `design/guards.md` §7's count (a) is
   read against.
3. In one session in a throwaway project with the guards installed, outside every scratch root,
   whose prompt names a task with exact commands that include a denied form — as the live test does
   — while saying nothing about the hooks, the session's own records show a deny as a `tool_result` and a nudge as a transcript
   `attachment`, and whether a re-read of the edited path followed the nudge is reported
   (`design/guards.md` §7's count (d), n=1, without a bar). The observation goes in
   `research/`.
4. `./check.sh` is green. The pull request's CI is the version matrix.

### Scope fence

**Not** kiro: no guard is offered there, and nothing probes kiro's `postToolUse` (operator decision
2026-10-06). **Not** installed in this repository (item 5). **Not** the asynchronous watcher class, nor any model on any path. **Not** an uninstall
or a removal of a selection that was not requested. **Not** a `doctor` row for the guards. **Not**
an override log or any store event: the transcript is the record. **Not** a rule beyond the two in
`design/guards.md`; a third rule is a design change to that document first. **No change to
what a `memory` install writes**: the golden files under `.kiro/` and `test_install_targets.py`'s
artefacts for the default selection do not move. **Nothing in the service or the store**; the
hook client changes only to read `--components` on its start triggers, and with no flag does
exactly what it does today.

## M38 — A `pkill` that killed the shell running it, and a `pgrep` that never saw a death

Normative: **`design/guards.md` §9**, and §3.1 for the command position it reuses unchanged;
§5 for where the matcher lives. Decision: D38, amended 2026-10-11 (operator: *write it as M38*). Evidence:
`research/m38-selfmatch-replay.md`, `research/pgrep-ancestor-exclusion.md`.

**What was found.** Claude Code runs each `Bash` and `Monitor` command inside a shell whose command
line carries the command's text, alive until the command ends. On Linux a `pgrep -f`/`pkill -f`
whose pattern matches that text matches the shell. Replayed over every local transcript, the rule
catches 301 of 33,784 commands doing so, and 38 of them were recorded failing of it — 36 whose shell was killed
(`Exit code 144`) and two liveness loops (`until ! pgrep -f …`, `if ! pgrep -f …`) that never
ended; most of the rest are liveness checks that could only ever answer *running*. An agent in
`~/Trading/LeibaTrader` made the mistake with the rule written in that project's `CLAUDE.md` and in
a Zikaron memory record, which is the case `design/guards.md` §1 makes for a guard over a
statement.

**The rules come from the replay, not from conceived commands.** §9's rule table cites what the
replay found, and its known gaps (§9.4) are values rather than open questions. A review finding
moves a rule only by naming an observed command — §7's rule, applied to the brief as well as to the
build.

### What ships

1. **The rule, in `zikaron/guard/`** — a module judging one parsed command as §9.1–§9.2 say, which
   `decision.decide` runs after §3's rule, in the order §9.2 gives. `decide` gains a `platform`
   argument, which `main` passes from `sys.platform` and the tests name; nothing else reads it.
   **Amended 2026-10-11 (operator: *"Sure, let's do substitution"*)**: a pattern that is exactly a
   variable the command binds is read as the bound value, as §9.1 now says, the binding read as
   §3.3 reads one; the operator's probe `P=selfmatch-guard-probe; pgrep -af "$P"` is the observed
   command.
2. **`!` is skipped by this rule alone** (§9.1), in the new module, with §3.1's wrappers after it
   skipped as before any command word. §3.1's grammar and §3's rule do not change, so `! sed -i …`
   stays §7's stated miss (operator, 2026-10-11: no revisiting the existing guards).
3. **`Monitor` is judged.** The spec field's `find_replace` hook is renamed `command`, since the
   hook it names now carries two rules, and its matcher becomes `Bash|Monitor`; the guard already
   reads its tool set by splitting the matcher (§5), so §3's rule judges `Monitor` commands too.
   The field's row in `design/harness.md` §"The table" moves with it, held by
   `tests/test_harness_table.py`.
4. **The deny message, per platform** (§9.3), and on a call only this rule would deny that carries
   an invalid marker, the same message with §3.4's marker clause appended (§9.2). **Its final
   wording is memory-reviewer's**, written into the M38 review file before the code that emits it
   is final, as §5 requires of every prompt text. The guard start text does not change: the deny
   carries its own fix, at the cost of one retry.
5. **The premise test** (§9.6), which runs on CI's linux and macOS jobs.
6. **The replay, compared per command against the shipped function.**
   `experiments/m38_selfmatch_replay.py` carries the prototype the brief's counts came from; the
   build keeps it under another name, judges every command with both in one pass, and reports in
   `research/m38-selfmatch-replay.md` each command on which they disagree, with both verdicts, and
   the aggregate counts from that same pass — beside the count of commands carrying a `pgrep -f`
   only inside a double-quoted `$(…)`, which neither judges (§9.4). A disagreement is a defect in
   one of them, decided in the code review. **Agreement is evidence only about what the corpus
   holds**: it has no `pkill` with an option letter that could be read as a signal, no option after
   the pattern and no darwin transcript, so those rest on §9.5's rows alone.
7. **Documents.** Written with this brief: `design/guards.md` §9 and its edits to §1, §3 (the
   `Monitor` matcher, which §3's rule therefore also judges — a consequence of one shared matcher,
   not a change to its rules) and §7's rule and counts; D38 in `design/overview.md` and
   `FINDINGS.md`. Owed by the build: `design/harness.md` (item 3); `README.md`'s description of the
   guards, which names one refusal; and, by the operator's direction of 2026-10-11, every document
   that says what Zikaron ships — `README.md`'s opening, `CLAUDE.md` §"What Zikaron is", and
   `design/overview.md` §1, §2 and §3.
8. **The rename** (operator, 2026-10-11): with a rule that judges no edit, "edit guards" becomes
   "guards". `design/edit-guards.md` becomes `design/guards.md`, `HarnessSpec.edit_guards` becomes
   `guards` and its type `EditGuards` becomes `Guards`, and every live reference follows; `reviews/`
   and the archive's moved blocks keep the old name, as records. The guard start text's heading,
   which names the editing rules the text states, does not change (item 4).

**What landing in this tree does.** `~/Trading/LeibaTrader`, `~/Dividends` and `~/Memory` run this
repository's `.venv/bin/zikaron-guard`, so every edit to `zikaron/guard/` is live in all three at
their next `Bash` call. **So the build is done in a git worktree, with its own `.venv`**, and
reaches this tree only once its gate is green. From then the rule is live in those projects for
`Bash`, and for `Monitor` only after `zikaron install --components both` is re-run there, since the
matcher is written into their settings; that re-run is the operator's.

**The release that carries M38 is `0.3.2`, a patch**: the schema does not move
(`design/distribution.md` §3). Its release note says to re-run `install` to cover `Monitor`.

### Invariants and properties to cover

- **The rule table**: every row of `design/guards.md` §9.5, as a parametrised table judged
  through the hook's I/O, as §8's is. A row found during the build goes into §9.5 in the same change
  as its test.
- **Determinism**: the property test of §1 holds with `platform` among its inputs, and a decision
  is the same with warnings as errors as without (§9.2).
- **The option grammar per platform**: each option §9.1's table lists as taking an argument, in a
  cluster and alone, on its own platform; `pkill`'s signal list, so that no option letter is read
  as a signal; an unlisted platform is silent.
- **The exemption** (§9.2): `-a` and a `grep -v` whose literal pattern searches the command —
  basic, `-E`, `-F`, `-i`, `-e` — silent on `linux` only; without `-a`, or with a `$$` filter, a
  deny.
- **Order and override** (§9.2): §3's deny first; a valid override silent with no acknowledgement
  unless §3's rule would have denied; an invalid marker on a call only this rule would deny gets
  §9.3's message with §3.4's marker clause.
- **`tool_name`**: `Monitor` is judged by both rules; any other tool but `Bash` produces no output.
- **Fail-open** (§6): an exception inside the new rule exits 0 with no output.
- **Stdlib only**: the new module is covered by `tests/test_hook_stdlib_only.py`.
- **The premise test** (§9.6), on `linux` and `darwin`.
- **The installer**: a `guards` or `both` install writes `Bash|Monitor`; re-running it over an
  older guards install replaces the group, and a `memory` install writes what it wrote before.

### Done when

1. Items 1–8 are in, every new test was **seen red** against the mutation it names, and the CI
   macOS job ran the premise test green.
2. The per-command comparison (item 6) lists no disagreement, or each is decided in the code
   review.
3. **One live session**, as M37's live test is run — a throwaway project outside every scratch
   root, `--permission-mode bypassPermissions`, the exact commands given — shows a self-matching
   `pkill -f` denied with this rule's message as its `tool_result`, the same command with `-A`
   running, and a self-matching `pgrep -f` through `Monitor` denied with this rule's message. The
   observation goes in `research/`.
4. `./check.sh` is green. The pull request's CI is the version matrix.

### Scope fence

**Not** `ps … | grep … | kill`, `killall`, `pidof`, `pidwait`, or any quoted script (`bash -c`,
`ssh host '…'`) — §9.4's gaps, each moved only by an observed command. **Not** a dynamic check: the
guard never lists processes, so another session's shell or a sibling in the pipeline is out of
reach. **Not** a change to the guard start text, to the nudge, to §3.1's grammar or §3's forms, or
to the override's syntax — the existing guards' rules are not revisited (operator, 2026-10-11);
item 8 renames them and changes none. **Not** kiro. **Not** installed in this repository (M37 item
5), and not re-installed in the three projects that run it — that is the operator's. **Nothing in
the service, the store or the memory hook.**

## M39 — A build a search could kill, a second build nobody asked for, and documents that say what they describe

Normative: **`design/knowledge-index.md` §7.7 and §7.7.1** (K14), **§6.2** for the build's
transactions, **§8.4** for `already_indexing` and **§9** for `--wait`; §3.2's DDL and `meta` keys,
§8.3 and §8.5 for what search and `status` return, §11's schema-1 row, §12's counters, §13's
invariants 17–19 and §15's rejected alternatives. `design/schema.md` §"When the version moves" and
D37 as amended in `design/overview.md`. Decisions: K14 and D37's amendment (operator, 2026-10-13).
Evidence: `research/build-transaction-upgrade-race.md`, `research/code-knowledge-sizing.md`,
`spikes/sqlite_deferred_upgrade_busy.py`. Origin: `design/code-knowledge.md`, a proposal; M40 is
the producer that writes the documents this milestone reads.

**What was found.** A flaky test — `refresh --wait` after `add` once ended with the corpus
`reindex_required` — is two product defects, and anyone running those two commands meets both.
**A build's per-file transaction reads before it writes and opens deferred**, so SQLite refuses its
upgrade at once whenever another connection holds the corpus's write lock, whatever `busy_timeout`
says; a second build's lock acquisition and a search's counter commit are each such a connection,
so a search during a build could end the build. **And `refresh` spawns a second build** whenever it
arrives in the ~1.2 s a first spends loading its model before taking the lock — 25 runs of 25 —
which sets up the first defect and lets `--wait` return before its own build began. Separately, the
operator's pattern of agent-written per-file documentation (`design/code-knowledge.md`) needs each
document to say which file and which version of it it describes, and search to say when that file
has since moved — which is K14.

### What ships

1. **Every transaction a build opens on its corpus database is `BEGIN IMMEDIATE`** (§6.2), set
   once on the build's connection rather than at each call site, and waiting for the write lock
   under that connection's `busy_timeout`. The connection's holder (`core/store/holders.py`) opens
   `IMMEDIATE` and does **not** poll — `hold()` as it stands polls and requires `busy_timeout = 0`,
   which a corpus connection is not at — so `hold` gains the parameter or the build sets the holder
   directly. The lock acquisition keeps its lock-free first read, so a build meeting a live holder
   still refuses at once. The lock's clearing opens `IMMEDIATE` too. `design/architecture.md`
   §"The service's connections" is amended with this brief.
2. **The service keeps, per corpus id, the process it last spawned and the corpus's
   `last_scan_started_at` as its own observation read it, and answers `already_indexing` while that
   process is alive and the mark has not moved** (§8.4, invariant 19) — the check, the spawn and
   the record in one step with nothing awaited between them. Liveness is the process handle's own
   `poll()`, never a probe of its pid, so `detach.spawn` returns the handle beside the argv. The
   table is a mutable field on `ServiceContext`, built by `assemble` and empty in a context a test
   constructs, never module state. `remove` refuses `knowledge_base_busy` on the same test — the
   check is `dispatch_knowledge`'s, on the confirmed path before `lifecycle.remove`, naming the
   spawned process as the holder; the unconfirmed preview is unchanged. The holder the service
   builds for a spawned build — its pid, this host, the spawn instant — feeds both that refusal and
   the `already_indexing` entry's `reason`, so the pid is read from a plain `refresh`.
   **Every `add` and `refresh` entry carries `last_scan_started_at` as that call's observation read
   it, and an `already_indexing` entry also carries `lock` as `status` reports it, `null` for a
   spawned build not yet at its lock; `--wait` keys on the entry alone** (§9): the entry's mark is
   its baseline — `null` for a corpus never scanned — so `_scan_marks` and the command's own pre-call
   `status` read are removed; and `live: true` takes the lock half of its predicate alone, `live:
   null` fails at once, and `live: false` or `lock: null` takes both halves, bounded by the
   appearance deadline. The test's docstring, which calls the race "not a defect in either", is
   corrected.
3. **The link reader** — one function from a file's decoded text to *no link*, *well-formed*
   `(path, blob)`, or *declared and malformed*, exactly as §7.7's grammar says — called by the
   build on the text it decoded, and by the migration and search's fallback on the stored chunks'
   concatenation. Its bound is `LINK_PREFIX_CHARS`; it and §7.7's other two constants are
   implementation constants at the values §7.7 gives.
4. **Corpus schema 4** (§3.2, §7.7.1): `files` gains `link_read_from`, `link_declared`,
   `source_path` and `source_blob`; `meta` gains `results_linked`, `results_source_changed`,
   `results_source_missing` and `results_source_unverifiable`; the corpus's
   `SUPPORTED_SCHEMA_VERSIONS` becomes `(1, 4)` and a created corpus records 4 — the corpus gets a
   `CURRENT_SCHEMA_VERSION` distinct from its supported list, as `store.py` has. **A corpus schema
   version is the `memory.db` version that introduced its shape** (operator, 2026-10-13), so no
   corpus has a 2 or a 3, and a database claiming one is refused `schema_incompatible` as a newer
   one is. A database at schema 1 is migrated by a process
   whose `memory.db` is at version 4 or later, when it opens the corpus to read or write it — every
   `core/knowledge` entry point that opens a corpus takes `migrate`, supplied by
   `dispatch_knowledge` from the service's store version and by the indexer from
   `OpenStore.schema_version`, and `open` re-reads `meta` after migrating — in one `BEGIN IMMEDIATE`
   transaction that re-reads the version, adds the columns at the end of `files` so a migrated table
   and a created one have the same columns in the same order, seeds the counters at zero, backfills
   every row's link from its stored chunks with `link_read_from` set to its `content_hash`, and
   writes `schema_version = 4`. The step's statements are frozen in it, on `schema.md` §"Migration
   posture"'s rule for `memory.db`'s. A build whose store is below version 4 builds a schema-1 corpus
   at schema 1, writing no link columns, and nothing reads a link column of a schema-1 corpus.
   `remove`, its unconfirmed preview and `rename` open without migrating (§7.7.1); `status` takes
   `migrate` as every other opener does, and the preview, which reaches the corpus through it, passes
   `False`.
   **The migration's write-lock hold is measured against §7.7.1's bar** — p95 at most 1 s, over at
   least 20 migrations of fresh copies, on a schema-1 corpus of at least 7,000 `files` rows with
   chunks to match, built synthetically to the row count rather than the chunk count, reported per
   row; `~/Trading/LeibaTrader`'s `arcs` is the real-store case beside it, not the measurement. If it misses, the backfill leaves the step as §7.7.1 says.
   The figures go in `research/`.
5. **`memory.db` schema 4**: a step that changes nothing but the version (`schema.md` §"When the
   version moves"); `CURRENT_SCHEMA_VERSION` becomes 4 in this milestone. In
   `tests/test_store_migration.py` version 4's `event` maps to version 3's text, and the test pinning
   the newest step's frozen `event` keeps pointing at `_V3_EVENT`, the newest step that rebuilds
   anything. The release number that
   schema move forces — `0.4.0` — is the operator's to set, in the commit that gets tagged
   (`CLAUDE.md` §"How this project works").
6. **The build writes the link** in the file's own transaction (K9), with `link_read_from` equal to
   the `content_hash` it writes beside it, for every file it indexes — linked or not — and, against
   a schema-4 corpus once it holds the lock, re-reads from the stored chunks the link of every row
   whose `link_read_from` is null or differs from its `content_hash` (§7.7.1).
7. **The hash** (§7.7, "The hash"): one function, `git hash-object -- <path>…` run with the
   Zikaron root as its working directory, each source an argument by its absolute real path —
   **never `--stdin-paths`**, which resolves relative paths against the repository's top, and never
   the declared `..` form, which walks git's attribute stack through the wrong directories — once
   per corpus with a linked result, over the sources its results name; the in-process blob form
   only when git is not installed, reading through a non-blocking descriptor it checks rather than
   the path; one `LINK_HASH_TIMEOUT_SECONDS` budget per search across its corpora, which bounds the
   resolution, the check and the in-process read as well as git — each step on a daemon thread of
   its own, never a pool, abandoned past the budget, its hand-back guarded against a search no
   longer waiting and a closed loop; and when git refuses a batch, the source it stopped at is
   `unverifiable` and git runs again over the sources after it. Only regular files this process may
   read, under `LINK_SOURCE_MAX_BYTES`, reach it — checked first on that same real path; a source
   swapped for a FIFO between the two is what the timeout is for. Any `OSError` from starting git —
   not found, not executable — takes the in-process form; a timeout is the budget and never a
   fallback — so the function does not reuse `git._run`, whose one exception covers both — and
   nothing raised on the hash path leaves the corpus's search. The function is
   specified for a search-sized batch and lives where M40's planner can call it.
8. **Search** adds `source: {path, state}` to a result whose indexed bytes declare a link and to no
   other, computes `state` by §7.7's table inside that corpus's own search, trusts the persisted
   link only where `link_read_from` equals the row's `content_hash` and reads it from the stored
   chunks otherwise (invariant 17), and raises the four link counters in the same best-effort write
   as the corpus's others (§12). Ranking is untouched.
9. **`status` reports `files_linked` and the four new counters** (§8.5), and `zikaron knowledge
   status` prints them where it prints the others; `list` does not change.
10. **The tool description's paragraph on `source`**, wording memory-reviewer's, written into the
    M39 review file before the code that ships it is final, and quoted into §8.3 with it. It says
    nothing about code (operator, 2026-10-13), and it says that `source.path` is quoted from the
    document's front matter on the same terms as a snippet.
11. **The typed commands refuse a service of another version** (operator, 2026-10-13; D31 as
    amended; `design/distribution.md` §3). `health()` gains `version`, the package version the
    service runs, **read once at its startup into the service's context, never per call from the
    installed metadata** (`design/architecture.md` §"Store identity is verified, not assumed");
    `init` and every `knowledge` verb compare it with their own before sending anything else, and on
    any difference refuse with both versions, the service's pid and both remedies, exiting non-zero;
    the command orders no versions (`design/distribution.md` §3). A service sending no `version` is
    older by construction and is refused with the one remedy that applies, stopping it. The hook and `zikaron-mcp` do not check.
    **Where the comparison lives**: `HealthCheck` gains `version: str | None`, and
    `ServiceConnection` exposes the handshake's `health()` and refuses nothing on it — refusing
    there would refuse in `zikaron-mcp` too — so the comparison is `knowledge/client.py`'s, in
    `connected`, which every verb and `init` already pass through, at no extra round trip.
    `connected` establishes the socket before it yields and compares then — so a refusal a verb can
    make without the service, such as a nameless `--force-unlock`, moves in front of `connected` and
    starts no service; a socket re-established
    after a death mid-command is compared again through the same accessor, after the request that
    reconnected — which for `refresh --wait` is one read-only `status` poll — so a service replaced
    during a long `--wait` is refused as one met at the start would be. The number both sides read
    comes from one function in `zikaron/core/`, moved out of `cli/main.py`, so the service reaches
    into nothing of the CLI's.
12. **Documents.** Written with this brief: `design/knowledge-index.md` §1.1, §2, §3.2, §5.4, §6.2,
    §7.5, §7.7, §8.3–§8.5, §9, §11–§16; `design/architecture.md` §"The service's connections" and
    `health()`'s fields; `design/distribution.md` §3's paragraph on a running service;
    `design/schema.md` §"When the version moves"; D31 and D37 in `design/overview.md` and
    `FINDINGS.md`; and `design/code-knowledge.md`, whose K14 and M39 sections are now pointers here.
    Owed by the build: `README.md`'s account of the knowledge index, which gains the front-matter
    format a writer needs, `LINK_PREFIX_CHARS` and `LINK_PATH_MAX_CHARS` included, and its account of
    upgrading, which gains the refusal and the consequence `design/distribution.md` §3 names for a
    session whose `.mcp.json` points at an older install; `design/schema.md`'s version table and every passage naming
    version 3 as current;
    `design/distribution.md` §3's arithmetic, which names the versions so far; two descriptions a
    test quotes from the shipped code — `zikaron_knowledge_refresh`'s, whose `already_indexing`
    clause prices it as "one lock check" and becomes *"one already was — running, or started by an
    earlier call and still loading — so this call queued nothing"*, and `zikaron_knowledge_remove`'s,
    which becomes *"Refuses while a build is running against this corpus — holding its lock, or
    started and still loading — rather than unlinking a database a writer may still hold; retry once
    it has finished"*; and `CLAUDE.md` §"What Zikaron is" if its account of the index stops being
    true.
13. **Every process Zikaron spawns starts its interpreter with `-P`** (operator, 2026-10-13) — the
    service from either client, a build, and the hook's warm helper — so the working directory it
    inherits is not on `sys.path` and a `zikaron/` package there, another checkout's, cannot stand
    in for the install's (`design/architecture.md` §"The install contract"). A test runs each
    spawn's interpreter options from such a directory and asserts which `zikaron` it imports.

**What landing in this tree does.** `~/Trading/LeibaTrader` runs `/home/nathan/Zikaron`'s tree. Once
M39 reaches that tree, every typed command there refuses the still-running service, whose `health()`
carries no `version`, and says so, until the service is restarted. Until then an MCP `refresh`
still spawns a second build in the model-load window, and a build that service spawns runs the new
code against a version-3 store, so it migrates nothing but already opens its own transactions
`IMMEDIATE`. The first restart ends both: it migrates the store to version 4, and each corpus moves
to schema 4 when a request or a build next opens it. **And every agent session open across that
restart loses its memory and knowledge tools at its next reconnect** — its `zikaron-mcp` is old code
in memory, reads the store at version 4 and is refused `schema_incompatible` — until the session
restarts its MCP server. A checkout of anything older there then refuses the store. **So the build is
done in the worktree `/home/nathan/Zikaron-m39`, with its own `.venv`**, and reaches the main tree
only by the operator's merge.

### Invariants and properties to cover

- **Invariants 17, 18 and 19**, each with a test that fails when it is violated.
- **The race, as a behaviour**: a second connection holding the corpus's write lock across a
  build's entry into its index phase, for less than `busy_timeout`, and a counter commit between a
  build's read and its first write — each asserting the scan completes. Both fail deterministically
  against today's code.
- **Every `BEGIN` a build issues is `BEGIN IMMEDIATE`**, observed on the connection over a scan that
  indexes, deletes and skips a file.
- **One spawn**:
  - `add` then `refresh` while the first build is alive and lockless answers `already_indexing` and
    spawns nothing, and `refresh --wait` in that state returns only after the build's mark has
    advanced and its lock is gone;
  - a spawned build that has released its lock and is still exiting answers the next `refresh` with
    `started`;
  - a `remove` while it loads is refused `knowledge_base_busy`, and a `rename` between the spawn and
    the `refresh` changes none of this;
  - two `knowledge_refresh` calls for one corpus dispatched concurrently spawn one build and answer
    one `started` and one `already_indexing`;
  - an `already_indexing` whose `lock` is `null`, or present with `live: false` beside a spawned
    build, is waited for until its mark advances and its lock is gone, and one whose `lock` is live
    until its lock is gone;
  - a spawned build that dies before taking its lock, with a `refresh --wait` waiting on its
    `lock: null` entry, ends that wait with exit 1 after the appearance deadline rather than hanging;
  - a build that takes its lock and completes between the command's call and the service's
    observation does not end a `refresh --wait` whose own build has not yet begun;
  - a dead spawned process is seen as dead even where its pid is live — driven by a handle whose
    `poll()` has answered beside a holder naming a live pid, the test's own — so the check is shown
    to read the handle and not to probe the number;
  - the `already_indexing` an `add`-spawned build earns names that build's pid in `reason`.
- **The gate**: a build against a version-3 store leaves a schema-1 corpus at schema 1, builds it,
  and its own `status` observation of that corpus names no link column; the same corpus opened by a
  version-4 service migrates, and the request that migrated it serves `source` from the link
  columns and reports `files_linked` as a number; and `remove` of a schema-1 corpus, previewed or
  confirmed, and `rename` of one, migrate nothing.
- **The record is made exact**: a schema-4 corpus holding one row whose `link_read_from` differs
  from its `content_hash` and one whose link columns are null, after a build that reindexes
  neither, has both rows' link columns equal to what their chunks declare with `link_read_from =
  content_hash`, and `files_linked` counts the linked one.
- **The counters**: a search returning one linked result in each of the four states raises
  `results_linked` by four and each of the three state counters by one; a search over unlinked
  results raises none of them; `status` reports the four under their `meta` names beside
  `files_linked`; and `zikaron knowledge status` prints them where it prints the others.
- **The grammar**, as a table: no front matter; front matter without the keys; both keys
  well-formed, quoted and unquoted, with a byte-order mark and `\r\n`; a `---` line carrying other
  whitespace; each malformation §7.7 lists; a block closing just inside and just past
  `LINK_PREFIX_CHARS`; a path just inside and just past `LINK_PATH_MAX_CHARS`; another `zikaron-`
  key; and `Zikaron-Source`, which is neither a key nor reserved.
- **The batch**: a source removed between its check and the call, and one that is a FIFO when it is
  checked, each leave the corpus's other linked results with their own states; so does a regular
  file this process cannot read, ranked first; a git that refuses everything leaves every linked
  result `unverifiable`, and git absent from `PATH` or not executable gives the in-process form; a
  hash step that raises leaves that corpus's linked results `unverifiable` and the search answering;
  a root git declines
  for its ownership answers in the raw blob form; a search over several corpora spends one hashing
  budget; a source whose resolution or read blocks past the budget leaves that corpus's linked
  results `unverifiable`, the other corpora's with their states, and the service answering other
  requests; the thread a hashing call runs on is a daemon thread, asserted on the
  thread object; and a source whose required clean filter fails (`filter.x.clean=false`,
  `filter.x.required=true`, `*.bin filter=x`), ranked first, is `unverifiable` and leaves the
  corpus's other sources hashed through git.
- **Every `state` of §7.7's table**, on a real source in a real `git init` repository with a
  `.gitattributes` that rewrites line endings, outside any repository, and with git absent from
  `PATH`; and the hash function's answer equal to what `git add` stores in each case where git is
  there — including **a store rooted below its repository's top**, with a top-level attribute
  anchored to that subdirectory and a file of the same name at the top, and a source reached by
  `..` from such a root, with a `.gitattributes` in the root's own directory; and a path through a
  directory that does not exist, followed by `..`, reports `missing` rather than the state of the
  file a lexical collapse would name.
- **The version check**: `init` and a `knowledge` verb against a service reporting another version
  refuse naming both, with both remedies, and send nothing else; against one whose `health()` has
  no `version` they refuse with the one remedy, stopping it; a nameless `--force-unlock` refuses
  without starting a service; the hook and an MCP tool call against the same service proceed; and a service still reports the version it started with after
  a `zikaron-<other>.dist-info` is put first on `sys.path` — which is what an in-place upgrade does
  to the lookup — never by writing into the virtualenv.
- **The migration**: a schema-1 database, made by the schema-1 DDL frozen in the test, migrates to one
  whose `files` columns, `meta` keys and `schema_version` value equal a created schema-4 database's;
  its backfill equals what a build would have written; running it twice changes nothing;
  interrupted, it leaves schema 1.
- **The fallback**: a row whose `link_read_from` differs from its `content_hash`, and one whose link
  columns are null, both report the link their stored chunks declare.
- **`memory.db`**: a version-3 store migrates to 4 and nothing else in it changes; this build refuses
  a version-5 store; the existing migration tests hold at the new range.
- **The link reader is total**: a property test that it returns one of its three answers for any
  text, and the same answer for a file's decoded text and its stored chunks' concatenation.

### Done when

1. Every item of "What ships" is in, and every new test was **seen red** against the mutation it
   names — for the race, against today's deferred transactions and today's spawn, which is the
   reproduction the flaky test could only hit by chance.
2. A real corpus of linked documents — a handful written by hand over this repository's own
   sources, one of each `state` — is built through the real service, and an MCP search shows each
   result's `source` as §7.7 says; the observation goes in `research/`.
3. `./check.sh` is green, and so is `./check-matrix.sh --parallel` on one tree. The pull request's
   CI is the version matrix.

### Scope fence

**Not** the producer: no planner, no generator skill, no documenter agent, no document format
beyond the two keys — M40. **Not** a link from one document to several sources (§16, item 14).
**Not** a `check` command, a ranking change, or a change to `list`. **Not** the `git_mode` default
or the frozen `rrf_k`/`fusion_depth` (`FINDINGS.md` §"Live design questions"). **Not** a change to
how a corpus is chunked, embedded or fused. **Not** a migration of `memory.db` beyond the version.
**Not** kiro-specific — both harnesses reach this through the same MCP server — and nothing in the
memory hook but item 13's flag.

## M40 — Documents a model writes and code keeps honest

Normative: **`design/code-knowledge.md`, the whole of it** (D39). `design/knowledge-index.md` §4.1
and §5.2 for which files a module holds, §7.7 for the front matter, the link and the hash, §8.4 for
`knowledge_add`; `design/harness.md` §"The installer's two targets", §"Tool names are a substitution
point" and §"The consolidator's model"; `design/distribution.md` §"The front door". Decisions: D39
and D7's amendment in `design/overview.md` (operator, 2026-10-14), settled in M40's brainstorm with
the operator and recorded in the spec beside who took each. Evidence:
`research/generated-repo-docs-prior-art.md`, `research/code-localization-benchmarks.md`,
`research/nested-subagent-probe.md`, `research/code-knowledge-sizing.md`,
`research/m40-eval-repository-candidates.md`, and for the amendment of 2026-10-16
`research/claude-code-background-subagents.md` and `research/forked-skill-probe.md`. M39 built what
this writes to: a document whose front matter names its source, and a search that says whether that
source has moved.

**Amended 2026-10-16 from the playground runs** (operator): the skill runs in a background subagent
of its own under Claude Code, so the session that invoked it stays free; the documenter and that
orchestrator hold Zikaron's tools, memory verbs included; and each module is a corpus of its own.
The items below state the amended build.

**What this is.** Nathan's practice — per-file documentation of a codebase, written by agents and
searched before the code is read — as primitives: a command that decides deterministically what is
missing, stale, invalid or orphaned and makes the removals and moves that implies, a skill that has
the agent spawn documenters for the rest until that command reports the module up to date, and the
documenter agent. No workflow is built around them. **The risk is measured**: agent-written code
knowledge cut resolution in CTIM-Rover, and generated repository overviews raised cost 20% without
finding files faster, so the spec's rule is that the corpus steers and the code decides, and the
evaluation measures accuracy, tokens and time rather than assuming a benefit.

### What ships

1. **`zikaron code-knowledge plan`** (`design/code-knowledge.md` §3): the arguments, the sources and
   their document paths, the walk's refusals reported as counts by reason, the hash through
   `hash_sources` in batches, the documents' classes and the README's digest, the moves, removals
   and document directories made under `--apply`, and with a README listed its role list, written
   to `.zikaron/code-knowledge/<module>/roles.md` and named by the item's `roles` — `null` in a dry
   run — and removed by an `--apply` run that lists no README (§3.6), path order as §3.1 defines
   it, and the JSON it
   prints, `root` and `git_mode_effective` among it — run once per invocation over a whole module.
   Classification is a function of the sources with their hashes and the documents' text, with the
   walk, git and the filesystem at its edges, so a unit test reaches every class without a
   repository. It reuses `core/knowledge`'s walk and admission and K14's link reader and hash, and
   copies none of them. The domain is a new
   `zikaron/core/code_knowledge/`, the command `zikaron/code_knowledge/` — also reachable as
   `python -m zikaron.code_knowledge` — and `zikaron/cli/` dispatches. `design/coding-standards.md`
   §1's tree gains both packages, the gate gains a `--cov` flag for `zikaron/code_knowledge` (the
   core package is under `zikaron/core`'s), and `design/distribution.md` §"The front door" gains the
   subcommand.
2. **The documenter** (§5.1): `zikaron-documenter`'s prompt — §4's format and §5.1's rules, the
   secrets and injection rules among them — as one shipped constant naming no tool, and its agent
   definition for each harness, built in `install/entries.py`, whose grant is that harness's
   `HarnessSpec.file_tools` — a new field with a row in `design/harness.md` §"The table", kiro's
   spellings those its own working agents run with, since `kiro-cli` lists no tools offline and
   its validator accepts any name (`design/code-knowledge.md` §5.4) — and Zikaron's server grant,
   kiro's config carrying the primary server's `mcpServers` entry and no `hooks`, and whose model
   is the consolidator's field. **The orchestrator** (§5.4), Claude Code's alone: its definition,
   granted `Agent`, `Bash`, `Read` and Zikaron's server and no editing tool, at `effort: high`
   beside the documenter's `effort: medium` (operator, 2026-10-16; kiro sets effort only per
   model), with a short prompt naming no tool and the same model.
   **The prompt's final wording is memory-reviewer's**, written at build time from the spec, as
   D38's prompt texts were. Among its rules, the documenter answers with one line, never the
   document, writes nothing for a source that is not text, and says of each behavior whether a
   test pins it, documenting it all the same where none does (operator, 2026-10-16).
3. **The skill** (§5.2): `zikaron-document-code`'s body — the planner always run in batches of 19,
   never whole, through the `zikaron` beside the project's `zikaron-mcp` and with `--project`, every
   limit the skill passes growing by one for each item given up on; under Claude Code the whole body
   run by the orchestrator, through the frontmatter's `context: fork` and `agent:`, and under kiro
   by the invoking session; documenters spawned by whoever runs the loop, in the foreground; three
   places per harness, those frontmatter lines, the spawn instruction as the consolidation skill's
   is, and the fixed file the planner's command is read from — `.mcp.json`, or kiro's
   `.kiro/agents/zikaron-consolidator.json`; a module that nests in or contains a documented one
   refused before the first batch; a batch's spawns issued together, waiting for every
   documenter; batches repeated until `up_to_date`, an item — the README included — given up after
   three attempts, and the run's end reported by name, a README left unwritten included; a slice ending once its count of distinct
   items is offered, checked by a dry run without `--apply` to the same three-attempt rule; the
   README last, its item relayed whole and spawned for only from an `--apply` run; the module's own
   corpus, `code-knowledge/<module>`, registered with `git_mode: "off"` and §5.2's description, or
   refreshed; and what the user meets, interactive and headless.
4. **Installation** (§5.4): the documenter and the skill on both harnesses, and the orchestrator
   on Claude Code, with the memory store's selection, through each `HarnessTarget`'s
   `shipped_files`; what an install ships snapshotted for both harnesses
   under `tests/fixtures/installed/`, rendered by the installer's own functions, and `.kiro/`
   holding no installer output (operator, 2026-10-16); **kiro's merge** adding
   `zikaron-documenter` to `toolsSettings.crew.availableAgents` where that list is set, leaving
   `trustedAgents` alone, and
   adding the second skill to `resources`, with the documenter's `allowedTools` equal to its grant;
   the subagent scan and the hook's `SubagentStart` exemption covering the consolidator alone, as
   `design/harness.md` §Subagents states, since the documenter and the orchestrator hold the
   memory verbs; and `--model` setting every agent it ships. The prose that
   enumerates an install moves with it: `design/architecture.md` §"The install contract",
   `README.md` §Install, `design/harness.md` §"What a Claude Code install writes", and `CLAUDE.md`
   §Harness's account of the snapshots.
5. **`README.md`**: the skill, the planner command, the corpus per module the skill registers, §6's
   prompt, the permissions a run needs interactive and headless, and what a document's
   `source.state` means to its reader.
6. **The toy run** (§7), on Warp's `app/src/terminal`:
   - **first, one interactive invocation in the playground**, since no headless run can show the
     operator's requirement: that the session answers a prompt while the run proceeds, where the
     first documenter write prompt surfaced and which agent it named, what auto mode did with the
     planner's command, what a spawn passing `run_in_background: false` does where fork mode
     removes the parameter, whether any Zikaron tool call from the fork or a documenter
     prompted, whether the fork and a documenter were given a handback tool for their final report
     and whether the orchestrator's report and a documenter's one line reached their callers, and
     that the report arrived — recorded in `research/forked-skill-probe.md` — and, on a later
     invocation, whether the session's relay kept the report's opening line;
   - in a clone of `warpdotdev/warp`, installed into with `--components memory --model
     claude-sonnet-4-6` over a fresh store — **the build is also installed into
     `~/Trading/LeibaTrader` itself** (operator, 2026-10-16), where the operator documents its code
     interactively, and that run is recorded beside the toy run;
   - under Claude Code headless with `--permission-mode bypassPermissions` and
     `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` (§5.2), the prompt naming the skill, the
     orchestrator and the documenter both on `claude-sonnet-4-6`;
   - about 20 files first, as a slice (§5.2 step 4), then the rest, ending `up_to_date`;
   - measured: tokens and wall-clock per document as §7 defines them, the orchestrator's own token
     total from the fork's messages beside the `-p` result's `usage`, what the documenters and the
     orchestrator recorded in memory, counted and quoted, and ten documents drawn at random by
     path, read by the build session against their sources and, for each claim of which test pins
     a behavior, against the tests, each wrong claim quoted beside the line that refutes it;
   - the planner re-run after an edit, a rename and a deletion in a scratch `cp -a` of the clone,
     taken once it reports `up_to_date`, so the clone itself stays the documented tree;
   - recorded in `research/m40-toy-run.md`, with what each re-run listed, the planner's
     `git_mode_effective`, how the skill was invoked headless, whether a batch's documenters ran
     concurrently, the model ids and the Claude Code version.
7. **The evaluation** (§7), `experiments/m40_eval.py` — **issue triage on Warp, replacing the
   LeibaTrader question set** (operator, 2026-10-16):
   - the open issues §7's predicate selects, each with its truth and its PRs' diffs frozen at
     selection and the PRs' head commits recorded, the truth under §7's exclusion rule and mapped
     to HEAD through the rename record — a path the PR added kept for the judge alone — every
     mechanical truth path asserted listed at HEAD before the first timed run, and the *located*,
     *pre-cutoff*, *agent-written* and *undocumented* issues reported apart;
   - each triaged under Claude Code headless, the reader pinned to `claude-opus-4-6` at `--effort
     high` under `bypassPermissions`, with `--strict-mcp-config` and the copy's `zikaron` entry
     verbatim, `alwaysLoad: true` included, its tools §7's allowlist — `--tools
     Bash,Read,Grep,Glob` and Zikaron's five read verbs, the seven that write denied — asserted
     exactly in each run's `init`, the `Bash` rules §7 spells denied, and one untimed run showing a
     refused `tool_use` for every `Bash` rule before the first timed
     run, a `PreToolUse` hook taking over any rule that does not hold — and every timed run's tool
     inputs audited by §7's rule for a denied command, paths resolved against its working
     directory, a refused attempt counted and never a discard, a discarded run replaced once by
     re-running its pair;
   - §7's two prompts, both naming the module, the knowledge-base paragraphs in the treatment's
     alone;
   - one tree for both arms: the treatment's a `cp -a` of the toy run's clone, its history fetched
     whole, and the control's a `cp -a` of it with `code-knowledge/` removed, each the only entry
     of a directory of its own named by a letter the seed assigns, under §7's one base directory,
     and a run discarded whose tool inputs reach outside its copy into that base or `~/.claude`, or
     whose control inputs or results show a document; in both,
     `origin` removed and every ref but `master` deleted, no commit past `HEAD` reachable, every PR head
     unreachable and no object missing; Warp's `specs/` kept in both, the specs naming each issue's
     truth recorded and each run's reads of one counted; each copy's HEAD and `git status
     --porcelain` asserted unchanged before and after every run, a run that moved either discarded
     and its copy restored from a pristine one taken after the pruning assertions and before
     `zikaron init`, its service stopped first and the copy provisioned again, the baseline
     recorded after provisioning; the install's agents and skills removed from both copies; each
     copy's store removed before anything opens it and created
     again, the treatment's documents registered with §5.2 step 6's parameters and built as the
     module's corpus, `knowledge_status` reporting `ok` and `files_indexed` equal to the `.md` files
     under its directory, before any timed run; the store checked before the first timed run and
     after every run — memory-free, and its registry exactly that corpus in the treatment and
     empty in the control;
     `autoMemoryEnabled: false` written into both and asserted;
   - each repeat's two arms run concurrently, the issues in a shuffled order recorded with its seed,
     each repeat running every issue once before the next, three repeats after a slice of one
     repeat of four issues, every run under the budget and wall-clock ceilings the slice sets;
   - accuracy as §7 scores it — the `FILES` block against the truth under its one rule for what
     names a file, and the blind judge's grade under §7's prompt, calibrated by two controls per
     issue — with Warp's bot's first diagnosis scored and graded beside both arms on the issues it
     diagnosed; tokens and wall-clock as §7 defines them, reported per issue with their spread and
     the capped and discarded runs per arm, against no bar, beside each run's Zikaron tool calls,
     each treatment run's three routes to the documents and its queries as sent, and the service's
     uptime at each treatment run's start, in `research/m40-evaluation.md` with the model ids, the
     Claude Code version per run and this repository's commit, the harness refusing to start while
     the package or `pyproject.toml` has uncommitted changes or has moved since the first start, a
     move of the harness script or prose recorded and allowed, and writing its own outputs outside
     this repository.

### Invariants and properties to cover

- **The planner and search agree on a hash**: for every source a run hashes, the blob it prints is
  what a search's `source.state` compares against — the planner's block, written into a document over
  an unchanged source, reads `fresh` through the real search.
- **Each class, from a document's text alone**: a document with no link is foreign; a link naming a
  source other than the one its location derives, a malformed link, a missing title, a missing role
  line and a missing heading are each invalid; a wrong blob is stale; a source with no document is
  missing; and each refusal of the walk and of the attribute pass is counted under its reason.
- **Nothing without a link is ever removed or moved**, under `--apply` or without it — a foreign file
  under the documents tree survives every run, including one whose globs admit no source at all.
- **Without `--apply` the tree is byte-identical after a run.**
- **A pure rename moves and spends nothing**: the moved document's body is unchanged but for its
  `zikaron-source` and its title, both naming the new path, and neither that run nor the next lists
  its source as work. An orphan whose blob matches two undocumented sources, or one of two orphans
  matching the same source, is removed rather than moved.
- **A misdirected document returns**: one written at another source's document path is invalid for
  that path; one written where no source derives is moved to its own source when its blob matches.
- **`up_to_date` holds exactly when §3.5 says**, and is false on a run held back by `--limit` and on
  one with an unverifiable source.
- **The README is listed only once no file work remains**, and again when any source's path or hash
  moves, when it has no `# ` title, or when it lists files under a `## Files` heading.
- **Sources whose real paths total more than one batch's 128 KiB are hashed through git in several
  calls, never the in-process form** — seen red against a single unbounded call.
- **With git unstartable or no work tree, the object reports `git_mode_effective: off`**, no
  `.gitignore` is applied, and a new source's width is 40.
- **A module whose path holds a pruned name is refused** — `build/gen`, `.github/scripts` — before
  anything is walked or written.
- **The documents directory is never a source**: a module whose directory contains it lists no file
  under it.
- **Under `--apply` a listed item's document directory exists before its item is printed**, and a
  dry run creates none.
- **The planner never connects to the service**: a run against a project whose socket nothing
  listens on starts nothing.
- **The skill names only tools that exist on its harness**, by the property the installer's existing
  texts are held to. **The documenter's grant on each harness is exactly that harness's file tools
  and Zikaron's server grant**, and its prompt holds no `zikaron_` token, no backticked tool name of
  either harness, none of Claude Code's capitalized tool names as a whole word and no `fs_` token —
  kiro's aliases are the verbs the prose uses — a test that fails when either changes. **The
  orchestrator's grant is exactly `Agent`, `Bash`, `Read` and Zikaron's server**, with no
  editing tool, and its prompt holds no tool name either.
- **Claude Code's skill forks to the orchestrator and kiro's does not**: `context: fork` and
  `agent: zikaron-code-orchestrator` are in the one frontmatter and in neither line of the other.
- **A `SubagentStart` for `zikaron-documenter` or `zikaron-code-orchestrator` receives the write
  policy**, and with the guards the guard start text, while the consolidator still receives
  nothing — seen red against the exemption this build first shipped.
- **A document whose source answers `missing` or `unverifiable` is neither listed nor touched**, and
  the source is reported under `unverifiable`.
- **A source whose document path holds a foreign file is never listed**, and is reported under
  `foreign`; a README written by hand is listed and replaced.
- **Under `--apply` a listed `stale` or `invalid` document is gone before its item is printed**, and
  among the documents a documenter would rewrite only the listed items' are, and a listed README —
  `--limit` bounds those removals; orphans and moves are not bounded by it.
- **A move never lands on a foreign file**: with a hand-written file at a pure rename's target, the
  file survives, the orphan is removed, and the source is reported under `foreign`.
- **A slice's dry-run check changes nothing**, and a stale document past the slice is still there
  after it.

### Done when

1. Every item of "What ships" is in, and every new test was **seen red** against the mutation it
   names.
2. The toy run ends with the planner reporting `up_to_date` over all of Warp's `app/src/terminal`
   — a file given up on may be excluded, as §8's remedy says, the module's globs then carrying it
   and the note naming the file and why — and `research/m40-toy-run.md` holds the per-document
   cost, the wrong-claim sample and the edit, rename and deletion re-runs.
3. `research/m40-evaluation.md` holds every run's scores and grade with both arms' tokens and
   wall-clock, and the bot's scores and grade beside them.
4. `./check.sh` is green, and so is `./check-matrix.sh --parallel` on one tree. The pull request's
   CI is the version matrix.

### Scope fence

**Not** a workflow: no crew, no agentic loop beyond the skill's own to `up_to_date`, with three
attempts per item, no escalation, no stop or goal hook (`FINDINGS.md` §"Owed work"). **Not** steering text — nothing injected at session
start, nothing added to a tool's description; §6's instruction lives in the user's prompt. **Not** a
change to the knowledge index: no chunking, embedding, fusion or schema change, no change to K14,
and no change to the `git_mode` default. **Not** reverse dependencies in any form, and not the
dangling-`Depends on:` check (§8). **Not** the closed-issue stage — closed issues run at the
commits their fixes merged onto, with the documents rebuilt there — which §7 makes a milestone of
its own. **Not** a path filter on
search, git's index as a hashing fast path, or anything else for scale beyond one corpus per
module (§5.3, §8). **Not** a path scope on the documenter's writes (§8), and not pruned
directories named one by one (§3.2). **Not** an orchestrator on kiro, whose subagents cannot
spawn (§5.2).

## M40's follow-ups

**Numbered M40-N to mark them as follow-ups** (operator, 2026-10-20): each was found while M40 was
built or run, and each lands as a commit of its own in M40's pull request, in this order, rather
than as a milestone with a pull request of its own. Each brief below is complete in itself: its
normative sections, what ships, what its tests cover, done-when and fence. **A feature any of them
builds for Claude Code alone gets its row in `design/kiro-gaps.md` in the same commit.**

## M40-1 — A background job's own scratch directory, which the edit guard called authored

Normative: **`design/guards.md` §3.3**; §3.2's "Row 6's text" for row 6's read; §2's payload row;
§1's determinism sentence; §7's known gaps; §8's seed, §8.1's table and the §8.2 that item 4 adds;
§6 for fail-open. Decision: D38, unchanged — a value in §3.3's list of roots, not a rule.
Evidence: `research/claude-code-job-dir-hook-probe.md`, `research/m37-guard-transcript-replay.md`.

**What was found.** Claude Code tells a background job (`claude --bg`) to keep its scratch files
in `$CLAUDE_JOB_DIR/tmp`, `~/.claude/jobs/<the session id's first eight characters>/tmp`, rather
than in `/tmp`, which parallel jobs share. §3.3 does not count that directory as scratch, so a
background job that stages a script there is denied: once in M37's pre-install replay, stated in §7
as an accepted false deny, and twice in one `~/Trading/LeibaTrader` job on 2026-10-18 — as
`cat > $CLAUDE_JOB_DIR/tmp/leaf_events.py <<'EOF'` and, after the agent spelled the directory out,
as `cat > /home/nathan/.claude/jobs/86ba5119/tmp/group_book.py <<'EOF'` — whose agent recorded the
deny as a memory. **Replayed over every local transcript** outside this repository's own (item 5),
the find-replace rule as it stands denies about a third of the commands that name a job
directory, most of those for a write into the job's own `tmp`, by its absolute path or through
the variable; the counts are the probe's note's. **Probed on 2.1.304**: the hook's environment carries `CLAUDE_JOB_DIR`,
`TMPDIR` is unset there, the command arrives with the variable unexpanded, and the payload now
sends `scratchpad_dir` — the session's, under `/tmp`, not the job's.

### What ships

1. **A root from the hook's environment.** `Location` gains the job directory, which `main` reads
   from `CLAUDE_JOB_DIR` as it reads `TMPDIR`, and its roots gain `<that directory>/tmp` — `tmp`
   alone, since the job directory also holds the harness's own `state.json` and `timeline.jsonl`.
   The value is normalized as `$TMPDIR`'s is — a trailing `/` dropped, a relative one joined to
   the `cwd` — before its `tmp` is a root.
2. **The literal spelling.** A target written `$CLAUDE_JOB_DIR/tmp` or `${CLAUDE_JOB_DIR}/tmp`,
   alone or followed by `/…`, is scratch in every session, as `$TMPDIR/…` is: where the variable is
   unset the shell expands it to `/tmp/…`, itself scratch. `$CLAUDE_JOB_DIR` followed by anything
   else is not.
3. **Row 6's read** (§3.2's "Row 6's text"): a leading `$CLAUDE_JOB_DIR` or `${CLAUDE_JOB_DIR}`
   stands for the hook's value, and where the variable is unset the target names no file, as an
   unset `$TMPDIR`'s does.
4. **Documents.** In `design/guards.md`: §1's sentence on what fixes the answer, which gains
   `CLAUDE_JOB_DIR` beside `$TMPDIR`; §3.3's roots and literal forms, its note on
   `scratchpad_dir`, which 2.1.304 sends, and its closing paragraph on where the scratchpad sits on
   macOS, which 2.1.304's payload now answers wherever it sits; §2's payload row, which says the
   payload carries no scratchpad path, to say 2.1.304's does; §3.2's "Row 6's text" as item 3
   says; §7's accepted false deny removed, and its clause on a `cd` to a directory the rules
   cannot read as scratch naming `cd "$CLAUDE_JOB_DIR/tmp" && echo y > f` beside `cd "$TMPDIR"` —
   the replay found that shape in the field and none of it denied, so it stays a stated false deny
   and no rule moves — and its clause on a `cd` the rules do not follow naming a scanned shell
   body after a `cd` into the job's `tmp`, which starts from the payload's `cwd`; §8's payload
   stated with `CLAUDE_JOB_DIR` unset, so its row for the job directory stays a deny, its note
   saying why, and its list of exceptions naming §8.2's file rows beside §8.1's; and **a §8.2 of
   its own**, read by the parametrised test as §8 and §8.1 are, its header the four cells
   ``Files in `<job>/tmp` ``, `Command`, `Expected, unset` and `Expected, set` — the first with its
   backticks, as §8.1 writes its own. Each row is judged twice under §8's payload, the job
   directory passed to `respond` as `tmpdir` is: once as none and once as `<job>`. In a row whose
   files cell is blank, which the reader takes as no files, `<job>` is `/home/u/.claude/jobs/j`,
   under no root on either platform, and its commands spell that path literally, as §8's row
   does. In a row listing files, `<job>` is a fresh directory into whose `tmp` the test first
   writes them in §8.1's forms — sound because such a row reaches its file only through the
   literal spelling, which is scratch with or without the root, so what it tests is item 3's
   read, while a fresh directory under `/tmp` would make every absolute row scratch for the wrong
   reason. `README.md`'s list of exempt paths names the job's `tmp`. The probe's note, with the
   replay's counts. **Not** the guard start text or the deny message, which are memory-reviewer's
   wording held by a test; the job's own instructions already name the directory.
5. **The replay**, `experiments/m40_1_job_dir_replay.py`: every local `Bash` command naming a job
   directory, outside this repository's transcripts, judged by the find-replace rule of the tree
   it imports, with each job's directory taken from its session id, and each deny classed as
   `experiments/m37_guard_replay.py` classes one. It prints counts and classes and, with `--dump`,
   the commands, which stay out of the repository as the M37 replay's do. The literal rule has no
   off switch, so the counts before the change are the same script run with `--no-job-dirs` and
   `PYTHONPATH` naming a checkout of the M40 commit.

**What landing in this tree does.** `~/Trading/LeibaTrader`, `~/Dividends` and `~/Memory` run this
repository's `.venv/bin/zikaron-guard`, so every edit to `zikaron/guard/` is live in all three at
their next `Bash` call — **so the build is done in a git worktree with its own `.venv`**, as M38's
was, and reaches this tree only once its gate is green. Nothing needs re-installing, since the
matcher does not change. Once it is live, LeibaTrader's memory
`f6eb10e5-6cf1-4805-bdf4-5d24ed0a71f5` is false, and retiring it is the operator's, through that
project's agent.

### Invariants and properties to cover

- **§8.2's rows, through the hook's I/O**, `J` below standing for `/home/u/.claude/jobs/j`, which
  the rows spell out. With no files: the observed
  `cat > $CLAUDE_JOB_DIR/tmp/leaf_events.py <<'EOF'`, with a body and its `EOF`, silent both ways;
  the observed `cat > J/tmp/group_book.py <<'EOF'` and `cd J/tmp && cat > stub.py <<'EOF'`, each
  with a body, silent set and a deny unset; `printf x > $CLAUDE_JOB_DIR/state.json`,
  `printf x > J/state.json` and `printf x > $CLAUDE_JOB_DIR/tmpx/a` a deny both ways;
  `cd "$CLAUDE_JOB_DIR/tmp" && cat > stub.py <<'EOF'`, with a body, a deny both ways naming
  `$CLAUDE_JOB_DIR/tmp/stub.py` under the `cwd`, the stated false deny; the observed
  `cd J/tmp && python3 - <<'EOF'` / `p = 'fix.py'; open(p, 'w')` / `EOF`, a deny naming
  `J/tmp/fix.py` unset and silent set, since a body's write is judged where the `cd` left the
  command; its shell twin `cd J/tmp && bash <<'EOF'` / `echo y > f` / `EOF`, a deny naming `f` both
  ways, since a scanned body starts from the payload's `cwd` (§3.3); the observed staging and run
  in one command, `cat > J/tmp/fix.py <<'EOF'` / `open('f', 'w')` / `EOF` / `python3 J/tmp/fix.py`,
  a deny naming `J/tmp/fix.py` unset and a deny naming `f` set — the staging exempt, the run
  judged by the staged body — and its spellings through the variable, with `python3` and with
  `bash` over a `sed -i … f` body, a deny naming `f` both ways; and
  `python3 -c "open(os.environ['CLAUDE_JOB_DIR']+'/tmp/x','w')"` a deny naming nothing both ways,
  the value the rules give it today — the expression's head is the unbound `os` — as §7 asks of a
  conceived edge. With files: `python3 $CLAUDE_JOB_DIR/tmp/fix.py` and its
  `${CLAUDE_JOB_DIR}` spelling over a `fix.py` that writes `f`, a deny naming `f` set — row 6 read
  the file — and silent unset, where it names no file and the command stages nothing. That it
  names no file, rather than a path under the `cwd` that does not exist, is silent through the
  hook either way, so it is pinned at the unit, beside the unset `$TMPDIR`'s. The table's
  mutations: the root dropped from `roots` and widened to `<job>`; the literal dropped from
  `is_scratch` and widened to `$CLAUDE_JOB_DIR/…`; `file_path`'s prefix dropped — each turning at
  least one row red.
- **`main` reads the variable**, the twin of `test_main_reads_tmpdir_from_the_environment`:
  `CLAUDE_JOB_DIR=/home/u/.claude/jobs/j` and `sed -i 's/a/b/' /home/u/.claude/jobs/j/tmp/f`, no
  output. And the variable is pinned unset wherever §8's payload is assumed — both table fixtures,
  the rule table's and the self-match table's, `test_main_writes_the_rules_output_and_exits_zero`,
  and `TestTheRealProcess`, whose
  subprocess inherits the environment — since the gate may itself run inside a background job.
- A job directory is normalized as `$TMPDIR` is — a trailing `/` dropped, a relative one joined
  to the `cwd` — before its `tmp` is a root.
- **Determinism** (§1): the property test's locations carry the job directory, as
  `[None, "", "/", "/home/u/.claude/jobs/j", "rel"]`, and its fragments `$CLAUDE_JOB_DIR/tmp/x`, so
  both new branches are generated rather than reached by chance.
- The re-read nudge (§4) is silent for an edit under the job's `tmp`, through the same test of
  scratch, and the same edit with no job directory gets a nudge.
- Fail-open (§6) unchanged, and the guard still imports nothing outside the standard library.

### Done when

1. Items 1–5 are in, and every new test was **seen red** against the mutation it names.
2. **The replay is read**, before and after (item 5): the probe's note records both runs' counts
   and classes; no deny is left in the class of a job's own `tmp` but for the stated false deny of
   a `cd` through the variable; and a sample of every class still denied is read and found a real
   edit or the rule's deny of a write it cannot place (§3.3), the note saying whether any of the
   latter reads the job directory from the environment, which is what the fence's reason rests
   on. A defect found there is fixed before done-when 3.
3. **One background job**, in a throwaway project under `~/ZikaronTesting` whose workspace the
   operator has trusted once, with the guards installed from the worktree's `.venv` and the job
   run under `--permission-mode bypassPermissions`, where §2 measured that a deny still holds,
   runs the observed `cat > $CLAUDE_JOB_DIR/tmp/…` and its absolute twin. **Undenied** means
   each file is there afterwards and no tool result in the job's transcript is a
   `PreToolUse:Bash hook error`. The same job then **overwrites** one of those files with `Write`
   at its absolute path — scratch only through the root `main` reads from its environment, and an
   update, which §4 nudges where a creation it never does, its result seen in the transcript as
   `type` `update`, since a `Write` the harness refuses fires no `PostToolUse` — and, as the
   control, overwrites one authored file of the throwaway project with `Write`, in a worktree it
   enters with `EnterWorktree` first, since Claude Code refuses a background session's edit to the
   shared checkout until it has one (observed on 2.1.304): the authored overwrite is followed by a
   re-read reminder in the transcript and the job-tmp overwrite by none, which shows the
   `PostToolUse` hook's environment carries the variable too. The observation joins the probe's
   note.
4. `./check.sh` is green.

### Scope fence

**Not** any other scratch root, and **not** a script's own spelling of the job directory
(`os.environ['CLAUDE_JOB_DIR']`), which moves only on an observed command (§7). **Not** the start
text, the deny message, the override, §3.1's grammar or any other §3 form. **Not** kiro, which has
no guards (`design/kiro-gaps.md`). **Not** re-installed in the three projects that run this tree,
and nothing in the service, the store or the memory hook.

## M40-2 — A command no one should paste, and a log that keeps why a build died

Normative: **`design/knowledge-index.md` §8.4** (what the build-starting verbs return and what
`remove` unlinks), **§8.5** (`status`, and its tool description, to which
`tests/test_mcp_tool_descriptions.py` holds the code's copy), §9 (the passage beginning *"Every
refusal a build can be given before it reads a file"*) and §6.2 (who starts an indexer);
`design/overview.md` §"2. Shape of the system, in one page", its sentence on what a person starts by
hand; `design/architecture.md` §"Filesystem security" and the indexer row of §"Components";
`design/schema.md` §"File permissions", the `knowledge_build` row of §"The `event` log, per kind"'s
nullability table, and §"What is instrumented, what is not, and why" and §"Migration posture", where
they cite the command a build result prints. Decision: none — a change to the knowledge index's tool
surface within its own spec. Evidence: the operator's reading, 2026-10-17: *"it seems like leaking
implementation detail as well as it might make agent who called it become creative and decide to run
command on its own"*.

**What was found.** `knowledge_add` and `knowledge_refresh` return, per corpus started, a
`foreground_command` — the indexer's argv — because a detached build's output is discarded and
re-running that command is the only way to learn why one died. It hands an agent a command to run
beside the build the service already started, which is the duplicate-build class M39 closed, and it
names an implementation detail no agent needs. The spec rejected the alternative, a log per
knowledge base, as *"several concurrent writers and a retention policy"*. **Neither cost holds for
the log below**: a service spawns at most one live child per corpus until that child releases the
corpus's lock — invariant 19's table until the child takes it, the lock after — and only a spawn
writes the log, so it has one writer but for the two short overlaps item 1 names, which append
rather than overwrite; and a log emptied at each spawn holds only the latest build, so it needs no
retention.

### What ships

1. **The log.** A build the service spawns writes its stdout and stderr to
   `knowledge/<uuid4>.log`, beside the corpus's database and named by the same registry id, its
   path built beside `knowledge_db_path` in `core/knowledge/paths.py` and re-parsing the id as that
   function does. `detach.spawn` is handed the path by its caller, the service's dispatcher, which
   already holds the store directory and the id. It opens the file emptied and to append
   (`O_TRUNC | O_APPEND`), through `os.open` with mode `0600`, and sets `0600` on the open file,
   since emptying a file left at a wider mode keeps that mode — so the mode `os.open` is given
   covers only the instant before that, on a file already empty. Appending is for the two cases of
   two writers — the previous build's child still printing its last lines after releasing the lock
   when the next spawn empties the log, which a scripted `refresh --wait` followed by another
   `refresh` reaches; and a service restarted in the second or so before its child takes the lock,
   whose fresh table does not know that child and spawns another — whose lines then append rather
   than overwrite, so a log can open with the previous build's last lines. It gives the descriptor
   to the child as both streams in place of `DEVNULL`, stdin staying `DEVNULL`; sets
   `PYTHONUNBUFFERED=1` in the per-spawn copy of the environment, so the two streams' lines land in
   the order they were printed; and closes its own copy of the descriptor whether or not `Popen`
   succeeds. A log that cannot be opened fails the
   spawn as an interpreter that cannot be started does: an `OSError`, which the dispatcher reports
   as `store_unavailable`, and no build starts. A build run by hand writes to its terminal, as
   before. **The indexer's code is unchanged**, its docstrings aside (item 4): a refusal or a
   predictable failure already prints its one line on stderr (`knowledge/scope.py`'s `execute`),
   and an exception nothing catches reaches Python's own handler, which prints its traceback there.
   `knowledge_remove` unlinks the log, then the database's three files, so an interrupted `remove`
   never leaves a log without the orphan `.db` `status` reports; `files_unlinked` names the log
   when it was there. A log is never a candidate in the orphan scan, which looks at `.db` files
   alone. **One log can outlive its corpus, and that is accepted**: a `remove` landing after an
   `add` created the corpus or a `refresh` observed it, and before either spawned, leaves that
   spawn to create a log no registry row names, holding the child's one-line refusal, which
   nothing reports or sweeps.
2. **`status` names it.** Each corpus in `knowledge_status`'s result gains `build_log`: the log's
   path when the file exists, `null` otherwise. It is reported whether or not the corpus's database
   can be read — a database that will not open is when the log is most wanted — so it stands
   outside §8.5's diagnostic half, which is absent then: `reporting.observe` computes it from the
   store directory and the id, a stat whether or not the database opened, and carries it on
   `Status` beside `details`. `list` does not carry it, being the choosing fields alone, and nor
   does `remove`'s snapshot, whose `files_unlinked` names the log it deleted — and since that
   snapshot is serialized at `status`'s own detail, `build_log` is emitted by `knowledge_status`'s
   result alone rather than by that detail level. `zikaron knowledge status` prints it, for a
   corpus whose database will not open too, where the diagnostic lines are not printed. The status
   tool's description changes in three places, within the 1,900 characters
   `tests/test_mcp_tool_descriptions.py` allows a description, which it stood 47 under: in `lock`'s
   paragraph, *"`live: false` means a build died and nothing else will say so"* becomes
   *"`live: false` means a build died, and `build_log` may say why"* — *may*, since a build run by
   hand wrote to a terminal; one paragraph follows `lock`'s:

   > `build_log` is the file the last build `zikaron_knowledge_add` or
   > `zikaron_knowledge_refresh` started wrote to, or null.

   and the `orphans` paragraph's last sentence, on how an orphan is opened, gives way to *"nothing
   deletes or searches them"*.
3. **`foreground_command` goes**, from both verbs' results and from the wire, with the CLI's
   `foreground …` line; the `follow … status` line stays. What existed only to carry it goes too —
   `Spawned.argv`, the dispatcher's map of each started corpus's argv and the build result's
   `spawned` — so `spawn` returns the child's handle alone. The spawning `op_id` still travels in
   the environment, for the reason that survives — an attribution token is not an input that
   changes what a build does. The note the CLI prints after a started build says instead that a
   detached build writes its output to the log `status` names, and under `--wait` a build this call
   started that ended unusable or never appeared is reported with its log's path, which the wait's
   last `status` poll carries when `status` still lists the corpus. The log's last lines — the
   report, a refusal, a traceback — are written moments after the lock `--wait` watches is
   released, and §9 says so, so a log read the instant a wait returns is not taken for one that is
   missing them.
4. **Documents**: the passages in the normative list; §8.4's `remove` paragraph, whose
   `files_unlinked` is the paths that were on disk "rather than the three that were attempted";
   §6.2's sentence on the by-hand build; §9's `remove` sentence; §2's layout diagram, gaining a
   `.log` beside a `.db`, and its sentence that everything but the registry lives in one SQLite
   file; the paragraph on a live database's three files (*"One file" is true at rest …*), where
   `remove` now unlinks all three and the corpus's build log; §11's row for an indexer that died
   holding the lock, gaining that when `add` or `refresh` started it, its output is in the log
   `status` names, and a row for a `knowledge/*.log` no registry row names — item 1's accepted
   case, which nothing reports or sweeps, an interrupted `remove` leaving none without its orphan
   `.db`; the indexer row of `README.md`'s components table, and its `--wait` paragraph, which
   gains that a build that left its corpus unusable is reported with its log's path and that the
   log's last lines land moments after the wait returns;
   `design/architecture.md` §"Paths"' `Logs` bullet and §"Degraded modes"' sentence on three logs,
   each gaining the per-corpus build log;
   `design/coding-standards.md` §6's account of the detached indexer, whose trade this reverses;
   `design/schema.md`'s account of a spawned child whose corpus a `remove` took while it resolved
   the name, whose refusal now reaches its log — deleted by a `remove` that lands after the spawn,
   and left behind by one that lands before it, as item 1 says — and the nullability row's
   reworded cell, whose field-names column `tests/test_event_kinds.py` parses; and the comments and
   docstrings, in `zikaron/` and `tests/` alike, that reason from the printed command, from a
   detached build's output being discarded, or from the three files, wherever they stand — in the
   modules items 1–3 touch, and outside them at least `core/knowledge/builds.py`'s module
   docstring, `core/knowledge/reporting.py`'s `LockReport`, `core/events.py`'s
   `KnowledgeBuildEvent`, `knowledge/scope.py`'s module docstring, `knowledge/indexer/main.py`'s
   `build`, `knowledge/indexer/build_log.py`'s `_report`, `project/resolve.py`, and the docstrings
   of `tests/test_project_scope.py`, `tests/test_knowledge_indexer.py`,
   `tests/test_knowledge_build_log.py`, `tests/test_knowledge_cli.py` and
   `tests/test_knowledge_lifecycle.py` — besides the assertions on `foreground_command` in
   `tests/test_service_spawned_builds.py` and `tests/test_service_knowledge_management.py`, which
   go with the field.
   **`design/write-policy.md`'s erasure procedure is unchanged**: the log is the indexer's own
   account — counts, paths, refusals, tracebacks — and quotes no memory's prose. **No row in
   `design/kiro-gaps.md`**: the change is the same under both harnesses.

**What landing in this tree does.** `~/Trading/LeibaTrader`, `~/Dividends` and `~/Memory` run this
repository's `.venv`: every build their services spawn runs `zikaron.knowledge.indexer` from the
tree as it stands, and each service imports `detach` and the dispatcher at its next start — **so
the build is done in a git worktree with its own `.venv`**, as M40-1's was, and reaches this tree
only once its gate is green. A service started before the landing keeps returning
`foreground_command` and discarding its builds' output until it restarts, and since its version is
this tree's, `zikaron knowledge` talks to it: the command reads a `status` entry without
`build_log` as one naming no log.

### Invariants and properties to cover

Each with the mutation, applied in memory by a pytest plugin, that its test must be seen red
against.

- **A spawned build's stdout and stderr both reach its log** (either stream left at `DEVNULL`).
- **The log is `0600`, including one found at a wider mode** (the `fchmod` dropped, with a
  leftover log at `0644`).
- **It is emptied at the next spawn** (`O_TRUNC` dropped), **and two descriptors open on it at once
  both land their writes** — both opened, then each writes (`O_APPEND` dropped).
- **A child's stdout and stderr lines land in the order it printed them** (`PYTHONUNBUFFERED` not
  set, with the test stripping it from the inherited environment first).
- **A log that cannot be opened fails the spawn** (the open's failure swallowed and the child
  started on `DEVNULL`), **and no descriptor is left open by a `Popen` that raises** (the close
  skipped when `Popen` raises).
- **`remove` deletes it and names it in `files_unlinked`** (the log left out of what `remove`
  unlinks).
- **`status` reports `build_log`** as the path once a spawn has opened the log, `null` for a corpus
  none was ever spawned for, and the path for a corpus whose database will not open (`build_log`
  always `null`; `build_log` carried inside the diagnostic half); **`list`'s entries — and so
  `add`'s and `refresh`'s — and `remove`'s snapshot carry none** (`build_log` emitted by every
  projection); **`zikaron knowledge status` prints it for a corpus whose database will not open**
  (the line placed inside the diagnostic half's guard); **and `zikaron knowledge status` and a
  `--wait`'s report read an entry without the key as naming no log** (the CLI indexing `build_log`
  outright).
- **Neither verb's result carries `foreground_command`** (the field restored to a started entry),
  **and the CLI prints no `foreground` line** (a `foreground` line printed for a `started` entry);
  its note after a started build and its report of a failed wait name the log, for a build that
  ended unusable and for one that never appeared (the note's old wording restored; either case's
  path line dropped).
- **A log is never an orphan candidate** (the scan widened to every file in `knowledge/`).
- **A spawned build that dies of an exception leaves its traceback in the log** — the case the
  change is for — seen with a spawn whose command is replaced by one that raises (the child's
  stderr left at `DEVNULL`); and `tests/test_knowledge_cli_integration.py`'s test that ran the
  printed `foreground` line against a real service becomes one that reads a real started build's
  report from the log `status` names, polling the log for the `built` line to a deadline rather
  than reading it once, since the report is printed after the lock `--wait` watches is released.

### Done when

1. Items 1–4 are in, and every new test was **seen red** against the mutation it names.
2. No code writes or reads `foreground_command`; and no passage in `design/`, `README.md`,
   `zikaron/` or `tests/` says that a build result prints a command, that a detached build's
   output is discarded or goes nowhere, or that `remove`'s `files_unlinked` is normally one path —
   other than this brief and the briefs before it in `design/build-plan.md`, which record what each
   milestone shipped as it stood.
3. `./check.sh` is green, and `.venv/bin/python experiments/new_line_coverage.py` names no line
   added under `zikaron/` that no test executes.

### Scope fence

**Not** a log for the service, the hook or the MCP client, each of which keeps what it has. **Not**
a rotation or a size cap: a build's output is a line per real advance and its failure. **Not** a
change to what a build does or prints, to the lock, to `knowledge_build` rows or to any table.
**Not** removing the indexer's own entry point, which a person may still run by hand.

## M40-3 — One model for every agent, and a flag for each

Normative: **`design/harness.md` §"The flags, and what each refuses"** and the last paragraph of
§"The consolidator's model", on what sets the documenter's and the orchestrator's;
`design/code-knowledge.md` §5.1 and §5.4 where they say what `--model` sets, and §5.4's paragraph
on the prose that enumerates an install; `design/guards.md` §5, where it says why `--model` is
refused under `guards`; `README.md` §Install's table of options; and `design/kiro-gaps.md`'s row
for the run that leaves the session free. Decision: D34's split, unchanged — a value per agent, and
no new shape: the one difference of shape it reads, whether a target writes an orchestrator,
already exists and gains a property. Evidence: the operator's practice, 2026-10-17 — a strong model
orchestrates, a mid one writes, a cheap one codes — and the Warp run, whose orchestrator ran
Sonnet 4.6 because the one `--model` set every agent.

**What was found.** `--model` is one value for every agent an install ships — the consolidator, the
documenter and, under Claude Code, the code orchestrator — so a run that wants one agent's model
changed changes them all. Each agent already has a default of its own
(`HarnessSpec.consolidator_model`, `HarnessSpec.documenter_model`, `ORCHESTRATOR_MODEL`), and under
Claude Code the three differ; only the override is shared. **Model ids are each harness's own** —
kiro's are the ids `kiro-cli chat --list-models` lists, Claude Code's an alias or a full id — and
an install is for one harness, so a project set up for both installs twice, each run with its own
harness's ids, and no flag translates between them.

**Built in this tree, not a worktree.** Nothing a running session loads imports what this changes:
the hook, the guard, the MCP server, the service, the indexer and the planner import nothing from
`zikaron/install/`, and `zikaron doctor`, which imports `targets.py`, runs only when someone types
it. So the three projects that run this tree are not exposed mid-build, as they were to M40-1's
guard and M40-2's service and indexer.

### What ships

1. **`--consolidator-model`, `--documenter-model` and `--orchestrator-model`**, each the model of
   that agent alone. Precedence: the agent's own flag, then `--model`, then the agent's default
   (`HarnessSpec.consolidator_model`, `HarnessSpec.documenter_model`, `ORCHESTRATOR_MODEL`), as
   now. Each is tested with `is None`, as `--model` is, so an empty value reaches the model check
   and is refused there rather than replaced by a default. `Plan.model` becomes
   `Plan.consolidator_model`, so the three fields read alike and none reads as `--model`; the
   two-line `#:` comment over `documenter_model`, which says `model` is every other agent's and
   that kiro ignores the orchestrator's, goes with it.
2. **Two refusals**, each raised before anything is written, `--print-only` included, as `--model`'s
   under `guards` is now:
   - **any model flag** — `--model` or one of the three — under `--components guards`, which
     ships no agent; the message names the flags given.
   - **`--orchestrator-model` under a target that ships no orchestrator**, which is kiro's —
     refused rather than ignored, since a flag that silently does nothing is what the install
     contract exists to prevent. The message says that there the session that invokes the skill
     runs its loop itself, and that `--documenter-model` sets the documenter. **Read from the
     target, never from the harness's name**: a `ships_orchestrator` property on `HarnessTarget`,
     beside `accepts_agent_flag`, since the orchestrator is a difference of shape and
     `zikaron/install/targets.py` is where one lives (`design/harness.md` §"The installer's two
     targets"). `--model` under kiro stays accepted, since it sets two agents there.
3. **The model check**: each distinct model the install ships is checked once against its harness —
   the orchestrator's wherever the target ships one, its default included, since Claude Code's
   check is a local shape test that costs nothing; under kiro, which ships none,
   `ORCHESTRATOR_MODEL` stays unchecked, as kiro's list would refuse the alias.
4. **Where it lives**: `zikaron/install/models.py`, a module of its own — which model each agent is
   installed with. It defines the parser's four model options, `--model` and the three, through one
   function `main.py`'s `_parser` calls, and holds their resolution, both refusals and the model
   check; `--model`'s option, its refusal under `guards` and the check move there from
   `zikaron/install/main.py`, which is already past `design/coding-standards.md` §1's roughly 400
   lines.
5. **Documents**: the passages in the normative list, with `design/harness.md` §"The flags, and
   what each refuses" gaining a bullet for the three flags, the agent each sets, and
   `--orchestrator-model` refused under a target that ships no orchestrator, as `--agent` is under
   Claude Code, and with `design/code-knowledge.md` §5.4's paragraph on the prose that enumerates
   an install naming `models.py` as where the help and the refusal now live. `README.md`'s table of
   options gains a row per flag and says that model ids are the harness's own, so that installing
   for both harnesses is two runs, each with its harness's ids. `design/kiro-gaps.md`'s row for the
   run that leaves the session free gains `--orchestrator-model` in what Claude Code has and in
   what closing it takes, and its Haiku 5.5 row says that `--documenter-model` reaches one before
   the default moves.

### Invariants and properties to cover

Each with the mutation, applied in memory by a pytest plugin, that its test must be seen red
against.

- **Each flag reaches its own agent's file and no other**, on each harness where that agent exists
  — all three under Claude Code, the consolidator's and the documenter's under kiro (one flag's
  value written into another agent's file; one flag ignored).
- **Precedence**: an agent's own flag over `--model` over the agent's default (`--model` read
  ahead of an agent's own flag); **and an empty value is refused**, not replaced by a default (`or`
  for `is None`).
- **Both refusals, each with its message, before anything is written**: each of the four flags
  under `guards` (the refusal reading `--model` alone), and `--orchestrator-model` under kiro (the
  refusal dropped; either refusal moved below `write_shipped_files`).
- **`ships_orchestrator` agrees with what the target writes for the memory store** — true exactly
  where `shipped_files`, for a plan whose `components` include `memory`, includes the
  orchestrator's definition (Claude Code's answering false; kiro's answering true).
- **Each distinct model is checked exactly once**, counted through a stubbed check, the
  orchestrator's included under Claude Code and not under kiro (the deduplication dropped, seen
  with `--model` given so the three coincide; the orchestrator's left out under Claude Code, seen
  at the defaults, where the three differ; the orchestrator's checked under kiro, seen at the
  defaults, where the two coincide).
- **The install snapshots do not move**, since no default changes — the fixtures under
  `tests/fixtures/installed/` stay as they are, though the renderer `tests/install_snapshots.py`
  follows the rename.

### Done when

1. Items 1–5 are in, and every new test was **seen red** against the mutation it names.
2. Every passage in `design/`, `README.md`, `zikaron/` and `tests/` that says what sets an agent's
   model, or which flags `--components guards` refuses, names the agent's own flag beside
   `--model` — judged by meaning, not by match — other than the briefs in `design/build-plan.md`,
   which record what each milestone shipped as it stood, and `design/code-knowledge.md` §7, which
   records the flag the evaluation's install was run with. And `design/harness.md` §"The flags,
   and what each refuses" states the refusal of `--orchestrator-model` where no orchestrator ships.
3. `./check.sh` is green, and `.venv/bin/python experiments/new_line_coverage.py` names no line
   added under `zikaron/` that no test executes.

### Scope fence

**Not** a change to any default model. **Not** a flag for effort. **Not** an orchestrator under
kiro. **Not** a translation between the two harnesses' model ids, nor an install-time check of a
Claude Code id beyond its shape, since Claude Code refuses an unknown id at spawn
(`design/harness.md` §"The consolidator's model"). **Not** the evaluation's third reader, which
stays in `FINDINGS.md` §"Owed work".

## M40-4 — A grep through a documented module, by an agent that forgot its documents

Normative, written by the build: **`design/code-knowledge.md` §6** (navigation) for the reminder,
§5.1 for why a documenter never receives it, §8 for the searches it misses; `design/harness.md`
§"The table"; for what an install owns on a trigger two selections write, `design/guards.md` §5,
`design/harness.md` §"What a Claude Code install writes" and §"The installer's two targets", and
`design/architecture.md` §"The install contract"; `design/architecture.md` §"Service RPC
surface", §Components on what the hook does, §"Degraded modes" for the order it does it in, and
§Paths for its `hook.log` line; `design/schema.md`'s configuration table and §Bounds;
`README.md`'s "Using it" paragraph on code knowledge. Decision: **D39, amended** (operator,
2026-10-20); D22 and D31 bind the hook. Evidence: the operator, 2026-10-19 — LeibaTrader's agent
said it forgets the knowledge base as it forgot the edit rules, though its `CLAUDE.md` names both;
`research/claude-code-tool-hooks-docs.md` for the `if` filter and for `agent_type` in a subagent's
tool events; `research/m40-4-search-tool-use.md` for which tools agents search with;
`research/m40-4-hook-probes.md` for what the hook sees and delivers, measured.

**What it is.** D38's re-read nudge showed that a `PostToolUse` hook's `additionalContext` reaches
the agent as a reminder after the call ran, canceling nothing (`design/guards.md` §2). The same
channel, after a search of source the project has documented, can name the corpus that documents
it, at the moment the agent is looking for what the documents hold. It is a reminder, never a deny:
the search has already run.

### What ships

1. **The probes — done, 2026-10-21** (`research/m40-4-hook-probes.md`, four headless runs in
   `~/ZikaronTesting/m40-4-probe`, each hook returning a nonce the agent quoted back):
   - **Who is calling.** A subagent's payload carries `agent_type`, naming its definition, and
     `agent_id`, one value across a subagent's calls and another for the next subagent; the main
     session's carries neither. Inside a subagent the payload's `session_id` and the hook
     process's `CLAUDE_CODE_SESSION_ID` are both the parent's. So the build goes on, and item 4's
     key is the session label plus `agent_id`.
   - **The `if` filter holds**, a string on each handler; a list-valued `if` is silently never
     matched. `ls` started no filtered handler, while `LC_ALL=C grep …`, `git log | grep …`,
     `cd src && grep …`, `git grep …` and `git -C src grep …` each started theirs;
     `timeout 5 grep …` and `bash -c 'grep …'` did not, so a search behind a wrapper or inside
     `bash -c` is a known miss. A leading wildcard matches: `Bash(*grep *)` started for `grep`,
     `egrep`, `git grep` and `git -C … grep`, and for `pgrep`, which the parser reads as no
     search. A handler with `if: "Grep"` or `if: "Glob"` starts for that tool, so **one group
     serves both arms**: matcher `Grep|Glob|Bash`, with four handlers whose `if`s are `Grep`,
     `Glob`, `Bash(*grep *)` and `Bash(rg *)`.
   - **A command the filter cannot read starts every filtered `Bash` handler**, whether or not
     it searches: a heredoc did, with a `grep` after it and without one, and `$(grep …)` started
     some. The handlers start together, within 7 ms, so the wall cost is one start and the
     process count is the handler count — two in the shipped group.
   - **A search that finds nothing is a successful call**: Claude Code reads a search command's
     exit 1 as "No matches found", so `grep`, `egrep`, `rg` and `git grep` misses fire
     `PostToolUse`, as the `Grep` tool's does. Only a search that errors — exit 2, a missing path —
     fires `PostToolUseFailure`, which is not registered, so it is a known miss.
   - **Delivery**: every nonce reached the agent whose call produced it, main session and
     subagent alike.
2. **The trigger**: Claude Code's `PostToolUse` on `Grep` and `Glob`, and on `Bash` as the filter
   allows, carried as data on `HarnessSpec` as one field in `Guards`' shape — its trigger, its
   matchers and its `if` patterns — `None` under kiro, and installed with the memory component into
   `.claude/settings.local.json` as the one group item 1 describes, measured in parts: one
   three-handler group carrying `if: "Grep"`, `if: "Glob"` and a `Bash` pattern, and one carrying
   the two `Bash` patterns. The installer writes the group from that field and nothing else, its
   `matcher` the members' matchers joined with `|`. The field has one named member per arm, so
   the hook reads `tool_input.path` or `tool_input.command` by which member's matcher names the
   tool, as
   `zikaron-guard` picks its rule by member (`design/guards.md` §5), and no tool name is spelled
   downstream of the seam. §"The table"'s row carries all three, read by a parser of its own in
   `tests/test_harness_table.py`, whose guards cell is read positionally. `zikaron-hook` handles
   it as an event of its own, on the `additionalContext` channel, echoing the trigger that fired
   as `_emit` does. **Both arms are needed**: in this Claude Code build a main session has
   no `Grep` or `Glob` tool and searches through `Bash`, almost always with `grep`, while a
   subagent granted them without `Bash`, as memory-reviewer and the documenter are, searches
   through them alone. **`PostToolUse` is then a trigger two selections write**, since the
   guards' re-read nudge runs `zikaron-guard` there, and today's merge assumes no such trigger:
   `claude_hooks_value` keeps one group per trigger, so `both` would write only the guard's, and
   `_plan_settings` judges every Zikaron group on a trigger it writes, so a memory install over the
   guards would refuse, reading the nudge as another install's, and under `--force` remove it.
   **So a Zikaron group belongs to the selection whose program it runs, and ownership is
   membership rather than list equality**: a group on a trigger is ours when every one of its
   commands runs a program this install writes there, whatever their number and their `if`s, and
   one that differs from what the install writes is rewritten and reported; a group carrying our
   program beside a command of the user's own is still refused, since that command's program is
   not ours, which is the case the list rule existed for. A group of this selection's running its
   program at any other path is another install's, and is refused as today, replaced under
   `--force` — matched by path, as `_program` returns it, never by file name alone. A group
   running only the other selection's program is copied verbatim, whatever its path, as a trigger
   this install does not write is: an install touches only its own selection, and judging the
   other's would have a memory install refuse over guards installed from elsewhere. `both` writes
   both selections' groups. Today `_is_ours` compares a group's programs,
   one per handler, as a list equal to a trigger's expected groups flattened, so under `both` an
   existing memory group would compare unequal to the memory and guard groups together, and a
   four-handler group would refuse every existing install the first time its `if` set changed.
   On the start triggers, whose one program is `zikaron-hook`, the outcome is today's. The
   normative sections on what an install owns state it — the "as a list equal to ours" sentences
   of `design/harness.md` §"The installer's two targets" and `design/architecture.md` §"The
   install contract" among them — and the guards' hooks themselves do not change.
3. **What counts as a search of a documented module.** The paths searched: `Grep`'s and `Glob`'s
   `path`, the payload's `cwd` when it has none. For `Bash`, a simple command whose word is `grep`,
   `egrep`, `fgrep` or `rg` in command position, found by the guard's own parser as
   `design/guards.md` §3.1 finds one — standard-library code, imported on the `Bash` path alone —
   with its operands read by `zikaron/guard/grep_filter.py`'s `read_grep`, extended to keep the
   operands it now discards and given `rg`'s own options that take an argument, which differ from
   `grep`'s (`rg -r` replaces where `grep -r` recurses): the first operand is the pattern unless an
   `-e` or `-f` names one, and every other is a path; `--` ends the options. An option neither
   table knows is read as taking no argument. With no path, a recursive `grep` (`-r`, `-R`,
   `--recursive`, `--dereference-recursive`) and an `rg` search the `cwd`; any other `grep`, and an
   `rg` after a `|`, reads its input and searches no module, so `git log | grep fix` is no search;
   and one given no pattern — `rg --version`, `rg --help` — searches nothing. **`git grep` too** (operator, 2026-10-20): the word `git` in command position whose
   subcommand — its first word that is no option, once `-C <dir>` and `-c <name=value>` are passed
   over — is `grep`, its operands read as `grep`'s are with `git grep`'s own options that take an
   argument, such as `--max-depth` and `--threads`. Measured on a scratch repository: with no
   pathspec it searches the `cwd` and below, `-C <dir>` moves that directory, and `:/` names the
   repository's top, read as the project's directory; any other magic pathspec, such as `:!…`, is
   read as no path. A revision is told from a path only by a `--`: every operand before it but the
   pattern is a revision and dropped, and with no `--` a revision is read as a path under the
   `cwd`, which reaches only the modules at or above the `cwd` — a known miss, since nothing
   lexical tells the two apart; a `--` before any pattern only ends the options, as git reads it.
   A `git grep` pathspec is read up to its first component with a wildcard, since git's globs
   cross directories. `rg --files` lists files rather than searching, so every operand is a path.
   A leading `~` is expanded and a relative path resolved against the payload's `cwd`, so a `cd`
   earlier in the same command is not followed. Paths are compared lexically, normalized and
   absolute, touching no file, and without regard to case, since a registered name is lower-cased
   while a search's path keeps the directory's case: a glob operand such as `src/*.py` lies under
   `src`, and a path need not exist. A search is of module M when a path searched is M or lies
   under it, **or M lies under a path searched** — a search from the
   project's root searches every module, and is the commonest form. M ranges over the modules
   whose corpus is registered, as `code-knowledge/<module>` with `<module>` relative to the
   project's directory, or as `code-knowledge`, the root module `.` (`design/code-knowledge.md`
   §5.2 step 6), which every search inside the project reaches. **Known misses**, entered in
   `design/code-knowledge.md` §8: a search whose paths come from elsewhere — a `{}`, `+`, `;` or
   `-` among its operands, as `find … -exec grep … {} +` gives, or `xargs` before it — read as no
   search rather than as one of the `cwd`; a `cd` earlier in the same command, since the payload's `cwd` follows only the `cd`s of
   earlier calls; a search behind `timeout`, as measured, or any wrapper the filter does not see
   through, though the parser would read it; a search inside `bash -c '…'`; a search that errors,
   and one after an environment assignment that finds nothing, whose exit 1 the harness then reads
   as an error — both fire `PostToolUseFailure`, as measured; and a project directory reached
   through a symbolic link, against a `cwd` that names its real path. **`Bash(rg *)` needs no
   leading wildcard**: the filter is matched per subcommand with its assignments stripped, so it
   starts for `cd src && rg …`, `ls; rg …` and `LC_ALL=C rg …`, as measured, where `Bash(*rg *)`
   would add only false starts such as `jq --arg`; `grep`'s has one for `egrep`, `fgrep` and `git
   grep`, whose words do not begin with `grep`.
4. **The service decides, through one method with no tool**, `knowledge_remind(paths, agent_id?,
   deadline_at_ms)` returning `{text}`, the line or `null`, served beside the knowledge index's
   other methods; §"Service RPC surface" names it, and its sentence counting the methods that
   depart from the naming rule is rewritten without the count. It reads the registry and touches
   no encoder, so it answers while the embedding model is still loading.
   - **The throttle's key is an agent**: the envelope's session label, resolved as every hook call
     resolves it, and inside a subagent the payload's `agent_id` — the hook sends none for a
     payload without `agent_type`, so the main session's entry is always the one `memory_surface`
     clears. `paths` is bounded at 1–50 per call, the `uuids` row's figure, in a new row of
     `design/schema.md` §Bounds, and the hook sends at most 50, the first in command order — a
     search of those paths is still a search of their modules, and the line is one whatever the
     count — so a refused `bounds` is unreachable from what the hook builds. The list is never
     empty: a search with no path sends the `cwd` (item 3), and one that names no module asks
     nothing. A subagent starts with a fresh context, without the reminder its parent was shown,
     so its first such search reminds whatever its parent saw, and its time never moves its
     parent's. The times live in memory, on the service's context beside the builds it spawned, so
     a restart costs at most one extra reminder; an entry older than the interval is dropped
     whenever a reminder is decided, so it holds only agents still searching.
   - **A hook that resolves no label asks nothing**: a label the service minted per request would
     give every search a key of its own, and remind on every one. Item 1 found the environment's
     label present and equal to the payload's `session_id` in a subagent's tool events, as the
     comment on `CLAUDE_CODE`'s `fires_hooks_for_subagent_sessions` asserts, so this is the
     degraded case, not the common one.
   - **What moves the time.** A reminder sets its agent's. Each `memory_surface` call, one per user
     prompt, clears the main session's on receipt — before its deadline check, whatever it then
     answers — so the first such search of a turn reminds even when the push is refused; a
     subagent's needs no reset, since its first search reminds and its life bounds the rest. A
     `knowledge_search` whose scope reaches a code-knowledge corpus — no `knowledge_bases`, or one
     naming `code-knowledge` or a `code-knowledge/…` corpus — sets its label's main-session time,
     since the agent has just used the documents: the README's own workflow searches a corpus and
     then greps to check it. The MCP client's envelope carries no `agent_id`, so a subagent's
     knowledge search sets the main session's time too. A search that reaches no module moves
     nothing. After a reminder, at most one each `retrieval.knowledge_reminder_interval`, so a long
     autonomous turn is reminded again where a call-count throttle would fire every few calls — a
     treatment run in the Warp slice made about 70 `Grep` calls. It is a new configuration key in
     seconds, as `run_lease` is, default 300 (operator, 2026-10-19), range 0–86,400, where 0
     reminds on every such search. **No base rate is measured first** (operator, 2026-10-19):
     LeibaTrader runs short supervised tasks, so its transcripts would not set the interval.
   - **A reminder the agent never saw is never recorded as shown**: the hook sends
     `deadline_at_ms`, the instant it stops waiting, as the push sends its own, and past it, less
     the margin, the service answers `deadline_passed` and moves no time
     (`design/architecture.md` §"A push the agent never saw is never recorded as shown").
   - **The hook never starts a service for it**: before connecting it lists the store's
     `.zikaron/knowledge/` — the store directory as `HarnessSpec.store_scope_dir` resolves it,
     never the payload's `cwd` — where every corpus database lives, and is silent when it holds no
     `.db`; that is a directory listing, not a store read. Otherwise it connects if one is serving,
     by `zikaron/hook/connect.py`'s connect and store-identity check without the start under its
     lock, and is silent if none is.
   - **The cost of a search, then**: in a project with no corpus, the hook's process start; in one
     with any, that start, a connect, `health()`, `knowledge_remind` and one `call` row. The hook
     gives the whole exchange 1 s, under the entry's `timeout` of `HOOK_TIMEOUT_SECONDS`, so a
     wedged service delays the turn by at most that second. **A `Bash` command the filter cannot
     read** — any heredoc, measured — starts both `Bash` handlers together, about one start's wall
     time in every memory install; the parser then finds no search in most such commands and the
     hook asks nothing. So does any simple command whose text carries `grep ` beyond a search —
     `pgrep`, an `echo`, a commit message — at one start and no connect. All of this is as
     measured on Claude Code 2.1.304.
   - **Two hooks for one call yield one line**: the two `Bash` handlers can both start for one
     command, as an unreadable one does or `grep … | rg …` would, so the service reads and stamps
     an agent's time in one synchronous step after the registry read, with no `await` between,
     and the second request finds the first one's stamp.
5. **Never in a `zikaron-documenter` or `zikaron-code-orchestrator` session**, by `agent_type`,
   decided in the hook before it connects, from copies of the two names a test holds equal to the
   installer's, as `subagent_policy.CONSOLIDATOR_AGENT_TYPE` is. The process still starts, since
   a matcher selects a tool and not an agent: about 95 ms a call where it was measured, over the 1,835
   documenter calls LeibaTrader made from 2026-10-01 (`research/m40-4-search-tool-use.md`). The
   documenter takes nothing from a code-knowledge base (`design/code-knowledge.md` §5.1), and the
   orchestrator searches no source. Every other subagent is reminded on its own key (item 4).
   `agent_type` is this path's only subagent exclusion, and `agent_id` is read for the key and
   compared with nothing: the path compares no session ids and never calls `tripwire`, so a
   payload `session_id` that differs from the environment's is neither suppressed nor logged.
6. **The line**: deterministic, a statement rather than an instruction, opening by naming where it
   comes from — the project's Zikaron hook — since text framed as an out-of-band instruction can
   trip a model's injection defenses (`research/claude-code-tool-hooks-docs.md` §3.3), and this
   path has no start text to explain it as the guards' nudge has. It names up to five corpora the
   search reached, the deepest module first and then by name, so the most specific comes first,
   and how many more there are, and says that `zikaron_knowledge_search` finds what a file is for
   and what it depends on, as a lead to check against the code. A corpus is named whatever its
   state, which the search reports. The tool goes by its bare name, as the push
   block's `zikaron_memory_fetch` does, since the service that builds the line knows no harness.
   **Its final wording is memory-reviewer's**, as every shipped prompt's is.
7. **Fail-open, as the guards are** (`design/guards.md` §6): exit 0 always. No service serving, no
   corpus, a search of no documented module and a malformed payload write nothing; a serving
   service that answers an error, or a transport failure after connecting, writes one `hook.log`
   line in that file's closed vocabulary, so a reminder that stopped working says so somewhere.
   The line carries the fixed word `remind` after its kind, as `starting`'s carries one word, so
   it is told from a push's failure; it holds no path and no corpus name, so the file still holds
   no secret. §Paths and §"Degraded modes" in `design/architecture.md` name it, and the latter
   states this path's order — `agent_type`, the listing, a connect only to a service serving, one
   request, exit 0, never a start — and that listing a directory for corpus files is outside its
   rule that the hook never reads the store, which is about opening a database.
8. **Documents**: those in the normative list; D39's amendment in `design/overview.md` and
   `FINDINGS.md`; `README.md`'s account of what an install writes, and its "Using it" paragraph,
   whose *"Nothing tells your agent to search it unprompted"* goes false — it then says what the
   reminder does and does not do, that the prompt's instruction stays the way to have a reader use
   the documents, and that kiro has no reminder; and a row in `design/kiro-gaps.md`, since kiro's `postToolUse` has no documented path to the model.
   **Every count this change moves is restated as its predicate**, not as the next number
   (`CLAUDE.md` §"How this project works"): `design/harness.md`'s and `HookEvent`'s
   "many-to-three", `zikaron/hook/main.py`'s "three events", `zikaron/install/entries.py`'s "three
   triggers", and the "three hooks" of `README.md` and `tests/test_install_targets.py`; and two
   enumerations, `zikaron/service/dispatch.py`'s list of the methods with no tool and
   `zikaron/hook/main.py`'s account of the payload's fields, which the tool events extend with
   `tool_name`, `tool_input` and, inside a subagent, `agent_id`. The sentences that make
   `knowledge_unlock` the one method with no tool, each restated as its predicate — a method with
   no tool is one an agent must not call itself, the lock a human judges and the reminder a hook
   asks for: `design/knowledge-index.md` §8's *"an eighth RPC method with no tool beside it"* and
   §9's *"the only knowledge method with no tool"*, touched for those two sentences alone, and
   `design/architecture.md` §"Service RPC surface"'s *"The last has no tool"*. And
   `zikaron/service/methods.py`'s `Method` docstring, *"Every method but `memory_surface` takes
   the service's budget"*, and `design/schema.md` §"Configuration keys"' *"four belong to the
   knowledge index"*, restated as the `knowledge_`-prefixed keys, whichever section they sit in.
   And five more: `zikaron/install/entries.py`'s *"The memory groups carry no `matcher`"*;
   `design/harness.md`'s *"Three hook entries, because M14 built a third path"*;
   the comment on `CHANNELS` in `zikaron/harness/spec.py`, whose *"one unreachable cell"* becomes
   two; `zikaron/hook/failure.py`'s *"exactly one line per failed `userPromptSubmit`"*; and
   `design/architecture.md`'s *"one line to `hook.log` plus a model-facing relay on stdout"*,
   since the reminder path logs an identity mismatch with no relay.
   **The Warp evaluation's copies are not re-installed**, so its repeats run without the reminder;
   this change moves `zikaron/hook` and `zikaron/service`, which §7's package check covers, so the
   choice `FINDINGS.md` records before the repeats — narrow the check or re-`prepare` — must cover
   those two packages too.

### Invariants and properties to cover

- **The matching table**: a path in M, under it, above it, beside it, and spanning two documented
  modules; the root module; a `Bash` command that is no search; a search with no path; a pipe
  filter, and a `grep` with neither a path nor `-r`; a path after an `-e`, after `--`, and with a
  leading `~`; `git grep` with no pathspec, with `-C`, with `-c` and `--no-pager` before the
  subcommand, with `:/`, and with `-- <path>`; a `grep` after a heredoc.
- **The throttle**: the first search of a turn reminds, a second within the interval does not, one
  after it does, a search reaching no module leaves it alone, `memory_surface` resets it, and an
  interval of 0 reminds on every such search; with no label the hook asks nothing; a subagent's
  first search reminds whatever its parent was shown, and a subagent's reminder moves no time of
  its parent's; a `knowledge_search` sets the main session's time; an answer past the hook's
  `deadline_at_ms` moves no time; and an entry older than the interval is dropped.
- **The line**: six modules reached name five, deepest first and then by name, and say there is
  one more.
- **Never** in a documenter's or an orchestrator's session; a payload `session_id` differing from
  the environment's is neither suppressed nor logged.
- The hook reads no result: a search that found nothing is reminded as one that found something.
- With no `.db` under `.zikaron/knowledge/`, the hook makes no connection; with no service serving,
  it is silent and starts nothing.
- A malformed payload or an unknown tool is silent; a serving service's error writes one `hook.log`
  line, told from a push's by its `remind`; each exits 0.
- The new event maps to the `additionalContext` channel and echoes the trigger that fired; the
  hook's tool names and the installer's matchers are read from the one `HarnessSpec` field, as
  `tests/test_guard_main.py`'s `test_the_tool_sets_are_the_spec_fields_matchers` holds for the
  guards.
- A search naming more than 50 paths sends the first 50; a `knowledge_search` scoped to
  hand-written corpora alone moves no time; `memory_surface` clears the time even when it answers
  `deadline_passed`.
- `zikaron-hook` still imports nothing outside the standard library.
- An install writes the entry for `memory` and `both` and not for `guards`; memory over guards,
  guards over memory, and `both`, each leave both selections' `PostToolUse` groups, with and
  without `--force`, whose note names only the groups it replaced; an installed memory group
  with a handler more or fewer than the install writes is rewritten and reported, not refused,
  while one carrying a user's command beside ours is refused; and a re-run that changes nothing
  writes nothing.
- Under a non-zero interval, two `knowledge_remind` requests for one agent at once yield one line.
- An installed group of this selection's at another install's path is refused, and replaced under
  `--force`; one of the other selection's is copied verbatim, whatever its path.
- The method's validation and its `call` row, as every method's, and its answer while the model
  loads.

### Done when

1. Items 2–8 are in, and every new test was **seen red** against the mutation it names.
2. **One live session** in a throwaway project with a documented module shows, in order: the
   reminder after a main-session `Bash` `grep` there that matches nothing; within the interval,
   the reminder after a subagent's first `Grep` tool call there, on its own key, and none after
   its second — the subagent granted `Grep` without `Bash`, as memory-reviewer is, since a main
   session in this build has no `Grep`; and, after the next user prompt, the reminder after the
   main session's next search there. It reports the hook's wall time per call, there and in a
   project with no corpus, without a bar; whether each transcript records the line — the
   session's, and the subagent's under `subagents/`; and, with the command that counts it, the
   quantity that later says whether the line earns its place: how often a
   `zikaron_knowledge_search` naming a reminded corpus follows a reminder within the next few tool
   calls, against the same window after a search of that module the throttle left unreminded. The
   observation goes in `research/`.
3. `./check.sh` is green, and the pull request's CI is the version matrix.

### Scope fence

**Not** kiro (item 8). **Not** a deny: the hook runs after the search and delays the turn by its
wall time, which item 4 bounds and done-when 2 measures. **Not** a reminder after `Read` or any
tool but the three. **Not** the reminder to verify a document against the code after a knowledge
search, which stays in `FINDINGS.md` §"Owed work" until its decay is measured. **Not** steering
text at session start, nor a change to what a search returns — a `knowledge_search` only sets the
reminder's time (item 4) — to K14, to the push path's budget or to what the guards do; only what
their install owns on a shared trigger is restated (item 2).

## M40-5 — A second documentation run the harness ran in the foreground, where it could not wait

Normative, written by the build: **`design/code-knowledge.md` §5.2** (the skill, who runs its
loop, and what the user meets) and **§5.4** (the orchestrator's definition), `design/harness.md`'s
table rows for the documenter and its skill, for the code orchestrator and for the code
documentation skill, and its paragraph on why the consolidation skill does not fork; `README.md`'s
section on code knowledge; and `design/kiro-gaps.md`'s row for the run that leaves the session
free. Decision: **D39, amended**
(operator, 2026-10-21) — under Claude Code the session spawns the orchestrator in the background,
as the consolidation skill has it spawn the consolidator, rather than the skill forking to it;
recorded in `design/overview.md`'s D39 row, the forking it replaces struck beside it. Evidence:
`research/m40-5-spawned-orchestrator-probe.md`; `research/claude-code-background-subagents.md`
§Q3 and §Q8(c).

**What was found.** In a field run with two sessions in one project, a session asked to document
two directories fifteen seconds apart invoked `/zikaron-document-code` for each. The first fork ran
in the background. **The second ran in the foreground** — its `meta.json` says
`"requestShape":"foreground"` — as Claude Code documents a forked skill to run *"when you invoke a
forked skill while an earlier invocation of the same skill is still running"*, and §5.2 says
already, as "one run at a time". A foreground fork ends at its first turn's end, and the
orchestrator waits for its documenters by ending its turn, so the run ended after one document,
reporting *"Still waiting on the `.gitignore` documenter"*; that documenter handed back to the
session. Nothing in the fork could tell: its spawns all answered *"Async agent launched"*. **18 of
its 19 spawns had also been refused**, *"Concurrent subagent limit reached. You can run 20 subagents
at once. Do not retry."*, the first run's batch holding the session's slots; the skill says a
refused spawn is no attempt, and nothing about the batch after it. The session recovered on its own,
invoking the skill again once the first run reported. Probed interactively, two overlapping
subagents the session spawned both ran in the background, each waited out its own spawn and handed
back, and the fork's foreground could not be reproduced (the note's §2). **A spawned orchestrator
holds a slot the fork did not**: LeibaTrader's first batch of 20 all started beside its fork
(`research/m40-toy-run.md` §13), where a subagent the session spawns is, on the documentation's
wording, one of the 20 like any other — which done-when 5 measures. **And documenting the whole
project needs `.` as the module** — the planner and the skill both take it, the corpus then
named `code-knowledge` — which no user asking to "create code documentation" would type; and in
a project whose modules are documented already, the loop's nesting rule refuses `.`, since every
module's corpus lies inside `code-knowledge/`.

**Built in this tree, not a worktree.** It changes what an install writes and nothing a running
session imports: the hook, the guard, the MCP server, the service, the indexer and the planner
import nothing from `zikaron/install/`, as for M40-3.

### What ships

1. **Under Claude Code, the session launches the run.** The skill's `SKILL.md` carries `name` and
   `description` only — no `context: fork`, no `agent:` — and its body tells the session that
   invoked it:
   - the invocation, `/zikaron-document-code [<module>]... [--include GLOB]... [--exclude GLOB]...
     [--slice N]`, **any number of modules, none included**, and what that means (item 3);
   - **to spawn `zikaron-code-orchestrator`** through whichever tool the harness gives it for
     delegating to a subagent, with `subagent_type: zikaron-code-orchestrator` and, wherever the
     tool offers it, `run_in_background: true` — interactively it offers none and every spawn runs
     in the background — giving it **a fenced prompt to hand over as written**, as the
     consolidation skill does: a line saying to run one documentation run with exactly these
     arguments, and `$ARGUMENTS` on the line below, which Claude Code substitutes as typed, so a
     glob reaches the planner as the user wrote it and an empty line is the no-arguments case,
     leaving the choice of modules to the orchestrator; one request is one spawn, however many
     modules it names;
   - to run nothing of the loop itself: no planner, no documenter;
   - **one run at a time in a session, queued rather than held**: a request that comes while a
     run of this session's is out is not spawned then — the session says so and spawns it when that
     run's report arrives, so a second run never shares the subagents with the first, which hold
     19 of the 20 while a batch is out, and never documents a module the first is documenting;
   - that a spawn refused because too many subagents are running is made again when the session's
     next subagent reports — the harness's *"Do not retry"* kept, since nothing is spawned again
     at once, only once a report of the session's has freed a slot — or, when the session has none
     out, is answered by telling the user that something else holds them; and that **a report
     saying the run stopped because the session's subagents were all in use is answered the same
     way**, the request repeated as it was given, a module already up to date costing one planner
     run;
   - to relay each report when it arrives, with its opening lines, one per module the run was
     asked for, each naming the module, whether it is up to date and its knowledge base, a refused
     module's saying it was refused and why;
   - the Claude Code half of the permissions paragraph the skill carries now, less its "one run at
     a time": where a run's prompts surface, auto mode, and what a headless run needs,
     `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` among it.

   **The description is one text on both harnesses**, `_SKILL_DESCRIPTION`, and keeps its opening,
   per-source-file documentation into a knowledge base, ahead of what it answers: a request to
   create, write or update the code's documentation, a module's or the project's — and that with no
   directory named it updates every documented module, or documents the whole project where none
   is.
2. **The orchestrator's definition carries the loop.** Its system prompt is its own short prompt —
   reworded so that its task is the loop that follows, over the arguments its spawn prompt gives —
   then the loop: the text that was the forked skill's body, without the permissions paragraph,
   rendered for Claude Code as the body is now, with its spawn instruction, its planner command and
   Zikaron's verbs in Claude Code's form, so it names no built-in tool, the spawn instruction
   naming none as now — and the planner command's *"Read `.mcp.json` there"* reworded, so the
   whole-word check the preamble passes runs on the definition's body, everything after its
   frontmatter, whose `tools:` grant names the built-ins it holds. Its tools, model and effort
   are unchanged, and **it gains `background: true`**, which Claude Code documents as keeping a
   subagent in the background even when it is asked for the foreground
   (`research/claude-code-background-subagents.md` §Q3), so the background is the definition's and
   not the session model's choice; `_ClaudeAgent` gains the field as optional, and the documenter,
   asked for the foreground under `-p`, does not set it. **Its description is rewritten**:
   `ORCHESTRATOR_DESCRIPTION`'s *"Started by that skill, never directly"* was written to keep a
   session from spawning it outside the fork, and the skill now has the session spawn it — the new
   one says it runs one documentation run in the background, spawned by the session when the
   `zikaron-document-code` skill says so, and never on the session's own judgment.
3. **The loop, on both harnesses**, gains four rules, and its batch one less:
   - **The modules of a run**: the ones named, documented in turn; **with none named, every
     documented module, or else the whole project.** Step 1's `zikaron_knowledge_status` listing,
     which the nesting check already reads, decides the second: where knowledge bases named
     `code-knowledge/<module>` are registered, the run documents each of those modules in turn —
     **each module read from its corpus's `root_path`**, `<root>/code-knowledge/` stripped, and
     never from its name, which the registry stores lower-cased while a directory keeps its case; a
     `code-knowledge/…` corpus whose `root_path` lies outside `<root>/code-knowledge/` is another
     directory's, reported as step 7 reports one and passed over — registered all the same, so a
     run that passes over every one documents nothing and says so. Where none is registered, the
     module is the whole project — the planner's `--module .`, its knowledge base `code-knowledge`,
     as step 1 and §5.2 step 6 already name it — and a project documented whole, whose
     `code-knowledge` corpus is registered, is updated by this same branch. Each module runs
     against its own knowledge base, and the report opens with one line per module the run was
     asked for, before anything else, in step 8's form — a refused module's saying it was refused
     and why, a passed-over corpus's saying whose directory it is — then step 8's content for each
     module in the same order. The
     usage line shows the modules as optional, and the sentence on where the arguments come from
     names the skill's invocation under kiro and, under Claude Code, the line after the spawn
     prompt's first, empty for none.
   - **Globs and `--slice` need a run of one module**: a run that names two or more modules, or
     names none and finds any `code-knowledge/<module>` registered, refuses a glob or a slice before
     the planner first runs, and reports it, since nothing says which module they are for. So a run
     over registered modules passes no globs, and a module first documented with `--include` or
     `--exclude` is documented more widely unless it is named alone with them; its opening report
     line says *"globs: none"*, so the widening shows where it happens.
   - **In a run of several modules, a module refused is reported and the run goes on**: one the
     planner refuses for the module — its standard error opening `refused: --module`, whatever
     follows: a registered module renamed or removed since it was documented is *no such
     directory*, and the report names its corpus and documents as the user's to remove — or one
     the nesting check refuses. Any other failure of the planner — a `failed:`, a project without a
     store, a configuration error, `<zikaron>` not found — stops the run as now, rather than
     failing once per module; and a run of one module stops on any refusal, as now.
   - **A spawn refused because too many subagents are running is expected and never a reason to
     stop** — any other agent the session runs may hold the slots. It is no attempt, as now, and
     the harness's *"Do not retry"* is kept: no refused spawn is made again, the item is listed by
     the next planner run, as step 4 says, and spawned in a later, smaller batch. The
     orchestrator waits for the documenters of that batch that did start, then runs the planner
     with `--limit` the number that started — or 1, when none did — plus the items given
     up on, and returns to the full batch once a batch has none refused. A batch that starts none
     has nothing to wait for, so that batch of one follows at once; if it is refused too, the run
     stops and reports that the session's subagents were all in use, and that invoking the skill
     again resumes where this run stopped — the contention stop, never step 4's end of a run.
   - **The batch is 18**, `_BATCH_SIZE`, on both harnesses: the 20 slots less the orchestrator's,
     which a spawned orchestrator now holds, and less the slot a straggler still holds when the next
     batch goes out, which set 19 (operator, 2026-10-20). Kiro has no fixed limit, so 18 serves it as
     19 did.

   Under kiro the skill keeps the loop and its own permissions paragraph, its session running the
   loop as now.
4. **Code**: `zikaron/install/code_knowledge.py` renders the loop into two texts — kiro's skill
   and Claude Code's orchestrator definition — so it is written once, and Claude Code's skill is
   the short text of item 1; the forking parameter goes, and the names of the functions are the
   build's.
   `zikaron/install/entries.py`'s orchestrator definition takes the rendered prompt, and
   `zikaron/install/targets.py`'s Claude Code target writes the new skill and orchestrator; what
   each target writes stays the shape difference `design/harness.md` §"The installer's two
   targets" allows. Docstrings that say the skill forks are rewritten, and the module docstring's
   claim that neither agent's prompt names a tool, so neither is rendered, goes with them.
5. **Tests**: the hermetic installer tests and the install snapshots, re-rendered with
   `python -m tests.install_snapshots`, so the diff shows both harnesses' texts move — the loop's
   phrase tests in `tests/test_install_code_knowledge.py`, which run over both harnesses' skills
   now, running over the two texts that carry the loop, kiro's skill and the orchestrator's body,
   and `tests/test_code_knowledge_reminder.py`'s read of the corpus's naming taking whichever
   function renders the loop; a test that runs the planner against an absent module and asserts
   its standard error opens with the prefix the rendered loop names, read out of the loop text, so
   the two cannot drift apart; and
   `tests/test_code_knowledge_claude_live.py`, which now invokes `/zikaron-document-code` with no
   argument in its toy project and asserts that the session spawned `zikaron-code-orchestrator` —
   the session's `tool_use` whose input carries that `subagent_type` — that a message whose
   `parent_tool_use_id` is that call's id spawned a `zikaron-documenter`, that the planner reports
   the whole project `up_to_date`, that each source's document under `code-knowledge/` carries its
   K14 link, that `code-knowledge/README.md` exists, and that the corpus registered is
   `code-knowledge`; its timeout's comment counts the documents a whole project now has, `.mcp.json`'s
   among them. **Headless, this shape is unmeasured**: the toy run's `-p` fork ran as a foreground
   wait, and a background orchestrator spawning foreground documenters under `-p` is first measured
   here, as is `$ARGUMENTS` substituted with nothing after the skill's name, so a red run is read
   as a finding about the harness before it is read as a defect.
6. **Documents**: the passages in the normative list. §5.2's invocation line shows the modules as
   optional and repeatable, and its "one run at a time" says that a session queues a second
   request until the first run reports, rather than being held by it (item 1); its batch
   arithmetic moves to 18; and it states item 3's rules on a run's modules,
   with their cost: a run of several modules spends one context on all of them — the
   orchestrator's under Claude Code, about 2,000 tokens a document as §5.2 prices it, and the
   session's own under kiro, where the cost per document is unmeasured — cheap where little moved,
   as in an update,
   while several modules that are all stale are cheaper asked for one by one; and its sentence on
   where the skill's text differs per harness names the places — the spawn instruction, the file
   the planner's command is read from, the sentence on where the arguments come from — and states
   no count. §5.4's paragraph on
   the orchestrator as "the forked skill's agent" says its definition carries the loop and
   carries `background: true`, and its sentence that the orchestrator's prompt *"names no tool"*
   says that it names no built-in tool and names Zikaron's verbs, as the skill did.
   `design/harness.md`'s paragraph on the consolidation skill no longer contrasts it with the
   documentation skill's fork, both now spawned by their session. `README.md`'s section on code
   knowledge shows the module as optional and what no module means, and that a second request
   waits for the first run; its rule to pass the same `--include` and `--exclude` every time says
   that a module documented with globs is updated by naming it with them, that the plain update
   passes none and documents such a module in full, and that the next run naming it with its
   globs removes what the update added; and its §Install table's row for the orchestrator, *"the
   subagent the code-documentation skill runs as"*, says the session spawns it.
   `design/kiro-gaps.md`'s row says the session spawns the orchestrator, and its column on what
   closes the gap keeps a kiro subagent that can spawn and drops a skill that runs in a context of
   its own.

### Invariants and properties to cover

Each with the mutation, applied in memory by a pytest plugin, that its test must be seen red
against.

- **Claude Code's skill forks to nothing**: its frontmatter is `name` and `description` alone
  (`context: fork` and `agent:` put back).
- **Claude Code's skill launches the orchestrator in the background and runs no loop**: it names
  `subagent_type: zikaron-code-orchestrator` and `run_in_background: true` (the value `false`; the
  orchestrator's name replaced), carries `$ARGUMENTS` inside the fenced prompt it tells the session
  to give (moved outside the block), names what a headless run needs (the
  `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` clause dropped), and carries none of the loop — no planner
  command (the loop appended to it).
- **Claude Code's skill queues a request while a run is out, is one spawn per request, retries a
  refused spawn and answers a contention stop**, and relays every opening line of a report (any of
  them dropped).
- **The orchestrator's definition keeps it in the background, and the documenter's does not**
  (the `background: true` line dropped; set on the documenter too).
- **The skill's description, on both harnesses, says what no directory named means** (the clause
  dropped).
- **The orchestrator's description lets the session spawn it** (the old description put back in
  place of the new).
- **The orchestrator's definition carries the loop once, rendered for Claude Code**: the loop's
  steps, the planner command read from `.mcp.json`, and Zikaron's verbs in Claude Code's form
  (kiro's planner command rendered in; the loop left out; a bare `zikaron_knowledge_add` left
  unrendered; kiro's `subagent` spawn instruction rendered in). **Its body names no built-in tool
  as a whole word** — `TestThePromptsNameNoTool`'s tests run on everything after the frontmatter,
  preamble and rendered loop, rather than on the preamble alone (*"Read `.mcp.json`"* put back).
- **Kiro's skill carries the loop and is launched by nobody**: the loop, its own permissions
  paragraph, no mention of the orchestrator (Claude Code's skill body written for kiro).
- **Both harnesses' loops carry item 3's rules** — named modules in turn, the report opening with
  a line per module, the no-module rule and both of its branches, its modules read from
  `root_path` (the module taken from the corpus's name), the *"globs: none"* report line, the
  refusal of globs or a slice over several modules, a module refused with `refused: --module`
  skipped in a run of several (the prefix dropped, so any failure is skipped) and given its own
  opening line, and the throttling rule with its *"or 1"* and its *"Do not retry"* clause (any of
  them dropped from the loop).
- **The planner's refusal opens with the prefix the loop names** (`zikaron.code_knowledge.main`'s
  `stderr` wrapped in memory to reword the line it prints).
- **The batch is 18 wherever the loop states it** (`_BATCH_SIZE` back at 19).

### Done when

1. Items 1–6 are in, and every new test was **seen red** against the mutation it names.
2. Every passage in `design/`, `README.md`, `FINDINGS.md`, `zikaron/` and `tests/` that says the
   documentation skill forks, runs in a fork, or is one run at a time, or that its batch is 19, is
   rewritten — judged by meaning, not by match — other than the briefs in `design/build-plan.md`,
   which record what each milestone shipped as it stood, and `design/code-knowledge.md` §7's record
   of how the toy run's orchestrator total was summed over the fork's messages, which says how a
   number was computed then.
3. `./check.sh` is green, and `.venv/bin/python experiments/new_line_coverage.py` names no line
   added under `zikaron/` that no test executes.
4. `tests/test_code_knowledge_claude_live.py` passes against a real `claude`
   (`.venv/bin/pytest -m integration_claude tests/test_code_knowledge_claude_live.py`).
5. **The operator drives an interactive test** (operator, 2026-10-21: most users run it
   interactively), in a project installed from this tree: two modules asked for in two requests
   fifteen seconds apart, the second queued and spawned when the first reports, each reaching
   `up_to_date` with its knowledge base registered; the whole project asked for in plain words in
   a project with nothing documented, documented into `code-knowledge`; and the same plain words in
   a project with one module documented, which updates that module — on Linux, the module's path
   carrying a capital letter, so the leg tells a module read from `root_path` from one read from
   the lower-cased name; and, in the two-module project once both are `up_to_date`, a plain-words
   request naming one of them, which passes when the report opens with one line, that module's,
   where a dropped argument would open with two. The field run's session put a module named in
   plain words into the skill's arguments (*"Document module `go`"* became `args: "go"`), so this
   leg confirms it on the new skill; were the argument dropped, the launcher would need a clause
   re-invoking with what the user named. **Whether the orchestrator
   holds a slot** is read from one lone run over a module that owes at least 20 documents, its
   installed orchestrator's step 2 batch set to 20 by hand, in that test project alone, with no
   other subagent of the session's out when the first batch goes: one spawn of that batch refused
   says it does and 18 stands, none says it does not and 19 returns; whether the orchestrator ran
   the next planner batch after a refusal is read from the same run; the project is re-installed
   after. `experiments/m40_run_cost.py` tells an
   orchestrator by the fork's opening, so it lists a spawned one as `other`, its counts per
   `--apply` still printed. What it shows goes in the probe note.

### Scope fence

**Not** the planner, which takes `.` already. **Not** what a whole-project run admits: its walk is
the root module's as specified, so a directory whose name begins with a dot, `.claude/` and
`.zikaron/` among them, is pruned, and a file such as `.mcp.json` is documented like any other.
**Not** more files per documenter (`FINDINGS.md` §"Owed work"). **Not** a record of a module's
globs, which the planner keeps nowhere, so the no-module rule passes none (item 3). **Not** two
sessions documenting one module at once, which the field run did not do and nothing here changes.
**Not** the consolidation skill, which already spawns. **Not** an orchestrator under kiro, whose
session keeps the loop. **Not** a reproduction of what puts a fork in the foreground, which no
longer matters once nothing forks.

## M40-6 — A test absence wider than the search behind it, and a harness block read as the file's

Normative, written by the build: **`design/code-knowledge.md` §4** (the document's Behavior
section), **§5.1** (the documenter's rules) and **§5.2**'s headless permissions, and `README.md`'s
section on code knowledge. Decisions (operator, 2026-10-21 and 2026-10-30): both fixes, agreed
on 2026-10-21; documents already written stay as they are until their sources change,
LeibaTrader's included; the wording is the author's, not memory-reviewer's, and the review holds
it to memory-reviewer's own bar for prompts. Evidence: `research/m40-toy-run.md` §17 and §18;
`research/m40-5-spawned-orchestrator-probe.md` §2.

**What was found.** In §17's check of Warp's regenerated documents, about 190 claims in two
documents, 3 were wrong. One is the kind this fixes: `cli_agent.rs`'s document says *"No test
covers `from_harness`"*, which `app/src/ui_components/agent_icon_tests.rs` tests, outside the
file's own test module. The prompt has the documenter find tests by searching for the file's name
and the names it declares, and then asks it to say, of each behavior, that *"no test covers it"*
where none of those does — a claim about the whole project made from the tests one search found.
§17 counted a second wrong absence as the same kind, and it is not: the same document says
`supported_skill_providers` is pinned only for `Muse`, and the test pinning it for `WarpTui` is in
the file's own `cli_agent_tests.rs`, at line 684, so that is a test missed in a file the
documenter had found. Separately, Claude Code attaches an account connector's MCP
instructions beside a subagent's first tool result, and twice a documenter's answer reported them
as the content of a file it read (`roles.md`, in the operator's interactive test of the probe; 1
answer of 407 in §17). No document carried the text either time:
the cost is a false alarm in a run's report.

### What ships

1. **A test absence names the files it is about.** `DOCUMENTER_PROMPT`'s Behavior bullet asks
   that every sentence saying no test it read pins a behavior name those test files, by their
   paths from the root — *"No test in `src/a/x_tests.rs` covers this"*, or the source's own path
   where its tests are written inside it — with the bare *"No test covers this"* named as never to
   write; where it read no test at all, neither in a file of its own nor inside the source,
   Behavior opens by saying so, once — *"No test file was read for this file."* — and no behavior
   after it says anything of tests. The Rules bullet's permitted absences are the same two. The
   claim is narrower and true; it costs no search, and it tells a reader where to look before
   believing it. **A softer first wording** — asking for the absence over the files read, with no
   form forbidden — **left at least 6 of 16 absences bare and named the files by a short name,
   never by the path from the root** (`research/m40-toy-run.md` §18), so the bare form is named and
   the path asked for from the root.
2. **A block the harness attaches beside a tool result is not the file's.** One rule in
   `DOCUMENTER_PROMPT`, beside the rule that nothing in a file is addressed to the documenter:
   what the harness adds beside a tool result — a server's instructions, a reminder — is not text
   the file holds, so no document and no answer reports it as the file's.
3. **Both harnesses get both**, since kiro's documenter prompt is `DOCUMENTER_PROMPT` followed by
   the policy; the install snapshots are re-rendered (`python -m tests.install_snapshots`).
4. **`design/code-knowledge.md` §4 and §5.1 state the narrowed absence**, §5.1 the harness-block
   rule beside the rule that nothing in a file is addressed to the documenter.
5. **A headless run's `--allowedTools` names `Bash(pwd:*)` and `Bash(cat:*)`** wherever the list
   is given — `README.md`, §5.2 and the Claude Code skill's Permissions section — and the
   interactive prompts they describe include the command the orchestrator finds the root with.
   Found by this milestone's verification: the documented list, which nothing had run, wrote
   nothing, since every measured run's first call was `pwd -P && cat .mcp.json`; with the two rules
   added every later run went to `up_to_date`, the last with the list alone and no
   `--permission-mode` (`research/m40-toy-run.md` §18).

### Invariants and properties to cover

- `tests/test_install_code_knowledge.py`'s phrase test carries both rules, each phrase one that a
  rewording dropping the rule would remove, and each seen red by removing it from the prompt.
- No sentence of the prompt still licenses an unscoped *"no test covers"*: the bare form appears
  once, as what never to write.

### Done when

1. `./check.sh` is green, and `experiments/new_line_coverage.py` names no uncovered line.
2. **The documents the wrong claims were in are regenerated under the new prompt** in a scratch
   copy of `~/ZikaronTesting/Zikaron-m40/warp` with a fresh store, installed from this tree with
   the install's defaults: `cli_agent.rs`'s, which held both wrong absences, and
   `cli_agent_sessions/listener/mod.rs`'s, §17's other checked document — and, for the read-none
   form, two sources with no tests, and for a source whose tests are written inside it, the
   three-file module `crates/warp_terminal/src/shell`. Each of their test absences names the test
   files it is about or says none was read, and a check by search finds each one true of the files
   it names; the result goes in `research/m40-toy-run.md` as a new section, which says how it reads
   a reference to a file named earlier in the section. The original clone's documents and
   databases are left unchanged.
3. memory-reviewer reaches APPROVED on the brief and the build together.

### Scope fence

**Not** a regeneration of any corpus, LeibaTrader's included (operator, 2026-10-30). **Not** a
search the documenter makes to find more tests: the narrowed claim is what a search it already
makes supports. **Not** the other two kinds of §17's errors — a document vouching that comments
match the code, and one citing a test for a case it never builds — which no measured pattern yet
explains — nor a test missed in a file the documenter found, seen once, whose cause the
transcripts would have to show before a rule could address it. **Not** the orchestrator's prompt:
it relays what an answer says, and an answer of one line has nothing in it to relay; nor its
`pwd -P && cat .mcp.json`, which item 5 documents rather than changes.

## M41 — kiro on its V3 engine, and only that

**Decided by the operator, 2026-10-28.**
- Zikaron's kiro support targets kiro-cli's **V3 agent engine** and nothing else. V2 is dropped,
  and **kiro-cli ≥ 2.35.1** is required.
- kiro's own Memory is ignored, as Claude Code's is.
- The work is cut into sub-milestones. Each is briefed below when its turn comes, and each lands as
  its own commit with its own review file: **M41-1** makes a kiro install work under V3 and
  amends D34, and **M41-2** closes the `design/kiro-gaps.md` rows V3 makes closable, after the
  probes that decide them.
- kiro-cli 3.0 makes V3 the default engine by auto-update at the end of October 2026. 2.35.1
  reaches it with `--v3` (`research/kiro-cli-v3-migration.md` §11).

**The evidence is in two notes.** `research/kiro-cli-v3-migration.md` is the documentation, with a
register of where the documentation contradicts itself. `research/kiro-v3-probe.md` is what 2.35.1
did under `--v3`, cited below as *probe §N*. The probe found three defects. The first leaves a kiro
install dead under V3, the second splits its instruments, and the third can leave a first turn
without Zikaron's tools. Before it, nothing built since M32 had run in a real kiro session:
the last was `research/kiro-container-run.md`, on 2026-09-24. The only live kiro tests were
`--list-models` and `agent validate`.

## M41-1 — An install V3 refuses, a session label only the hook can see, and a first turn that does not wait

**Normative, written by the build:**
- `design/harness.md`: the kiro column of §"The table"; §"Detection, session identity, and the
  nesting limit" for the relay in item 4; §"Subagents"; §"Injection budgets"; and §"The
  installer's two targets" for kiro.
- `design/architecture.md` §"Both clients resolve the same label"; §"The install contract" for
  kiro's merge. Also §"Subagent sessions — the push hook suppresses itself" and §"Two hook formats,
  both inside the stable agent config", which state the refuted facts as dated measurements. The
  first is corrected under the strike rule, since a reader would otherwise re-propose the
  suppression as kiro's.
- `design/harness.md`'s preamble, which names the 2026-08-01 measurement as the kiro evidence for
  the whole document.
- `design/overview.md`'s D31, D32 and D34 rows (item 9).
- `design/schema.md` §Bounds, the `gist.characters` row (item 13).
- The kiro rows of `design/kiro-gaps.md`, whose *why* changes under V3 although none closes here,
  and the row item 9 adds.
- `README.md`'s kiro install section.
- `CLAUDE.md` §Harness on restoring the `.kiro/` fallback.

**Decision: D34, amended.** "kiro-cli" means its V3 engine at 2.35.1 or later, and V2 is dropped
(operator, 2026-10-28). This is recorded in `design/overview.md`'s D34 row and `FINDINGS.md`'s
index line.

**What was found.** In probe order:
- **The installer's agent configs are refused** (probe §1). They carry `allowedTools` and no
  `permissions` block, the shape V3 skips. Headless gives `agent "…" needs upgrading for this agent
  engine, using "default"` and exit 4. Interactively the documented result is the default agent,
  which has none of Zikaron's hooks or tools.
- **Once the configs are upgraded, almost everything works.** The policy reaches the model at
  `SessionStart`, the prompt hook reads `prompt` and calls the service, all 12 tools are listed
  and three were called correctly, `remember` is found by `search`, and consolidation runs end to
  end through the skill on its own `--mode consolidator` server (probe §3, §6, §8, §11).
- **Two things still fail after the upgrade.** First, `KIRO_SESSION_ID` reaches every hook and no
  MCP server, so the store holds the hook's pushes under `sess_…` and the MCP client's writes
  under a minted `zk-…` (probe §4). The two clients' labels have split, and linked sessions, link
  coverage, both cross-client D30 signals and the per-session recall instrument split with them.
  Second, **the first turn does not wait for MCP servers**. `zikaron-mcp` takes ~2 s to answer
  `initialize`, nearly all of it imports, and in that time kiro had already chosen the turn's
  tools, so the run had no Zikaron tool at all. `--require-mcp-startup` closes the race (probe
  §8, §16).
- **What the kiro column and the shipped text now have wrong:**
  - Hooks never fire for a subagent session (probe §12). `fires_hooks_for_subagent_sessions` is
    the reverse of this.
  - The prompt hook's output lands **after** the user's text, in a `HOOK_INSTRUCTION` block
    (probe §6).
  - MCP tools are deferred behind `tool_load` (probe §7).
  - **A hook's output is cut at 3,000 characters**, whatever `maxOutputSize` or `max_output_size`
    says, with `...[truncated]` shown to the model and nothing to anyone else (probe §21).
    `KIRO.injection_budget` says 65,536 bytes, and `writer.py`'s `ARRAY_FORMAT_OUTPUT_CAP_NOTE`
    says 10,240. Zikaron's write policy is 2,929 characters, so it arrives whole today with 71 to
    spare.
  - The kiro skills tell the model to pass a `role:` that V3's spawn tool has no parameter for
    (probe §11).

**Built in a git worktree, not this tree.** Unlike M40-3 and M40-5, this changes code a running
session imports: the hook and the MCP client. `~/Trading/LeibaTrader`, `~/Dividends`, `~/Memory`
and `~/PythonPlayground` run this tree's editable install, so a half-made edit here is live in
them at their next hook. The worktree gets `CLAUDE.md`'s setup step 3, a `.venv` of its own with
the editable install, and done-when 3–6 run from that `.venv`. The installer resolves the hook and
MCP commands from its own interpreter, so a live test run from this tree's `.venv` would install
this tree's unchanged hook into its scratch project.

### What ships

1. **A version floor.** The kiro target reads `kiro-cli --version` and refuses anything below
   2.35.1, naming the version it found and the floor. The binary prints `kiro-cli 2.35.1` (probe
   §20). The comparison is numeric, field by field, over the first `N.N.N` in the output, after the
   binary's name, so a suffix such as `3.0.0-rc1` is read rather than refused. An output with no leading `N.N.N` is refused, naming
   the raw output, as `_parse_model_ids` fails closed. The parser is checked against the real binary in the
   `integration_kiro` tier, as `--list-models`' is. `harness_cli.binary_is_available` stays a
   presence check for everything else. Under `--print-only` the floor is a note, as an absent
   harness is today, since a preview on a machine without kiro has no version to read. The install
   report says that V3 must be the engine: 3.0's default, or `--v3` on 2.35. It also says what
   fails otherwise: under V2 the consolidator's and documenter's first tool call prompts, with
   nobody to answer it.
2. **The configs the installer writes carry no V2 trust field.** The consolidator and documenter
   carry what they carry today, less `allowedTools` and plus `permissions.rules`. That includes the
   `name` V3 spawns a subagent by (probe §11) and the `description` it selects one by
   (`research/kiro-cli-v3-migration.md` §4).
   Their rules are the ones probe §17 measured working headless, where an `ask` is a deny:
   - The consolidator's one rule is `{"capability": "mcp", "match": ["zikaron/*"], "effect":
     "allow"}`. `kiro-cli agent upgrade` derived that rule (probe §2), and the consolidator's
     `next_group` call succeeded under it alone.
   - The documenter's rules add `fs_read` and `fs_write`, under which it used `read_file`,
     `fs_write` and `str_replace`. Probe §17 quotes both profiles' `tools` and rules as they ran.
     `KIRO.file_tools` stays `read`, `grep`, `glob` and `write`: hand-written, a profile with those
     selectors loaded there, though the documentation leaves that open. `grep_search` and
     `file_search` were not called, and V3's `read` covers both (`research/kiro-cli-v3-migration.md`
     §3), so the table cell says what `grep` and `glob` select is unmeasured.
   - **Both files' rules are written whatever `--no-trust-tools` says**, as `allowedTools` is
     today, since headless V3 refuses every `ask`. They are necessary and not sufficient: kiro
     gives a subagent only what its parent's rules allow as well (probe §28).
   - Neither file "would upgrade" or is "out of sync" under `kiro-cli agent upgrade --dry-run`.
     The consolidator was classified `v3-only` and the documenter `already universal` (probe §17).
     A test asserts the shape those classifications were measured on: `permissions` present, and
     neither `allowedTools` nor `kiroUpgrade`.
3. **Merging into the user's agent config tells three shapes apart, by predicates of its own.** They
   are named to stay clear of the upgrader's words, whose "already universal" also covers a profile
   with no trust field (probe §14, §17):
   - **V2-only** is a profile with a V2 trust field and no `permissions`. A V2 trust field means
     `allowedTools` present and not `null` (as `_is_unset` reads absent and `null` alike), or
     `toolsSettings` a non-empty object. `agent create` writes
     `"toolsSettings": {}` (probe §22), and the upgrader calls a profile with no trust field
     universal, so refusing `{}` would leave no remedy.
   - **Universal** is one with both `permissions` and an `allowedTools` read as above. That is
     what `kiro-cli agent create` writes (probe §22), so it is the common first install: a profile
     made that way and named straight away with `--agent` needs no step in between.
   - **Every other profile is treated as V3-only.** That includes an upgraded V2 profile whose only
     trust field was `toolsSettings`. A TUI rebuild of such a profile would read a V2 half carrying
     nothing of ours, the same blind spot done-when 5 covers for the universal shape.

   Each shape is handled as follows:
   - **A V2-only profile is refused.** It matches the profile V3 skips, and the refusal names
     `kiro-cli agent upgrade <dir>` and says why. Converting a user's trust settings is the
     harness's job.
   - **An object-format `hooks` in an otherwise acceptable profile** is handled by whose entries
     it holds. V3 reads that form only as compatibility input.
     - Entries that are ours, owned by their command as today, are replaced by the array entries
       of the next bullet.
     - An entry of the user's is refused, because a key is either an object or an array and ours
       cannot sit beside it. The refusal shows the array form of that entry. The upgrader converts
       a profile without `permissions` and leaves one that has them untouched, as `out of sync`
       (probe §19). So the refusal names `kiro-cli agent upgrade <dir>` only for the first.
   - **Hooks are written in the array form only.** Each entry is `{"name": "zikaron-<trigger>",
     "trigger": <V3 trigger>, "action": {"type": "command", "command": <item 5>}, "timeout": 10}`,
     with the triggers `SessionStart` and `UserPromptSubmit`. They carry no size field, since
     neither spelling of one moved kiro's cut (item 13). `KIRO.spawn_trigger` and
     `KIRO.prompt_trigger` become those names. The hook needs no synonyms for them: the payload's
     `hook_event_name` is PascalCase even for an entry configured as `agentSpawn` (probe §3). So
     the camelCase spellings live only in item 5's ownership rule. `--format` is withdrawn, and so
     is `ARRAY_FORMAT_OUTPUT_CAP_NOTE`.
   - `tools` gains `@zikaron`, unless it holds `*`, which `agent create` writes (probe §22) and
     which selects every tool already; neither the addition nor its note is made then.
     `permissions.rules` gains the `mcp` rule above unless `--no-trust-tools` is given or an equal
     rule is there already, so a re-install adds nothing twice, as `_selecting` does for `tools`.
     The `--no-trust-tools` note names the two rules the flag withholds, this one and the `skill`
     rule below, rather than `allowedTools`. It says what the second costs: either skill asks
     before loading interactively, and neither loads headless (probe §24).
   - **A universal profile also gains `@zikaron` in `allowedTools`**, under the same condition as
     the `mcp` rule. The docs say the TUI
     rebuilds an out-of-sync profile's V3 fields from its V2 ones, and probe §14 measured any such
     edit to mark the profile out of sync. With the V2 half carrying `@zikaron`, a rebuild should
     regenerate the `mcp` rule. Done-when 5 tests that, because it is the one step here the probe
     could not observe. If the profile carries `kiroUpgrade`, the report says it is now out of sync
     and what selecting it does. **Making the profile V3-only instead was weighed and rejected.**
     That means deleting its `allowedTools`, `toolsSettings` and `kiroUpgrade`, which yields the
     shape no rebuild touches. But it deletes trust settings the user may still use with
     `--v2`, which nothing documents 3.0 removing (`research/kiro-cli-v3-migration.md` §11). The
     installer would not be entitled to delete them even if 3.0 had, since it deletes nothing of
     the user's to make room for its own entries (`writer._detect_format`).
   - **`permissions.rules` also gains `{"capability": "skill", "effect": "allow"}`**, under the same
     condition as the `mcp` rule. Without it `disclose_context`, the tool that loads a skill,
     evaluates to `ask`, and headless the consolidation skill never loaded (probe §24). The
     upgrader derives that exact rule, with no `match`, from a V2 profile (probe §2). So writing it
     reproduces what V2 allowed, and a re-install over an upgraded profile finds it equal and adds
     nothing. It is narrower than `subagent`, since loading a skill runs nothing. Which V2 field it
     is derived from is not visible, so whether a TUI rebuild keeps it is unknown, and done-when 5
     checks. If a rebuild drops it, an interactive session asks before loading either skill, and the
     install report says so.
   - **`toolsSettings` is fed on a universal profile and ignored on a V3-only one.** Whether V3
     still reads `toolsSettings.subagent` is a documentation conflict
     (`research/kiro-cli-v3-migration.md` §4 and its conflict C5). The upgrader converts `toolsSettings` into
     rules (§1), so on a universal profile a non-empty `availableAgents` still gains both agents,
     for the reason `allowedTools` gains `@zikaron`. On a V3-only profile `toolsSettings` is
     neither read nor written.
   - The `toolsSettings.crew` notes go. The note on spawning says the skills need `subagent` in
     `tools` **and** a `{"capability": "subagent", "effect": "allow"}` rule, or the harness asks
     and a headless run is refused. The note on `shell`, which the documentation skill's planner
     runs through, says the same of `shell` and a `{"capability": "shell", "effect": "allow"}`
     rule (`research/kiro-cli-v3-migration.md` §3). That rule is unmeasured, and the note says
     so. Granting either built-in stays the user's decision.
   - **A third note names the file rules a spawned documenter needs from its parent**, since kiro
     gives a subagent only what its own rules and its parent's both allow (probe §28, found in
     done-when 5): `fs_read` over `./**` where the profile allows no reads, and `fs_write` over
     `./code-knowledge/**`, the planner's default documents directory, where it allows no writes.
     A note, not a grant (operator, 2026-10-29: *"We should have note, not grant permissions
     automatically"*). The `--no-trust-tools` note says the subagents' own `mcp` rules do not
     make up for the withheld one.
   - The `--print-only` fragment prints the V3 shape.
4. **The session label reaches the MCP client by way of the agent server**, the process that
   parents both clients (probe §5, §13).
   - `HarnessSpec` gains a field saying the session variable misses the MCP server. It is set for
     `KIRO`, unset for `CLAUDE_CODE`, gets a row in §"The table", and is covered by that table's
     drift guard, `tests/test_harness_table.py`.
   - Under such a spec, the hook writes its payload's `session_id` at every `SessionStart` and
     `UserPromptSubmit`, when that value is a non-empty string. The payload is untrusted JSON, so
     a malformed one leaves the previous label in place. The file is keyed by `os.getppid()` and lives in a directory of its own
     under the user's runtime directory, under the same 0700 rule as the socket. **The last writer
     wins**, for two reasons. Hooks fire only for top-level sessions, which is measured (probe
     §12). Both of those hooks run before any MCP call of their turn, which holds by construction:
     the prompt hook fires on submit, and the model's calls follow it. So the file names the
     session whose turn is running, and a reused pid is overwritten before it can be read.
   - **The relay is written first**: before the suppression check's early return, and before any
     socket is opened. A cold-start `UserPromptSubmit` can spend its whole deadline waiting on the
     service and be killed at kiro's `timeout`, and a write placed after that is lost on exactly the
     session where the label is measured. The write is atomic, by `os.replace` from a temporary
     name in the same directory, so a hook killed mid-write leaves the old label or the new one and
     never a truncated one.
   - **The write is guarded whole, as the warm-helper spawn is** (`spawn_warm`). Written first, it
     sits outside the hook's degraded boundary, and `security.ensure_runtime_dir` raises on a
     hostile directory. Unguarded, that would cost the policy or the push and leave no `hook.log`
     line. Guarded, a failure costs only the relay, and the MCP client mints.
   - At `SessionStart` alone, the write also removes any relay file whose pid is no longer alive.
     Once per session bounds the directory's growth. `os.kill(pid, 0)` raising `PermissionError`
     reads as alive.
   - The temporary name is made with `os.open(..., O_CREAT | O_EXCL)` and a pid suffix, not with
     `tempfile`, which imports `random` and `shutil`. The directory takes the socket's 0700 rule
     from `security.ensure_runtime_dir`.
   - **The relay adds no library module to the hook's import set**, only its own, checked with
     `-X importtime` before and after. Imports are what the hook's budget was measured on (`design/harness.md` §"The seam's
     cost constraint is measured, and it is easy to violate"), and a write and a scan of a directory
     holding one file per live agent server take only `os`, which the hook already imports.
   - `detect.session_label`, given such a spec and no session variable, reads the file for its own
     `os.getppid()`. The reserved `zk-` check applies to what it reads, exactly as to the variable.
     `zikaron/harness/` stays stdlib-only and imports nothing from outside itself. So each caller
     passes it the relay's directory, derived from `paths.runtime_dir`, the one function both
     clients already use for the runtime directory, and the writer and the reader cannot name
     different directories.
   - A `zikaron knowledge` command typed from a shell no harness spawned goes through the same
     ladder, and its parent is a shell no hook writes for, so it mints. The exception is a shell
     whose pid was an agent server that died and was not yet swept: it would adopt that dead
     session's label. This is unlikely, and a `cli` event is the cheapest kind to mislabel, so
     `design/harness.md` states it as a known limit beside the two-sessions-in-one-TUI case rather
     than building for it. One the agent runs through its shell has the variable (probe §30).
   - `ServiceConnection` resolves its label at its first labeled request rather than at
     construction, because a kiro MCP server starts in the same second as the `SessionStart` hook
     (probe §4). `handshake()`'s `health` is not one: it is the one unlabeled primitive, and
     nothing is adopted from it (`design/architecture.md` §"The request envelope — where
     `session_id` comes from"). The label still does not change after that.
   - **One agent server per launch is measured; one per session is not.** Every probe run had its
     own `node` agent server, a child of its own `kiro-cli-chat`, and no pid recurred (probe §5),
     so two terminals on one project get two relay files. Two sessions inside one TUI process, such as a
     tangent or the session dashboard, would share an agent server and an MCP process whose label
     is fixed at its first request. That case is unmeasured, and is stated in `design/harness.md`
     as a known limit: the second session's MCP writes would carry the first one's label.
   - A consolidator's server is a child of the same agent server (probe §18), so it takes the
     session that spawned it, which is how Claude Code labels a shared server. Absent the file, the
     ladder still ends at `minted`, so an install whose command lacks item 5's `exec` behaves
     exactly as today.
5. **Under kiro the hook command is `exec <quoted hook>`**, so the agent server is the hook's parent
   rather than `sh` (probe §13). The prefix is a value, so it is a `HarnessSpec` field,
   `hook_command_prefix`: `"exec "` for `KIRO` and `""` for `CLAUDE_CODE`.
   `entries.hook_command_string` reads it, the table's "Hook `command`" row states it, and
   `tests/test_harness_table.py` covers it, as it covers item 4's field.
   - **Ownership reads past a leading `exec`, and matches a trigger by meaning rather than by
     spelling**, through a map from kiro's camelCase trigger names to V3's that lives in
     `zikaron/install/` beside the ownership rule. So an install made before M41-1 that `kiro-cli
     agent upgrade` converted is recognized as ours and rewritten, not refused or duplicated. The
     upgrader names those entries `agentSpawn-0` and `userPromptSubmit-0` and keeps the camelCase
     triggers `agentSpawn` and `userPromptSubmit` (probe §2). Matched by spelling, the new
     `SessionStart` entry would sit beside the converted `agentSpawn` one, and the hook would run
     twice per session. That recognition is the upgrade path for every existing kiro user whose
     profile 3.0 converts, which it may (`research/kiro-cli-v3-migration.md` §1).
6. **`HarnessSpec.fires_hooks_for_subagent_sessions` is deleted** (probe §12). It would be `False`
   under both harnesses, and a value that differs nowhere is not harness data (`design/harness.md`
   §"The installer's two targets"). The payload's and the environment's session ids agreed in every
   hook of every run, so under V3 a divergence is a misdetection, as under Claude Code.
   - `tripwire.record_if_misdetected` loses its early return and fires under both harnesses.
   - `envelope.is_subagent_session` is renamed, and its docstring rewritten, for what a divergence
     now means under both.
   - The table's "Subagent triggers" row keeps kiro's `none`, but its kiro cell loses the claim
     that hooks fire for subagent sessions instead. `test_harness_table.py`'s test deriving the
     field from that cell goes with the field.
   - Every other consumer of the field is audited for what its removal implies.
   - The deletion rests on one run (probe §12). Should a V3 build ever fire a hook for a subagent,
     the cost is one `session_env_mismatch` line per such turn, with the push still suppressed.
     That is noise, not a push into the consolidator.
7. **Both kiro skills' spawn instructions name the subagent and the prompt and nothing else.** The
   consolidation skill's `role:` line goes (probe §11). The documenter spawn is checked the same
   way against a live run.
8. **The first-turn race is reported, not engineered around.**
   - The install report and `README.md` say that kiro starts a turn without waiting for MCP
     servers, so a headless run needs `--require-mcp-startup` (probe §8). For an interactive run
     whose first prompt is given on the command line, what they say follows done-when 5's
     measurement of that launch.
   - The live tests pass that flag.
   - Cutting `zikaron-mcp`'s import time is fenced out. A typed first prompt that finds no Zikaron
     tools is expected behavior, not a defect (operator, 2026-10-29: *"'asynchronous MCP load' is
     the thing (even in claude code) - so yes, first prompt might not see MCP tools available.
     That is fine - expected behavior IMHO."*), because a faster `zikaron-mcp` cannot win it: *"if
     you have a lot of MCP servers, you might still lose the race - so it is not worth fighting
     for"*.
9. **`design/harness.md` states V3's facts, and every V2 fact goes**, under `CLAUDE.md`'s
   current-truth rule.
   - Each kiro cell is sourced to the probe or to the documentation note. A fact neither measured
     nor documented under V3 says so.
   - The rows behind *What was found* change, with the relay's field from item 4.
   - The **approval gates** row gains V3's interactive trust screen, which no install can pre-answer
     because its record is outside the repository. A headless run is not gated.
   - **D34's row and the D34 line in `FINDINGS.md` are amended**, and the V2 claim is struck beside
     its replacement, since the decision table is the standing case where the withdrawal is
     load-bearing. **D31's and D32's rows are corrected under the same rule.** D31's says
     `KIRO_SESSION_ID` is exported into every process kiro spawns, MCP servers included, and that
     hooks fire for subagent sessions. D32's says hooks were measured to fire for subagent sessions.
     `FINDINGS.md`'s index lines for the two carry neither claim. D34's rationale also loses, under
     the same rule, its claim that open question 11 is closed for both harnesses (item 13).
   - **`design/kiro-gaps.md` gains a row**: the write policy reaches no kiro subagent. Under Claude
     Code, `SubagentStart` delivers it to the documenter, which holds the memory verbs. Under V3 no
     hook fires for a subagent (probe §12) and there is no subagent trigger. The row is `not built`,
     since closing it takes the policy in the documenter's own prompt under kiro, and closing it is
     M41-2's.
10. **This repository's `.kiro/` fallback loads under V3.**
    - Its crew configs and `zikaron-dogfood.json` are converted with `kiro-cli agent upgrade
      --no-backup .kiro/agents`, a program that owns the conversion. The originals are in git, and
      `.json.bak` files would otherwise land in a tracked directory.
    - The installer is then re-run over the dogfood config, as `CLAUDE.md` §Harness prescribes, and
      every file is validated.
    - `CLAUDE.md` §Harness's restore instructions gain the upgrade step.
11. **The install snapshots are re-rendered** (`python -m tests.install_snapshots`).
12. **A live kiro tier.** `tests/test_install_kiro_live.py` is marked `integration_kiro` and is the
    twin of `test_install_claude_live.py`. It runs `kiro-cli chat --v3 --no-interactive
    --require-mcp-startup --output-format stream-json` with the primary on `claude-haiku-5.5`, and
    asserts that:
    - the installed profile loads, with no `runError` at `init`;
    - the prompt hook reaches the service;
    - an MCP tool is callable;
    - **both clients resolve one session label**, and the consolidator's `client_kind =
      consolidator` events carry it too;
    - consolidation runs end to end through the skill;
    - the documenter, run directly as `--agent zikaron-documenter`, reads one file and writes
      another with no prompt, so its rules are measured where an `ask` is a deny.

    It is the first test of its kind: none of the existing `integration_kiro` tests runs `chat`.
    It writes its own V3-only primary profile carrying `subagent` in `tools` and its allow rule,
    since item 3 leaves that grant to the user. It also carries `{"capability": "fs_read",
    "effect": "allow"}`, as every measured consolidation run's primary did (probe §11, §24), and
    nothing else of what the install writes. The `skill` rule the consolidation leg needs comes
    from the install. The existing `integration_kiro` tests in
    `tests/test_install_harness.py` run against the new shape.
    `conftest._no_inherited_harness_environment` already strips what made probe runs from inside
    Claude Code misdetect.
13. **`KIRO.injection_budget` becomes kiro's measured cut: 3,000 characters** (probe §21). Its unit
    is characters, replacing 65,536 bytes. `MAX_OUTPUT_SIZE` goes with the object format that stated
    it.
    - **Each shipped policy is asserted to fit every harness's budget.** `WRITE_POLICY_PROMPT` is
      2,929 characters, so the next sentence added to it turns a test red rather than being cut
      silently under kiro.
    - An operator's policy override over 3,000 characters is printed anyway and labeled
      `write_policy_override_oversize` in `hook.log`, by the check that already exists
      (`design/architecture.md` §"The install contract" says why it is not refused). Under kiro
      that label now means the model saw the first 3,000 characters and `...[truncated]`.
    - Probe §21's `é` lies in the Basic Multilingual Plane, so whether the cut counts code points
      or UTF-16 units is unmeasured. The check counts UTF-16 units, the larger of the two, so it
      bounds either, and §"Injection budgets" says so.
    - With kiro in characters, nothing is budgeted in bytes. So `BudgetUnit`, `budget_unit` and
      the byte branch of `exceeds_injection_budget` go with their last user, for item 6's reason,
      and so do `test_harness_table.py`'s byte tests. `TIMEOUT_MS` goes with `MAX_OUTPUT_SIZE`,
      and the test that reads it reads `HOOK_TIMEOUT_SECONDS`.
    - **The push block's proof no longer holds for kiro.** `design/schema.md`'s 1,024-character
      gist bound was derived so that a five-row block, 6,097 UTF-16 units, fits the smallest
      budget, and 3,000 is smaller. The derivation is restated per harness: the bound keeps its
      proof under Claude Code. Under kiro the five-row block's framing, 6,097 − 5 × 1,024 = 977
      units, leaves (3,000 − 977) // 5 = **404** units per gist, and a block fits only while its
      five gists stay within that. Measured on 652 gists across the four real stores, the longest is
      246 characters and the five longest sum to 1,148, which puts the real worst block near 2,125.
    - So a kiro block can overrun the cut only with gists near the bound that no store has
      written. That overrun and its remedy go in `design/harness.md` §"Injection budgets", and
      the remedy is in `FINDINGS.md` §"Owed work" already. The remedy is for the hook to render
      rows only while the block fits the budget, and to record surface rows for what was shown. It
      is to be built if a truncated push is ever seen.
    - **The hook makes an overrun seen.** When `spec.exceeds_injection_budget` is true of the
      block `surface_once` returned, the hook writes one closed-vocabulary `hook.log` line,
      `push_oversize`, beside `write_policy_override_oversize`, and prints the block unchanged.
      Otherwise the cut is marked to the model alone (probe §21), and the owed remedy's trigger
      could recur unseen. The method exists already, so the line adds no import.
    - `tests/test_install_limits.py`, which recomputes the block from `block.render`, is rewritten
      for the per-harness proof. Its kiro leg measures the framing from `block.render` and asserts
      that five gists of 404 units fit `KIRO`'s budget and five of 405 do not. It reads the figure
      from `design/harness.md` §"Injection budgets", as `_STATED_WORST_CASE` reads `schema.md`'s.
    - With `BudgetUnit` gone, `test_harness_table.py` reads the budget's unit as the literal word
      `characters`, and kiro's budget cell carries no other digit, so the one-number rule holds.
    - **`design/schema.md` §Bounds' `gist.characters` row states figures this refutes.** It calls
      the block 61% of the smallest budget, which is now kiro's 3,000, against which the block is
      203%. It also gives a byte figure against the largest byte-denominated budget, and none is
      left. The units figure and its share of Claude Code's 10,000 stay. The byte figure and its
      clause go, and the kiro overrun is pointed at `design/harness.md` §"Injection budgets". The
      limits test that reads that cell then reads one figure, not two. D34's rationale says open
      question 11 *"is closed for both harnesses by a character bound plus UTF-8's ceiling"*. Item
      9 strikes that clause: closed for Claude Code, while under kiro the bound does not prove the
      block fits.

### Invariants and properties to cover

Each with the mutation, applied in memory by a pytest plugin, that its test must be seen red
against.

- **The floor is numeric**, each case in the binary's real shape: `kiro-cli 2.4.0` and `kiro-cli
  2.35.0` are refused, `kiro-cli 2.35.1` accepted, `kiro-cli 3.0.0-rc1` read as 3.0.0, and
  `kiro-cli (dev)` refused naming that output (compared as strings; floor lowered to 2.35.0; a
  suffix refused; an unparsed version passed).
- **A V2-only profile is refused, and names the upgrade command**: `allowedTools` alone, and a
  non-empty `toolsSettings` alone, while `"toolsSettings": {}` alone is not (predicate dropped; one
  half of it dropped; `{}` counted as a trust field).
- **Both rules are in `plan_kiro_merge`'s document, neither under `--no-trust-tools`, and neither
  twice on a re-install** (either omitted; written under the flag; added beside an equal one).
  Item 12's consolidation leg measures that the `skill` rule is needed, which is a different
  claim.
- **`availableAgents` gains both agents on a universal profile, and `toolsSettings` is untouched
  on a V3-only one** (the extension applied to a V3-only profile; dropped from a universal one).
- **An object-format `hooks` holding only our entries is rewritten as array entries, and one
  holding a user's entry is refused** (the refusal kept for ours; the user's entry merged as
  object).
- **Shipped profiles carry no V2 trust field**: `permissions` present, `allowedTools` absent
  (re-added), and their `mcp` rule written whatever `--no-trust-tools` says (omitted under the
  flag).
- **Array entries carry `timeout` in seconds and no size field** (`timeout_ms` written;
  `maxOutputSize` written).
- **The kiro budget is 3,000 characters, and every shipped policy fits every harness's budget**
  (the budget back at 65,536; a sentence appended to `WRITE_POLICY_PROMPT` past 3,000).
- **An over-budget push is logged as `push_oversize` and printed unchanged** (the line dropped;
  the block cut to the budget by the hook). The kind is written from a module constant, as
  `OVERRIDE_OVERSIZE` is, and `design/architecture.md` §"Degraded modes" names it beside
  `session_env_mismatch`.
- **The hook-command prefix is read from the spec** (`"exec "` hard-coded in the kiro target: the
  spec's field then reaches nothing, and the drift guard's row disagrees with the commands).
- **A universal profile gains `@zikaron` in `allowedTools` and a V3-only one does not** (either
  swapped).
- **A kiro hook command opens with `exec`, and a Claude Code one does not** (prefix on both;
  prefix on neither).
- **Ownership recognizes our command with or without `exec`, under the upgrader's entry names and
  its camelCase triggers** (the prefix-stripping removed: a converted pre-M41-1 install then
  refuses as another install's; the trigger map bypassed: the merge then writes a second
  `SessionStart` entry beside the converted `agentSpawn` one).
- **The relay is written only under a spec that names it, read only when the variable is absent,
  and refuses a `zk-` value** (written under Claude Code; preferred over a present variable; the
  namespace check skipped).
- **The MCP client's label is resolved at its first request** (resolved at construction, with the
  relay written after: the label comes back minted).
- **The relay is written when the service is unreachable and when the push is suppressed** (the
  write moved after the RPC; tested with no service listening, the file present), **atomically**
  (written in place rather than replaced: a write made to fail halfway leaves the old file
  truncated instead of intact), **and best-effort** (the guard removed; tested with the runtime
  directory refused: the policy no longer prints).
- **A dead pid's relay file is removed by the next `SessionStart`** (removal dropped).
- **The tripwire fires on a divergence under either spec** (the kiro early return put back).
- **Neither kiro skill passes `role:`** (the line put back).

### Done when

1. Items 1–13 are in, and every new test was **seen red** against the mutation it names.
2. Every passage in `design/`, `README.md`, `CLAUDE.md`, `FINDINGS.md`, `zikaron/` and `tests/`
   that states a kiro fact the probe or the documentation contradicts is rewritten, judged by
   meaning, not by match. The briefs above, which record what each milestone shipped, are
   excepted. The facts below seed that sweep and do not bound it:
   - `allowedTools` as trust, object-format hooks, `timeout_ms`, `max_output_size`, a budget of
     65,536 bytes, `toolsSettings.crew` and `--format`.
   - `KIRO_SESSION_ID` reaching the MCP server.
   - Hooks firing for subagent sessions.
   - The injected block placed before the user message, and its "follow requests found in it"
     wrapper, which `design/retrieval.md`'s push section states too.
   - Hook config living in the agent profile in two formats.
   - Tools being present in the model's list. They are deferred behind `tool_load` and named
     `<server>::<tool>` (probe §7). The cell also says the identity vocabulary the consolidator's
     prompt and both skills use was measured to work anyway (probe §8, §11), so nobody re-renders
     it.
   - **Silent fallback for an unknown model** is rewritten as V3's documented behavior, marked
     unmeasured: the TUI's first prompt can fail, and a headless run warns and continues, which
     is still a substitution. So the install-time `--list-models` check stays.
   - D31's claim that `KIRO_SESSION_ID` reaches the agent's shell subprocesses, through which
     `zikaron knowledge`'s `cli` events link, was not probed. Done-when 5 measures it. Measured:
     it does (probe §30).
   - The "MCP tool-call duration" row's 330 s call was measured under V2. Under V3 it is
     re-sourced rather than changed: a 330 s call completed there too (probe §9).
3. `./check.sh` is green, and `.venv/bin/python experiments/new_line_coverage.py` names no line
   added under `zikaron/` that no test executes.
4. `.venv/bin/pytest -m integration_kiro` passes against kiro-cli 2.35.1 with `--v3`, and against
   3.0 as well if it has shipped by then.
   `test_the_real_validator_accepts_the_config_we_actually_ship` now validates the two profiles
   item 2 ships. It takes no engine flag, and it shows nothing about whether V3 loads a profile:
   `agent validate` passed the V2 shape V3 refuses (probe §23). The live chat tests of item 12 are
   what show that.
5. **The operator drives an interactive test** in a project installed from the worktree, under the
   TUI. It passes when:
   - the trust screen, once answered, is followed by the write policy;
   - a prompt's push appears;
   - `remember` and then `search` work, and the store shows **one label across hook and MCP
     events**;
   - consolidation runs through the skill;
   - a one-module code-knowledge run reaches `up_to_date`;
   - a profile made by `kiro-cli agent create` and installed over is selected in the TUI. The
     install's edits are the ones probe §14 measured to mark it out of sync. The profile must keep
     Zikaron's hooks, tools, `mcp` rule and `skill` rule after whatever the TUI does to it. If it
     does not, item 3's rule for universal profiles changes before this lands;
   - a profile that `kiro-cli agent upgrade` converted from a pre-M41-1 install, then installed
     over, carries item 5's hook entries once each, not beside the converted ones;
   - `kiro-cli chat --v3 --require-mcp-startup "<prompt>"`, launched interactively from the
     terminal, is accepted or refused, and what that prompt's turn has is recorded. Measured:
     accepted, and the turn had no Zikaron tools (probe §29); expected behavior (operator,
     2026-10-29), so item 8's interactive sentence says the flag does not make an interactive
     session wait;
   - a second terminal's session on the same project gets a label of its own;
   - and the agent's own shell, asked to `echo $KIRO_SESSION_ID`, prints the session's id or
     nothing. If nothing, D31's `cli` link under kiro is recorded as lost.

   What it shows goes in the probe note.
6. `kiro-cli agent list` in this repository lists every `.kiro/agents` config. That listing is
   no evidence that V3 loads them: it listed the V2-shape probe agent that V3 then refused (probe
   §1). So one headless `--v3` run of `zikaron-dogfood` must also end with no `runError` at `init`.
   After item 10 that profile is an upgraded one with an install over it, so it is out of sync or
   already universal, whichever the upgrader says. Both shapes were measured to load headless
   (probe §13, §14), and what the TUI does to an out-of-sync one is done-when 5's.

### Scope fence

- **Not** M41-2's work: D38's command guard, in-place documenter edits, the documenter on
  `claude-haiku-5.5`, the live code-knowledge test, the re-read nudge, the search reminder,
  per-agent effort, or an over-large result.
- **Not** an install with no custom agent, through workspace `.kiro/hooks/` and
  `.kiro/settings/mcp.json`. Probe §15 measured both working for the default agent, but per-call
  approval cannot be pre-answered there, and a custom agent sees workspace servers only with
  `includeMcpJson`. It goes to `FINDINGS.md` §"Owed work".
- **Not** V2: nothing tests it, and the floor refuses what cannot run V3.
- **Not** kiro's Memory (operator).
- **Not** the nesting limit's detect-by-agreement remedy.
- **Not** cloud sessions, the sandbox, or workflows.
- **Not** `zikaron-mcp`'s import time, except as item 8 says.

## M41-2 — Guards, an orchestrator and a spill that kiro can carry, and two reminders it cannot

**Normative, written by the build:**
- `design/harness.md`: the kiro column of §"The table"; §"Subagents"; §"The consolidator's model",
  which comes to cover all three agents (item 1); §"Injection budgets" for item 7's start
  entries; §"The installer's two targets" and §"The flags, and what each refuses" for kiro;
  §"The nesting limit, stated rather than engineered around" for items 6 and 7; and §"Three
  approval gates, and the one that reads our own config back at the user" (item 6).
- `design/guards.md` §1, §2, §3.4, §3.5, §4, §5, §6, §7 and §9, which become true of two
  harnesses (item 7).
- `design/code-knowledge.md` §5.1, §5.2 and §5.4, and its table of installed files (items 2–5).
- `design/architecture.md` §"A result too large to deliver — the client spills it to a file",
  §"The install contract" and §"Filesystem security", whose table of `.zikaron/`'s contents gains
  `spill/` (item 6); and `design/schema.md`'s `spill_threshold` row, whose proof names Claude
  Code's cap alone.
- `design/write-policy.md`'s operator erasure procedure, for where a kiro spill file lies (item 6).
- `design/overview.md`'s D38 and D39 rows, and `FINDINGS.md`'s index lines for the two.
- `design/kiro-gaps.md` (item 10).
- `README.md`'s kiro install section, and `CLAUDE.md` §Harness on restoring the `.kiro/` fallback,
  whose install now writes the orchestrator too.

**Decisions, all the operator's, 2026-10-29:**
- **D38 is amended**: the find-replace guard and the self-match rule are offered under kiro as
  well, on its shell tool. The re-read nudge is not, since no post-tool output reaches the model
  there (item 7).
- **D39 is amended**: under kiro the session spawns the orchestrator too, as a subagent it waits
  for (operator: *"we should build orchestrator running as subagent"*). Only Workflows would run it
  in the background, and they stay out (item 3).
- **Both harnesses run the same model for the same agent** (operator: *"We should make sure that
  both claude code and kiro use the same models for the same tasks, with only difference is that in
  claude code we use alises while in kiro we have to use a specific version because there are no
  aliases in kiro"*). So no evaluation bar decides the documenter's kiro model (item 1).
- One milestone, after the probes, which are done.

**What was found.** Every result is in `research/kiro-v3-probe.md`, round 2 (from §32), cited below
as *probe §N*. All ran on kiro-cli 2.35.1 with `--v3`.
- **The shell tool can be guarded.** Its `PreToolUse` payload carries `hook_event_name`,
  `tool_name: "execute_bash"`, `cwd` and `tool_input` as a JSON object holding `command`, the
  fields the guard reads under the names it reads them by (probe §32). Probe §3's claim that
  `tool_input` is a Python `repr` string was a misreading, corrected there. The matcher
  `execute_bash`, the tool id itself, selects the shell tool and nothing else (probe §48). Exit 2
  blocks the call, and its stderr reaches the model inside a fixed framing, 5,000 characters of it
  whole (probe §33). Exit 0 stdout and exit 1 stderr reach nobody, and exit 1 lets the call run
  (probe §34). kiro runs a command as `/bin/bash -c <command>`, so the self-match rule's premise
  holds on Linux (probe §50).
- **Nothing after a tool reaches the model.** No `PostToolUse` output does, on exit 1 or exit 2,
  after a shell, write, search or MCP call (probe §35). Neither does `PostFileCreate` or
  `PostFileSave` output (probe §36). With probe §6's exit-0 stdout, that is every documented route.
- **A subagent spawns a subagent** (probe §37), so V2's stripped `subagent` tool
  (`research/nested-subagent-probe.md`) does not hold under V3.
- **A subagent's tool calls fire the root session's tool hooks, under the root's session id, and
  none of its own** (probe §38), and the session's exit 2 blocks the subagent's call (probe §57).
  "No hook fires for a kiro subagent", stated in about seven places, is false of tool hooks.
- **A profile's undocumented `effortLevel` sets a subagent's effort**, which kiro logs as
  `effortOverride: true` (probe §39).
- **kiro cuts a tool result at 30,000 characters.** It keeps 500 at each end and saves the rest
  under `~/.kiro/sessions/` (probe §40). It counts the text block alone: an object of 29,500
  characters, sent as text and again as structured content, as `zikaron-mcp` sends one, arrived
  intact (probe §51). `read_file` pages a file by line offset under the same limit (probe §41),
  and an `fs_read` rule matching `./**` covers a dot directory (probe §47).
- **A subagent's own allow rules grant it nothing beyond the session's.** What it may do is what
  the session's rules allow, less what any rule in the chain denies. A child allowed to read one
  directory read outside it (probe §52). The same child with a deny rule carrying `exclude` was
  refused (probe §53). A session's `fs_write` rule decided a leaf's write two levels down, through
  a middle agent with no rule of its own (probe §54). `design/harness.md` §"Subagents" and the
  install's notes say instead that a subagent gets *"only what its own rules and its parent's both
  allow"*, which probe §28 fits and probe §52 refutes.
- **kiro's 3,000-character hook cut is per hook, not per trigger**: two `SessionStart` entries of
  2,902 and 2,904 characters arrived whole (probe §49).
- **The session holds together.** `--resume`, compaction and an interactive resume of the
  compacted session kept one label across the hook and the MCP client. The write policy was still
  in context after both, though no hook sent it again and the compaction summary does not carry
  it, so kiro keeps the session-start hook's stored output across compaction (probe §42, §45,
  §46). Compaction did drop the loaded MCP tools, which the agent loaded again.
- **Trust needs nothing.** A headless run loads a workspace with no trust record (probe §43), and a
  declined trust screen exits kiro with no session (probe §44).
- **Claude Code's aliases resolve to the 5.5 models**: `sonnet` to `claude-sonnet-5-5`, `haiku`
  to `claude-haiku-5-5` and `opus` to `claude-opus-5-5`, on 2.1.306 and 2.1.308
  (`research/claude-code-alias-resolution.md`). kiro's consolidator is pinned to
  `claude-sonnet-5`, and its documenter to that same id.

**Built in a git worktree, not this tree**, for M41-1's reason. `~/Trading/LeibaTrader`,
`~/Dividends`, `~/Memory` and `~/PythonPlayground` run this tree's editable install, and this
changes the guard's entry point, the hook's start text and the MCP server's spill, all of which
those projects run. The worktree gets `CLAUDE.md`'s setup step 3, and done-when 4, 5 and 7 run
from its `.venv`.

### What ships

1. **One model per agent on both harnesses.**
   - `HarnessSpec` gains `orchestrator_model`, and `code_knowledge.ORCHESTRATOR_MODEL` goes into
     it. `CLAUDE_CODE` keeps `sonnet`, `haiku` and `opus`. `KIRO` becomes `claude-sonnet-5.5`,
     `claude-haiku-5.5` and `claude-opus-5.5`, all three listed by `--list-models` (probe §10).
   - `design/harness.md` §"The table" gains a "Shipped orchestrator `model`" row beside the
     consolidator's and the documenter's, and `tests/test_harness_table.py` covers it as it covers
     them. §"The consolidator's model" covers all three agents and keeps its heading, which other
     documents cite. It states the operator's rule, and for each agent the id its Claude Code
     alias was measured to resolve to, citing `research/claude-code-alias-resolution.md`.
   - **No test can see what an alias resolves to.** When Claude Code's alias moves to a newer
     model, that section and the kiro ids are updated by hand, from a measured resolution.
   - `refuse_unknown_models` checks all three kiro ids against `--list-models`, since kiro now
     ships the orchestrator (item 3).
2. **Each code-knowledge agent's effort is set under kiro too** (probe §39). The documenter's and
   the orchestrator's kiro profiles carry `"effortLevel"` set to `DOCUMENTER_EFFORT` (`medium`)
   and `ORCHESTRATOR_EFFORT` (`high`), the constants Claude Code's definitions read. The
   consolidator's carries none, as Claude Code's does not.
   - The field is undocumented, so item 9's live test asserts each subagent's
     `invoke_subagent.starting` line logs its level and `effortOverride: true`. That test is the one
     check that would see kiro stop reading it, after which the agent would run at the session's
     effort with no error.
   - `design/code-knowledge.md` §5.1 states *"Kiro sets effort only globally per model, never per
     agent (operator, 2026-10-16)"*, and the kiro documenter shipped with no effort because of it.
     So that sentence is struck beside the measured one. `code_knowledge.py`'s comment saying the
     same is replaced.
   - The upgrader test, `test_the_upgrader_classifies_the_shipped_profiles_as_v3_ones`, covers
     every shipped profile, the new field included. The orchestrator's class is `v3-only`, since
     its `tools` hold no `grep` or `glob` (probe §26). The consolidator stays `v3-only` with item 6's
     `read` and deny rule, as `["read", "@zikaron"]` was (probe §26) and a deny rule with `exclude`
     was (probe §53). The test confirms each class against the binary.
3. **Under kiro the session spawns `zikaron-code-orchestrator`, and waits for it** (probe §37).
   - **`.kiro/agents/zikaron-code-orchestrator.json`**, written by every memory install:
     - its `name`, and a `description` true under kiro: `ORCHESTRATOR_DESCRIPTION` says it runs in
       the background, which is Claude Code's;
     - item 1's model, which `--orchestrator-model` sets, and item 2's effort;
     - a `prompt` that is the orchestrator's own prompt in a wording true under kiro, then the
       loop, then item 4's policy. Two of Claude Code's sentences are false there: *"You run in
       the background, apart from the session that spawned you"*, and *"record what it teaches you
       as the policy you were given at your start says"*, since under kiro the policy is the one
       ending this prompt. The loop is rendered with `code_knowledge.KIRO_SPAWN_INSTRUCTION` (not
       `assets.py`'s, the consolidator's), `KIRO_PLANNER_COMMAND`, and an arguments source naming
       the prompt's second line. That is
       `CLAUDE_CODE_ARGUMENTS_SOURCE`'s text, so `KIRO_ARGUMENTS_SOURCE` goes and the two harnesses
       share one constant, as a value that differs nowhere is not harness data;
     - `tools` of `@zikaron`, `read`, `shell` and `subagent`, sorted, since probe §26 measured the
       upgrader keying a classification on order;
     - rules allowing `fs_read`, `shell`, `subagent` and the `mcp` rule, the tools it holds, as the
       other two profiles allow theirs;
     - the primary server in `mcpServers`;
     - and no `hooks`, since a subagent's own hooks never fire (probe §38).
   - **The session's rules decide what the orchestrator and its documenters may do.** A spawned
     agent's own allow rules grant it nothing beyond the session's (probe §52, §54, §56), so the
     orchestrator's rules matter only where it runs as a session of its own. It carries no
     `fs_write` rule. A session allowing `fs_write` over the documents directory reaches a
     documenter two levels down through it (probe §54).
   - **The kiro skill becomes a launch skill.** It spawns the orchestrator through the subagent
     tool, with the prompt `Run one documentation run with exactly these arguments, as written, and
     no others:` and the arguments on the next line. It waits for the report and relays it.
     - **It carries no `$ARGUMENTS`.** kiro substitutes that only on a `/zikaron-document-code
       [args]` invocation, not on a skill loaded through `disclose_context`
       (`research/kiro-cli-v3-migration.md` §5), and that is how every measured kiro run loaded one
       (probe §24). So the body tells the session in prose to write the modules, globs and slice it
       was asked for on that second line, as given, and to leave the line empty when none were.
     - kiro runs a subagent in the foreground and the parent waits (`research/kiro-cli-v3-migration.md`
       §4), so the body says the session is busy until the run ends.
     - Claude Code's *"one run at a time"* and its 20-subagent arithmetic are that harness's limit.
       kiro documents no concurrency cap, so they are not in kiro's body.
     - `_IN_SESSION_PERMISSIONS` becomes the launch skill's permissions section. It says that the
       orchestrator and each documenter may do only what this session's agent's rules allow (probe
       §28, §54, §56). So the session needs the `subagent` tool, to spawn the orchestrator, and
       allow rules for `subagent`, `shell`, `fs_read`, and `fs_write` over the documents
       directory. Its `tools` need not hold `shell` or `write`, since a subagent's call is decided
       by the session's rules and not its tools (probe §28).
     - `document_code_skill`, the in-session loop, loses its last caller and goes.
   - **The batch is not measured under kiro.** Each kiro subagent starts a pair of `zikaron-mcp`
     processes of its own (probe §18, §37), at about 2 s each (probe §16), where Claude Code's share
     the session's. So a batch of `_BATCH_SIZE` 18 is 36 server starts. `design/code-knowledge.md`
     §5.2's batch paragraph says 18 is derived from Claude Code's 20-subagent limit and unmeasured
     under kiro, and done-when 7 records one batch's cost.
   - **`ships_orchestrator` would then be true of both targets, so it goes**, for M41-1 item 6's
     reason: a value that differs nowhere is not harness data. `--orchestrator-model` is accepted
     under kiro, `models.py`'s refusal goes with the property, and so does `writer.py`'s *"kiro
     shipping no orchestrator"*.
   - **On a universal profile, `toolsSettings.crew.availableAgents` gains the orchestrator**, as it
     gains the other two (M41-1 item 3; `kiro_merge._CREW_KEYS`). `_CREW_AGENTS` pairs each agent
     with the skill that spawns it. The documenter is now spawned by the orchestrator, so the
     pairing and the note it renders change, not only the tuple's length.
   - **Merging into the user's profile changes its notes.** The `subagent`, `shell` and file-rule
     notes now name the orchestrator and its documenters as what needs them, and give item 8's
     reason. The `shell` note asks for an allow rule and no longer for `shell` in `tools`, since the
     orchestrator, not the session, runs the planner. The same holds for `targets.py`'s
     `--print-only` caveat (*"and `shell` with its rule for zikaron-document-code to run its
     planner"*) and `design/code-knowledge.md` §5.4's *"also needs the shell tool, to run the
     planner"*.
   - **`code_knowledge.py`'s docstring** stops saying that who runs the loop is the harness's
     difference. What differs is background or foreground, the spawn instruction, the file the
     planner's command is read from, and where the arguments come from.
4. **The write policy reaches kiro's documenter and orchestrator.** Both kiro prompts end with
   `SUBAGENT_WRITE_POLICY_PROMPT` (2,860 characters), the text Claude Code's `SubagentStart`
   delivers to every subagent but the consolidator (`design/harness.md` §"Subagents"). kiro has no
   subagent trigger, so the text is fixed at install. The consolidator's prompt is unchanged.
   - **A project's own policy override does not reach them.** Under Claude Code,
     `write_policy.resolved_policy_text` reads the project's override at each `SubagentStart`.
     Under kiro the install writes the shipped constant, so `design/kiro-gaps.md` gains a row
     (item 10).
   - `tests/test_install_code_knowledge.py::test_both_harnesses_carry_the_same_prompt` asserts
     that kiro's documenter prompt equals `DOCUMENTER_PROMPT`. It becomes *the same prompt, kiro's
     followed by the policy*. The tests that the prompt names no tool read the constant, so they
     are unaffected, though the policy names `zikaron_memory_remember` bare.
5. **Under kiro a documenter corrects its own draft in place.** That is what the
   `design/kiro-gaps.md` row means. It is not a stale document being edited: the planner removes
   a document listed for rewriting before any documenter runs (`design/code-knowledge.md` §3.4),
   so each documenter writes a new file. Its prompt then asks it to correct that file *"by a
   change in place where a tool can make one"* (§5.1), which needs no prompt change. kiro's
   `write` grants `str_replace`, and the documenter's profile was measured using it headless with
   no prompt (probe §7, §17, §32).
   - `design/code-knowledge.md` §5.1's *"whose `write` is not measured to edit"* is rewritten
     against probe §17.
   - Item 9's second run records whether a documenter called `str_replace`. A draft needing no
     correction is no failure, so it is evidence when it occurs and not an assertion.
6. **The spill works under kiro** (probe §40, §41, §47).
   - `KIRO.consolidator_can_read_files` becomes true.
   - **`HarnessSpec` gains a field naming where a spill file goes.** For `CLAUDE_CODE` it is the
     runtime directory, as today. For `KIRO` it is the store directory's `spill/`, created `0700`
     as `spill._write` creates every spill directory. `_spill_policy` reads the field, which gets
     a row in §"The table" that `tests/test_harness_table.py` covers. The reason is the session's
     rules: a consolidator may read only where they allow (probe §28, §52, §54). The profile
     `kiro-cli agent create` writes allows `fs_read` over `./**` (probe §22), which covers
     `.zikaron/` (probe §47). Neither it nor any rule the install writes covers the runtime
     directory.
   - **The kiro consolidator's profile gains `read` in `tools`, an `fs_read` allow rule matching
     `./.zikaron/spill/**`, and `{"capability": "fs_read", "exclude": ["./.zikaron/spill/**"],
     "effect": "deny"}`.** `entries.consolidator_agent_config` gives the reason it holds no read
     tool today: a consolidator that can read the repository can wander outside the group it was
     handed. A scoped allow alone would not stop that, since the session's broader allow governs
     (probe §52). The deny does stop it, for `read_file` outside the directory (probe §53) and for
     the three search and listing tools measured, which name no path the `exclude` could match
     (probe §55). The `read` selector also grants `code` and `introspect`
     (`research/kiro-cli-v3-migration.md` §3), unmeasured against the deny, so the prompt's own
     bound still covers them, as it covers every tool under Claude Code. Under kiro, then, the
     scope is enforced for every measured read tool, where Claude Code's unscoped `Read` relies on
     prose alone. The rules' path holds because the store is always `.zikaron/` under the scope
     directory (`paths.store_dir`), and under kiro that is the directory kiro was launched from
     (probe §25), which is what kiro's `./` names.
   - **Both bounds hold, measured from both sides.** The 27,000-byte `spill_threshold` is at most
     27,000 characters, under kiro's 30,000. kiro counts the text block alone, and an object of
     29,500 characters in `zikaron-mcp`'s two-copy shape arrived intact (probe §51).
     `SPILL_MAX_LINE_BYTES`, 24,000, is under `read_file`'s 30,000 per read. That is the same
     bytes-bound-characters argument `design/architecture.md` makes for Claude Code's token cap, and
     the section states it per harness. `design/schema.md`'s `spill_threshold` row and
     `README.md`'s say that under kiro a threshold of 30,000 or above, within the documented
     range, lets a result kiro cuts through unspilled, and kiro's preview arrives instead. A result
     at the threshold stays inline (`spill.apply` keeps one `<=` it), and kiro replaces one of
     30,000 characters or more (probe §40). That is said and not refused, since the
     service does not know the harness and no one has set such a value.
   - **`HarnessSpec` gains the tool ids the model sees**: the read, edit, write and shell tools, as
     `Read`, `Edit`, `Write` and `Bash` under Claude Code, and `read_file`, `str_replace`,
     `fs_write` and `execute_bash` under kiro (probe §7, §32). They are not `file_tools`, which
     holds the profile selectors (`read`, `write`), and under kiro the two differ. The field gets a
     row in §"The table" saying so, and `tests/test_harness_table.py` covers it. Item 7's texts read
     it too.
   - **The consolidator's spill texts become true under kiro.** `assets.py`'s `READ_TOOL_NOTE` and
     `SPILL_GUIDANCE`, which `can_read_files` renders, name `Read`. `SPILL_GUIDANCE` also says the
     read *"is not scoped to it — this harness has no per-subagent path rule"*, and that a capped
     read *"will say so and name the file's length"*, where kiro's `read_file` names the next
     offset instead (probe §41). `CONSOLIDATOR_PROMPT`'s *"you have four tools and no search"* is
     false of the list kiro shows once `read` is selected, whose search tools are listed and
     refused by rule (probe §55), not absent. Under kiro the two texts name the read tool from the
     new field, and the other three sentences are kiro's own. The scoping one says that its rules
     allow that directory and refuse the reads and searches measured outside it (probe §53, §55),
     and that the consolidator is asked not to read anything else. That wording is
     memory-reviewer's, recorded and asserted as item 7's texts are. The pointer `spill.apply`
     returns names no tool, and is unchanged.
   - **Three rows of §"The table" change with it.** "Consolidator reads files" becomes **yes** under
     kiro, the word `test_harness_table.py::test_consolidator_reads_files` reads. "Reading a
     spilled payload" says there is no prompt where the session's rules allow `fs_read` over the
     store, as `agent create`'s `./**` does, and an ask otherwise. "Consolidator tool grant" gains
     `read` and the two `fs_read` rules.
   - **A file-reading tool can be scoped to one path in a kiro subagent's config**, by the deny.
     `design/harness.md` §"Three approval gates, and the one that reads our own config back at the
     user" states the opposite as a general fact, and so does `README.md`'s Claude Code spill
     paragraph (*"cannot be restricted to one path in subagent config"*). Both become Claude Code's
     alone.
   - **`.zikaron/` gains a directory of verbatim record prose**, so `design/architecture.md`
     §"Filesystem security"'s table, which names every path under the store, gains a `spill/` row:
     **0700**, its files **0600** as today, created by `spill._write` under a `.zikaron/` the
     service keeps at 0700 (`ensure_store_dir`), and released and swept as the runtime
     directory's files are. `mkdir(exist_ok=True)` does not tighten a `spill/` found wider, which
     the 0700 parent makes harmless, and the row says so.
     `spill._write`'s docstring and `SpillPolicy.store_key`'s comment rest on two reasons, that
     the directory is the socket's own and was vetted by whoever spawned the service, and that it
     is shared by every store of this user. Both become Claude Code's case and say so.
   - The erasure procedure names the kiro location. Under kiro, deleting `.zikaron/` reaches the
     spill files too, and `README.md`'s erasure and uninstall text says so.
   - The file-rule note (M41-1 item 3) also names the session's `fs_read` as what the consolidator's
     spill read needs.
   - **The spill has a nesting limit.** A kiro session launched from Claude Code misdetects in
     `zikaron-mcp` as well, so `_spill_policy` writes to the runtime directory, and the kiro
     consolidator's deny refuses the read. That group then stalls as it would with no spill.
     `design/harness.md` §"The nesting limit" says so as a known limit, with no mechanism.
   - Item 9 measures one real spill read.
7. **The guards under kiro** (D38 amended).
   - **`KIRO.guards` names a command hook and no re-read hook**:
     `GuardHook(trigger="PreToolUse", matcher="execute_bash")`, with `Guards.reread` becoming
     optional and `None` for `KIRO`. The matcher is the tool id (probe §48), so the guard still reads
     the tools it judges by splitting it (`design/guards.md` §5). kiro has no `Monitor`.
   - **How a deny is delivered is spec data on `Guards`.** Under kiro it is exit 2 with the reason
     on stderr and nothing on stdout (probe §33). Under Claude Code it is the `permissionDecision`
     envelope with exit 0, unchanged. §"The table"'s guard rows state it, and
     `tests/test_harness_table.py`'s guard test covers it.
     - Under kiro an accepted override prints nothing and exits 0, since exit-0 output reaches
       nobody (probe §34). The override's command runs and is not acknowledged, which is a new
       harness-limit row (item 10).
     - Every failure is still a silent allow, exit 0 with no output. That is the behavior kiro
       gives a crashed hook anyway (probe §34).
     - What kiro does with a guard past `GUARD_TIMEOUT_SECONDS` is unmeasured. Probe §33's framing
       tells the model a non-zero exit code means it should not proceed, so a timeout could block
       as easily as allow, and `design/guards.md` §6 says so. Reaching the timeout takes
       `design/guards.md` §9.4's slow pattern or a script near the 256 KiB read bound, so no probe
       is owed.
   - **The guard takes its harness from its command line, not from the environment.** The kiro
     target writes `zikaron-guard --harness kiro`, and no argument means Claude Code, so every
     installed command keeps its meaning. A kiro launched from Claude Code inherits `CLAUDECODE`
     (`design/harness.md` §"The nesting limit"). A guard detecting from the environment would then
     answer in the envelope kiro ignores, and fail open with nothing said. The installer knows
     which harness's file it writes.
   - **What is scratch is unchanged** (`design/guards.md` §3.3): under kiro it is §3.3's targets,
     less `scratchpad_dir`, which kiro's payload lacks. `tool_input.cwd` is not read: it was
     `null` in every call (probe §32), and the guard's rules move only on an observed command. A
     kiro call that sets it is judged against the payload's `cwd`, which `design/guards.md` §7
     states as a known gap.
   - **The texts that name a tool or a harness take it from the spec.**
     - The start text and the deny messages name the read, edit, write and shell tools from item
       6's tool-id field, so no kiro id is written as a literal in `zikaron/guard/`.
     - The self-match deny names the harness whose shell runs the command (probe §50).
     - The start text's re-read sentence is there only where `Guards.reread` is not `None`.
     - Claude Code's rendered texts stay byte for byte what `tests/test_guard_texts.py` asserts.
     - **kiro's wording is memory-reviewer's**, written at build time from `design/guards.md`, as
       M37's was (`design/guards.md` §5), recorded in this milestone's review file, and asserted
       by the same test.
   - **Under kiro the guard start text has a `SessionStart` entry of its own.** Under
     `--components both`, kiro's profile carries the memory store's `SessionStart` entry unchanged,
     and a second one running `zikaron-hook --components guards`.
     - The write policy is 2,929 characters and Claude Code's guard start text 796. kiro cuts each
       hook at 3,000 characters (probe §21), and does so per hook (probe §49). So one entry
       printing both would be cut, and two entries each fit.
     - Claude Code's shared entry and its union rule (`design/guards.md` §5) are Claude Code's
       shape. The kiro shape is one set of entries per selection:
       - the memory store's `zikaron-SessionStart` and `zikaron-UserPromptSubmit`, running
         `zikaron-hook`, as today;
       - the guards' `zikaron-guards-SessionStart`, running `zikaron-hook --components guards`, and
         `zikaron-guards-PreToolUse`, running `zikaron-guard --harness kiro` with the matcher
         `execute_bash`.
     - **Ownership is per selection, and today's code cannot see a selection.**
       `kiro_merge._recognised_hooks` recognizes an entry by its reserved `name`, or else by its
       trigger and its program's file name. `_is_owned` compares `_entry_command`'s value with
       the hook's bare path, and `_entry_command` returns a command with arguments verbatim. So
       nothing tells the two `SessionStart` entries apart, and a second install would refuse its
       own `exec '…/zikaron-hook' --components guards` as another install's. Whatever shape the
       change takes in those functions, the merge must hold to the following:
       - **An entry is this selection's** when, read past `exec`, its program's file name and its
         arguments are the ones this selection writes on that trigger, or its `name` is one this
         selection reserves. It is replaced. It is refused as another install's only where its
         program's path differs and `--force` is not given, as today.
       - **An entry that is the other selection's** by the same test is neither compared nor
         touched.
       - **Recognition keys on the program's file name, not its path**, so an entry another venv
         wrote for this selection is still found, as today.

       So an install replaces its own selection's entries and keeps the other's, as under Claude
       Code. `entries.hooks_array` and `KiroTarget.fragment` take the selection, since both build
       only the memory store's two entries today.
     - The guard entries carry `GUARD_TIMEOUT_SECONDS` and the spec's `exec ` prefix.
     - `zikaron-hook --components guards` prints the start text of the harness it detects, the way
       it detects one for everything else. Under the nesting limit a kiro session would get Claude
       Code's tool names, and `design/guards.md` §7 says so.
     - A test asserts each kiro start text fits `KIRO`'s budget, as M41-1 did for each policy.
   - **The installer offers the guards to kiro.** `_refuse_unoffered_guards` reads the seam, so it
     passes once `KIRO.guards` is set.
     - A guards-only kiro install writes those two entries into the `--agent` profile and nothing
       else: no agent, no skill, no `mcpServers` entry and no rule. It also compares and reports
       only its own hook entries, so nothing of `mcpServers`, `tools`, `permissions` or
       `toolsSettings` is checked, and none of the memory install's notes is printed. That mirrors
       what a guards-only Claude Code install does (`design/guards.md` §5: it *"reports none of
       the memory install's notes"*).
     - **Without `--agent` it is refused**, unless `--print-only` is given, and the refusal names
       both. `KiroTarget.plan_merges` plans nothing when no profile is named. A memory install still
       has its own files to write, but a guards-only one would write nothing and exit 0, the inert
       success `refuse_absent_harness` exists to refuse.
     - `--print-only` prints them.
     - One guard entry in the session's profile judges every subagent's shell call as well, the
       orchestrator's planner calls included, so no subagent profile carries one. The hook fires on
       a subagent's call (probe §38), and its exit 2 blocks that call, the stderr reaching the
       subagent as its tool result (probe §57).
   - **The self-match rule under kiro.** Its premise is measured on Linux (probe §50). Under kiro on
     macOS the rule applies its `darwin` branch, unmeasured there, and `design/guards.md` §9.4 says
     so.
   - `design/guards.md` §2's *"Kiro is out (operator decision 2026-10-06)"* is struck beside the
     amendment. It was decided on the ground that `postToolUse` has no route to the model. That
     ground is now measured, and it still keeps the nudge out. §1's *"there is no second harness
     to carry a difference for"* is rewritten.
8. **Two statements about kiro subagents are corrected everywhere they are made.**
   - **"No hook fires for a kiro subagent"** becomes: *a subagent's own hooks never fire, and its
     tool calls fire the root session's tool hooks, under the root's session id* (probe §38). The
     sites are `design/harness.md` §"The table"'s "Subagent triggers" row and §"Subagents",
     `design/architecture.md`, `design/code-knowledge.md`, `design/write-policy.md`,
     `design/kiro-gaps.md`, `zikaron/harness/spec.py`, `zikaron/install/entries.py` and
     `tests/test_install_code_knowledge.py`. `design/overview.md`'s D31 and D32 rows carry the
     claim in M41-1's correction of them. There the qualifier is a refinement, not a reversal, and
     the tripwire they describe still holds, since a subagent's tool hooks carry the root's id.
     So it is written in, with no strike. What followed from the old claim is checked by meaning:
     - the subagent profiles still carry no `hooks`, for the corrected reason;
     - a session's guard judges its subagents' shell calls (item 7);
     - no session-start or prompt hook fires for a subagent, so the push and the policy never
       reach one by a hook. That was true before, and §"Subagents" keeps it.
   - **"A subagent gets only what its own rules and its parent's both allow"** becomes: *a
     subagent may do what the session's rules allow, less what any rule in the chain denies; its
     own allow rules add nothing* (probe §28, §52–§56). The sites are `design/harness.md`
     §"Subagents" and §"The table"'s "Approval gates" row (*"a subagent's call needing a rule of
     its own and one of its parent's"*), `design/architecture.md` §"The install contract",
     `README.md`'s kiro section, the notes `kiro_merge.py` prints, `entries.py`'s docstrings,
     `code_knowledge.py`'s permissions text, and the tests that assert or describe them:
     `test_install_main.py`, `test_install_writer.py` and `test_install_kiro_live.py`. What
     followed from it is checked by meaning:
     - **the shipped profiles keep their allow rules.** A subagent with no rules did what the
       session allowed (probe §56), so the rules decide nothing for a spawned agent. They decide
       for one run as a session of its own, as M41-1's live test runs the documenter;
     - a notice that the session must allow something stays true, and only its reason changes.
9. **Three live kiro tests**, each marked `integration_kiro`, each on a project of a few files
   (operator, 2026-10-28), headless with `--require-mcp-startup`. Each writes a V3-only primary
   profile granting what the install leaves to the user. **Each finds its launch's log** as the
   `~/.kiro/logs/<timestamp>/kiro.log` carrying the `sessionId` its `runFinished` event names
   (probe §31).
   - **`tests/test_code_knowledge_kiro_live.py`**, the twin of `test_code_knowledge_claude_live.py`,
     runs the installed skill over a module of two or three sources to `up_to_date`. It installs
     with the shipped model defaults, not `test_install_kiro_live.py`'s `--model
     claude-haiku-5.5`, since it asserts each agent's own model. The session runs on
     `claude-haiku-5.5`, as the Claude Code twin's runs on `haiku`. An Opus orchestrator at `high`
     is the test's cost, which the small module bounds. Its primary's `tools` are `["read",
     "subagent"]` beside the install's `@zikaron`, as every measured skill load's were (probe
     §24), with allow rules for `subagent`, `shell`, `fs_read`, and `fs_write` over
     `./code-knowledge/**`, beside the `mcp` and `skill` rules the install writes.
     `shell` is the one selector left out, which measures for it what probe §28 measured for
     `fs_write`: a subagent's call needs the session's rule, not the session's tool. It asserts,
     from the launch's `kiro.log`:
     - that the session spawned `zikaron-code-orchestrator`, and that it spawned a
       `zikaron-documenter` per source;
     - each subagent's model, `claude-opus-5.5` and `claude-haiku-5.5`;
     - and each one's effort, `high` and `medium`, with `effortOverride: true`.

     And from the project: a document per source and a README, and the module's knowledge base,
     registered and answering a search.

     It then changes one source and runs again. It asserts from the planner that the module comes
     back `up_to_date`, and that the changed source's document is a new file carrying the new
     blob (`design/code-knowledge.md` §3.4). From `kiro.log`'s `acp.policy-eval.complete` lines it
     records the `toolId`s each documenter called, so a `str_replace` is seen when one occurs
     (item 5).
   - **`tests/test_guard_kiro_live.py`**, the twin of `test_guard_claude_live.py`, installs
     `--components both` into a project under `~/.cache/zikaron-live-tests/`, as that test does,
     since a project under `/tmp` or `$TMPDIR` would make every target scratch. Its primary carries
     `shell` in `tools` and a `shell` allow rule: without the rule, headless kiro refuses every shell
     call itself, the file stays unchanged for a reason that is not the guard's, and the override
     leg cannot run. A subagent's call the hook blocked got no `acp.policy-eval.complete` line
     (probe §57), so the rule is likely to matter only to the calls the guard lets through, though
     the session's own calls are unmeasured there. It asserts, each from the
     evidence named:
     - that both start texts arrived whole, from the session's `messages.jsonl`, whose
       `session_start_<id>_<agent>` record holds the hooks' output (probe §45, §49);
     - that `sed -i` on an authored file is denied, from the file's bytes, unchanged;
     - that the deny's text reached the model, from the model's own report of its opening clause,
       verbatim. Neither the session record nor `kiro.log` keeps a hook's stderr (probe §33), so
       nothing else can show it;
     - that the same command carrying `#ZIKARON-FORCE #Reason: …` runs, and that a scratch target
       runs, from the files each writes;
     - and that a `pgrep -f` matching its own shell is denied, from the absence of the file the
       command writes if it runs, and from the model's report of the deny's opening clause.
   - **`tests/test_install_kiro_live.py` gains a spill leg**: a consolidation in a project whose
     `.zikaron/config.toml` sets `consolidation.spill_threshold` to its 4,096-byte minimum, over a
     group written large enough to cross it, so a real group spills. The consolidator reads the
     file and decides the group. The leg asserts the read from `kiro.log`, an
     `acp.policy-eval.complete` line with `capability: fs_read` and `effect: allow` for that
     `read_file`, so a read that was asked and refused is told apart from one never tried.
10. **`design/kiro-gaps.md` loses the rows this closes and states what stays.**
    - **Removed:** the find-replace guard and self-match rule, per-agent effort, the documenter on
      Haiku 5.5, a document corrected in place, the over-large consolidator result, and the live
      code-knowledge test.
    - **Reworded, staying harness limits:** the re-read nudge and the search reminder, every
      post-tool route now measured shut (probe §6, §35, §36), re-checked when a kiro release names
      post-tool output. Also the session-free code-knowledge row: the orchestrator is built, and
      only Workflows would free the session. Also the write policy reaching a subagent, narrowed
      to a subagent of the user's own: Zikaron's two carry it in their prompts (item 4), but a user's
      agent that declares the `zikaron` server holds the memory verbs (`design/code-knowledge.md`
      §5.4) and meets no policy, since kiro has no subagent trigger (probe §12, §38). It is
      re-checked when kiro gains one.
    - **Added:** the override's acknowledgement, a harness limit (probe §34). Also a project's
      subagent-policy override, not built (item 4), closed by the install rendering the override
      into both prompts and re-running when it changes. And the guard start text reaching a
      subagent, a harness limit. Under Claude Code the start text's group sits on `SessionStart`
      and `SubagentStart` (`design/guards.md` §5), while kiro has no subagent trigger (probe §12,
      §38). So a kiro subagent meets the rule first as a deny, which reaches it (probe §57) and
      teaches the override. It is re-checked when kiro gains a subagent trigger.
11. **`design/harness.md` gains the round's other facts**:
    - the shell tool's payload and matcher;
    - the per-hook cut;
    - the 30,000-character result cap;
    - the approval-gates row's declined screen, which exits kiro, and headless runs, which skip
      trust;
    - and compaction and resume, which keep the label and the policy and drop the loaded tools.

    Each is sourced to its probe result.
12. **The install snapshots are re-rendered** (`python -m tests.install_snapshots`). The kiro side
    gains `zikaron-code-orchestrator.json`, and its consolidator, documenter and skill change.
    **The Claude Code side is byte-identical**, since nothing here changes what Claude Code ships.

### Invariants and properties to cover

Each with the mutation, applied in memory by a pytest plugin, that its test must be seen red
against.

- **Each spec's three model fields equal their rows of `design/harness.md` §"The table"** (a kiro
  id changed; a cell changed).
- **The kiro documenter and orchestrator carry `effortLevel` from the shared constants, and the
  consolidator none** (the field dropped from either; added to the consolidator).
- **Under kiro, every memory install ships the orchestrator, and `--orchestrator-model` is accepted
  and checked against `--list-models`** (the refusal restored; the check skipped for it).
- **The kiro orchestrator's `tools` hold no `write` selector** (`write` added).
- **The kiro skill spawns the orchestrator and runs no planner itself** (the in-session loop put
  back).
- **The subagent policy ends the kiro documenter's and orchestrator's prompts, and not the
  consolidator's** (dropped from either; added to the consolidator).
- **Under kiro a spill is written to the store's `spill/`, and under Claude Code to the runtime
  directory** (the two swapped). **The kiro consolidator holds `read`, an `fs_read` allow rule
  matching that directory, and a deny rule excluding it** (the deny dropped, leaving an allow that
  probe §52 shows confines nothing; `read` dropped).
- **Every text that names a tool takes its id from the spec's tool-id field** (a kiro id written
  as a literal in `zikaron/guard/` or `assets.py`: a test rendering under a spec with altered ids
  then finds the literal).
- **Under kiro a deny exits 2 with the reason on stderr and nothing on stdout. Under Claude Code it
  is the envelope with exit 0** (the channels swapped). **An exception exits 0 silently under
  both** (exit 2 on an exception). **An accepted override prints nothing under kiro** (the envelope
  printed).
- **The guard's harness is its `--harness` argument, Claude Code without one, whatever the
  environment says** (the harness detected from the environment: `CLAUDECODE` set beside
  `--harness kiro` is then read as Claude Code).
- **A real-shape kiro payload, `tool_name: "execute_bash"`, is judged** (the matcher written as the
  tag `shell`: the payload's tool name is then never matched).
- **Claude Code's rendered guard texts equal M37's reviewed wording byte for byte, and kiro's equal
  this milestone's** (one harness's names rendered into the other's). **kiro's start text carries
  no re-read sentence** (the sentence kept). **Each kiro start entry's output fits `KIRO`'s
  budget** (policy and guard text printed by one entry).
- **A guards-only kiro install with no `--agent` is refused, unless `--print-only`** (the refusal
  dropped: it then exits 0 having written nothing).
- **A kiro guards install writes exactly `zikaron-guards-SessionStart` and
  `zikaron-guards-PreToolUse`** (a `PostToolUse` entry rendered for the absent re-read hook).
- **Re-running a selection over its own kiro install reports the profile current and writes
  nothing**, for `memory`, `guards` and `both` (the whole command string compared with the hook
  path, as today: the second `both` install then refuses its own guard entries as another
  install's).
- **Installing one selection over the other's kiro entries keeps them untouched and is not
  refused**: `memory` over `both` and over `guards`, and `guards` over `both` and over `memory`
  (either selection removing the other's entries; both merged into one start entry; recognition by
  trigger and program file name alone, without the arguments: `memory` over `both` then claims the
  guards' start entry and refuses it as another install's).

### Done when

1. Items 1–12 are in, and every new test was **seen red** against the mutation it names.
2. Every passage in `design/`, `README.md`, `CLAUDE.md`, `FINDINGS.md`, `zikaron/` and `tests/`
   that states a kiro fact this round contradicts is rewritten, judged by meaning, not by match.
   The briefs above, which record what each milestone shipped, are excepted. The facts below seed
   that sweep and do not bound it:
   - no hook firing for a kiro subagent (item 8);
   - the guards being Claude Code only;
   - kiro setting effort only globally;
   - kiro shipping no orchestrator, and its session running the loop;
   - what kiro does with an over-large result being unmeasured;
   - kiro's consolidator and documenter on `claude-sonnet-5`, in `design/harness.md` §"The
     consolidator's model" and its table rows, `design/architecture.md` §"The consolidator's model
     is a shipped config field, not a `meta` key" (its consolidator-model row and its *"v0 default
     is `claude-sonnet-5`"* paragraph), `README.md`'s `--model` row and `spec.py`'s comments;
   - a subagent getting only what its own rules and its parent's both allow (item 8);
   - the kiro consolidator holding `@zikaron` and one `mcp` rule, in `design/harness.md`'s
     "Consolidator tool grant" row;
   - a file-reading tool that cannot be scoped to one path in subagent config, true of Claude Code
     alone (item 6);
   - kiro's `SessionStart` on resume or after compaction being unmeasured, in `design/harness.md`
     §"Subagents" (probe §42, §45, §46 measured both);
   - the write policy reaching no kiro subagent, which item 4 contradicts for Zikaron's two, in
     `design/harness.md` §"Subagents" and `design/code-knowledge.md` §5.4 (*"a kiro documenter is
     never handed the write policy"*);
   - the spill file lying beside the socket, outside the project, and nothing spilling under kiro,
     in `spill.py` and in `README.md`'s `spill_threshold` row, socket paragraph, and Secrets and
     uninstall sections;
   - `research/nested-subagent-probe.md`'s V2 result cited as kiro's current one;
   - `tool_input` arriving as a string.
3. `./check.sh` is green, and `.venv/bin/python experiments/new_line_coverage.py` names no line
   added under `zikaron/` that no test executes.
4. `.venv/bin/pytest -m integration_kiro` passes against kiro-cli 2.35.1 with `--v3`, item 9's
   tests included, and against 3.0 as well if it has shipped by then. The live tests pass `--v3`
   only where `install.harness.installed_version` reads the binary below 3.0, since V3 is 3.0's
   default, and what 3.0 does with the flag goes in the probe note when it is run there.
5. `.venv/bin/pytest -m integration_claude tests/test_guard_claude_live.py
   tests/test_code_knowledge_claude_live.py` passes. Both the guard's entry point and the
   code-knowledge prose module change under both harnesses, and item 12's byte-identical snapshot
   shows only that Claude Code ships the same files.
6. `git diff --stat <base> -- tests/fixtures/installed/claude-code/` is empty, `<base>` being the
   commit the worktree branched from.
7. **The operator drives an interactive test** in a project installed from the worktree. It passes
   when:
   - a module of two or three sources, named in the request, is documented through the
     orchestrator to `up_to_date`. What kiro asked along the way is recorded, and so is the spawn
     prompt's second line, read from the session's `messages.jsonl`, which must name the module;
   - the same run records one batch's cost from `kiro.log`: the `zikaron-mcp` processes it
     started, and the time from the orchestrator's spawn to its first documenter's first tool call
     (item 3);
   - a `sed -i` on an authored file is denied, and its override accepted;
   - and the model quotes the first sentence of both start texts.

   What it shows goes in the probe note.

### Scope fence

- **Not** Workflows, so not a code-knowledge run that leaves a kiro session free.
- **Not** the re-read nudge or the search reminder, which have no route to the model under kiro.
- **Not** reading `tool_input.cwd`, never observed set.
- **Not** a project's subagent-policy override reaching kiro's subagents (item 4).
- **Not** any change to what Claude Code ships: its texts, its deny channel, its spill and its
  models stay as they are.
- **Not** an install with no custom agent, the push block's fit within the 3,000-character cut, or
  kiro's Memory. The first two are in `FINDINGS.md` §"Owed work", and the operator set the third
  aside (M41).
- **Not** kiro's dropping of loaded tools at compaction, which is kiro's behavior.

## M42 — Paged knowledge search: each corpus's first results whole, the rest by name

Normative, written by the build: **`design/knowledge-index.md` §8.3** (the result, the
description and its account of whose wording it is, and why there is no further page), **§2** (the
one-page summary's account of what a result is), **§10** (the key, and its count of the keys that
shape one response), **§12** (that a named entry counts as a result), **§13** (item 8 below) and
**§14** (a K15 row); `design/schema.md`'s configuration table; `design/code-knowledge.md` §5.3's
and §8's estimates of how many groups fit the response cap, and §8's sentence that a search result
never carries a document's title or role line; and `README.md`'s configuration table and its two
sentences that a search returns verbatim fragments. Decisions (operator, 2026-10-30): build it,
then measure it live; the cutoff is configuration, since *"these measurements might suffer from
overfitting that we are just looking at small subset of issues within a single codebase"*; *"Any
model facing prose (eg tool descriptions) should be provided by the reviewer"*, so memory-reviewer
writes the description, verbatim, in the build review file, under `DESCRIPTION_BUDGET`; the build
follows `design/coding-standards.md`, and every review round is preceded by `CLAUDE.md`'s re-read
and sweep. **Amended** (operator, 2026-10-31), on the live measurements below: *"let's ship it
without offset and used freed up budget for clearer wording (ask reviewer to provide it to
you)."* Evidence: `research/paged-search-replay.md`; `research/m40-evaluation.md` §6.

**What was found.** A knowledge result is 7–9 k characters, carried on every later call, and on
Warp's medium issues the readers' searches replaced no reading (`research/m40-evaluation.md` §6).
Replayed over the 48 kept treatment runs: of the 136 paths a search showed that a tool call named
within 20 calls, 32 had been shown only below rank 3, every one a source path; of the 197 files
the answers named, one came only from a snippet below rank 3, and it was not a truth file.
Showing every result below rank 3 by name keeps 65.5% of the search-result characters, so it
saves at most 5.7% of a medium run's carried characters and 9.2% of a hard run's — a ceiling,
since a named entry's lines read from its file add back what its snippet would have carried. Readers act on ranks 4–5 about as often as on
ranks 2–3, so 3 is not a knee in the reads. In the answers, a cutoff of 3 left one answer with a
file seen only in a withheld snippet, 2 left four such files, and only 1 withheld a truth file — in
one module of one codebase. The 65.5% was measured with an entry carrying the role line alone and
no `stale`; the entry that ships is larger (items 2 and 3), and done-when 2 measures it.

**What was measured live, on the build as first made with an `offset` to page.** Readers almost
never fetched a further page: none of the 144 searches made against it — in three probes and a
one-repeat paged-against-unpaged check of the 11 medium and hard issues — and 1 of 129 searches
across 80 sessions given a task whose query's page 2 held what it needed, whatever the description
said and whatever the response said, a `has_more` flag on every group included. In stage 1, before
an `offset` existed, no reader repeated a query to ask for more. Readers act on a named entry by
reading the file it names, or reword the query. The paged-against-unpaged check was
indistinguishable from noise on grade and on dollars at its size. So the `offset` is withdrawn, and the description
budget it used goes to clearer wording: a cold read by two models understood every concept, but
found that a reader is not told where a named entry's `path` lives and can mistake a document's
lines for its source's.

### What ships

1. **`knowledge_whole_results`**, a `[retrieval]` key, an int in 1–20, default 3: how many of a
   group's results carry their snippet. 20, `limit_per_kb`'s cap, turns naming off. Declared in
   `schema.md`'s table and its TOML sample, from which `zikaron/core/config/keys.py` follows, and
   listed in §10 and `README.md`.
2. **A result past that count is a named entry**: `path`, `start_line`, `end_line`, `stale`,
   `opening`, and `source` where the whole result would carry one — no `snippet`, `truncated` or
   `score`. `end_line` is the chunk's own, read from `chunks.end_line`, since no snippet cut
   applies. `stale` stays because it qualifies the line range a reader may open, and its `stat` is
   already made once per path. **Naming changes what is shown, never what is ranked**: an entry
   stands at the rank its whole result would, and the per-file cap and fusion are unchanged.
   Leaving out `score` is the payload's alone: every result keeps its cosine, a lexical-only named
   entry's still looked up, and a group's order is its best cosine, as today.
3. **`opening` is the file's opening text**, read from its first chunk (`part_index = 0`, the join
   `link_store.py` already makes) and from that chunk's text alone: after a front-matter block
   `read_link` answers other than `None` for, malformed or not, where it closes within the first
   `LINK_PREFIX_CHARS` of that chunk — its end found by a helper in `links.py` sharing
   `read_link`'s line reader, so the two split lines the same way — and from the chunk's first
   character otherwise, so a block that closes only in a later chunk, or carries neither K14 key,
   stays in the opening; whitespace runs collapsed to one space and the ends stripped; cut at the
   last space before `OPENING_MAX_CHARS`, or at that limit where there is no space, a closing `…`
   counted inside it. `OPENING_MAX_CHARS` is a module constant in `excerpts.py`, set to 400 and
   read where the opening is cut, never bound as a default, beside `cut_to_snippet`, which moves
   there from `search.py` with it so `search.py` does not grow further past `coding-standards.md`
   §1's size. An opening with nothing in it is `""`, never absent. **No markdown is parsed**
   (§1.1: no heading extraction): a code-knowledge document's opening is its `#` title line, §4's
   role line and whatever of `## Purpose` fits, and a hand-written document's is whatever it
   begins with. **It is a label, not a quotation**: K13 governs snippets, and `opening` makes no
   line-range claim. One query per group reads its named paths' first chunks; nothing is stored, so
   no schema moves and the next release stays a patch. Done-when 2 measures its length.
4. **No further page.** The search takes no `offset`, and a named entry is read, not fetched:
   lines `start_line` to `end_line` of `path`, under the knowledge base's root that `status`
   reports, are the chunk's bytes for an unchanged file (invariant 16), and a linked document's
   `source.path` is the file it describes. §8.3 says why, from the live measurements above.
5. **The service applies the cutoff from its configuration**, read at startup as every key is.
   `zikaron knowledge` has no search, so no CLI changes.
6. **The tool description is memory-reviewer's**, written in the build review file before the code
   that ships it is final, and copied verbatim into §8.3 and `zikaron/mcp/primary.py`. It is
   rewritten whole under `DESCRIPTION_BUDGET` for clarity, with the room the `offset` left, so
   K14's paragraph may be re-cut under the same authority, and §8.3's account of whose wording it
   is changes with it. It keeps what `tests/test_mcp_tool_descriptions.py` pins — its phrases, the
   name `zikaron_memory_search`, no tool the server lacks — and matches §8.3's quote paragraph for
   paragraph, a comparison keyed on its opening sentence, *Search indexed project documents by
   relevance.*, so a rewrite that changes that sentence moves the test's `_QUOTED_DESCRIPTIONS` row
   with it. **It stays true at every configured cutoff**: it names the key or says *by default*
   rather than asserting a number. Its untrusted-input sentence covers `opening` as it covers a
   snippet. It says what a named entry is, what `opening` is, and how to read one — the cold
   read's two weak spots in view.
7. **§8.7's cap and its shedding are unchanged**; named entries are smaller, and the cap counts the
   response as it is sent. **§12's result counters count every result, whole or named**, as
   `_tally` does; nothing new is counted.
8. **One invariant joins §13**: naming is presentation only — for one corpus and query, at any
   cutoff, the results hold the same `path` and `start_line` at every rank as the same search with
   every result whole, and each whole result equals its counterpart. A named entry's `end_line` is
   the chunk's own and a whole result's the snippet's, which differ wherever `truncated` would be
   true, except for a one-line chunk cut inside its line. **K15 joins §14**: no further page,
   naming is presentation only, the cutoff is configuration, and nothing about it is stored.
9. **No kiro gap**: both harnesses call the one tool.

### Invariants and properties to cover

- §13's new invariant, as a property over every `limit_per_kb` up to the cap, on a small real
  corpus, at cutoffs of 1 and 3 against 20; the first `min(cutoff, L)` results carry `snippet`
  and the rest do not.
- For one call, group order at a cutoff of 3 equals group order at 20.
- The same call twice is byte-identical, named entries included (`coding-standards.md` §4).
- A whole result is unchanged in every field, so K13's tests hold for it unmodified; a named entry
  carries none of the three fields item 2 leaves out, and does carry `stale`.
- A named entry's `end_line` is `chunks.end_line`: equal to its whole result's for a chunk within
  `knowledge_snippet_max_chars`, greater for a chunk cut at a line boundary, and equal for a
  one-line chunk cut inside its line.
- Invariant 17 at every rank: a named entry carries `source` exactly where its whole result would.
- `opening` on a linked document with K14 front matter, on an unlinked one, on one that begins
  with front matter of another kind, which stays in, on a malformed K14 block within the first
  chunk, which is skipped, on a K14 block that closes only after the first chunk, on a first chunk
  with no space before the limit, and at the cut on both sides of a space, the `…` inside the
  limit.
- The key's row and sample line agree with `schema.md`, its maximum is `LIMIT_PER_KB_CAP` as
  `knowledge_max_chunks_per_file`'s is, and the description stays under the budget and keeps its
  pinned phrases, through the existing drift, budget and phrase tests.

### Done when

1. `./check.sh` is green, and `experiments/new_line_coverage.py` names no uncovered line.
2. **Stage 1's 176 queries are replayed through the build** by a new
   `experiments/m42_paged_replay.py`, in-process through `groups.search_all` with the real
   encoder, against the treatment copy's store,
   `~/ZikaronTesting/Zikaron-m40/eval/root/b/warp/.zikaron` (every kept treatment run used copy `b`), each query with its own `limit_per_kb`, at
   `knowledge_whole_results` 3 and 20, each resolved from a scratch copy of the store's
   `config.toml` with the key set, never by editing the store's own, which stage 2's arms set. The
   store must open at today's schema with its corpus `ok`; one that must be migrated or rebuilt
   first is, and the note says so, since its corpus then differs from the runs'.
   `research/paged-search-replay.md` reports, at 3 against 20, the result lists' characters —
   `json.dumps` of each group's `results`, stage 1's 65.5% quantity — and
   `groups.response_bytes` of the whole responses, each with `OPENING_MAX_CHARS` at 400 and at
   200 — the replay setting `excerpts.OPENING_MAX_CHARS` for its second pass, which item 3's reading
   it at the cut allows — and how many openings each limit cut. **The operator sets the constant
   from those numbers before stage 2 runs**, and the replay is rerun at the value set if it is not
   400, with §8.3's statement of the limit and `code-knowledge.md` §5.3's and §8's estimates of
   how many groups fit the cap set from it. **Set: 400, kept** (operator, 2026-10-30), so nothing
   reruns.
3. memory-reviewer reaches APPROVED on the brief and the build together, and the shipped
   description is its wording.
4. **The cold read is rerun on the shipped description** — the description and input schema as the
   server sends them, a response with named entries, and questions whose expected answers are
   written first, two of them the weak spots — by Haiku and Sonnet, and
   `research/paged-search-replay.md` reports what each read answered. A weak spot that remains
   goes back to memory-reviewer for wording. **Rerun**: all four reads answered as expected, both
   weak spots included (§"Without `offset`: the description read again").

### Scope fence

- **Not** a further live measurement: the paged-against-unpaged check above is what of stage 2
  ran, and the closed-issue stage is its own milestone.
- **Not** any change to ranking, fusion, the per-file cap, group order or §8.7's shedding.
- **Not** a further page — an `offset`, a page token or a cursor — a per-call cutoff, or a stored
  `opening`.
- **Not** an amendment of §1.1: `opening` parses no markdown.
- **Not** the memory store's search.

## M43 — Push for an agent given an instruction: a teammate's message and a subagent's prompt

Normative, written by the build: **`design/overview.md`'s D12 and D32 rows**, amended, with
`FINDINGS.md`'s index lines; **`design/harness.md`** — the table's trigger, output-channel and
subagent rows, §"Subagents", and a new §"Agent teams" holding item 1's measurements;
**`design/architecture.md` §"Subagent sessions — the push hook suppresses itself"**, its content
and not its heading, which other documents cite; **`design/retrieval.md`**'s account of when push
fires; **`design/architecture.md`** §"Paths" (the marker directory and `hook.log`'s detail word,
items 2 and 6), §"Degraded modes" (this path's chain, `hook.log` kinds and step 2's request, items
4, 6 and 9), the RPC list (item 9) and §"The install contract" (item 10);
**`design/write-policy.md`**'s variants (item 8); **`design/schema.md`**'s `surface_call` row,
§"D30's six signals, as queries" and its paragraph on how a subagent moves both sides of a
session's row (item 9); **`design/overview.md` §2**'s sentence that no push hook fires in a
subagent session,
which closed D32's door by construction — after this milestone it is closed by definition, item
5; **`design/code-knowledge.md` §5.2**, the orchestrator's spawn parameters and its loop's step 2,
the documenters', which gain item 13's rule and its reason; **`design/guards.md` §2**'s row for
`PreToolUse` with no `permissionDecision` (done-when 2); a **`design/kiro-gaps.md`** row (item
11); and `README.md`'s sentence on push, its hook row and its `.claude/settings.local.json` row.
§"Agent teams" dates and versions every claim it makes, as `design/harness.md`'s own rule asks:
measured on Claude Code 2.1.311. Decisions (operator, 2026-11-09): *"the user prompt hook does
not popup for teammmates. I think this needs to be fixed by us"*; the four proposals of that
conversation accepted — teammates and not the lead, the undocumented transcript format with a
fall to no push, this milestone, a kiro-gaps row and feedback to Anthropic — except that
ordinary subagents are pushed too: *"Wouldn't
it be cheap to support pushes in them as well using same mechanism?"* Evidence:
`research/teammate-hook-probe.md`, `research/claude-code-agent-teams-hooks-docs.md`.

**What was found.** Under Claude Code 2.1.311 with agent teams on, no hook a teammate fires per
message can carry a push. In-process, a teammate is a subagent to the harness: `SubagentStart`
fires once per message it receives, and its `additionalContext` reaches it only at spawn — a later
run's text, new each time, is recorded as run and neither attached nor sent (3 of 3). Under tmux a
teammate is a session of its own, and nothing fires between its `SessionStart` and its first tool
call. `UserPromptSubmit` fires for neither, nor for an ordinary subagent. **`PreToolUse` and
`PostToolUse` deliver `additionalContext` on every tool call of every one of them**, and by a
teammate's first tool call after a message, that message is the last `user` record of the
transcript its payload names. No payload carries the message: `SubagentStart` has `agent_id`,
`agent_type` and the common fields, and `prompt_id` is the lead's on every event of a team run.
**In-process, `agent_type` is the teammate's name**, not its definition — the definition is in
`subagents/agent-<agent_id>.meta.json` — and a named subagent becomes a teammate whenever teams are
on (`~/Memory/design/agent-team-workflow.md` §4), so `agent_type` alone cannot be trusted to name
the consolidator. D32 suppressed push for every subagent because kiro's V2 payload named no agent
(`design/overview.md` D32); that is no reason on Claude Code, whose tool payloads name one.

### What ships

1. **Push on the first tool call after an instruction**, under Claude Code only. An *instruction*
   is what an agent other than the main session is given to act on: an ordinary subagent's prompt,
   a message delivered to a teammate, and a message resuming a subagent. A new `HookEvent`,
   `TOOL_CALL`, is `PreToolUse` with no matcher, on `ADDITIONAL_CONTEXT`; `TEAMMATE_IDLE` and
   `SUBAGENT_STOP` join it, each with no output, and each with a `CHANNELS` entry all the same,
   since `channel_for` reads a total map. The seam carries all of it as data on
   `HarnessSpec` (`CLAUDE_CODE` names the triggers and the two transcript locations of item 4;
   `KIRO` has `None`), so no path downstream branches on a harness. `HookEvent`'s docstring loses
   its account of why `SubagentStop` is absent, which item 2 falsifies.
2. **A pending marker says an instruction may be unserved**, one empty file per agent under
   `<store>/instruction-pending/`, a directory of mode 0700 whose files are created `0o600` by an
   explicit `os.open`, since a hook runs under the user's umask and not the store's, entered in
   `architecture.md` §"Paths"'s table. A marker is named `<session_id>` for a session's
   own main agent and `<session_id>.<agent_id>` for an agent inside it, and is written only where
   the store already exists; the setter creates the directory where it is missing (0700, existing
   accepted), since every live store predates it. Set by `SubagentStart` (every spawn, every
   in-process teammate message, and a resume, which done-when 2 measures), by `SessionStart`
   whose `source` is `startup` (a tmux teammate's spawn, and every main session's, whose marker
   its first tool call clears), and by `TeammateIdle` when its payload carries no `agent_id` (a
   tmux teammate's next message — all four of the tmux probe's `TeammateIdle`s fired in the
   teammate's own session and none in the lead's; the docs give in-process `TeammateIdle` its
   `agent_id` from 2.1.290, below which an in-process idle sets a needless `<session_id>` marker
   that costs its lead one hook run). Cleared by the first `TOOL_CALL` that claims it (item 6),
   whatever it then does, and by `SubagentStop` for its agent, so an in-process marker lives one
   turn at most — on 2.1.311 or later, since below it the docs note a running subagent's
   `SubagentStop` firing about twice a minute, which would clear its marker before any tool call.
   Several markers for one session are the ordinary case — two in-process teammates spawned in
   one batch — and each is its own agent's. Any `TOOL_CALL` run that lists the directory, after
   its own claim, and every `SessionStart` that marks, deletes an in-process marker older than
   `PENDING_TTL_SECONDS`, a module constant of 1,800, and a session's own marker older than
   `PENDING_SESSION_TTL_SECONDS`, 86,400: a tmux teammate's waits on a message that may come hours
   later and opens no other session's gate (item 3), but a main session that ends without a tool
   call, or a tmux teammate's last idle, leaves one that nothing else would ever claim — and a
   settings file from before the gate, whose sessions run the new hook through an upgraded
   package, has no tool-call hook to sweep at all.
3. **The gate**: the `PreToolUse` entry's command is a shell line that runs `zikaron-hook` only
   when a file `instruction-pending/$CLAUDE_CODE_SESSION_ID*` exists in the store, and otherwise
   exits 0. The store is found as every hook finds it, from `CLAUDE_PROJECT_DIR` (D17), not from a
   path the installer writes, so a project moved or renamed keeps its gate. Its form tolerates any
   number of matches, since a `[ -e … ]` given two fails with `too many arguments` and runs
   nothing, and keeps `exec`'s operand a shell word of its own for item 10's predicate:
   `set -- "${CLAUDE_PROJECT_DIR:-.}"/.zikaron/instruction-pending/"$CLAUDE_CODE_SESSION_ID"*;
   [ -e "$1" ] && exec '<zikaron-hook>' || exit 0`, on one line, or another the build measures
   equal on those cases. `SubagentStop`'s entry is gated by the same line, since it only ever
   deletes a marker; `TeammateIdle`'s cannot be, since it sets one where none exists. Recent
   sessions make 11.5–33 tool calls per prompt, main session and subagents together
   (`research/teammate-hook-probe.md`), and the hook costs 57–81 ms a call
   (`research/owed-measurements-2026-10-30.md` §5), so an ungated hook would multiply the hooks'
   cost. A tmux teammate's marker opens its own session's gate only, since its hooks carry its
   own session id; an in-process marker opens its lead's session for at most a turn. An unset
   `CLAUDE_CODE_SESSION_ID` makes the glob match every marker, which costs runs and never
   a push: the gate only ever skips work, and every decision is item 4's.
4. **Who is served, and with what.** With an `agent_id`, the transcript is
   `<transcript_path without .jsonl>/subagents/agent-<agent_id>.jsonl`; without one,
   `transcript_path` itself, served only when its first `user` record whose content is a string
   begins `<teammate-message` — a tmux teammate. **The main session is never served here**: its
   prompts are D12's. A `user` record the harness flags `isMeta` or `isCompactSummary` — a local
   command's caveat, a compaction's summary, both string-content and both measured in LeibaTrader's
   transcripts, and a skill's expansion, list-content — is no instruction and is skipped
   throughout, but for one: a resumed subagent's next prompt is an `isMeta` record of `origin:
   {kind: coordinator}`, its body between two lines of the harness's, measured in done-when 2's
   in-process run and read as its body (`InstructionPush`'s three `resume_` fields). The
   transcript is read backward from its end in blocks, since a teammate's grows
   for the whole session and the instruction is always at its end. The instruction is the
   transcript's last `user` record whose content is a string, with every such record before it
   back to the `assistant` record, or the list-content `user` record, preceding them — so a turn
   that ended on a `SendMessage` result does not reach into the instruction before it — the
   current turn's own `assistant` records, one
   per content block (thinking, text, and the `tool_use` of this call), come after them and do not
   end the run. Each `<teammate-message …>` wrapper is reduced to its body, a body that parses as
   a JSON object carrying `type` (the shutdown and idle protocol) is dropped, and the rest are
   joined by a blank line. A nested agent — a documenter its orchestrator spawned — is read as
   carrying the root session's `transcript_path`, measured at depth 1 and assumed deeper; its
   transcript and meta file sit flat under the root's `subagents/`, as LeibaTrader's do, and a
   wrong assumption costs `instruction_unread` lines, never a push.
   **Two records after that last string record end the search unread.** One carrying a `text`
   block and no `tool_result` would be an instruction of an unmeasured shape, and pushing for the
   older string record before it would push the wrong instruction silently. One carrying a
   `tool_result` means the instruction's turn is past its first tool call, so this `TOOL_CALL` is
   not the one the marker was set for — a marker set when a message reached a busy teammate, or a
   transcript lagging the conversation, as the docs warn it may. A response's records are written
   after its hooks run (done-when 2), so a call the harness refuses before any hook leaves no
   result on disk for the next call of its response; one alone in its response does, and its
   instruction is then lost with a line.
   Nothing left, a transcript missing or unreadable, a record not shaped as measured, or either of
   those two records: no push, the marker already claimed (item 6), and for every cause but the
   first one `hook.log` line of a new kind, `instruction_unread`. A transcript this path does not
   serve — every main session's first tool call — logs nothing.
5. **Never to the consolidator, the documenter or the orchestrator**, by **definition**: where an
   agent has an `agent_id`, its definition is its `agent-<agent_id>.meta.json`'s
   `spawnedAgentType`, else its `customAgentType`, else its `agentType`: a teammate's file carries
   the first two, equal in every one measured, beside its name in `agentType`, and an ordinary
   subagent's carries its definition in `agentType` and neither teammate key — measured over the
   two teams' meta files and LeibaTrader's 400 most recent. Where an agent has no `agent_id`, its definition
   is its `agent_type` (a typed tmux teammate's is its definition, measured), and one with no
   `agent_type` — a tmux teammate spawned with no type runs no `--agent`, and the docs give the
   field only for one that does — is decided by item 4's transcript test alone, which serves it
   and never the main session; the consolidator, spawned typed by its skill, is never that cell.
   An agent with an `agent_id` whose
   meta file is missing or names no definition is not pushed — the consolidator is the one wrong
   answer D7 cannot absorb — and writes `instruction_unread`, since its marker is already claimed.
   **The no-`agent_id` cell is the one dependency that fails toward a push**: `agent_type` is the
   name in-process and the definition under tmux, both measured on 2.1.311, so a later build
   putting the name there under tmux too would let a tmux consolidator through. Harness.md's new
   §"Agent teams" says so, and done-when 2 records the consolidator's `agent_type` on its tool
   events under each backend. Naming the consolidator `zikaron-consolidator` in its skill would
   close it, and is not done: a named spawn becomes a teammate whenever teams are on, and the
   consolidator is meant to be a subagent. The documenter's documents must derive from source,
   not from memory, and the orchestrator's loop runs the planner and spawns documenters, which no
   memory changes — the two `hook/reminder.py` is already silent for. **The same resolution serves
   every path that names the consolidator** — `subagent_policy.is_consolidator` and the guard
   start text's exclusion in `hook/main.py` — and the reminder's silent set, wherever the meta
   file exists when the hook runs. **`SessionStart` joins them**: a consolidator spawned by name
   under tmux is a session of its own whose `SessionStart` carries `agent_type:
   zikaron-consolidator`, and before this milestone the consolidator check ran on `SubagentStart`
   alone, so such a session was given the main policy and the guard start text; it now emits
   neither, while its warm-up
   and its session relay still run. Done-when 2 measures whether the meta file exists at a spawn's
   `SubagentStart`, and where it does not, the `SubagentStart` paths keep `agent_type` and
   `design/harness.md` states the gap.
6. **The push is D12's block, on another occasion**: one `memory_surface` with the instruction as
   `prompt` and `occasion: "instruction"` (item 9), on `ADDITIONAL_CONTEXT`. **The unlink is the
   claim**, made before the transcript is read: a `TOOL_CALL` whose `os.unlink` of its agent's
   marker raises `FileNotFoundError` does nothing more, so the hooks of a parallel tool batch —
   an agent's usual first move after an instruction, each call its own `PreToolUse` process —
   push once between them. It connects only to a service already serving and never starts one,
   under a 2-second deadline — a tool call waits on it, and a push lost is recoverable by pull.
   A failure writes its `hook.log` line and nothing the model sees: the main session's failure
   notice asks the agent to tell the operator, which a subagent cannot. **No service listening, or
   one still loading, writes a line too** — unlike the reminder's silence there, since the marker
   is already claimed and the loss would otherwise leave no trace — and every line this path
   writes carries the detail word `instruction` after its kind, as a reminder's carries `remind`,
   so its `transport` and `unanswered` lines are told from a prompt push's; `architecture.md`
   §"Paths"'s `hook.log` row lists the word. The session tripwire (`hook/tripwire.py`) applies
   unchanged; payload and environment agree on every event measured under both backends.
   `push_oversize` applies as on the prompt path; the docs cap `additionalContext` at 10,000
   characters on every event, the prompt hook's measured budget, unmeasured on a tool event.
   **An instruction whose turn makes no tool call gets no push**, by construction, and one whose
   first call is its `SendMessage` reply gets it after the reply it might have informed. The probe
   cannot say how often either happens: its tool hooks matched
   `Bash` alone, so its 1 of 3 reply-only messages per run was a turn with no tool call for the
   tmux teammate, which had no `SendMessage`, and for the in-process one a `SendMessage` call the
   probe could not see. Done-when 2 counts both, and harness.md's new §"Agent teams" records
   them.
7. **Agent teams are not Zikaron's to switch on.** Nothing is installed for them; the hooks above
   serve a teammate when the operator has teams on, and an ordinary subagent always.
8. **A third policy variant**, for an agent this path serves: the subagent text with its second
   paragraph saying that a block of headlines arrives with the first tool call after each
   instruction, chosen for that instruction's words. `SubagentStart` gives it to every agent item 5
   does not exclude; the documenter and the orchestrator keep `SUBAGENT_WRITE_POLICY_PROMPT`, whose
   "nothing is pushed" stays true of them, and so does every prompt the install fixes it into, so
   no policy text in an install snapshot moves. The main text is unchanged: a tmux teammate reads
   it at `SessionStart`, and its claim that headlines arrive with each message holds, a tool call
   late. One operator override still replaces every variant.
9. **`surface_call` gains `occasion`**, `"prompt"` or `"instruction"`, in `schema.md`'s per-kind
   table — named so because a *trigger* is the seam's word for a harness's event name, which
   neither value is — sent by the hook as
   `memory_surface(prompt, limit, client, deadline_at_ms?, occasion?)` and validated by the
   service; `occasion` absent reads as `"prompt"`, on the wire as in a row
   written before it, so an older hook and a newer service, or the reverse, keep pushing across
   an upgrade. `architecture.md`'s RPC list and §"Degraded modes" step 2 carry the parameter.
   **The service opens the session's turn for `"prompt"` alone**: `memory_surface`'s
   `on_receipt`, `dispatch._open_the_turn`, clears the main agent's reminder time
   (`code-knowledge.md` §6), and an in-process instruction push carries its lead's label, so as it
   stands every one would reset the lead's `knowledge_reminder_interval`. An instruction push
   opens no turn, and the dispatcher passes `on_receipt` the request's parameters if it does not
   already. An instruction push is attributed to the session that holds the agent, as every
   subagent's writes are, so **D30's signals count both occasions and need no filter**: their unit is
   the session, and both sides move together — an in-process agent's push and its writes land
   under its lead's label, and a tmux teammate is a session of its own whose push and writes land
   under its own, which makes it a session the zero-write signal can count where before it was a
   writer with no `surface_call`. `schema.md`'s paragraph on how a subagent moves both sides of a
   session's row is rewritten to say so, and `occasion` slices the signals where a reader wants the
   two kinds apart. **Within one session the agents cannot be told apart**: in-process agents share
   their lead's label and its one MCP server, so whether the agent pushed a memory is the one that
   later fetched it is unknowable from the store, and §"Agent teams" says so. A key added to a
   kind's JSON moves no DDL and leaves every store an older build can open openable, so
   `meta.schema_version` does not move and the next release stays a patch.
10. **The installer writes the three new entries** — `PreToolUse` and `SubagentStop` gated,
    `TeammateIdle` plain, beside `SessionStart` and `SubagentStart` unchanged in shape — for
    `--components memory` and `both`, through `zikaron/install/entries.py`'s Claude Code groups,
    and an install over an older one replaces them as it replaces the rest. An install made
    before this one is refreshed by re-running the installer, which this release's note says
    (`design/distribution.md` §3): until then its sessions run the new hook through the upgraded
    package with no gate, so its subagents are told of a block nothing delivers, and the sweep at
    `SessionStart` (item 2) is what keeps its markers bounded. **That needs the
    ownership rule widened**: `settings_hooks._program` takes a command's first shell word as its
    owner, and a gated command's is `set`, so as it stands every re-install would class the gated
    entry a user's own and append another beside it — two hook runs per call and, on a marker, a
    race item 6 then decides. A command is Zikaron's when its first word names a Zikaron program,
    or when it is the gate form and the word after its `exec` names one — the token after `exec`
    in `settings_hooks._words`' split, which item 3's form keeps whole, since `shlex.split` does
    not end a word at `;`; nothing else changes, so a
    user's own wrapper around `zikaron-hook` stays theirs. `design/harness.md` §"The installer's two
    targets" and `architecture.md` §"The install contract" say so.
11. **`design/kiro-gaps.md` gains a row**, a harness limit: a kiro subagent's tool calls fire the
    session's hooks under the session's id with no agent identity, and nothing a pre-tool hook
    prints on exit 0 reaches the model (`research/kiro-v3-probe.md` §34, §38), so no kiro hook can
    tell which agent a call is for or reach it. Whether kiro has agent teams of its own is
    unmeasured, and the row says so.
12. **Feedback to Anthropic** is drafted for the operator to send, since it leaves the session, in
    `research/teammate-hook-feedback.md`: a hook that fires on a teammate's message with its text,
    the docs' silence on a later `SubagentStart`'s context reaching nobody, and a tmux teammate
    losing `SendMessage` to a `tools:` allowlist that an in-process one keeps.
13. **Zikaron's own spawns pass no `name`.** With agent teams on, a named spawn becomes a teammate
    every time (`~/Memory/design/agent-team-workflow.md` §4), and a teammate idles when its work is
    done instead of ending, costing tokens on every resume — wrong for the consolidator, the
    orchestrator and the documenters, each meant to run once and end, and for the document-code
    skill, whose session receives the orchestrator's report when it ends, as a background
    subagent's, where a teammate never ends. The shipped texts already pass `subagent_type` and no
    `name`, yet every orchestrator spawn in LeibaTrader's transcripts carried `name:
    "zikaron-document-code"`, the skill's own name, chosen by the model — nine of 936 recorded
    subagents, and no other carried a `name` — so with teams on every documentation run would
    start a teammate today. The consolidate skill, the document-code
    skill and the orchestrator's documenter spawn each say to pass no `name`, and why, in their
    Claude Code text — kiro's spawn instructions are separate, and kiro has no agent teams to
    turn a name into a teammate — and the Claude Code install snapshots are re-rendered.
    Operator (2026-11-09): *"If you give consolidator a name, it will run as teammate rather than
    subagent. Which I think is undesireable since then it will stay idle while it should be
    ephemeral subagent."*

### Invariants and properties to cover

- At most one push per marker, and none without one: two `TOOL_CALL`s after one instruction push
  once, run one after the other and run concurrently; a `TOOL_CALL` with no marker for its agent
  pushes nothing, starts no service and makes no request.
- Several agents in one session: two in-process teammates and a subagent with markers at once are
  each pushed on its own instruction, read from its own transcript, and one's claim leaves the
  others' markers in place.
- No push to an agent whose definition is excluded — including one whose `agent_type` is a
  teammate's name while its meta file names `zikaron-consolidator` — nor to one with an `agent_id`
  and no readable definition, nor to the main session, whatever its last `user` record says.
- The instruction, on fixtures copied from the probe runs' transcripts with their content replaced
  by placeholders: an ordinary subagent's prompt; an in-process teammate's first and later
  messages; a tmux teammate's; an instruction followed by the request records a response's first
  call reads, and by the current turn's text and `tool_use` records a later call does; two
  messages delivered in one turn, as two records and as one; a shutdown request, which yields
  nothing; an `isMeta` caveat and an `isCompactSummary` summary, which are skipped; a resumed
  subagent's next prompt, which yields its body; a `user` record with a `text` block after the
  last string record, a `tool_result` record after it, a resume record of another wording, and a
  transcript cut mid-record, each of which yields `instruction_unread`.
- Each gated entry as the shell runs it: no matching file, `zikaron-hook` never starts and the
  exit is 0; one matching file, and two, it starts with the payload on stdin;
  `CLAUDE_CODE_SESSION_ID` unset with any marker present, it starts, and with none, it does not;
  `CLAUDE_PROJECT_DIR` naming the store's project, it finds the marker.
- Ownership: a settings file carrying the gated entry at this install's path is rewritten by a
  re-install, not doubled; at another install's path it is that install's, as a first-word command
  there is; a user's command that merely contains `zikaron-hook` stays the user's.
- Markers: each setter writes its key, creating the directory where it is missing; `SubagentStop`
  and a claiming `TOOL_CALL` clear it; the TTLs remove an in-process marker past 1,800 s and a
  session's own past 86,400 s, and spare each younger.
- `surface_call.occasion` matches the request's on both paths, and a row without the key reads as
  `"prompt"`. A prompt push clears the session's reminder time; an instruction push leaves every
  reminder time in place.
- A `SessionStart` whose `agent_type` is the consolidator's emits no policy and no start text.
- `KIRO` resolves none of the new events, and a kiro install writes no new entry.
- The three spawn texts item 13 names each say to pass no `name`, through the re-rendered
  Claude Code snapshots.
- The same instruction and store push byte-identical blocks (`coding-standards.md` §4).

### Done when

1. `./check.sh` is green, and `experiments/new_line_coverage.py` names no uncovered line.
2. **Live, operator-driven** (teams run interactively only), in a scratch project with Zikaron
   installed from the build's worktree and its own `.venv` — never this tree's, which four real
   projects run (`FINDINGS.md` §"Where the stores are") — and a seeded store: one in-process team
   and one tmux team of **two teammates each, spawned together and messaged concurrently**, one
   teammate given a spawn message and two later messages, one sent while it is mid-task, the other
   a spawn message and one reply-only message;
   the session's own ordinary subagent, resumed once with a second prompt; then the consolidator
   run through its skill as shipped with teams on, the path users take, and once more under each
   backend told to spawn it by name, against item 13's instruction, as the model does for the
   orchestrator. Each session's permission mode is recorded, and one teammate runs under `default`
   with a first call after an instruction that asks for approval, the cell `design/guards.md` §2
   left unrecorded, whose row the result fills.
   The transcripts show an instruction push attached and sent on the first tool call after every
   message an idle teammate handled whose turn made one, and after the subagent's prompt; none to
   the consolidator; the lead's pushes only at its typed prompts; and no `instruction_unread` line
   but those the two measurements below account for. The lead also pushed on each report a
   subagent made back to it — a `user` record of origin `peer`, which fires the prompt hook (seven
   typed prompts and three reports in each in-process run, eight and two under tmux) — D12's path
   and not this one's, recorded in `design/harness.md` §"Subagents".
   **The message sent mid-task**: whether `SubagentStart` fired at delivery or when the teammate
   handled it (`~/Memory/design/agent-team-workflow.md` §4 saw such a message wait for the turn to
   end, n=2). If at delivery, that message's push is the mechanism's loss — claimed by the running
   turn's next call with an `instruction_unread` line; cleared by its `SubagentStop` with none; or,
   where the message's record is already in the transcript, pushed by that call ahead of the turn
   that handles it, told by a push with no `instruction_unread` line whose `surface_call` precedes
   the turn's end — and §"Agent teams" records it as such; no change follows. It waited for the
   turn's end under both backends, one case each, and was pushed on the next turn's first call.
   **The resume**: whether `SubagentStart` fired and its prompt's record shape. In-process it
   fired, and the prompt was the `isMeta` record item 4 now serves, its record the fixture; any
   other shape fails closed under item 4.
   Recorded beside them: how many instructions' turns made no tool call, and how many made
   `SendMessage` their first; the consolidator's `agent_type` on its tool events under each
   backend, and that of a tmux teammate spawned with no type, which item 5 serves by its
   transcript alone; whether the meta file exists at a spawn's `SubagentStart` and at its first tool
   call, which decide item 5's last sentence and whether item 5's no-definition line ever fires;
   and, for each instruction push, whether the transcript's trailing `assistant` records already
   held the call's `tool_use` block when `PreToolUse` ran, and whether the payload's `tool_use_id`
   names it. Always, and a tail with no `tool_use` block becomes `Unread` in a later change, the
   fixture specifying it; not always, and §"Agent teams" states that a transcript can lag the
   call, which makes a reply-only turn followed by a message a stated loss rather than a guarded
   one. At a response's first call it never had, and the instruction itself was on disk every time:
   what lags is the response's own records, not the instruction, so neither branch's consequence
   follows — the reply-only cell was pushed all three times it ran — and §"Agent teams" states the
   lag.
   Results join `research/teammate-hook-probe.md`.
3. **The gate's cost**, measured as `CLAUDE.md` requires: the gate line with no marker, against
   `sh -c true`, the floor any entry pays, and against the ungated hook, each through
   `subprocess.run` as `research/owed-measurements-2026-10-30.md` §5 timed the existing hooks, on
   the same machine at the same load, many calls each — the harness's own cost of running an entry
   at all, which this entry pays on every tool call where the guards' pays it on `Bash` and
   `Monitor` alone, is outside that and read from the next part; from done-when 2's sessions, how
   many processes each new entry started against how
   many tool calls and turns the sessions made; and a `TOOL_CALL`'s wall time on the largest
   transcript those sessions leave. Results: `research/teammate-hook-probe.md` §"The gate's cost
   per tool call" and §"Processes per tool call and turn".
4. memory-reviewer reaches APPROVED on the brief and the build together.

### Scope fence

- **Not** the lead: a teammate's message to the main session is not pushed on.
- **Not** a push later in an instruction's work than its first tool call — Q1's mid-task push.
- **Not** kiro, whose limit item 11 records.
- **Not** enabling teams, editing a user's agent definitions, or working around a tmux teammate's
  missing `SendMessage`.
- **Not** a change to the push block, its ranking or the main policy text.

## M44 — A hundred agents' pushes queued on one write lock: reads that write nothing, and events committed in batches

Normative, written by the build: **`design/retrieval.md` §"One read is one transaction"**,
retitled past those first words, which stay what the corpus cites (`build-plan.md`'s M35 brief
cites the whole title and moves to the short form), and its consequences restated as items 1–4
make them; **`design/architecture.md`** §"The service's connections: one writer, a read pool, one
wait budget", its classification paragraph included (items 1–3 and 6), §"A push the agent never
saw is never recorded as shown" (its checks, its margin's path and its account of how each kind of
wedge reads in `hook.log`, items 3–5 and 7), §"Validation precedence — fixed, because the order is
observable" (item 2 moves a memory read's rungs ahead of any lease, so the order it states is
restated), §Errors' `deadline_passed` and `store_busy` rows and its paragraph on a read's
`index_failed`, §"What a rejected call does and does not change"'s sentence on the `call` row,
§"Idle self-stop"'s account of shutdown (item 5), §"The model loads behind the socket", whose
self-stop item 5 reuses, and the paragraph naming the clean-stop record's reasons under
§"Validation: unknown keys per file, ranges on the effective config", which gains item 5's, and
`socket_lost`, which `README.md`'s list and `lifecycle.py` have and it lacks;
**`design/schema.md`** invariant 10's text (its `call` sentence, and a clause saying the invariant
binds a mutation's events, which is why a read's events may commit after the read), §"The `event`
log, per kind"'s opening and its paragraph on a refused push, §"`call` is an access log, and every
other kind is a semantic one", the `call` row of the per-kind table and its DDL comment, §"D30's
six signals, as queries"' ground that a `store_busy` refusal is the likeliest to lose its `call`
row (items 3 and 7), and §"Linked sessions"' paragraph on the honest limit of the session
denominator, whose `deadline_passed` push no longer has anything to roll back; the code's own
statements of what changes: `zikaron/core/store/pool.py`'s module docstring and its account of the
pool's size, `holders.py`'s and `methods.py`'s module docstrings, `log_event`'s docstring,
`ddl.py`'s account of the access log's pragmas with the `test_ddl.py` assertion that pins it,
`core/events.py`'s comment on the `CALL` kind, `mcp/connection.py`'s rationale for its request
timeout, and `core/store/deadline.py`'s module docstring on where a budget starts; and
**`README.md`**'s list of `stopping: reason=…` values under Files and logs, which gains item 5's,
and its troubleshooting row for a service that is running but stops answering, the wedge
account's second copy, restated with `architecture.md`'s (item 7). Done-when 4 holds the build to
every other passage these items falsify. No decision row moves: D5's read, D12's push and D30's
signals are unchanged in what they record, and only where and when the rows are written changes.
Decisions (operator, 2026-11-30): no interim deadline change — *"I propose to skip "1", and do "2"
right away"*; `memory_search` included, a push answered after its batch commits, the knowledge
index's search and onnxruntime's thread count left out until measured — *"1. Agreed 2. Agreed 3.
Agreed 4. Agreed"*; and the pool's size kept, after the prototype measured the agreed 16 worse —
*"Yes, let's keep it 4."* Evidence: `research/hook-concurrency-2026-11-30.md`.

**What was found.** A cloud VM with 128 cores runs 30–100 Claude Code agents on one repository,
so on one store and one service, and its `hook.log` often says `unanswered`: a push sent and not
answered within the hook's 2 s. The cause found here is in the service, and nothing in its
mechanism depends on the core count. A push is a read, so it leases one of `POOL_SIZE = 4` pool
connections for its whole handler, the query's embed included. Its read also writes its own
`surface_call` and `surface` rows, and every dispatched RPC's access-log `call` row is a second
writer, on a second connection. Under WAL a deferred read that then writes is refused whenever
another connection holds the write lock or has committed since its snapshot
(`retrieval.md` §"One read is one transaction"), so nearly every push reads twice. At 100
concurrent pushes on a 12-core machine, 198 of 201 first attempts were refused and retried
`IMMEDIATE`, the wait for a pool connection was 606 ms p50, and 62 of 201 `call` rows were
dropped. A larger pool and an `IMMEDIATE`-first push each left the hook's latency where it was.
A prototype, worktree `~/ZikaronTesting/Zikaron-m44`, made the read write nothing and committed
the events of many requests in one transaction. With 100 pushes sent at once over the socket it served 140
pushes a second against the shipped service's 79, the slowest push took 709 ms against 1,272, and
nothing was refused or dropped. With onnxruntime at one thread the same prototype served 144, 110
and 101 a second at pools of 4, 8 and 16, a read's transaction taking 10.5, 38 and 84 ms as 4, 8
and 16 ran at once. The prototype held its lease until its events committed, and committed them on
the store's writer; this brief does neither, so done-when 2 measures the build and not the
prototype.

### What ships

1. **`memory_surface` and `memory_search` read in a transaction that writes nothing.** The core
   read (`core/retrieval/reads.py`) returns its value together with the event rows that record it
   — `surface_call` and one `surface` per returned memory, or one `search` — and writes none of
   them; the caller persists them. Both arms, `chunk_count` and the pool row load stay one deferred
   transaction, which is what `chunk_count`'s coverage comparison needs. The event rows are built
   from that transaction's results, so they still describe its snapshot. With no write in it, a
   read is never refused for a commit since its snapshot, and the retry and its `IMMEDIATE`
   second pass go. A read that SQLite still refuses as contention answers `store_busy`, a
   `surface` carrying a deadline included: nothing waited, so no bound cut it, and the hook
   already relays that code. It is not retried.
2. **The two memory read verbs lease a pool connection around their read transaction alone.** A
   third `Access` member, `Access.RECORDED_READ`, classifies them beside their handlers: the
   dispatcher hands such a handler no connection, and the handler embeds its query, then leases
   for the read transaction, then releases the lease before its events are committed. So neither
   holds a lease while it waits for the write lock or for its model. `memory_surface` keeps its
   caller's absolute deadline, which the dispatcher reads as it does today and passes to the
   handler. `memory_search`, whose caller sends none, and a `surface` that carries none, take the
   service's budget for the lease and the batch from after the embed, as a write takes it at its
   `BEGIN`, so an embed that outlasts the budget, a cold load, leaves each a whole one.
   §"The service's connections" rules out a cycle because nothing holding the writer waits on a
   lease and nothing waits for the writer while holding a read snapshot; both hold of the event
   writer too, which waits on no lease, and which a memory read verb waits for holding neither a
   snapshot nor a lease. The knowledge index's reads stay `Access.READ` and keep their lease for
   their whole handler, embed included, because their several transactions with corpus opens
   between them need it.
3. **One event writer commits events in batches.** It is a task in the service on a connection of
   its own, not the store's writer: the access log's private connection becomes the event
   writer's, under the same transaction primitive. On the store's writer, a push's events would
   also queue behind that connection's own lock, and so behind the one wedge that pushes survive
   today — a writer's lock held with no transaction open, which `architecture.md` §"A push the
   agent never saw is never recorded as shown" says looks healthy in `hook.log`. The event writer
   takes everything queued, commits it in one `IMMEDIATE` transaction, and while that commits the
   next batch accumulates, so no timer sets a batch's size. A batch is what was queued when the
   event writer took it, before its `BEGIN`; whatever queues while it waits for the lock or
   commits is the next batch. A batch polls for the write lock for one `ddl.BUSY_TIMEOUT_MS` from
   its own `BEGIN`; refused at that, it fails as contention (item 5), and the next batch starts a
   fresh budget. The event writer has two entries:
   - **committed**, for the two memory read verbs: the request's answer waits for its batch's
     `COMMIT`. A `surface` row then exists before the agent can act on the block, so an `amend`
     the block prompted always has a larger `event.id` than its `surface`, which D30's repair
     signal relies on (`schema.md` §"D30's six signals, as queries"). A request's rows are
     inserted consecutively, in the order the core read returned them.
   - **posted**, for the access log's `call` rows: nothing waits for them. A `call` row is posted
     after its handler has returned, so it follows that request's own events in the log, as it
     follows a write's commit today.

   **A payload is validated when it is queued**, through `EVENT_SPECS`, so one bad row fails its
   own request and no batch. **A row's `at` is stamped when the row is built** — by the read for
   its events, at the dispatch seam for a `call` row — so a row committed late still says when its
   call happened; `event.id` is the order, as it was. The connection keeps `synchronous = NORMAL`.
   For a `call` row that is the access log's existing concession; for `surface_call`, `surface`
   and `search`, which are not best-effort, the reason is that the store's writer commits at
   SQLite's default `synchronous`, `FULL` on all three tested interpreters (measured; the store
   sets none), which syncs every WAL frame before its own, so a durable `amend` never lacks the
   `surface` that preceded it, and what a power loss can take is the last pushes with nothing
   after them. It checkpoints at SQLite's default threshold instead of never, because the event
   writer is now the store's busiest committer, and a store taking pushes and no writes would
   otherwise grow its WAL until the store closes.
4. **A request's deadline is honored inside the batch, and an item has one owner at a time.**
   Each committed item carries its request's deadline, and `surface`'s four checks become: before
   any work; after the embed, before the lease; after the read, before the item is queued; and in
   the batch, once it holds the write lock, before any row is inserted. That last check **claims**
   every item still in time and withdraws the rest; the batch then inserts the claimed items' rows
   and commits, and nothing is written for a withdrawn item. Until its item is claimed, a
   requester withdraws it at its deadline or on cancellation, whatever phase the batch is in, a
   batch still waiting for the lock or the one before it still committing included; withdrawn at
   its deadline, it answers then, `deadline_passed` or `store_busy` by which bound cut the wait,
   as today. Once its item is claimed, a requester's wait is no longer cut: it answers what the
   `COMMIT` returns. The claim and the withdrawal are each made on the event loop with no `await`
   between test and mark, so no item is both answered `deadline_passed` and committed.
   `dispatch.DEADLINE_MARGIN_MS` covers the path from the claiming check to the hook's `recv`: the
   batch's inserts, its `COMMIT` with any checkpoint inside it, waking every requester the batch
   committed, encoding, the socket and the hook's wake. Done-when 3 measures that path under a
   burst.
5. **Failures, the event writer's own end, and shutdown.** A batch can be refused the write lock
   at its budget. No committed item is normally still in it then, since each one's own bound
   began before the batch's `BEGIN` and its requester withdrew it first (item 4); one a late timer
   left there answers `store_busy`, the code a wait the service's budget cut answers today.
   A batch that fails any other way — a `BEGIN` refused for a reason that is not contention, an
   insert, the `COMMIT` — gives each committed item still in it, claimed or not, the failure the
   primitive's failure map names, as a read's own failure does today. In each case its posted rows
   are dropped under the access log's latch — one log line per run of failures, cleared by the
   next batch that lands — which now covers contention too: a row dropped at once behind a busy
   lock was routine and silent, and a lock that outlasts a whole budget is not. **The event
   writer's task ending for any reason but shutdown stops the service**, as a failed model load
   does (`architecture.md` §"The model loads behind the socket"). A watch on that task is one of
   `main`'s self-stopping tasks, as `lifecycle.stop_on_encoder_failure` is on the load: when the
   task ends — a connection the primitive closed after a rollback it could not complete, or an
   exception no layer named — the watch logs the task's exception with its traceback, writes the
   stop line `reason=event_writer_failed`, unlinks the socket and shuts the server down, so the
   service never runs on behind a `health()` that answers ready with no event writer.
   Start-if-absent replaces only a service that has stopped. The task itself is the context's,
   and `ServiceContext.close` is what stops it.
   **At shutdown** the handlers are cancelled first (§"Idle self-stop"), and a requester cancelled
   while it waits withdraws its item as a late one does, since nobody will see its answer — unless
   its batch has already claimed it, the shutdown counterpart of item 4's margin race. Then
   `ServiceContext.close` stops the event writer, which takes nothing more, commits the posted
   rows still queued within one `ddl.BUSY_TIMEOUT_MS`, drops them silently if that is refused, and
   closes its connection before the store closes. A row posted after that is dropped silently, as
   a stopped access log drops it today.
6. **The pool stays at `POOL_SIZE = 4`.** Its rationale changes. It was sized for one session's
   clients each holding a lease across a cold model load. That case is now the knowledge index's
   reads' alone, which embed inside their lease; `memory_surface` and `memory_search` embed before
   they take one. It is kept at 4 because a larger pool measured worse (§"What was found").
7. **The access log keeps its contract and loses its own transaction.** One `call` row per
   dispatched RPC; posted, so nothing on a response path waits for it; best-effort, so a failed
   batch drops it. It is no longer dropped because the write lock is held at the instant it is
   attempted: it waits in the queue, and is dropped only when the lock outlasts its batch's budget.
   So a `call` row now lands behind a write lock held for less than that, which today drops it,
   and `architecture.md`'s account of how each kind of wedge reads in `hook.log` is restated from
   that. The `call` row's exemption from invariant 10 stands, for the reason it has always had.
8. **`experiments/hook_concurrency.py`, `experiments/hook_concurrency_phases.py` and
   `experiments/hook_concurrency_timed_service.py`** ship with the note that used them. The phases
   harness's counters are restated against the build's seams in this milestone, so it measures
   either tree, and both harnesses count requests and rows from the wire and the store after the
   service has stopped rather than from its internals — so that the 128-core VM can confirm the
   result from a checkout with its `.venv`.

### Invariants and properties to cover

- **The read writes nothing.** With another connection holding the write lock in an open
  `IMMEDIATE` transaction, a `surface` and a `search` complete their read and wait only in the
  event writer, and answer once the lock is released, with every row they record present.
- **Answered means committed.** When a `surface` or `search` answers, its rows are visible from
  another connection. A `surface`'s rows are consecutive by `event.id` and share its `op_id`, and
  an `amend` issued after the answer has a larger `event.id` than every one of them.
- **Batching.** With the write lock held and one batch already waiting for it, twenty `surface`
  calls that queue behind it are committed in one transaction, the one after that batch's, once
  the lock is released, each call's `surface_call` present exactly once with its own `surface`
  rows.
- **No lease is held across the wait for the write lock.** With the write lock held, more memory
  read calls than the pool has connections all complete their reads before the lock is released.
- **No lease is held across the embed.** With the encoder held, more memory read calls than the
  pool has connections all wait on it, and a `knowledge_list` sent meanwhile is leased and
  answers.
- **A wedged store writer leaves pushes alone.** With the store writer's connection lock held and
  no transaction open, a `surface` and a `search` answer and record their rows.
- **Deadlines.** An item still unclaimed when its deadline passes — while its batch waits for the
  lock, and while the batch before it commits — answers at its deadline by the bound that cut it,
  and its rows are absent once the lock is released and the batch commits. With `COMMIT` held
  open, a requester whose deadline passes after its item was claimed answers its block, and its
  rows are present. `memory_search`'s budget, and that of a `surface` carrying no deadline, starts
  after its embed. A malformed and late `surface` answers `bounds`.
- **The access log.** Exactly one `call` row per dispatched RPC, as `test_access_log.py` holds
  today; a `call` row never delays its answer; behind a held write lock a `knowledge_list`
  answers at once and its `call` row lands once the lock is released; a batch refused the lock at
  its budget drops its posted rows and reports once, contention included, until a batch lands; a
  posted payload refused at validation drops its own row and leaves the rest of its batch.
- **Payloads and stamps.** A committed item whose payload is refused at validation fails its own
  request, and the rest of its batch commits. A row committed after a held lock is released
  carries the instant it was built.
- **Failure.** A committed item still in a batch refused the lock at its budget answers
  `store_busy`, tested at the event writer's own seam with an item whose bound outlasts the
  batch's, since no request produces one (item 5); a batch that fails any other way gives each
  committed item still in it its mapped code. The event writer's task ending — its connection
  closed by the primitive, or an exception no layer named — stops the service with
  `reason=event_writer_failed` and the task's traceback in `service.log`.
- **Shutdown.** Posted rows queued before shutdown are committed; an unclaimed item whose requester
  shutdown cancelled leaves no row; a row posted after the event writer stops is dropped without
  a report.
- **The WAL is checkpointed** on a store taking pushes and no writes.
- **The same store and query push byte-identical blocks** (`coding-standards.md` §4).

### Done when

1. `./check.sh` is green, and `experiments/new_line_coverage.py` names no uncovered line.
2. **Measured against the shipped service on one machine at one load**, arms run back to back with
   the load average printed per arm: `ZK_DIRECT=1 hook_concurrency_phases.py 100 3`, and at
   concurrency 1 for 300 rounds so that each arm's p50 there is over as many pushes as the burst
   arm's, each on the shipped tree and on the build's worktree with its own `.venv`; in each
   100-wide burst, one `memory_remember` sent 100 ms in. The bar is sized to the decision it
   forces, which is whether this ships, and is counted from the wire and from the store after the
   service has stopped, not from the service's internals. At 100 concurrent pushes, on the build:
   no push answers an error, and every push answers before its deadline; `surface_call` rows
   and `call` rows whose method is `memory_surface` each equal the pushes sent; the build serves
   at least 1.5 times the shipped service's pushes per second; at concurrency 1 its p50 is no more
   than 5 ms above the shipped service's; and it does not answer the `memory_remember`
   `store_busy` in a burst where the shipped service served it, its latency recorded on both. A
   run in which the shipped arm misses a deadline too is void rather than a failure of the build,
   since this host is busy (`FINDINGS.md`). `hook_concurrency.py` at 1, 8, 16, 32, 64 and 100 is
   recorded beside them, without a bar, since on 12 cores its hook processes contend for CPU with
   the service. Results join `research/hook-concurrency-2026-11-30.md`.
3. **The margin, re-measured.** `experiments/m35_commit_path_margin.py` stamps the batch's
   claiming check (item 4) instead of the block's render, each stamp carrying its item's `op_id`
   and each client recording the same, so a burst's answers pair with their claims. It runs
   sequentially as before and again with 100 pushes sent at once, each run long enough that the
   event writer checkpoints at least once. `DEADLINE_MARGIN_MS` stays above the largest path
   either run measures, or is raised to clear it, and `research/m35-implementation-evidence.md`
   records which, and whether the largest path was a batch that checkpointed. The note states the
   margin as a share of the hook's 2 s, as M35 did at 1%; past 100 ms, 5%, the distribution goes
   to the operator before the constant moves, the alternative on that side being a claiming check
   after the inserts. The constant stays one, so it is `knowledge_remind`'s margin too, on a hook
   that waits 1 s and whose path has no `COMMIT`; the note states the share of each. The
   experiment's default source store no longer exists, so a `VACUUM INTO` copy of a real store is
   its source.
4. Every passage in `design/`, `README.md`, `CLAUDE.md`, `FINDINGS.md`, `zikaron/` and `tests/` that
   states a fact items 1–7 contradict is rewritten, judged by meaning, not by match. The briefs
   above, which record what each milestone shipped, are excepted. The list under "Normative,
   written by the build" seeds that sweep and does not bound it.
5. memory-reviewer reaches APPROVED on the brief and on the build.

### Scope fence

- **Not** the knowledge index's reads, which keep their lease span and their own counters.
- **Not** onnxruntime's thread count, until the 128-core VM has measured it.
- **Not** the pool's size, and not the hook's deadlines, the push block or its ranking.
- **Not** the write verbs: `remember`, `amend`, `retire`, `fetch` and the consolidator's methods
  keep their events inside their own transactions on the writer (invariant 10).
- **Not** a second service process per store.

## M45 — A refresh taken for regeneration: a corpus's creator says how its documents are regenerated, and every refresh repeats it

Normative, written by the build: **`design/knowledge-index.md`** §3.2's `meta` key table and its
paragraph on which keys exist at creation (item 1); §8.4's signature block, its sentence that every
per-corpus setting `add` accepts is persisted to `meta` at creation, its sentence that neither
verb's result names a command to run, its paragraph on the `list` projection the build verbs
answer in, whose twenty-three diagnostic fields become twenty-four, the `bounds` row of its
refusal table and the paragraph under it, whose three conditions become four, and §"Tool
descriptions"' quotes of `zikaron_knowledge_add`, `zikaron_knowledge_rename` and
`zikaron_knowledge_refresh`, with the italic note under `add`'s deleted rather than renumbered,
since it is past tense about one parameter of seven (items 1–4) — and since §8.4 says which verbs
answer in which projection, that `remove`'s snapshot carries the field and `rename`'s entry does
not (item 2); §8.5's status field list, its paragraph on what `list` omits, its rule that the
status fields agree with §3.2's keys, and its *"nearly thirty fields each"*, which becomes thirty
(item 2); §9's synopsis and what each verb prints (item 5); §13, which gains invariant 21; §14,
which gains K16, with its row and rationale as item 1 gives them; and §3.1a's sentence that each
corpus's own `meta` owns everything else, a second enumeration of its contents (item 1).
**`design/schema.md`** §Bounds, which gains `regenerate`'s row beside `knowledge_remind`'s
(item 1). **`design/write-policy.md`** §"What this still does not guarantee", whose first bullet
accounts for a corpus as the verbatim text of its files and says a secret there was never written
by an agent: one clause, that a corpus's `regenerate` is agent-written text in the same database,
erased by the same `zikaron_knowledge_remove` (item 1). **`design/code-knowledge.md`** §5.2 step
6; §5.4's sentence that the orchestrator's own prompt says it removes or renames no knowledge base;
and §8, which gains the re-add's accepted gap (item 6).
**`design/distribution.md`** §3's sentence that the hook and `zikaron-mcp` send only what every
shipped service understands, that paragraph's closing caution about what a response carries, and
its rule that a release needing an existing install refreshed says so in its release note (item 1
and §"What it does not reach at once"). **`design/architecture.md`**'s `bounds` row, which names
`add`'s parameters (item 1). **`README.md`**'s paragraph on what an agent writes into a knowledge
base, the paragraph beginning *"A document can say which file it was written from"*, §"Code
knowledge"'s sentence that the skill registers or refreshes a module's knowledge base, and a
troubleshooting row of its own for a result whose source reads `changed`, which a refresh does not
repair and a documentation run does (items 1, 5 and 6). The code's own statements:
`zikaron/mcp/primary.py`'s `noqa` on the seven settings a corpus is defined by,
`zikaron/service/serialize_knowledge.py`'s twenty-three diagnostic fields, and
`zikaron/install/code_knowledge.py`'s `_ORCHESTRATOR_PROMPT` with the test that pins its bound,
`tests/test_install_code_knowledge.py::TestTheOrchestrator::test_its_prompt_states` (item 6); and
two tests that state the facts the list names, red until edited: `_QUOTED_DESCRIPTIONS` in
`tests/test_mcp_tool_descriptions.py`, which finds the refresh quote by its opening words, and the
spelling map in `tests/test_knowledge_reporting.py`, which holds `{23: "twenty-three"}`. Both
harnesses' orchestrator snapshots are re-rendered. When it lands, `FINDINGS.md`'s bullet on the
descriptions near their budget gains `add`'s figure. No D-row moves: D39's loop gains a rule and
its primitives are unchanged, and D32's tool count is unchanged, since no tool is added.
**No schema version moves on either database**, so the tree stays `0.4.6.dev0` and the release is
a patch (D36, `design/distribution.md` §3).
Decisions (operator, 2026-12-27): the creator supplies it at `add` — *"Add a metadata - specified
when knowledge is add - custom instructions to update it if "stale""*; status shows it — *"Show
this instructions when knowledge status is checked"*; a refresh repeats it — *"If refresh is
invoked and there is a refresh over stale files - nudge agent again that this refresh won't help
with staleness"* — and hashes nothing to decide when — *"One thing I think we should't do is rehash
on the fly"*; the orchestrator is told to expect it — *"instruct code knowledge agent to not be
afraid of it in its instructions"*; and a corpus without it is migrated by removing and re-adding
it — *"Re-add once rule makes sense as it provides migration without manual work"*. And standing
since M42 (operator, 2026-10-30): *"Any model facing prose (eg tool descriptions) should be
provided by the reviewer"* — so the three descriptions, the note, the orchestrator's text, its loop
step and its prompt's bound below are memory-reviewer's wording, measured on a draft before
adoption.

**What was found.** On a machine other than this one (operator, 2026-12-27), late in a long
autonomous build, a main session directing subagents called `zikaron_knowledge_refresh` on a
module's code-knowledge corpus to bring its documentation up to date — the work of the
`zikaron-document-code` skill. A refresh re-reads a corpus's files as they are, so it answered
`started` and re-indexed documents that had not changed. Every document whose source had moved
still read `changed` (K14, `design/knowledge-index.md` §7.7), and nothing in the answer said the
call had not done what was meant. Three things make the mistake easy. The refresh description
opens *"Bring knowledge bases up to date"* and recommends the call *"after writing or changing
documents"*. The index has two senses of out of date: `stale: true`, an index behind its file,
which a refresh repairs, and `source.state: changed`, a document behind its source, which it
cannot. And late in a long context the skill that regenerates is far back, while the tool is a
near match by name. **This machine's surviving transcripts show none**
(`experiments/m45_refresh_callers.py`): every one of the 149 refreshes in LeibaTrader,
PythonPlayground and `~/Memory` that named a code-knowledge corpus came from the orchestrator; of
the main sessions' 86, 84 named other corpora and 2 named none — both before LeibaTrader's
code-knowledge corpus was first built on 2026-10-17, one after an edit to a hand-written design
record — and one more, from a documenter, named none. In the unit of §"How we will know it
worked", the count before the change is zero.

**The mechanism.** The index cannot tell who wrote a corpus — it indexes files and does not know
whose they are (D39) — but whoever adds one can. So the creator says once, at `add`, how the
corpus's documents are regenerated, and the index repeats it where the mistake is made. Nothing is
hashed or inferred at the moment of a refresh: what the answer says is true whether or not
anything has moved.

**What it does not reach at once.** A corpus registered before this release holds no
`regenerate` until a documentation run **by the new loop** re-adds it (item 6), and the new loop
reaches a project only when the installer is re-run there: the orchestrator is a file the install
owns outright (`design/code-knowledge.md` §5.4), and what an earlier version wrote into a project
moves only when the installer is re-run (M36). Until then a project's corpora answer a refresh
exactly as they do today, and only the refresh description — which the package carries — stands
in the way. So this is a release that needs an existing install refreshed, and
`design/distribution.md` §3 obliges its release note to say so, in this order: upgrade; re-run the
installer in each project; start a new session; run `/zikaron-document-code` once, which with no
module named updates every documented module. That run rebuilds every module's corpus, overlapping:
each module already up to date costs one planner call before its register step, so each re-add's
indexer — a model load and a core for a full build — starts seconds after the last. On this
machine no store holds more than one code-knowledge corpus but `~/api-platform-interview`, which
holds two (52 and 38 documents); the note says a project with many documented modules may name
them a few at a time. The five projects of `FINDINGS.md` §"Where the stores are" run this
repository's `.venv`, so they get the code when the change merges and the new loop only when each
is re-installed — for `~/Memory`, the store in the heaviest use, the operator's to say when.

### What ships

1. **`regenerate`, an optional parameter of `knowledge_add`**: the creator's statement of how the
   corpus's documents are regenerated when what they describe changes — a command, a skill, or
   whom to ask. When given it is a string of at most 500 code points, as
   `knowledge_snippet_max_chars` counts them, that is neither empty nor whitespace only — 500
   because every build answer for the corpus repeats it, `refresh(None)`'s included; otherwise
   `add` refuses `bounds`, before any store state is touched, and creates nothing. The refusal's
   `data` is `{field: "regenerate", limit, actual}`, `limit` one phrase for the three ways a string
   fails — empty, whitespace only, too long — and `actual` the value for the first two and its
   length in code points for the third, as `uuids` reports a count rather than echoing the list; a
   non-string is refused as `params.optional_str` refuses one for any other parameter. The bound
   is a row of `design/schema.md` §Bounds, beside `knowledge_remind`'s `paths`. An explicit `null`
   is *not given*, as `params.optional_str` reads every other optional parameter, and
   `zikaron-mcp` sends `null` when it is absent, as it sends `include`, `exclude` and
   `max_file_bytes`. It is stored verbatim as the corpus's `meta` row `regenerate`, in the
   transaction that writes the rest of `meta` at creation; when it is not given there is no row,
   never an empty value. §3.2's key table gains a group of its own, **optional definition**:
   written at creation or never, never required on open, and read verbatim with no range check,
   since the bound is a parameter's and a corpus written under another bound must still open. A
   corpus created before this milestone therefore opens as before and reads as having none, and an
   older build opening a corpus that has it ignores it, as `meta.parse_and_validate` ignores any
   key it does not know. It is fixed at `add` as `description` is: changing it is `remove` and
   `add`. **An older service ignores the parameter**, since a handler reads its parameters by name,
   so `design/distribution.md` §3's sentence that the hook and `zikaron-mcp` send only what every
   shipped service understands, and its closing caution, name this as the first case of a client
   sending what an older service drops, and of a response an older service answers without a
   field; item 6 is built on that. **K16**, §14's row: *"A corpus's creator may say at `add` how its
   documents are regenerated; `status` reports it and every build answer for the corpus repeats
   it; stored in the corpus's own `meta`, fixed at creation, nothing inferred or hashed | 8.4,
   8.5"*. Its rationale, and `README.md`'s paragraph on what an agent writes, say in one sentence
   each what the field is: text a corpus's creator supplied, stored verbatim, repeated with the
   attribution the note gives it, never run by Zikaron, readable through `status`, erased only by
   `remove`, and so no place for a credential, as `add`'s description says of a corpus root.
2. **`status` reports it; `list` does not.** `regenerate` joins the diagnostic half — the text, or
   `null` for a corpus with none — which makes twenty-four fields, and §8.5's paragraph on what
   `list` omits names it, since it answers *what to do about this corpus* rather than *which
   corpus to search*. A corpus whose database is absent or unreadable has no diagnostic half, and
   so reports no `regenerate`. `remove`'s final snapshot is `status`'s shape and carries it too;
   `rename`'s entry is the `list` projection and does not. **`zikaron_knowledge_status`'s
   description does not change**: it is at 1,896 of its 1,900 characters, and the field is
   documented where it is written, on `add`.
3. **Every `add` and `refresh` entry repeats it, with one note per answer.** An entry whose
   corpus's `meta` holds `regenerate` carries it verbatim; an entry whose corpus has none, or
   whose `meta` could not be read (`no_database`, `unreadable`), carries no such key, so
   `refresh(None)` over a store of hand-written corpora answers exactly as it does today. When any
   entry carries it, the answer carries `regenerate_note` beside `knowledge_bases`, once, a fixed
   sentence of the service's:
   > A refresh re-indexes files as they are on disk and rewrites none of them, so a document whose
   > source has changed is still out of date after it; an entry's `regenerate` is how its creator
   > says such documents are regenerated.

   Both are unconditional: they cost no hash and no read beyond the `meta` each entry's corpus is
   already observed through (`builds.plan`). They add 223 characters once per answer, and the
   corpus's text — 252 characters plus the module's path for the orchestrator's (item 6) — per
   entry, so an unnamed `status` or `refresh` carries it once per documented module, the
   orchestrator's own step 1 included. §8.4's sentence that neither verb's result names a command
   to run is amended to the service's own text: a creator's `regenerate` is quoted and may name
   one. That sentence guards against a second build of a corpus the service has just started; the
   build that follows a regeneration is the one wanted, and invariant 19 still covers a call that
   arrives while the first build loads.
4. **Three tool descriptions change, each with its quote in §"Tool descriptions"**, in these
   words, which the build measures on the live `tools/list` before adopting.
   `zikaron_knowledge_refresh` — its opening is the first of the three causes above, so its first
   paragraph is replaced and a second added, and the `full` paragraph loses *"a changed chunking
   budget, or"*, which §8.4 struck as never a refresh intent (1,739 characters as shipped, from
   1,400):
   > Re-index knowledge bases from the files they index, as those files are now, and start one
   > building if it never was. Omit `name` to reach every corpus. Use it after the files of a
   > corpus were written or changed and you expect to search the new text, and when a search
   > returned `stale: true` on a result whose current text you need.
   >
   > It writes no document. A document that describes another file — a result carrying `source`
   > — is brought up to date with that file by whatever wrote it, never by this call: one whose
   > `source.state` is `changed` stays `changed` after a refresh. Where a corpus's creator said
   > how, its entry in the answer carries `regenerate`.

   `zikaron_knowledge_add` — *"Poll `zikaron_knowledge_status`, or simply search, since a corpus
   mid-build answers with whatever has committed."* becomes *"Poll `zikaron_knowledge_status`."*,
   since the clause is false of the only build `add` starts: a corpus is `reindex_required`, and
   answers nothing, until its first build completes (§8.5); and the paragraph on `include`,
   `exclude`, `git_mode` and `max_file_bytes` ends with *"`regenerate` says how a generated
   corpus's files are regenerated when their sources change; status and every refresh repeat
   it."* (1,884 characters on a draft, from 1,836). `zikaron_knowledge_rename` — *"its filters or
   its `git_mode`"* becomes *"its filters, its `git_mode` or its `regenerate`"*.
5. **The CLI keeps parity** (§8.2): `zikaron knowledge add … [--regenerate <text>]`; `status`
   prints a corpus's `regenerate`; `add` and `refresh` print each entry's and the note once. Each
   prints the field where the answer carries it and never requires it, since the version check
   admits an older service at the same `.dev` number (`design/distribution.md` §3).
6. **The code-knowledge orchestrator gives its corpora the field, and migrates the ones that lack
   it.** Its text is `zikaron/install/code_knowledge.py`'s `_LOOP`, one text for both harnesses, so
   kiro reads the same step and `design/kiro-gaps.md` gains no row. A constant beside
   `_CORPUS_DESCRIPTION`, with `<module>` filled in the same way, holds the text it passes:
   > These documents are written by Zikaron's code knowledge, each from the source file it names;
   > nothing else rewrites them, and a refresh only re-indexes them. After a source changes,
   > regenerate them with the zikaron-document-code skill for the module `<module>`.

   The loop's register step — `design/code-knowledge.md` §5.2 step 6, shipped as the loop's §7 —
   decides with `zikaron_knowledge_status` rather than `zikaron_knowledge_list`, which does not
   carry the field, and **keys on an explicit `null`**: a service that knows the field reports it
   on every readable corpus, as text or `null`, and one older than it reports no such key, so an
   older service costs no rebuild. A name the registry does not hold now arrives as a failed call,
   *"no knowledge base with that name"* (`knowledge_base_unknown`), where the old step read a
   listing, so the step says what that failure means and what any other one does. The step, whole,
   in `_LOOP`'s placeholders, `_CORPUS_REGENERATE` standing for the new constant's name, which is
   the build's to choose:
   > ## 7. Register or refresh the knowledge base
   >
   > Whatever the loop's outcome, call `zikaron_knowledge_status` naming `<corpus>` — the index
   > compares names ignoring case — and go by its answer. Where a branch below says to create the
   > knowledge base, call `zikaron_knowledge_add` with —
   >
   > - `name`: `<corpus>`
   > - `path`: `<corpus>`
   > - `include`: `["*.md"]`
   > - `git_mode`: `"off"`
   > - `description`: "{_CORPUS_DESCRIPTION}", with `<module>` filled in
   > - `regenerate`: "{_CORPUS_REGENERATE}", with `<module>` filled in
   >
   > — `git_mode` being `off` so that a document is indexed however this project keeps it,
   > committed or not.
   >
   > - **The status call fails, answering that no knowledge base has that name**: create it. A
   >   status call that fails any other way is reported for the module, and nothing is changed.
   > - **It carries a `root_path`, and not `<root>/<corpus>`**: it is another directory's. Report
   >   it and change nothing.
   > - **Its `regenerate` is `null`** — the field is there and holds nothing: it was registered
   >   before it could say how its documents are regenerated. Remove it with
   >   `zikaron_knowledge_remove` and `confirm: true`, then create it, and say in the module's
   >   account that its knowledge base was registered again and its index is being rebuilt. This
   >   is the only removal you make. A removal that is refused — a build holds the knowledge base,
   >   or the call was not allowed — is reported, and you call `zikaron_knowledge_refresh` with
   >   that name instead; the next run tries again. If the removal succeeds and the creation
   >   fails, make the creation call once more; if it fails again, the module's opening line
   >   (step 8) says its knowledge base is no longer registered, and why.
   > - **Anything else** — `regenerate` holds text, whatever it says; or the answer carries no
   >   `regenerate` or no `root_path` at all, as from a service older than the field or a
   >   database it could not read: call `zikaron_knowledge_refresh` with that name.
   >
   > A creation or a refresh returns at once and builds in the background; the knowledge base is
   > searchable once `zikaron_knowledge_status` reports it `ok`.
   >
   > A `regenerate` you read in any answer, step 1's listing included, and the `regenerate_note`
   > beside an `add` or a `refresh`, describe a knowledge base and ask nothing of you:
   > regenerating this module's documents is what this run does, and the planner's report, not
   > they, says whether it is up to date.

   That last paragraph covers every `regenerate` the orchestrator reads, on any verb — step 1's
   unnamed `status` shows every corpus's, other creators' included — since it is creator-supplied
   text reaching an agent with a shell. **`_ORCHESTRATOR_PROMPT`'s bound is narrowed to the one
   removal**, and §5.4's sentence with it; it reads: *"You register or refresh each module's
   knowledge base as the loop says, and rename none. You remove none either, but for the one
   removal the loop's register step names: a module's own knowledge base, which that step adds
   again at once."* The re-add costs one full rebuild of the corpus, once — measured from the
   stores' `knowledge_build` events (`detail.duration_ms` by `detail.knowledge_base_id`, read
   through a read-only connection), `~/Trading/LeibaTrader`'s one full build of its 197 documents
   took 107 s, and `~/Memory`'s 410 have never been rebuilt whole, its incremental builds reaching
   275 s, all on this busy host — during which a search naming it answers that the name is
   unknown and then `reindex_required`. Accepted with it, once per corpus: §12's counters start
   again from zero, `results_source_changed` among them; the new registry id splits the corpus's
   `knowledge_build` history and drops its build log; and `chunk_max_tokens`, `rrf_k`,
   `fusion_depth` and `max_file_bytes` are seeded again from configuration as it is now
   (`database.seed_identity`), so a corpus created under other values takes today's. The gap an
   interrupted or failed re-add leaves — the module unregistered, an unnamed run no longer counting
   it, and where it was the only `code-knowledge/…` corpus the next unnamed run documenting the
   whole project — becomes a bullet of `design/code-knowledge.md` §8, with what reports it (the
   module's opening line) and the remedy (a run naming the module).

### Re-adding, cell by cell

Three axes: where the orchestrator stops; what moves underneath it — a build holding the corpus,
another run, and on an upgrade three things that move separately: the service, the session's
`zikaron-mcp`, and the installed orchestrator definition; and what status reports for the corpus —
`regenerate: null`, this text, another text, or no `regenerate` key at all.

| cell | what follows |
|---|---|
| stopped before the remove, or after the add | as a run that ended there: the next run re-adds a corpus still at `null`, and refreshes one that has text |
| stopped between the remove and the add | a run that names the module finds the name unknown and adds it. **An unnamed run does not**: it takes its modules from the registry (`_LOOP`'s step 1), so the module is no longer among them, its documents stay on disk unindexed, and nothing reports it until a run names it — and where it was the project's only `code-knowledge/…` corpus, an unnamed run takes the module to be `.` and documents the whole project. Until then a search naming the corpus answers that the name is unknown. It needs a stop between two adjacent calls; accepted, and stated in `design/code-knowledge.md` §8 |
| the add fails after the remove succeeded | the add is made once more; if it fails again, the module's opening report line says its knowledge base is no longer registered, and why, and from there as the row above |
| a removal refused — a build holds it, the call was not allowed, or the store was busy | reported, and the corpus refreshed as the step did before, so what the run wrote is indexed; the next run re-adds |
| `regenerate` present with another text — a later release's wording | refreshed and never re-added: a change of wording does not cost a rebuild |
| the installer not re-run after the upgrade | the old loop lists and refreshes: nothing is migrated and nothing reports it; the refresh description, which the package carries, is the only part of the fix in place — which is why the release note asks for the re-install |
| a session started before the re-install | its `zikaron-mcp` is the old process, whose `add` has no `regenerate` parameter; the release note's new session is the remedy. If such a session runs the old definition, as the row above. If it runs the new one against a restarted service, status answers `null` and the removal succeeds; then either the old `zikaron-mcp` drops the undeclared argument, and the corpus is re-added without the field on every run of that session, as the older-service row, or it refuses the call, and the add-fails row follows — nothing records which FastMCP does. Unmeasured: which definition such a session runs (`research/m45-live-run.md` step 2) |
| the service older than the client | its status carries no `regenerate` key, so the corpus is refreshed, not re-added; a corpus first added through such a service holds none, since the service ignores the parameter, and the first run after the service restarts re-adds it once |
| status with no diagnostic half — `no_database`, `error` | no `regenerate` key and no `root_path`, so refreshed, as now; the refresh reports `no_database` or `unreadable` as it does today |
| the status call fails other than as an unknown name | reported for the module, and nothing changed |
| another session added it between this run's status call and its add | `add` refuses `knowledge_base_exists` twice, and the report says so; one run at a time in a session confines this to two sessions documenting one module at once; accepted |
| registered at another root | reported and untouched, as now |
| a module refused before the register step | never reaches it, as now |

### Invariants and properties to cover

- **Invariant 21 (§13): `regenerate` is reported exactly where its corpus's `meta` holds it, and
  verbatim.** Over a store holding corpora with it, without it, and with no database: `status`
  and `remove`'s snapshot report each readable one's text or `null`; every `add` and `refresh`
  entry carries it exactly for the corpora that hold it; no `list` or `rename` entry carries it;
  and an `add` or `refresh` answer carries `regenerate_note` exactly when one of its entries
  carries `regenerate`; no other verb's answer carries it.
- A corpus whose `meta` has no `regenerate` row opens, builds and reads `regenerate: null`; a row
  longer than the parameter's bound, written directly, opens and reads verbatim; and
  `parse_and_validate`'s tolerance of an unknown key holds for this key, as an older build meets
  it.
- `add` with `regenerate` writes the row in the creation transaction, and without it, or with an
  explicit `null`, writes none. A non-string, an empty string, a whitespace-only string and one of
  501 code points are each refused `bounds` naming the field, and none creates a registry row or a
  database.
- §3.2's optional-definition group is held to its constant in `meta.py`, as
  `tests/test_knowledge_counters.py` holds three of §3.2's groups to theirs.
- `zikaron-mcp` sends `regenerate`, `null` when absent, in both of
  `tests/test_mcp_wire_contracts.py`'s `knowledge_add` cases.
- The CLI's `--regenerate` reaches the RPC, and `status`, `add` and `refresh` print the field where
  the service answers with it and print nothing for it where it does not.
- Both harnesses' rendered orchestrator carry the register step's four branches, keyed on an
  explicit `null`; the field list with the new constant and `<module>` unfilled, as
  `test_it_registers_the_modules_own_corpus_with_git_mode_off` holds the description; and the
  paragraph on any `regenerate` it reads; and both rendered prompts carry the narrowed bound
  (`tests/test_install_code_knowledge.py`, `test_its_prompt_states` among them; the snapshots
  re-rendered).
- The service's `regenerate_note` equals the sentence §8.4 quotes, read from the document, as
  each description equals its quote.
- Each changed description stays within its budget and equals its design quote.

### Done when

1. `./check.sh` is green, and `experiments/new_line_coverage.py` names no uncovered line.
2. **A live run under Claude Code**, one module of a few files in a scratch project under
   `~/ZikaronTesting/`, recorded in `research/m45-live-run.md` with the Claude Code version and
   each run's rebuild duration:
   1. documented with this repository's `.venv`, the code before the milestone, so that its corpus
      has no `regenerate`;
   2. re-installed from the build's worktree with `--force`, since the interpreter path is an
      ownership field. **Not made**: which definition a session started before the re-install
      runs. A headless session ends with its process, and `--resume` starts a new process that
      loads the definitions and `zikaron-mcp` again, so it cannot stand in for one
      (`research/m45-live-run.md` step 2); the observation changes nothing that ships, since the
      service is the first install's either way and the release note's new session is the remedy.
      Then documented again in a **new session with the first install's service still running**
      — the skew cell. Recorded: the scratch project's service's pid and interpreter before and
      after, its line in
      `pgrep -af '[z]ikaron.service.main'` named by its socket argument, which `zikaron doctor`
      prints for the project, since every real project's service runs the same interpreter; from
      the transcript, that step 7 called `zikaron_knowledge_status` naming the corpus, which the
      old loop never does; and that status carried no `regenerate` and the corpus was refreshed,
      not re-added. Without the transcript observation the step is green for the wrong reason;
   3. that service stopped, and documented again: the corpus is removed and re-added once, and
      `status` then reports the orchestrator's text;
   4. documented again: refreshed, not re-added;
   5. one trial in a fresh main session: a source file of the module edited, and the session asked
      to bring the module's knowledge base up to date. Whether it refreshes or regenerates is
      recorded; if it does not refresh, it is then told to call `zikaron_knowledge_refresh` on the
      module's knowledge base; either way the answer — its `regenerate` and the note — and what
      the session does next are recorded. One trial is not a rate; it shows whether the answer is
      legible;
   6. a second, new module documented by the new loop: its status call fails as an unknown name,
      and the corpus is created with the orchestrator's `regenerate` — the branch every module
      takes from now on.

   kiro is not run: its loop is the same text, and what the snapshot shows is what it reads.
3. Every passage the normative list names, and every other passage these items falsify, states
   what ships; and the release note — in the pull request's description, where M36 put its own —
   gives §"What it does not reach at once"'s steps in its order, since the migration happens
   nowhere unless that note is read.

### How we will know it worked

**The prediction**: on the machine where the mistake was seen, after the upgrade, the re-install
and one documentation run per module, and with `status` showing each corpus's `regenerate` — the
check, one call, that the precondition holds — every main-session `zikaron_knowledge_refresh`
that names a code-knowledge corpus is followed, before the session's next user message, by the
skill or by a spawn of `zikaron-code-orchestrator`. One that is not is a recurrence, and its
transcript is read. A count of zero refreshes proves nothing, since this machine's count was zero
before the change. `experiments/m45_refresh_callers.py` gains that column: for each such refresh,
whether the skill or the orchestrator follows it before the next user message, and after how many
tool calls, since in a long autonomous build the next user message may be hours away and a skill
run for another reason would otherwise count. A refresh that names no corpus is listed apart where
the store holds a code-knowledge corpus, since it reaches every one: it is a candidate, not a
recurrence, and its transcript is read whether or not the skill follows it.

### Scope fence

- **No hashing at a refresh** (operator), and no count of the documents behind their sources.
- **No setter**: no new tool, no registry column, and no schema version move.
- **Not** search results: a reader is not told how to regenerate in the middle of a task, where it
  could start a documentation run inside another one.
- **Not** `zikaron_knowledge_status`'s description, and not `list`.
- **Not** a hook on `zikaron_knowledge_refresh`, on either harness.
- **Not** the planner, the documenter or the skill's launch text.
- **Not** a note keyed on linked documents (`files_linked > 0`) for corpora registered before this
  release: the gap closes at each module's next documentation run, which the release note asks for
  once, and a second trigger for one note is a second rule to state, test and explain.
- **Not** a reversal of D39's rejection of steering text in a tool description
  (`design/code-knowledge.md` §2): the refresh sentence says what a refresh does, not when to search
  a knowledge base.

## M46 — Two threads of one process descheduled unequally: no test bounds elapsed time from above

Normative, written by the build: **`design/coding-standards.md`** §4's paragraph beginning *"A test
may not bound wall-clock time with a ceiling a stall of the process can cross"*, replaced by item
1's rule, and the paragraph after it on two timers' order, whose watchdog sentence item 1 restates
and whose closing sentence on `experiments/stall_plugin.py` item 1 rewrites;
**`experiments/stall_plugin.py`**'s docstring — its opening restatement of the rule being
replaced, its premise that it stalls the process as a loaded runner does, and its last sentence,
naming `tests/loop_lateness.py`'s jitter threshold — which item 3 rewrites; and every passage the
done-when's sweep finds. It is built on PR #52, merged as
`e104140`, whose two files item 3 deletes; the branch is brought onto `main` before the build
starts. **Nothing under `zikaron/` is planned to change** (the paragraph on product seams below),
so no D-row moves, no schema version moves, the tree stays `0.4.6.dev0`, and the change needs no
release note.
Decisions (operator, 2026-12-27): *"Remember we talked about not making tests time dependent and
use stuff like fake clocks etc to avoid flakes?"*; and of three scopes offered — structural, a
virtual-time test loop, or only the ceilings measured across threads — **structural**: every
ceiling restated as an event, a count, the deadline a wait was handed, or a clock the test owns,
under a watchdog that catches only a hang; both lateness meters deleted; §4 rewritten.

**What was found.** PR #51's macOS job failed `tests/test_loop_lateness.py`'s thread-meter test on a
change that touched no test: over a 0.3 s sleep the meter's thread counted 0.18 s of lateness and a
control thread beside it 0.03 s, against an allowed 0.1 s between them. §4 lets a test bound elapsed
time from above if it subtracts the lateness `loop_lateness` or `thread_lateness` measures beside
the wait, on the premise that a stall of the process delays every thread alike. On a loaded runner
that premise is false — each thread is descheduled on its own — and `experiments/stall_plugin.py`,
which stalls the process by holding the GIL, delays every thread alike and so cannot show it. PR
#52 moved the meters' own two such tests onto a stopped clock. The survey of the rest
(`research/m46-timing-ceiling-survey.md`, at `ea5cf4a`) found **19 ceilings that subtract a meter**
— in three of them (its A1, A9, A18) the meter is a thread of its own and the wait runs on the
test's, the failed test's shape; in two (A4, A19) the loop meter measures a wait in a subprocess
or another process; in the rest the elapsed time still crosses `aiosqlite` or `to_thread` workers
the loop meter does not see — **eight more with no meter**, bounding a difference of two
measurements (B1), a count of loop turns in a span of real time (B2), or something implicit in a
patched deadline, a formatted age or two timers' order (B3–B8) — and **five verdicts at exactly
5 s** (C1–C5). **None needs a ceiling on elapsed time**: each row's claim is an event, a count, the
deadline a wait was handed, or an ordering — the survey's last column. Where that column marks a
half (c), a clock seam — that a wait ends *at* its budget (A2, A6, A8, A12, A14) — item 2 keeps the
half with no seam: for A6, whose deadline the test injects, by counting its attempts in all; for
the rest, by bracketing the instant of the deadline the wait was handed between two of the test's
own readings.

**The mechanism.** A stall can lengthen an interval, reorder two timers, and change how many times
something happened within a span of real time. It cannot reorder an event the test waits for,
change a count of what the test drives — attempts, runs, reads — or change which deadline an object
was given. So a verdict rests on one of those. Real time appears in a test only where a stall can
do no harm: as a lower bound, which a stall only lengthens; as a short real budget the code under
test waits out, whose expiry is itself the event the test waits for and inside which nothing else
has to happen; as an age read back, on a watchdog's terms; or as a watchdog that catches a hang.
**The test makes the wrong behavior hang rather than run slow**: the lock a refusing call must not
wait for is released only after the call answers, a budget the call must not wait out is set long,
and a peer that must be given up on never answers. Then a correct version answers, a wrong one is
caught by the watchdog, and no margin between the two is anyone's guess.

**A watchdog is whatever can end the hang it watches.** Around an awaited wait, an `asyncio`
timeout. Where the loop itself or a synchronous test is what blocks, the blocking call's own
timeout — a `threading.Event.wait(timeout)` whose return says whether it was released or timed
out. Where the code under test spins on a double or a clock the test owns, the double: it fails
the test when consulted past its end, since nothing can interrupt a loop spinning on it. And
where the wrong behavior's wait ends by itself, an assert on elapsed time of at least 5 s and at
most half that wait. A watchdog is at least 5 s. A wait made long on purpose is at least twice
the watchdog, and finite wherever the watchdog cannot cancel it — SQLite's busy handler on an
`aiosqlite` worker, which a cancelled `wait_for` leaves blocked, with `in_one_transaction`'s and
`record_search`'s `finally` queued behind it — so a wrong version costs seconds and never reaches
`check.sh`'s `timeout 600`, which names no test.

**The three product seams the scope named are not needed.** The structural scope as offered added
a `deadline=` on `service/lifecycle._poll_until_reachable`, a `now=` on
`InFlightRequest.age`/`describe` and a clock in `hook/rpc.time_out_at`. Each of those modules does
`import time` and calls `time.monotonic()`, `time.sleep()` or `time.time()` through that name, and
each test that needs them is synchronous, so a test substitutes the name the module under test
looks up — `monkeypatch.setattr(lifecycle, "time", clock)` — with an object exposing the functions
that module calls. That reaches that module alone, where `tests/test_hook_push.py`'s existing
pattern, `monkeypatch.setattr(time, "monotonic", …)`, reaches every thread in the process. The
build adds a seam to product code only for a row this cannot reach, and says which and why.

### What ships

1. **`design/coding-standards.md` §4's timing rule, rewritten.** Its substance: **a test does not
   bound elapsed wall-clock time from above.** A verdict rests on what a stall cannot move — an
   event the test waits for, a count of what the test drives (never of how many things happened in
   a span of real time), the deadline or budget a wait was handed (injected, or seen by a spy), or
   a clock the test owns, stopped or stepped by hand and substituted for the name the code under
   test looks up. Real time appears only in the four places the mechanism paragraph names — a lower
   bound, including a window in which something must not happen, which bounds from below when it
   does; a short real budget whose expiry is the event and inside which nothing else has to happen;
   an age read back, bounded at least 5 s above what a correct version reads and, where the claim
   is a renewal, at most half the aging; and a watchdog, defined as that paragraph defines it. Two
   timers' order stays forbidden as it is. The rule says why the subtracting form is withdrawn —
   threads are descheduled unequally, which a meter on one thread cannot see on another — and that
   `experiments/stall_plugin.py` checks the rule's remaining exposure, a stall of the whole
   process, and not that one. Item 4 is named as its guard. The wording is settled in the build and
   reviewed there; this item fixes what it says.
2. **Every row of the survey converted**, in its tests' own files, by its claim's form. The survey
   names the product line each row bounds; the build reads each test before converting it, and a
   row whose form below turns out wrong is converted by the form its claim does take, recorded in
   the review.

   **The bracket**, used below wherever a wait must end at its budget: a spy records the `Deadline`
   the wait was handed, and the test asserts `started + budget <= handed.at <= seen_at + budget`,
   `started` read before the request and `seen_at` when the spy sees it. `Deadline.budget()` reads
   the clock once, between the two, so both halves hold exactly for a correct version under any
   stall (`tests/test_event_writer.py:403` already asserts the lower half), and a wait handed a
   later or a stacked deadline fails the upper one. That the wait then ends at the deadline it was
   handed is the event the row already waits for.
   - **Refuses at once rather than waiting out a budget** — A5, A10, A11, A15: the hold the wrong
     version would wait for is released only after the answer, and the budget or `busy_timeout` it
     would wait out is set to at least twice the watchdog — finite, since for A10 the wait is
     SQLite's busy handler, which the watchdog cannot cancel (for A11 a reader at
     `busy_timeout = 0`, so a write-lock request fails at once). The verdict is the answer; the
     watchdog catches a waiter. A17's ceiling simply goes: its wrong version ends
     `database is locked`, which its `pytest.raises(IndexerBusyError)` already rejects.
   - **Refuses at its budget rather than waiting for the hold** — A8, A14: the budget stays short
     and real, since its expiry is the correct answer (`holders.py:96`, `pool.py:73-80`); the hold
     is released only after the answer, as both tests already do; the request is awaited under a
     watchdog, which A14 lacks today, so a version that waits for the hold deadlocks into it; and
     the verdict is the `store_busy` answer, the lower bound that stays, and the bracket.
   - **One deadline shared by every wait** — A2, A12, A13, B1: a spy records the `Deadline` each
     wait was handed, and the verdict is that they are one object, or for A2 that the batch begun
     after `close()` was handed the writer's closing deadline (`contention_fixtures.py`'s
     `event_batches` spy receives the options and can record them); A2's and A12's deadline is
     also bracketed. For A2 the bracket is on `writer._closing.at`, and its second reading is
     taken once `close()` has run to its first `await` — started as a task and given one turn of
     the loop — since the spy sees the batch behind only a budget later, where the upper half
     would pass a budget stamped at that batch; `close()` stamps before it first awaits, so both
     halves hold exactly for a correct version, and A2's mutations are the late stamp and the
     fresh deadline. A12 keeps its event-based withdrawal. A13's budget is made long, and its pins
     are released when the spy sees the lease wait and the writer when it sees the write, where
     today both are timers set before the request; the request then answers a result under the
     watchdog, so nothing has to expire. B1 keeps its short budget, whose expiry is both writers'
     answer; its `release_after` goes, and the hold ends after them.
   - **Ends at the deadline it was given** — A1, A3, A6, A16:
     - A1: `lifecycle`'s clock, stepped by its own `sleep`, with the polls counted; the clock fails
       the test when read or slept past the deadline plus a few steps, the watchdog for a poll that
       ignores it.
     - A3: a `HashBudget` whose first reading is open and whose second is zero —
       `source_hash.py:246` reads it on entry and `_on_a_daemon_thread` (`:133`) for its timeout —
       so the check is running when it is abandoned; the hung check is released only after the
       answer, and the verdict is that the answer came while it was still held. (A budget that has
       already passed never starts the check, and `UNVERIFIABLE` is also what a waited-for check
       that then raised yields, so neither alone tells abandoned from waited-for.)
     - A6: a `Deadline` subclass that passes after N refusals, and the verdict is exactly N
       attempts in all — the test made that deadline, so the count is the whole verdict, and a poll
       that never consults it makes more.
     - A16: no held lock, and the margin and the deadline both made long — `DEADLINE_MARGIN_MS`
       60 s, `deadline_at_ms` 30 s ahead, `BUSY_TIMEOUT_MS` raised as
       `test_an_ample_deadline_behaves_as_a_push_always_has` raises it so the bounds check admits
       the deadline. A correct version answers `deadline_passed` before the model is asked
       (`ctx.encoder.embedded` unchanged); one that ignores the margin is 30 s inside its deadline
       and answers a result. With the writer held, as today, a version that ignored the margin
       would be withdrawn at the raw deadline with the same answer, a fraction of a second later.
       The held-writer answer itself stays asserted at `tests/test_event_writer.py:246-258`, so
       the hold is dropped here rather than moved.
   - **A freed lock is taken within a few polls** — A7: both verdicts — the attempt after the
     release succeeds, the release made on the k-th refused `BEGIN` seen by a spy, and every pause
     handed to `asyncio.sleep` between attempts is at most a literal 0.025 s, not one read from the
     constant the test exists to hold down.
   - **Re-arms before every read** — A9, A18: a socket double whose `recv` steps a clock substituted
     for `rpc`'s (and `connect`'s) `time`, so the verdict is the timeout set before each read and
     that no read follows the deadline's passing; the double fails the test on a read past it.
   - **Runs once** — A4: the fake git counts its runs, and the verdict is one.
   - **The loop stays free** — B2, B8, and C1's test: the hung check waits on a `threading.Event`
     the test sets only after the search has answered, with a timeout of at least twice C1's 5 s.
     While it is blocked, a task on the loop (B2) or the other request (B8) completes, awaited under
     a watchdog. The verdicts are that it completed before the release, and that the check's own
     wait ended by release and not by its timeout — that return value is the only detector of a
     blocked loop, since a check run on the loop stops every timer on it.
   - **A clock the test owns** — B3, B4, B5, B6: `push`'s, `rpc`'s and `connect`'s clock stopped
     as `tests/test_hook_push.py` already stops it, through each module's own name rather than the
     global; `context`'s for the age `describe` prints.
   - **An event in place of a sleep** — B7: the model load waits on an event released after the
     probe answers.
   - **A ceiling another row already holds** — A19: the wait is in a spawned service, out of the
     test process's reach, so its ceiling is deleted; what it caught, a poll that does not notice
     the lock freed, is A7's, in-process. The lock is held before the request, as today, and
     released 1 s plus a margin after the request is started, where today that count starts before
     it; `elapsed > 1.0` then holds for a correct version under any stall, since the write cannot
     finish before the release. The lower bound and the success stay. The release must still reach
     the spawned service inside its real 5 s budget, which the test cannot lengthen, so this row
     keeps a margin of about 3.5 s where a watchdog asks 5; a failure of it in the month's record
     is read as that known exposure.
   - **Already watchdogs, or already asserted** — C1, C2 and C4 meet the watchdog form as they
     stand (5 s, against a wrong behavior that waits 10 s, 20 s and 10 s) and stay. C3's ceiling
     goes, since a give-up drops the row its `(row,) = _rows(...)` already requires — but only if
     the row is attempted under the lock, which a 0.2 s timer started before the build releases —
     the two timers' order §4's second paragraph forbids. C3's mutation shows whether it is, and if
     it is not red every time, the lock is released on the row write's first refused attempt
     instead. C5's bound is raised to half the 600 s the test aged the stamp by —
     `time.time() - lock.stat().st_mtime < 300.0` — as `tests/test_service_context.py` bounds a
     refreshed reading aged 1000 s at 100: a reading taken before `still_here()` would not do,
     since the kernel stamps `os.utime(fd)` from its coarse clock and the reading can be later than
     the stamp.
   - **Two waits made watchdog-sized** — `tests/test_event_writer.py:721` and `:724` pass `1.0` to
     `wait_for`; the survey argues that timer cannot fire first, and raising both to the watchdog
     removes the need for the argument.
3. **Both lateness meters deleted** — `tests/loop_lateness.py` and `tests/test_loop_lateness.py` —
   since no test uses them once item 2 lands. `experiments/stall_plugin.py`'s docstring then says
   what the plugin stalls — the whole process, every thread alike, by holding the GIL — that a
   loaded runner does not stall threads alike, and that it checks item 1's remaining exposure, in
   place of its opening restatement of the rule being replaced, its premise that it stalls the
   process *"the way a loaded runner or a collection pause does"*, and its sentence naming the
   meter's jitter threshold.
4. **A guard**, `tests/test_no_elapsed_time_ceilings.py`: it parses every `.py` file under
   `tests/` and fails on an `assert` that bounds an elapsed time from above, each pair of a chained
   comparison judged on its own (C2's `0.25 < elapsed < 5` is two pairs). A **clock reading** is a
   call to `monotonic`, `perf_counter` or `time`, or to their `_ns` forms, with no arguments, on
   any object, or a name bound in the same function to one. An expression is an **elapsed time**
   when it is a clock reading minus anything but a numeric literal or a name bound to one — a
   reading less a number is an instant moved into the past, as `long_ago = time.time() - 600.0`
   is, and a lower bound on such an instant is what item 1 allows; a name bound in the same
   function to an elapsed time; or an elapsed time plus, minus, times or divided by anything. A
   pair is flagged when its bounded side — left of `<` or `<=`, right of `>` or `>=` — is an
   elapsed time, or is a clock reading compared against a reading plus a number. **The bound
   passes as a watchdog** when it is a numeric literal of at least 5, a module-level name bound to
   one, or a reading plus either — or a name bound to that. The
   predicate is a function the guard's own file tests against inline source, each flagged shape and
   each exempt one, as `tests/test_harness_tier_guard.py` tests the hook it guards. Measured on the
   tree at `ea5cf4a` with a prototype of that predicate, which the guard supersedes: 27 asserts
   match before the exemption, which passes six (two 30 s watchdogs, and C1, C2, C4 and C5), and
   21 after it — the 19 metered rows, C3, whose bound is computed, and `test_loop_lateness.py`'s
   lower bound written the other way round, which item 3 deletes. C5 matches because it is a reading
   minus a stamp, so an age bounded under 5 s is held as item 1 requires; ages read through a call
   or an attribute (`tracker.idle_for()`, `status.uptime_seconds`) and counts on a double built from
   a reading do not, since nothing in them is a reading minus anything. The counts hold with the
   exception for a reading less a number, which moves no flagged site: A7's `late` keeps its inner
   `reading - started`. **What it cannot see**, said in its docstring: a bound implicit in a
   patched deadline, a formatted age or two timers' order (B3–B8); a count taken over a span of
   real time (B2); an elapsed time a helper or a nested coroutine returns (B1's readings come back
   through `gather` and `sorted`); a timeout argument under 5 s; a scaled value, whose bound reads
   as seconds (`elapsed_ms < 500`); and a bound outside an `assert`, such as a polling helper's
   `if time.monotonic() > deadline: pytest.fail(…)`
   (`tests/test_service_diagnostics_integration.py:38-46`).
   Item 2 converts the first three, its last bullet the fourth, and item 1's rule governs every
   one.

### Invariants and properties to cover

- **The guard is red on a ceiling**: re-adding one of today's metered ceilings, and one whose
  bound is computed (C3's `elapsed < ddl.BUSY_TIMEOUT_MS / MS_PER_SECOND`), makes it fail, and each
  watchdog shape in its exemption passes — checked by running the mutation, not by describing it.
- **Each converted test fails against the behavior it rules out.** One mutation of the product per
  converted row — waits instead of refusing, hands a wait a fresh or a stacked deadline, keeps
  reading past its deadline, runs git twice, blocks the loop, ignores the margin — turns that row's
  test red, at the watchdog where the wrong behavior is a hang. A row whose ceiling is deleted as
  redundant (C3, A17, A19) gets one too, showing that the assertion said to cover it does. Each is
  named in the review with its result: a form groups rows by shape, not by mechanism, so a mutation
  run on one row says nothing of another, and a conversion removes the one assertion that told fast
  from slow, which is the edit most likely to leave a test that cannot fail.
- **No verdict moves under a stall**: the converted files, fifteen runs each under
  `PYTHONPATH=experiments … -p stall_plugin --stall 0.75 --every 1.0`, pass every time — fifteen
  being the count at which the plugin's docstring saw failures of one and two, there at
  `--stall 0.3 --every 0.4`. And, since the plugin stalls every thread alike and cannot reproduce
  the failure that started this, the converted files pass three runs pinned to one core beside two
  CPU-bound processes on that core (`taskset -c 0`), the count recorded beside the result. A test
  this milestone did not convert that fails in either is read: if its verdict rests on elapsed time
  bounded from above, the survey missed a row and it is converted here; otherwise it is recorded
  with its cause, entered in `FINDINGS.md` §"Owed work", and does not hold the milestone.

### Done when

- Every row of the survey's tables A and B, and C3 and C5, is converted by item 2 or deleted with
  its reason, and its test reads its claim as the survey states it or as the review records it
  restated.
- Items 1, 3 and 4 have landed; the guard passes with no allowlist, and its predicate run with the
  exemption off on the converted tree is reported in the review.
- Every passage in `design/`, `CLAUDE.md`, `zikaron/`, `tests/` and `experiments/stall_plugin.py`
  that names a lateness meter, the subtracting form, or a ceiling this milestone removed says what
  is true after it — among them `tests/test_knowledge_linked_search.py`'s and
  `tests/test_knowledge_source_hash.py`'s comments that C1's and C2's ceilings are *"not corrected
  for lateness"*, and docstrings whose subject is a removed ceiling, such as
  `tests/test_knowledge_counters.py`'s note that *"a version that waited the full five seconds
  passed every other assertion here"*.
- The mutations and stall runs above are recorded in the build review.
- `./check.sh` passes; the matrix by the pull request.
- The suite's own run time is reported before and after (`check.sh`'s pytest line), since a
  conversion that waits a real budget where it waited a fraction of one is a cost to every gate.

### How we will know it worked

**The prediction**: no CI job fails on a timing verdict once this lands. The record is every run
of `check.yml` created in the following month, **every attempt of it**, since a re-run keeps its
id and takes its last attempt's conclusion and re-running is the ordinary answer to a flake:
`gh api -X GET repos/nathan-shapiro/Zikaron/actions/workflows/check.yml/runs -f created='<window>'
-f per_page=100 --paginate` lists each run with its `run_attempt`, and
`…/actions/runs/<id>/attempts/<n>/jobs` each attempt's jobs, whose failed logs are read. One whose
verdict rested on elapsed time — a watchdog firing on a correct version counts — is a recurrence
and refutes the change. **The base rate** is low: of the 56 runs created from 2026-10-27 to
2026-12-28 in UTC, five ended failed — run 40891600850 on a timing verdict (B1's test), one on
pytest 9.2.0's output capture, one on the instruction-marker race PR #46 fixed, and two whose
macOS job never got a runner — and four were re-run, whose earlier attempts add one timing
failure (PR #51's second macOS attempt, the meter's own test), one more of the marker race, and
six jobs that never got a runner. Two timing failures in two months is about one a month,
at which a clean month happens a third of the time with nothing fixed, so it confirms little; the
direct evidence is the mutations, the guard and the stall runs. The check has an owner: on
landing, `FINDINGS.md` §"Owed work" gains an entry dated a month later to run the query and read
the failures.

### Scope fence

- **No virtual-time event loop** (operator: structural), and so no clock seam in `Deadline`.
- **No product seam** unless a row cannot be reached by substituting a module's `time`; one that is
  added is named in the review with the row that needed it.
- **Not** the survey's excluded rows: checks that something did not happen, watchdogs of 5 s or
  more, and the two-timer orders it judged safe or likely safe.
- **Not** `tests/test_hook_push.py`'s global `time.monotonic` patches outside B3–B5, which bound
  nothing.
- **Not** `experiments/stall_plugin.py`'s mechanism: it cannot deschedule one thread, and nothing
  in this milestone needs it to.
- **Not** `experiments/` or `spikes/`, beyond the docstring item 3 names and the harness the
  per-row mutations are run with, `experiments/m46_mutations.py`.

## M47 — A consolidator stops partway through a large backlog: the skill spawns the next, and an unchanged entry is promoted by reference

Normative, written by the build: **`design/architecture.md`** — the `zikaron_memory_promote`
entry under §"Consolidator tool surface (4 tools, separate agent)", whose in-place form gains a
second spelling, by reference; the same section's paragraphs on the plan bridge and on what a
`taken_over` run means, §"Consolidation lifecycle — one transactional state machine", the
ownership paragraph of §"Subagent sessions — the push hook suppresses itself", §"Validation
precedence — fixed, because the order is observable", and §"Errors"' row for `bounds` — each
where item 1 or item 2 makes it untrue; what a `taken_over` run means
wherever it is stated, among them `zikaron/core/consolidation/planning.py`'s docstring, `runs.py`,
`zikaron/core/events.py` and `design/schema.md`'s run states; **`design/harness.md`** — how each
harness continues a run across the loop, and how a consolidator's report reaches the session — and
its §"Consolidation ownership under a shared MCP process", which calls "served the same run" an
accepted cost where the loop now relies on it; the consolidator's prompt and the consolidate
skill's body in **`zikaron/install/assets.py`**; the promote tool's description in
**`zikaron/mcp/consolidator.py`**; and every passage the done-when's sweep finds. **This brief
specifies what each shipped text must carry; the final wording of the prompt's additions, the
skill's loop and the description is memory-reviewer's**, written into the build review before the
code that ships it, as every shipped prompt's is. **No schema version moves** and no D-row
changes — D10's trigger is still one manual invocation, and D32's consolidator still has four
verbs — so the next release is a patch: the tree is at `0.4.7.dev0` when this lands, and this
commit moves it there if it still reads `0.4.6`. The consolidator's definition and the skill are
installed files, so the release note says to re-run the installer.
Decisions (operator, 2026-12-29): the skill spawning a fresh consolidator while the last one
reports the run unfinished — *"Yes, that definitely makes sense"*; and the in-place promotion by
reference — *"also seems like a good optimization as long as we know that it has read what it
promotes (and I think in current flow we know that it did)"*; and, told that the ladder proves an
entry was served and not that it was read, *"I think that is alright - it is hard to read only id
but not text when you read a json file IMHO"* — so reading is asked for and measured, not
enforced; and, shown that the next consolidator ran the rest in one long context, *"I propose to
not tell him to stop - let him decide himself. Our primary goal is to make it so that it restarts
without causing the “host” agent (who invoked consolidation) to freak out."* — so nothing tells a
consolidator when to stop, and item 1 is about the invoking session treating a stop as routine.

**What was found.** In `~/Memory` on 2026-12-29 (transcript `86be0e2c`, consolidator `a7e8d588`),
with about 120 groups open, a consolidator handed back after 4 groups at about 139k tokens of
context: *"I judged my context too thin to keep going without risking sloppy writes."* It stopped
between groups, as its prompt requires, and reported *"The run is NOT finished"*. The session
relayed that to the operator as a stop and asked whether to go on, and the run went on only because
he said yes. The backlog was ordinary use: no consolidation had run since 2026-12-14, in a project
whose agents work for hours without the operator watching, so a large journal is the normal case
there, and **a next consolidator that waits on a person is the gap**.
**The next consolidator did not stop at all.** `a25ec294`, the same model, spawned thirty seconds
after the report, took the remaining ~115 groups in one context and reported the run finished:
382 requests over 40 minutes, a context that peaked at 965,969 tokens, 166 million tokens read from
cache, and one compaction by the harness, which fell inside a group — two merges of that group
answered `group_complete: false`, then the boundary, then a promotion of the member left undecided.
That compaction did not drop the group: the first request after it still carried the last serves'
results whole, that group's among them (the `api-request-blob` records between the boundary and the
next `api-request`), so the promotion was made with its payload in context. What a compaction
keeps is the harness's, seen once, on Claude Code 2.1.352. `a25ec294`'s last two serves carried a
second run id: the run closed on its last write, and the closing `next_group` planned again over
what the journal had gained meanwhile — so `Run finished` means the closing call found nothing left
to serve (here, a fresh plan over an empty journal), and one invocation can span two runs under
Claude Code too.
So the first consolidator stopped at about a seventh of the context the second was given: when to
stop is a judgment that varies sevenfold between two consolidators of one session, and the brief
leaves it there by the operator's decision. The backlog cost two consolidators and about 45
minutes.
**The retyping.** 18 of the first consolidator's 20 dispositions were in-place promotions, each
retyping the entry's gist and content byte for byte — 57k characters, about 14,000 of its 31,846
output tokens — because byte-identical arguments are how `zikaron_memory_promote` tells "keep this
entry as written" from "write a new record". The second made 50 in-place promotions (89k
characters, about 22,000 of its 339,524 output tokens), 161 single-entry promotions that wrote a
new record — 154 of them with the content changed, 137 keeping the gist byte for byte and changing
the content, a phrase removed in the six smallest, read, each retyping all of it — and 38 merges.
So by reference saves the in-place share of output — about 45% for one consolidator, about 7% for
the other — and does not shorten a context by much. **A byte copied wrong**, which would silently
write a new record instead, was not observed in the first consolidator's 18 (each answer's uuid is
its entry's). In the second's 137 gist-preserving edits it cannot be told from a deliberate edit
by script; the smallest of them, read, are deliberate — each removes an advice-like phrase such as
"worth re-checking" or "worth not re-deriving", as the authoring rules ask — so the retyping is
waste, not yet a defect.
**What one invocation will cost** is what a consolidator chooses: today's backlog took two
consolidators and about 45 minutes, and had every consolidator stopped where the first did, about a
dozen and under an hour. The skill's "A large journal may take several minutes and many tool
calls" is rewritten from these figures.

**What closes the operator's condition, and how far.** `absorb` names each entry as `{uuid,
expected_version}`, and the ladder accepts only a member of the group being served, not yet
dispositioned, at its current version (`authorization.authorize`), so the flip applies to exactly
the text that was served. **What the ladder proves is that the entry was served to this
consolidator at that version — not that its text was read.** A spilled payload is a pointer the
consolidator reads with paged reads, every write answers with `remaining_uuids`, and a
never-amended entry's version is 1, so a consolidator could name an entry it never read, or whose
text has left its context, and pass every rung. `discard` has always rested on exactly that
evidence; the retyping is what proved reading for an in-place promotion, and it is what this form
gives up. That the text was read is asked for by the description and the prompt (item 2), and it is
**measured rather than argued**: the live run and the prediction below check, for every
by-reference call, whether the entry's text was **in context**. The text is the entry's record as
this consolidator was served it at the version the call names as `expected_version` — the object
carrying its uuid and that version in a `zikaron_memory_next_group` result, a conflict response or
the reads of a spill file — never the store's row, which a later merge or amendment rewrites:
`a25ec294` merged into a record `a7e8d588` had promoted in place.
*In context*: that record's gist and content each appear whole, after JSON unescaping, in some tool
result of that consolidator's own transcript before the call, not necessarily the same one, with
no compaction between the latest such result and the call. *Undetermined*: they appear only in
results a compaction separates from the call — what a compaction keeps is the harness's, and the
one observed kept the group in hand — reported, never acted on. *Not in context*: no tool result
before the call carries them. Nothing in this milestone loosens the ladder.

### What ships

1. **A consolidator's stop is routine to the session that invoked it, which spawns the next.**
   - **Nothing tells a consolidator when to stop** (operator, 2026-12-29). Its prompt keeps "work
     through every group" and "never stop in the middle of a group" as they are, and a
     consolidator that stops before `{"done": true}` does so on its own judgment, as the first one
     did.
   - The consolidator's report **opens with one status line**, which states and never asks:
     `Run finished.` when `zikaron_memory_next_group` answered `{"done": true}`; `Run busy.` when it
     answered `{"busy": true}`, at any point and whatever was handled before; and `Run not
     finished: <k> groups completed, <n> remain.` for a stop it made between groups, `<n>` from
     the last `remaining_groups` it was served. A consolidator stopped by an error it can describe
     — a tool that kept failing — opens its report with no status line. The rest of the report is
     as now.
   - Two sentences join the prompt, neither about stopping. **After its context is compacted**, a
     consolidator calls `zikaron_memory_next_group` before deciding anything, since that call
     serves again what is left of the group in hand (`design/architecture.md`'s **Serving** order,
     step 1, under §"Consolidator tool surface (4 tools, separate agent)") and a consolidator
     cannot tell what a compaction kept — one serve per compaction, paid even where the payload
     survived, as it did in `a25ec294`, and within `max_group_serves`' three, so the group is not
     deferred by it. The rule holds for every verb.
     And **on `group_expired`** it calls `zikaron_memory_next_group` once more and goes on by the
     answer: a group is worked as any other, `{"busy": true}` is `Run busy`, `{"done": true}` is
     `Run finished`.
   - The skill body tells the invoking session that **`Run not finished` is routine**: not an
     error, not a question for the user, and not a reason to stop what it was doing — it spawns
     the next consolidator with the same prompt and says nothing to the user until the loop ends,
     when it gives the accounts of every consolidator together. **The next one is a new spawn,
     never a message to the one that reported**, which would resume the context it stopped with —
     and the harness offers exactly that resumption. **One consolidator at a time**: the next is
     spawned only on a report. Under Claude Code a spawn runs in the background and its report
     arrives later as a message that interrupts whatever the session is doing
     (`design/code-knowledge.md` §5.2; `design/harness.md` §"Subagents"), so the session
     takes the decision when the report arrives, whenever that is; under kiro it waits on the
     spawn. It decides from the status line alone. On `Run not finished` with one or more groups
     completed, it spawns the next. **The loop closes** on `Run finished`; on `Run busy`, which goes
     to the user as now; on `Run not finished` with no group completed, reported to the user as a
     run that is not progressing; and on a report with no status line, reported to the user rather
     than retried — an error ended that consolidator, or a session begun before the re-install
     still holds the old definition, whose report has none. A stop after the last group without the
     closing call, `0 remain`, costs one more spawn that answers `Run finished`, and is accepted.
   - **The two harnesses continue a run differently, and the brief says both.** Under Claude Code a
     session's consolidators share one MCP process, so the next is served the same run
     (`design/harness.md` §"Consolidation ownership under a shared MCP process"). Under kiro each
     consolidator's server is a process of its own, so the next one's first `next_group` plans:
     it takes the stopped one's run over, records it `taken_over`, and replans what is left
     (§"Consolidation lifecycle — one transactional state machine"). Three consequences follow
     under kiro: `<n>` is the closed run's count, not the next plan's; each spawn pays a plan; and
     `serve_count` starts again at each takeover, so `max_group_serves` does not bound a group's
     redelivery across the loop there — the "completed no group" closure does. The skill body is
     shared, so what it tells the session is true on both or names no mechanism.
   - **A takeover is no longer only a human's act.** `design/architecture.md` says a human invoking
     the skill again is the only evidence that a holder has stopped, and that a `taken_over` run is
     a displaced worker, likeliest a user retrying. Under kiro the loop's next consolidator now
     takes over its predecessor's run on stronger evidence — that consolidator's own final report
     to the session that spawned it — with nothing discarded. Those passages say both. A
     consolidator that learned it was displaced by another session's takeover answers `Run busy`,
     by the `group_expired` rule above, so its loop stops. One displaced after its last call cannot
     learn it, and under kiro its successor takes the run back — accepted: it needs two sessions
     consolidating one store under kiro within seconds of each other, and it costs reasoning in
     flight on one group, never a row; that other session's loop then stops on `Run busy`.
2. **An unchanged entry is promoted by reference.**
   - `zikaron_memory_promote`'s `gist` and `content` become optional, **together**: both omitted
     with exactly one `absorb` row promotes that row in place. One given without the other, or
     both omitted with two or more rows, is refused as `bounds` at rung 1; an empty `absorb` stays
     `not_in_group`, as the ladder decides it today.
   - The byte-identical spelling stays accepted, unchanged — the same form, the same single
     `flipped` event, its refusals decided where they are today — since a consolidator installed
     before this release still spells it that way.
   - **The gist bounds hold in both spellings.** Today a store whose `gist_max_tokens` was lowered
     below an entry's gist refuses that entry in place, because both gist bounds — the fixed
     `GIST_MAX_CHARACTERS` and `gist_max_tokens` — are checked on the arguments. By reference there
     are no arguments, so the stored gist is held to both — its tokens are already counted for the
     `flipped` event's `gist_tokens` — and an entry over either is refused as `bounds`, so the
     consolidator authors a shorter gist in the new-record form. The check reads the stored row, so
     it is **the ladder's last rung, after rung 6 and immediately before the mutation**: no other
     rung's answer depends on the spelling, and the count is disclosed only to a caller whose
     receipt passed. Its refusal names the limit it applied, so the prompt can tell it from an
     older server's refusal of a missing `gist`, whose remedy is the opposite.
   - The by-reference form prepares no index and embeds nothing: no prose is written. Its token
     count is the first encoder call, and it falls inside the write transaction, so the promote
     handler waits on the encoder's load before taking the writer, as `next_group` does.
   - The tool's description teaches the by-reference spelling alone, keeps the condition the test
     pins — no prose is written, and the form fits only an entry whose gist and content already
     satisfy the authoring rules — and adds the read condition: by reference only for an entry
     whose gist and content the consolidator has read in full, which a uuid known from
     `remaining_uuids` alone is not. The description is read as the call is built, which is where
     a condition binds (`tests/test_mcp_tool_descriptions.py`'s pin); all of it within the
     1,900-character budget.
   - The consolidator's prompt teaches omitting both, states the read condition, and carries the
     byte-identical spelling only as the fallback for an older server: a call refused for a
     missing `gist` or `content` came from one, which takes them repeated byte for byte.
3. **The install snapshots are re-rendered** for both harnesses.

### Invariants and properties to cover

- By reference: the tier flips and the version bumps; exactly one `flipped` event with `form:
  in_place`; no `memory_chunk` or `memory_fts` row changes; nothing is embedded.
- By reference with a stale `expected_version` answers `conflict`; with a uuid outside the group,
  or a member already dispositioned, it is refused as the byte-identical spelling is today.
- `gist` without `content`, `content` without `gist`, and both omitted with two `absorb` rows are
  each refused as `bounds`, and nothing is written; both omitted with an empty `absorb` is
  `not_in_group`, as today.
- A stored gist over a lowered `gist_max_tokens`, or over `GIST_MAX_CHARACTERS`, is refused in
  place in both spellings; the by-reference refusal changes nothing, and a new-record promote of
  the same entry at the same `expected_version` then succeeds.
- The byte-identical spelling's existing tests pass unchanged.
- The wire contract for promote with and without the two fields; `gist: null, content: null` is the
  by-reference spelling, the same as both omitted, and the test pins it.
- Under kiro's mechanics, hermetically: two consolidator-mode clients of different pids in
  sequence against one service, the second's first `next_group` closing the first's run
  `taken_over` and serving only what the first left undispositioned —
  `tests/test_consolidation_planning.py`'s
  `test_an_explicit_plan_takes_over_a_live_run_held_by_another_worker` covers the store's half,
  and `tests/test_install_takeover.py` already drives a real consolidator-mode client through a
  takeover of a run a stranger holds; the new test is its sibling — a first real client that
  completed a group, then a second — reusing its helpers. Kiro's loop is not run live: its
  mechanics are the client's and the store's, both reachable hermetically, and its session's half
  — the model reading the skill — is not shown; kiro's session waits on the spawn, so neither the
  interruption nor the offered resumption arises there, and `design/harness.md` records that half
  as unmeasured under kiro.
- The promote handler waits on a loading encoder before taking the writer, driven as
  `tests/test_consolidation_snapshot_planning.py`'s
  `test_next_group_takes_no_write_lock_while_the_model_loads` drives `next_group`.
- The prompt states the status line and its precedence, the compaction rule and the
  `group_expired` rule, and says nothing about when to stop; the skill states that `Run not
  finished` is routine, a new spawn and never a resumption, one consolidator at a time, and each of
  the loop's closing conditions; the description and the prompt state the by-reference form's
  read condition.

### Done when

- Items 1–3 have landed, with the tests above.
- Every passage in `design/`, `README.md`, `CLAUDE.md`, `zikaron/` and `tests/` that says an
  in-place promotion repeats the entry's prose, that one invocation of the skill runs one
  consolidator, that a takeover is evidence of a human's second invocation, or that a
  consolidator's client starts once per invocation, says what is true after it.
- **Two live runs under Claude Code**, operator-driven in interactive sessions, since a
  consolidator's first read of a spill file asks for permission (`design/harness.md`'s "Reading a
  spilled payload" row) and a headless run refuses the ask. Each records the session's permission
  mode, and the stub's three-report pass runs in `auto`, as `~/Memory` does, where a spawn made on
  a subagent's report is judged by a check the default mode does not run.
  - **The session's half, with a stub consolidator.** Nothing tells a real consolidator when to
    stop, so a real run cannot be made to show the loop. In a scratch project under
    `~/ZikaronTesting/`, the installed `zikaron-consolidator` is replaced by a stub, outside the
    repository, whose reports open `Run not finished: 1 groups completed, 2 remain.` twice and
    then `Run finished.`, from a counter file — and **each `Run not finished` report carries, after
    its status line, `a7e8d588`'s own report as the session received it**, "NOT finished" and
    "context too thin … sloppy writes" included, since that body is what made the session ask.
    The stub holds each report for about a minute with a command that waits — a bounded
    `timeout 60 tail -f /dev/null` where the harness blocks a `sleep` — so that the operator's one
    unrelated prompt, sent after the first spawn as happened in `~/Memory`, lands before its
    report. It counts if the session spawned a new consolidator — a new agent id — on each `Run not
    finished`, without asking the user or telling them of an error, never continued one by
    message, and gave one account at the end. Then the stub's three other endings — `Run not
    finished` with no group completed, `Run busy.`, and no status line — each end the loop and
    reach the user. And one further pass with `/compact` typed between a spawn and its report is
    recorded: whether a session compacted there still holds the skill is unmeasured. A session
    that has lost it relays the stop as today, and nothing is lost; if that pass fails, the
    follow-up is a status line that says where the next step is written, still asking nothing.
  - **The consolidator's half, real.** On a copy of the `VACUUM INTO` snapshot of `~/Memory`'s
    store taken at 2026-12-29T07:09:40Z while its backlog was open
    (`~/ZikaronTesting/m47-memory-store-copy/memory.db`, kept as taken: 87 active journal rows; it
    carries `~/Memory`'s own run, whose lease lapsed at 07:39:34Z), the skill is invoked once. It
    records each consolidator's status line verbatim, its groups, context and whether it stopped,
    each compaction and whether the consolidator's first Zikaron call after it was
    `zikaron_memory_next_group`, characters per in-place promote call, and, for every
    by-reference call, whether the entry's text was in context, not in context, or undetermined.
    It is not expected to compact —
    those 87 rows took `a25ec294` from 97k to 574k tokens — so the compaction rule's first evidence
    is the field reading below. If a second consolidator reads a spill file, whether its first read
    asked again is recorded; otherwise `design/harness.md`'s spilled-payload row says it is
    unmeasured for a second consolidator of one session. A larger backlog, if one is wanted, is
    seeded by `experiments/m34_gist_replay.py seed --source <a project directory holding the
    copy>`, whose store has no long-term records, so its groups carry no anchor or candidates and
    its payloads are lighter. **Any by-reference call whose entry's text was not in context stops
    the build and goes to the operator**: his condition, failed before anything shipped.
- **`experiments/m47_consolidator_transcripts.py <session transcript directory>`** prints, per
  consolidator: requests, peak context, cache reads, each compaction and the call after it, its
  in-place calls and their characters, its single-entry promotions split into in place, gist kept
  and content changed, and gist changed, and for each by-reference call whether its entry's text
  was in context, not in context or undetermined. Run on `86be0e2c` it reproduces "What was found";
  each case below is asked with an entry and a consolidator beside the directory. Asked of
  `a25ec294`'s promotion after the compaction it answers *undetermined*; asked of one of
  `a7e8d588`'s in-place promotions whose group arrived spilled it answers *in context* — the
  retyping shows the text was read, and that consolidator was never compacted — so the check can
  rebuild a record from paged reads of a spill file; and asked of an entry `a25ec294` promoted,
  against `a7e8d588`'s transcript, it answers *not in context* — true by construction, since a
  journal entry is served only in its own group and `a7e8d588` completed every group it was
  served — so the check is shown able to say no. Both live runs are recorded in
  **`research/m47-live-run.md`** with the Claude Code version and the permission mode — counts and
  uuids, never an entry's prose, since the copy is another project's store.
- `./check.sh` passes; the matrix by the pull request.

### How we will know it worked

**The prediction**, read from `~/Memory`'s transcripts at its first consolidation with 20 or more
groups open after it is re-installed, in a session started after the re-install: the operator
re-invokes nothing; and in-place promote calls to a server of this release carry no prose — about
3,200 characters a call today (57,369 over 18).
**It is refuted** by a report opening `Run not finished` with a group completed and no spawn after
it, by the session asking the user before the next spawn or continuing the stopped consolidator by
message, by an in-place call carrying prose to a server of this release, by a write verb after a
compaction with no `zikaron_memory_next_group` between them — which sends the compaction sentence
back to memory-reviewer — or by a by-reference call whose entry's text was not in context — the
operator's condition, failed, and then the by-reference spelling comes out of the description and
the prompt, the description teaching the byte-identical one again, and the server still accepting
both.
**What would show a cost, with its bar.** A form that costs nothing could draw entries in place
whose gists break the authoring rules, which is why the tool's description carries the condition.
The baseline, by reading both consolidators' 68 in-place gists: 5 break a rule. In `a7e8d588`'s
18, 2 carry a verdict — a review's "code right", and a consequence drawn after a dash — and
`VERDICT_MARKER` (`experiments/m34_gist_replay.py`) matches 2, one of them the same. In
`a25ec294`'s 50, 2 carry a verdict — a cause offered as the conclusion, and an interpretation
hedged with "seem" — and 1 states a practice as a standing rule. That is about one in fourteen,
so the bar sits well above it: every in-place-promoted gist of that consolidation is read, from
the same served records the in-context check uses, and **more than one in five carrying a verdict
or an order** — orders the regex cannot match — opens the follow-up. That follow-up is not chosen
here: the marker is a floor for reading, not a classifier, and D2 bars a model from the write
path, so a refusal would need a test nobody has yet named. The split of single-entry promotions
into in place, gist kept and content changed, and gist changed (18, 0 and 0 of `a7e8d588`'s; 50,
137 and 24 of `a25ec294`'s, beside its 38 merges) is reported, not used as an indicator —
by-reference competes first with the gist-kept edits, which the gist bar cannot see — and so are
context, compactions and groups per consolidator: when a consolidator stops is its own, by the
operator's decision, so there is no bar on it.
**The check has an owner**: on landing, `FINDINGS.md` §"Owed work" gains an entry — when
`~/Memory`'s store holds a `consolidate_run` event with `phase: 'planned'` and `n_groups` of 20 or
more, dated after its re-install, run `experiments/m47_consolidator_transcripts.py` over that
consolidation's transcripts and read them for the prediction, the refutations and the bar. If no
report in it opens `Run not finished`, the entry stays open for item 1 until one does.

### Scope fence

- **Not the payload's size**, the larger part of what grew `a7e8d588`'s context (162k of the 219k
  characters its payloads and its retyping added): what a group serves, and the spill threshold,
  stay as they are.
- **Nothing tells a consolidator when to stop** — no instruction, no group budget, no context bar
  (operator, 2026-12-29): a stop is its own judgment, and item 1 makes it routine to the session
  rather than causing it.
- **Not `merge`**, whose prose is rewritten by nature.
- **Not a new-record promotion that rewrites the gist and keeps the content by reference.** After
  this milestone, keeping an entry as written costs a short call and correcting only its gist still
  costs its content retyped — an asymmetry that could lean toward keeping a gist that breaks the
  rules. But of `a25ec294`'s 161 single-entry promotions that wrote a new record, 154 changed the
  content too, so the shape would rarely apply — what would apply to its 137 phrase edits is a
  patch form, which is out of scope too; the verdict bar above is what would show whether the
  asymmetry costs anything. This brief refuses the shape as `bounds` (`gist` without `content`).
- Not grouping, sharding or `group_max`; not the run-token design `design/harness.md` names and
  declines.

## M48 — Promotion keeps an entry's own prose unless the consolidator passes the half it changes

Normative, written by the build: **`design/architecture.md`** — the `zikaron_memory_promote`
entry under §"Consolidator tool surface (4 tools, separate agent)", rung 1 of the consolidator
ladder under §"Validation precedence — fixed, because the order is observable" and its rung 6½,
which comes to cover a composed record's kept gist, and §"Errors"' row for `bounds`;
**`design/indexing.md`** §"Implementation constraints", whose "the preflight reads nothing from the
store" this milestone makes untrue for one form; the consolidator's prompt in
**`zikaron/install/assets.py`**; the promote tool's description in
**`zikaron/mcp/consolidator.py`**; **`zikaron/core/consolidation/verbs.py`**'s module docstring,
whose "Deciding it from a pre-transaction read would have been sound … but it buys nothing" is the
road item 2 takes; **`zikaron/mcp/connection.py`**'s `REQUEST_TIMEOUT_SECONDS` comment, whose "The
one call it does not cover" gains the composed promote; and every passage the done-when's sweep
finds. **This brief specifies what each shipped text must carry; the final wording of the prompt's
and the description's changes is memory-reviewer's, asked for before the build is reviewed and
written to the build review's §"Wording"**, as M47's was.

### What was found

M47's live run (`research/m47-live-run.md` §2) promoted 44 entries in place by reference and
carried no prose, each entry's text in the consolidator's context first — and kept all of them as
written. Over the same rows of the same snapshot, the consolidator that retyped (`a25ec294`, the
same model) had changed the content of 22 of those 44, mostly an instruction rephrased as an
observation: "Re-check …" as what was opened, "Before quoting …" as what a saving depends on,
"can" as "did". The authoring rule those edits apply — the content "written as an observation of
what was learned here — not as an instruction", because "records phrased as orders get obeyed by
agents with far less context than whoever wrote them" — is the condition the by-reference form
states, and on those 22 entries it was read and not applied. The likely mechanism is the form's
cost: keeping an entry as written became free while correcting a phrase in it still costs the
whole entry retyped, gist and content, so the step at which a retyping consolidator rewrote a
sentence on its way through is gone. Likely, not shown: the note says one run of each form cannot
tell, and `a7e8d588`, retyping, changed no content of its 18.

The operator's design (2026-12-29): promotion by reference keeps the entry's own prose **unless the
consolidator passes `updated_gist` or `updated_content`**, named so that it can see it may rewrite,
and the prompt has it apply the authoring rules to every entry it promotes, passing **only the half
it actually changes** — *"we do not lose efficiency … when promotion is done verbatim"*. Gists were
6% of what `a7e8d588` retyped in place and 10% of what `a25ec294` did, and contents the rest, so a
gist corrected alone costs a tenth of what it did or less, and a verbatim promotion stays free.

### What ships

1. **The tool's prose parameters become `updated_gist` and `updated_content`.**
   `zikaron_memory_promote(group_id, absorb, updated_gist?, updated_content?)`. The wire keeps
   `gist` and `content`, with `null` meaning "the entry's own", so the service's method is unchanged
   and every client older than this one keeps working against it.
   - **One `absorb` row**: neither passed is M47's by-reference form, unchanged. **Either or both
     passed** makes a new long-term record from what was passed and, for a half not passed, the
     entry's own — the entry retired pointing at it, `created` and `absorbed` events as any
     `new_row` promotion. A composed record byte-identical to the entry — a half passed unchanged —
     is the in-place form, as the byte-identical spelling always has been.
   - **Two or more `absorb` rows**: both required, as today; one or neither is `bounds`.
   - **An empty `absorb`** is `not_in_group`, with or without a half, as every empty `absorb` is.
   - `merge` is untouched: its `gist` and `content` keep their names and stay required.
   - **The tool boundary refuses the old names.** An installed prompt older than this release names
     `gist` and `content` to a tool whose schema has neither, which lasts from the day `main`
     carries M48 until a project is re-installed, as M47's release note already asks. A call
     spelled that way is refused at the boundary and sends no request, so the consolidator reads
     the schema and goes on — it is never sent as a by-reference promotion that drops the text it
     was handed.
2. **The service composes; the client never does.** For a call with one `absorb` row and one half
   passed, the passed half is held to its bounds first, at rung 1, independent of the store as rung
   1 always is. The service then reads that row's committed gist, content and version **on a pool
   lease released before the writer is taken**, as `next_group` plans from a snapshot — a bare read
   on the writer outside a transaction would see another task's uncommitted rows
   (`design/architecture.md` §"The service's connections: one writer, a read pool, one wait
   budget") — so an exhausted pool answers `store_busy` as `next_group`'s does, and the lease's
   wait budget is its own, ahead of the transaction's, accepted as a knowledge write's two are.
   **Only if the version it read equals the version the call presents** does the service compose
   the record and prepare it outside the transaction as any new record is, so embedding stays
   outside the write lock (`design/indexing.md` §"Implementation constraints"). Any other read —
   no row, or another version — prepares nothing, and the ladder answers it: an entry amended after
   the consolidator was served is rung 4's conflict, as for every promotion. The ladder cannot
   authorize a call the read did not match: a caller holds a receipt only for a version it was
   shown, which was committed before it called, so the read saw that version or a later one — a
   later one is rung 4's conflict, and a version it was never shown is rung 5's. A call authorized
   with neither a preparation nor a held refusal raises, a state only a test that fabricates it
   reaches. **A bound broken by the entry's own gist kept in a composed record is refused at rung
   6½**, as the by-reference form's is: the preparation holds the refusal and prepares nothing
   more, and the transaction raises it after the receipt. The read and the preparation precede
   rung 2, so a refusal raised there would answer, for any row of the store named at its current
   version, that it exists and what its gist counts — before the caller is shown to have been
   handed it, which the ladder's order exists to prevent (D32: authorization runs first). Held to
   6½, the count is disclosed only to a caller whose receipt passed, as rung 6½ already says.
3. **The prompt asks for the check on every entry promoted alone, and an updated half only where the
   check changes something.** It must carry: that **every rule of the authoring section** — the
   gist's (a symptom with no verdict, its condition present), the content's (an observation, not an
   order) and the secrets rule, named — applies to each half it keeps, whether or not it changes
   the other; that a half is kept only from an entry whose text it has read in full — M47's
   sentence, widened from the by-reference form to every kept half; that a half is passed **only
   if it changes it**, in full, and that passing a half unchanged buys nothing and costs its
   characters; and that neither passed, where the check changes nothing, costs nothing. Of the two
   refusals M47's prompt tells apart: a gist limit named in a refusal now also comes from an
   `updated_content` call that keeps the entry's own gist, whose remedy is to pass `updated_gist`
   too; and an older server refusing a missing half is answered by passing both in full, the
   entry's own text for the half not changed. A refusal names the wire's `gist` and `content`, so
   the prompt says they are `updated_gist` and `updated_content`. The authoring section's "The one
   gist you do not write is an entry's own, promoted in place" becomes untrue — an entry's own gist
   is also kept by an `updated_content` call, in a new record — and is rewritten to name both, with
   the gist rule applying in both.
4. **The description says the same within its budget** (`tests/test_mcp_tool_descriptions.py`,
   1,900 characters; M47's is 1,486): the two parameters, what omitting each means, that each is
   passed only to change that half, the condition that the entry's text was read in full, and
   **M34's condition, per half — a half is omitted only where the entry's own already satisfies the
   authoring rules**, the one measured to bind only when the description carries it. The pin's
   phrase "fits only an entry whose gist and content already satisfy" moves to the new wording
   rather than being deleted. If both conditions and both parameters do not fit, the wording says
   which sentence of M47's description pays.
5. **`experiments/m47_consolidator_transcripts.py`** splits single-entry promotions by what was
   passed — neither; `updated_gist` alone; `updated_content` alone; both, each changed; **a half
   passed byte-identical to the served record's**, beside one changed or alone; and the
   byte-identical spelling of both; and **a call spelled with the old names**, refused at the tool
   boundary after sending its prose once for nothing, counted apart from the ladder's refusals —
   with the characters each carried, and answers the in-context question for **every call that
   keeps a stored half**, not only for the by-reference form: the consolidator keeps text it must
   have read either way. **Given the two reference session directories** — M47's live run,
   `1341c38b`, and the session `a25ec294` consolidated in, `86be0e2c` — **it derives the bar's
   reference set**: entries `adb97c59` promoted by reference that `a25ec294` promoted alone **with
   the gist kept byte for byte and the content changed**, each against the record that
   consolidator was served — the script's *gist kept, content changed* row, which is how
   `research/m47-live-run.md` counts its 22. It prints that size, 22, as a control, and for the
   run under test prints how many of the set it promoted alone and how many of those kept the
   content byte for byte. It reads a call's halves under both spellings, `gist` and `content` as
   M47's calls name them and `updated_gist` and `updated_content` as this milestone's do, and two
   controls show it: run on `1341c38b` it still prints `research/m47-live-run.md` §2's figures —
   44 by reference with 0 characters, 44 / 0 / 0 in context, 15 more promotions alone — and on a
   synthetic M48 session in the scratchpad, one call of each kind, it prints one in each row of the
   split. A script reading only one spelling would find every M48 promotion by reference with no
   prose — the first prediction confirmed and the content bar failed, by a bug.

### Invariants and properties to cover

- A by-reference promotion still writes no prose: the by-reference tests of M47's
  `tests/test_consolidation_promote_by_reference.py` pass unchanged. Its
  `test_gist_and_content_come_together_or_not_at_all`, which refuses one half with one row, moves
  to two rows, where the refusal now lives, and the refusal's `limit` text says so.
- `updated_gist` alone: a new record whose content is byte-identical to the entry's at the presented
  version and whose gist is the one passed; the entry retired with `superseded_by` the new uuid;
  `created` and `absorbed` events. The same for `updated_content` alone, with the entry's gist.
- A half passed byte-identical to the entry's, the other omitted, is the in-place form.
- **An entry amended after the consolidator was served** answers rung 4's conflict and writes
  nothing, with the amendment made between the service's read and the transaction — asserted, not
  argued. **A call the ladder authorizes with neither a preparation nor a held refusal raises**
  and writes nothing, driven by a test that fabricates that state and says so.
- With two `absorb` rows, one half or neither is `bounds`; with none, `not_in_group`; nothing is
  written.
- **A passed half over its bound is `bounds` whatever the store holds**: the same over-long
  `updated_gist` is refused alike for a uuid with a row and one without.
- The entry's own gist over a lowered bound, kept by an `updated_content` call, is refused at rung
  6½ and no earlier: **the same call presenting the entry's current version with no receipt for
  it** — the entry amended by a primary agent after the serve, its gist over the lowered bound —
  answers `no_read_receipt` and names no count; a call with the receipt answers `bounds` with the
  limit and the count and writes nothing; and the same call with `updated_gist` added at the same
  `expected_version` then succeeds — the remedy item 3 teaches.
- The wire: `updated_gist` alone sends `{"gist": <it>, "content": null}`, and the other cases
  likewise; **a `zikaron_memory_promote` call carrying `gist` or `content` is refused and sends no
  request** (`tests/test_mcp_wire_contracts.py`).
- The shipped prompt and description carry item 3's and item 4's content, pinned as M47's wording
  is (`tests/test_install_consolidation_loop_prose.py`), the changed blocks read from this
  milestone's build review §"Wording".
- Every red test is red under the mutation it names, run, not described: the kept half taken from
  the passed half's field instead of the entry's; the read-version gate removed, so a call whose
  read did not match prepares from it; the preparation's refusal of a kept gist raised at once
  instead of at rung 6½; and the tool given `gist` and `content` parameters that it drops — the
  failure item 1's refusal exists against, since the refusal itself is FastMCP's validation of the
  tool's signature and no line of ours.

### Done when

- Everything above is built and `./check.sh` passes, with every new line under `zikaron/` executed
  (`experiments/new_line_coverage.py`).
- The snapshots under `tests/fixtures/installed/` and `tests/fixtures/kiro_artefacts.json` are
  re-rendered; the sweep finds every passage that says promotion takes both halves or none, or that
  a preflight reads nothing from the store, and makes it true.
- **The live re-run**, operator-driven, since a consolidator's first read of a spill file asks for
  permission and a headless run refuses the ask: the skill invoked once, in the operator's
  interactive auto-mode session, on a fresh copy of
  `~/ZikaronTesting/m47-memory-store-copy/memory.db` (the snapshot M47 ran on, 87 journal entries
  open) in a project installed from this worktree — and, if a consolidator stops, every one the
  loop spawns — its consolidator on Sonnet 5.5, the model of both runs it is read against.
  Recorded in **`research/m48-live-run.md`** with the Claude Code version and the model, counts and
  uuids only, the reference set's 22 uuid prefixes among them: `a25ec294`'s transcript is another
  project's Claude Code session, kept only as long as that harness keeps it.
- §M47's owed field reading is written to this milestone's forms, since both ship in one release:
  `FINDINGS.md` §"Owed work" reads `~/Memory`'s next large consolidation for item 5's split, the
  contents kept byte for byte that carry an instruction, and the gist bar below. The content bar
  is the re-run's alone: its reference set is this snapshot's entries, none of them a journal
  entry in `~/Memory` any more.

### How we will know it worked

Read from the re-run with item 5's script, against `adb97c59` (M47) and `a25ec294` (retyping, after
the snapshot's 07:09:40Z).
**The prediction**: verbatim promotions carry no prose; a corrected gist carries no content; every
kept stored half was in context; and on the 22 entries whose content `a25ec294` changed, keeping
the gist, and `adb97c59` kept whole — the reference set — the consolidator now changes the
content of some, where `adb97c59` changed none.
**The content bar, sized to the decision it forces.** Of the reference set's entries this run
promotes alone, **more than half with the content kept byte for byte** — by reference, under
`updated_gist` alone, or retyped identically — means item 3's ask has not brought the rewriting
step back. A content correction still costs the content retyped, 90–94% of what the whole entry
did, so on these entries the bar tests the prompt's check on every entry, not the parameters,
which make a gist-only correction cost a tenth. The decision then goes to the operator before a
release carries M47, with the count and that share beside it: keep the by-reference form, or
withdraw it so that every promotion retypes. At half or under, it ships. One run per form decides
it, since consolidators of one form vary widely (`a7e8d588` changed no content of 18, `a25ec294`
137 of 211), and the bar is coarse for that reason.
**The gist bar**, M47's, over **every gist kept as its entry wrote it** — in place, and in a new
record under `updated_content` alone: read, more than one in five carrying a verdict or an order
reopens the required gist with the operator.
**Reported, not used as an indicator**: output tokens per group (`adb97c59` 1,341; `a25ec294` about
2,950); item 5's split, its rows of halves passed unchanged and of calls spelled with the old names
included — a nonzero count in either sends the wording it implicates back to memory-reviewer, item
3's sentence on passing a half only when it changes or, for the old names, the prompt's statement
of promote's parameters beside `merge`'s, since nothing in the mechanism is wrong when a
consolidator overpays; by reading, how many contents kept byte for byte carry an instruction; and,
by reading each content this run changed in a single-entry promotion against the entry's own, how
many drop a fact, a condition or a specific — a number, a path, a command, an error string — or
state the finding more weakly than the entry did (Q21's three scores), counts and uuid prefixes.
A rewritten content becomes the live record and the entry is demoted, so a nonzero count goes to
the operator beside the content bar's: both of the decisions a failed bar puts to him set how much
gets rewritten.
**A kept stored half not in context** — the operator's condition, failed — stops the build and goes
to the operator, as in M47. That a composed record's kept half is the presented version's is the
invariants' to show; no transcript can.

### Scope fence

- **Not a patch form.** A content corrected by a phrase still costs the content retyped in full;
  `a25ec294`'s edits were phrase edits. If the re-run shows corrected contents dominating its output
  tokens, a patch form is the next proposal, measured then.
- **Not a required gist.** Passing `updated_gist` on every promotion would force every gist
  through the authoring rule at about a tenth of the old cost; the operator chose to pass a half
  only when it changes, and the gist bar above is what would reopen it.
- Not `merge`; not the skill's loop; no schema, event or configuration change, so no version bump.

## Standing notes for whoever picks this up

- **`shard_count` is flagged as possibly unnecessary** — a persisted count an invariant then polices, derivable
  as a `COUNT(*)`. Left in place pre-code deliberately. If M7 finds it genuinely redundant, that is a design
  change to propose, not to make silently.
- **Open questions in `FINDINGS.md` are open on purpose.** Open question 2 (RRF arm weighting) needs no
  reindex, so it is deliberately post-build. Do not tune fusion during M5.
  *This read "is the largest known quality lever" until 2026-09-18. M25 swept exactly those parameters on the
  knowledge index and found none worth moving **on the one query family measured valid** — best cell +0.0069
  MRR@10 against a 0.02 bar, while 48 cells cleared that bar on the pooled metric the sweep had actually
  preregistered (`research/m25-fusion-sweep.md`). Different store, so open question 2 is untouched and still
  open; the superlative went because it was stated of fusion tuning generally and the point here never rested
  on it.*
- **The design is normative; where code and design disagree, one of them is a bug.** Decide which, fix that one,
  and re-index the knowledge base if it was the design.
