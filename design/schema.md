# v0 schema

> Written 2026-08-01. Reconciles the decision table. Companion to `design/architecture.md` (process model, RPC, MCP
> surface), `design/indexing.md` (chunking contract), `design/consolidation.md`, and — since M20 put the
> knowledge-base registry in `memory.db` — `design/knowledge-index.md`, which owns that table's *meaning*
> where §"The knowledge-base registry" below owns its shape.
> Verified locally on **each tested Python version, because the SQLite library is bundled with the
> interpreter rather than chosen here** and so varies with how that interpreter was obtained: **FTS5
> compiled in** and `enable_load_extension` available for `sqlite-vec` on a distribution-packaged
> 3.12.3 (SQLite **3.45.1**) and on downloaded 3.13.15 and 3.14.7 builds (SQLite **3.53.1**), the
> latter two checked with a real `vec0` nearest-neighbour query rather than only for the attribute's
> presence. **Neither property is guaranteed by the Python version**: the extension-loading capability
> is a compile-time option, off in some widely used distributions, so a new interpreter is a new
> measurement. Full-text ranking is a function of the linked library, which is why the service logs
> both versions at startup.
>
> *This sentence read "stdlib `sqlite3` 3.45.1 on Python 3.12.3" while `requires-python` pinned that
> one version. Widening the range made a single-point verification read as a universal one.*

## The main structural decision: one table, not two

`~/Memory` uses separate `journal` and `memory` tables. Zikaron uses **one `memory` table with a `tier`
column**, because in Zikaron the two tiers have become identical in every respect that would justify
separate tables:

| | `~/Memory` | Zikaron |
|---|---|---|
| shape | journal has `text` only; memory has `gist`+`content` | **both** carry `gist`+`content` — D6 has the agent author a gist on every write, and D12 injects gists, so a journal entry without one could never be surfaced |
| amendable | journal append-only | **both** — D11's repair loop and D26's version apply to journal rows too |
| retrieved | `journal(consolidated=0) ∪ memory(active=1)` | **both**, D15, in one ranking |
| chunked | n/a | **both**, D28 |

Two tables would mean two FTS5 indexes, two `vec0` tables, and a union-plus-merge on every read for no
gain. One table means one index, one query, one code path.

**Consequence: "consolidated" is not a flag.** A journal row is unprocessed iff
`tier='journal' AND active=1`. Consolidation either flips `tier` to `long_term` in place, or retires the row
with `superseded_by` pointing at the record it merged into, or retires it outright as discarded. If the
consolidator returns nothing for a row, none of those happen and the row is picked up next run — D29's
never-lose guard expressed structurally instead of with a separate boolean.

`consolidation_group_member.disposition` is a **plan-tracking** column, not a second source of truth: it
records what a run did so a group's completeness can be checked (invariant 16) and so `remaining_uuids` can
be computed. The authoritative answer to "is this row consolidated" remains the `memory` row itself, which
is why a run that ends without completing — `expired`, `abandoned` or `taken_over` — loses nothing — and why a member that left the journal between plan and
serve can simply be marked `'vacated'` without anyone having to reconcile two truths.

## Tables

```sql
PRAGMA journal_mode = WAL;          -- concurrent readers: service + hook degraded path + a 2nd session
PRAGMA busy_timeout = 5000;
PRAGMA foreign_keys = ON;

-- ─────────────────────────────────────────────────────────────────────────────
-- memory: both tiers (D3, D4)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE memory (
  rowid          INTEGER PRIMARY KEY,          -- FTS5 external-content linkage
  uuid           TEXT    NOT NULL UNIQUE,      -- D4; the handle exposed to the agent
  tier           TEXT    NOT NULL DEFAULT 'journal'
                         CHECK (tier IN ('journal', 'long_term')),
  gist           TEXT    NOT NULL,             -- D4, D13: relevance triage
  content        TEXT    NOT NULL,             -- D4: stored untruncated, always
  active         INTEGER NOT NULL DEFAULT 1    CHECK (active IN (0, 1)),   -- D16 soft retire
  superseded_by  TEXT             REFERENCES memory(uuid) ON DELETE RESTRICT,  -- D25
  version        INTEGER NOT NULL DEFAULT 1    CHECK (version >= 1),      -- D26
  created_at     TEXT    NOT NULL,             -- D27, UTC ISO-8601
  updated_at     TEXT    NOT NULL,             -- D27
  session_id     TEXT,                         -- D27: consolidation grouping, audit
  token_count    INTEGER NOT NULL DEFAULT 0,   -- current size of THIS row; per-write sizes live in `event`

  -- Declarative guards. The graph rules a CHECK cannot express (acyclicity,
  -- target state) are code invariants below.
  CHECK (length(trim(gist))    > 0),                              -- no empty prose (indexing.md §preflight)
  CHECK (length(trim(content)) > 0),
  CHECK (superseded_by IS NULL OR superseded_by <> uuid),          -- no self-edge
  CHECK (superseded_by IS NULL OR active = 0)                      -- superseded ⇒ retired (D25/D16)
);

CREATE INDEX idx_memory_unconsolidated ON memory(tier, active, created_at);  -- D29 oldest-first scan
CREATE INDEX idx_memory_eligible       ON memory(active, superseded_by);     -- the retrieval predicate below
CREATE INDEX idx_memory_superseded     ON memory(superseded_by);             -- D25 correction lookup
CREATE INDEX idx_memory_session        ON memory(session_id);                -- D30 writes-per-session

-- ─────────────────────────────────────────────────────────────────────────────
-- Lexical index: UNCHUNKED over the whole record (D28)
-- Plain unicode61 tokenizer — D24 measured that custom `tokenchars` COSTS
-- -0.052 useful-recall on its own, so the default is the evidence-backed choice.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE VIRTUAL TABLE memory_fts USING fts5 (
  gist, content,
  content      = 'memory',
  content_rowid= 'rowid',
  tokenize     = 'unicode61'
);

-- ─────────────────────────────────────────────────────────────────────────────
-- Dense index: CHUNKED (D28). One row per chunk.
-- Split into a normal table + a bare vec0 table rather than relying on vec0
-- metadata columns, whose syntax varies across sqlite-vec versions. The vec0
-- rowid is the chunk_id, so the join is free.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE memory_chunk (
  chunk_id     INTEGER PRIMARY KEY,
  memory_uuid  TEXT    NOT NULL REFERENCES memory(uuid) ON DELETE CASCADE,
  part_index   INTEGER NOT NULL,
  token_count  INTEGER NOT NULL,
  truncated    INTEGER NOT NULL DEFAULT 0 CHECK (truncated IN (0, 1)),  -- D28 canary
  embed_model  TEXT    NOT NULL,          -- D20 reindex guard
  embed_dim    INTEGER NOT NULL,          -- D20: guards the fixed-dim vec0 contract
  UNIQUE (memory_uuid, part_index)
);

CREATE INDEX idx_chunk_memory ON memory_chunk(memory_uuid);

-- TEMPLATE, not a literal: <embed_dim> is substituted with the VALIDATED EFFECTIVE
-- embed_dim at creation. 384 is only the v0 default (bge-small, D20). vec0 fixes a
-- column's width at CREATE time, so this is the one DDL that cannot be written as a
-- constant while embed_dim is configurable -- see "Creating the dense index" below.
CREATE VIRTUAL TABLE memory_vec USING vec0 (embedding float[<embed_dim>]);
-- INVARIANT: memory_vec.rowid == memory_chunk.chunk_id

-- ─────────────────────────────────────────────────────────────────────────────
-- event: append-only log backing D30's six instrumented signals
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE event (
  id          INTEGER PRIMARY KEY,
  at          TEXT NOT NULL,
  session_id  TEXT,
  client_kind TEXT NOT NULL CHECK (client_kind IN ('hook', 'mcp', 'consolidator', 'cli',
                                                   'indexer')),
                                    -- from the request envelope, except 'indexer'. Makes
                                    -- cross-client session linkage OBSERVABLE: pushes come from
                                    -- 'hook', writes from 'mcp'.
                                    -- No 'service' value: the service emits every event it writes
                                    -- inside a client call, which is why invariant 18 can speak of
                                    -- the envelope at all.
                                    -- 'indexer' is the exception and has no envelope: a build is a
                                    -- spawned process that opens the store directly, so it mints
                                    -- its own session_id and op_id (invariant 18).
                                    -- Widening this CHECK is what BOTH schema_version 2 and 3 ARE
                                    -- (§"Migration posture"): 2 admitted 'cli'; 3 admitted 'indexer'
                                    -- here and two kinds in the CHECK below, in one rebuild.
                                    -- NO label_source column. It is DERIVED from session_id --
                                    -- `session_id LIKE 'zk-%'` is 'minted', anything else is
                                    -- 'harness' -- so storing it would be a second source of truth
                                    -- for a pure function (architecture.md §"`label_source` is
                                    -- derived, not stored").
  op_id       TEXT NOT NULL,        -- one RPC = one op_id; correlates the events of a single call.
                                    -- An indexer build has no RPC and mints one per build, on the
                                    -- same rule: one unit of work, one op_id
  kind        TEXT NOT NULL CHECK (kind IN (
                'surface_call',     -- push answered within its deadline; EXISTS EVEN AT ZERO RESULTS
                'surface',          -- one per memory the push path returned (D12)
                'search',           -- pull path
                'fetch',
                'remember',
                'amend',
                'retire',
                'merge',            -- consolidator: rewrote a long-term record
                'promote',          -- consolidator: created or flipped a long-term record
                'discard',          -- consolidator: retired journal rows as noise
                'dedup_offered',    -- D15 handed back a near-duplicate
                'version_conflict', -- D26 rejected a write
                'no_receipt',       -- D26 rejected a write for want of a read receipt
                'group_served',     -- one per row a consolidation serve actually delivered
                'consolidate_run',
                'call',             -- at most one per dispatched RPC, at the seam; the ACCESS log,
                                    -- where every kind above is SEMANTIC. Exempt from invariant 10:
                                    -- posted after the handler, it commits in a later batch of the
                                    -- event writer's, and is best-effort -- hence "at most"
                'knowledge_build'   -- at most one per indexer build; the only kind no client emits
              )),
  memory_uuid TEXT,
  detail      TEXT                  -- JSON; per-kind shape fixed below, never free-form
);

CREATE INDEX idx_event_kind_at ON event(kind, at);
CREATE INDEX idx_event_session ON event(session_id);
CREATE INDEX idx_event_session_kind ON event(session_id, client_kind);  -- linked-session coverage
CREATE INDEX idx_event_op      ON event(op_id);
CREATE INDEX idx_event_uuid_at ON event(memory_uuid, at);   -- locates the rows about one uuid for the
                                    -- "surface then amend" signal; that signal GROUPS by
                                    -- (session_id, memory_uuid) and ORDERS by event.id, since `at` collides

-- ─────────────────────────────────────────────────────────────────────────────
-- read_receipt: what makes D26's read-before-write mechanical rather than trusted
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE read_receipt (
  session_id   TEXT    NOT NULL,
  client_kind  TEXT    NOT NULL,    -- REQUIRED in the key: since 2026-08-01 every client of one
                                    -- kiro session shares one session_id (a subagent's MCP client
                                    -- takes the PARENT session's label), so without this column a
                                    -- receipt minted by next_group's serve would license the PRIMARY
                                    -- agent to amend that row without ever fetching it. Lost-update
                                    -- protection never depended on it (the version must still match)
                                    -- but D6's read-before-amend would have decayed from "this agent
                                    -- read it" to "some client of this session did".
  memory_uuid  TEXT    NOT NULL REFERENCES memory(uuid) ON DELETE CASCADE,
  version      INTEGER NOT NULL,
  at           TEXT    NOT NULL,
  source       TEXT    NOT NULL CHECK (source IN (
                 'fetch',           -- zikaron_memory_fetch delivered full content
                 'group',           -- zikaron_memory_next_group delivered full content
                 'conflict',        -- a rejected write returned the current full record
                 'own_write'        -- the caller authored this exact prose (remember/amend/merge/promote)
               )),
  PRIMARY KEY (session_id, client_kind, memory_uuid, version)
) WITHOUT ROWID;

-- ─────────────────────────────────────────────────────────────────────────────
-- Consolidation runs and groups: persisted so a group_id survives a restart and
-- cannot be handed to two consolidators (architecture.md §Consolidation lifecycle)
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE consolidation_run (
  run_id      TEXT PRIMARY KEY,
  session_id  TEXT    NOT NULL,     -- with pid, the OWNER PAIR. NOT NULL since 2026-08-01: every
  pid         INTEGER NOT NULL,     -- client of one kiro session shares a session_id, so session
                                    -- alone no longer identifies a worker, and a NULL in either
                                    -- column would silently collapse ownership back to session-only.
                                    -- architecture.md rejects a missing envelope `pid` with `bounds`.
  started_at  TEXT NOT NULL,
  expires_at  TEXT NOT NULL,        -- lease; refreshed by every successful call in the run
  status      TEXT NOT NULL CHECK (status IN ('active', 'complete', 'expired', 'abandoned',
                                               'taken_over'))
);

CREATE TABLE consolidation_group (
  group_id    TEXT PRIMARY KEY,
  run_id      TEXT NOT NULL REFERENCES consolidation_run(run_id) ON DELETE CASCADE,
  anchor_uuid TEXT             REFERENCES memory(uuid) ON DELETE RESTRICT,  -- NULL for orphan groups
  order_key   TEXT NOT NULL,        -- 'earliest_created_at|min_uuid' of the PRE-SHARD cohesive subgroup,
                                    -- so every shard of one subgroup carries the SAME order_key and
                                    -- `shard_index` is the load-bearing tiebreak between them
  shard_index INTEGER NOT NULL DEFAULT 1,   -- 1-based position of this shard within its subgroup
  shard_count INTEGER NOT NULL DEFAULT 1,   -- total shards the subgroup was split into; 1 when unsplit
  status      TEXT NOT NULL CHECK (status IN ('pending', 'served', 'complete', 'deferred')),
  serve_count INTEGER NOT NULL DEFAULT 0,   -- deliveries of this group in this run, INCLUDING the first;
                                            -- `pending → served` sets 1. Deferred once it reaches
                                            -- `max_group_serves` (invariant 17)
  served_at   TEXT,
  CHECK (shard_count >= 1),
  CHECK (shard_index BETWEEN 1 AND shard_count),
  CHECK (serve_count >= 0)
);

CREATE INDEX idx_group_run_order ON consolidation_group(run_id, status, order_key, shard_index);

-- SHARD IDENTITY IS PERSISTED, NOT RECOMPUTED, and both halves of it are. `consolidation.md` step 4
-- requires the payload to carry `shard: {index, of}` and `architecture.md` §`zikaron_memory_next_group` exposes
-- it, so `of` has to survive a service restart like everything else the lifecycle promises to recover
-- from state. Storing only `shard_index` would have left `of` derivable in exactly one way — replanning
-- the cohesive subgroup from the current store — which is illegal twice over: membership is frozen at
-- plan time (invariant 16's premise), and the store has moved since, because D29 processes groups
-- oldest-first with earlier groups mutating it. Both fields are written at plan time and returned
-- verbatim on every serve. Indices are **1-based**, so an unsplit group is `{index: 1, of: 1}` rather
-- than a third convention meaning "not sharded"; invariant 19 states the completeness condition.

CREATE TABLE consolidation_group_member (
  group_id     TEXT    NOT NULL REFERENCES consolidation_group(group_id) ON DELETE CASCADE,
  memory_uuid  TEXT    NOT NULL REFERENCES memory(uuid) ON DELETE RESTRICT,
  version_seen INTEGER NOT NULL,    -- version at PLAN time. Change detection only — NOT the version
                                    -- the payload carries; see `version_served`.
  version_served INTEGER,           -- version whose prose was actually delivered on the most recent serve
                                    -- that delivered this row, and the version its receipt was minted at.
                                    -- This is the `expected_version` the payload carries. NULL IFF the row
                                    -- has never been delivered (see §"The `event` log, per kind").
  disposition  TEXT             CHECK (disposition IN ('merged', 'promoted', 'discarded', 'vacated')),
  disposed_at  TEXT,
  PRIMARY KEY (group_id, memory_uuid)
) WITHOUT ROWID;
-- MEMBERS ARE JOURNAL ROWS ONLY. The anchor and the candidates are long-term records the group is
-- shown *against*; they are never dispositioned, so they are not members. That is why invariant 16
-- can define completeness as "no member left undispositioned" without stranding an anchor.
-- 'vacated' means the row left the journal by another path between plan and serve (a primary agent
-- retired it, or promoted it) — it is not delivered, it blocks nothing, and nothing was lost. It
-- COUNTS AS DISPOSITIONED, so vacating the last open member closes the group inside the serve
-- transaction itself (invariants 16-17); it does not leave the group waiting for a write verb that
-- has nothing left to write.

CREATE INDEX idx_group_member_open ON consolidation_group_member(group_id, disposition);

-- The exact set a `merge` is authorized to target, persisted at serve time so authorization survives
-- a service restart and does not depend on recomputation. Rewritten on each (re-)serve, in the same
-- transaction as the serve. `group_served` events are instrumentation; THIS is the authority.
CREATE TABLE consolidation_group_candidate (
  group_id       TEXT    NOT NULL REFERENCES consolidation_group(group_id) ON DELETE CASCADE,
  memory_uuid    TEXT    NOT NULL REFERENCES memory(uuid) ON DELETE RESTRICT,
  role           TEXT    NOT NULL CHECK (role IN ('anchor', 'candidate')),
  version_served INTEGER NOT NULL,  -- version whose prose was delivered; the receipt's version
  rank           INTEGER NOT NULL,  -- 0 for the anchor; 1..N for candidates, in retrieval order
  PRIMARY KEY (group_id, memory_uuid)
) WITHOUT ROWID;

-- ─────────────────────────────────────────────────────────────────────────────
-- meta: store-level configuration and the reindex guard
-- Every key, its type, range, v0 default and validation rule is in
-- §"`meta` -- the store-coupled values, and the initialization contract" below.
-- ─────────────────────────────────────────────────────────────────────────────
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
```

### Creating the dense index — the one width-bound DDL

`embed_dim` is a config key (§"Configuration keys") **and** a `meta` row, and `vec0` fixes a column's width at
`CREATE` time. Those two facts together mean the `memory_vec` DDL above is a **template**, and three things must
happen in one transaction at store creation, in this order:

1. Resolve the effective config and validate `embed_dim` (integer, ≥1).
2. **Load the embedder named by the effective `embed_model` and check the width it actually emits equals that
   `embed_dim`.** A mismatch is `−32023 bad_config` naming both values, *before* any table exists. Without this
   check a typo produces a store whose every write fails at insert time with a dimension error that points at
   the wrong culprit — the file says 768, the model emits 384, and nothing has said which is wrong.
3. Create `memory_vec` at that width and write `embed_model` / `embed_dim` into `meta`.

**On a later open**, `meta.embed_dim` is authoritative and is compared against both the `vec0` column width and
the config's value; any disagreement is invariant 11's forced reindex, not a silent continue.

**A dimension-changing reindex is not an in-place migration.** It must **drop and recreate** `memory_vec` at the
requested width — `vec0` cannot widen a column — and only then re-embed every chunk and update `meta.embed_dim`.
That whole sequence runs inside invariant 3's unavailable window, with the `reindexing` sentinel set, because
between the drop and the last insert the dense index does not describe the store. This is the sharpest
difference between the two hard keys: a changed `embed_model` at the same width can in principle re-embed into
the existing table, while a changed `embed_dim` cannot.

**v0 scope, stated plainly:** the only value exercised by any measurement is **384**. The key is honoured rather
than pinned so that D20's deferred question — whether a more capable embedder helps, `FINDINGS.md` open
question 8 — is a config edit plus a reindex rather than a schema change. Any other width is untested.

## The knowledge-base registry

`memory.db` carries one table that is **not** part of the memory store and is **not** created by store
creation. It is the registry the knowledge index keys its corpora on; `design/knowledge-index.md` §3.1a is
normative for what it means, and this section is the contract for its shape and its creation.

```sql
CREATE TABLE IF NOT EXISTS knowledge_bases (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  description TEXT NOT NULL,
  created_at  TEXT NOT NULL,

  CHECK (length(trim(name)) > 0),
  CHECK (name = lower(name))
)
```

`id` is a server-generated uuid4 and names the KB's own database file at `.zikaron/knowledge/<id>.db`. `name`
is free-form and lower-cased on write with Python's `str.lower()`; the `UNIQUE` constraint on a `TEXT` column
compares under the default `BINARY` collation, which is the plain string equality invariant 14 states. Both
are constraints rather than caller discipline, because the alternative is a rule enforced by every call site
and by none of them.

**The `lower(name)` `CHECK` is a partial backstop and is documented as one, because SQLite's `lower()` is
ASCII-only** (measured). Two consequences, and only the second is a limit:

- **It never rejects a correctly normalised name.** SQLite's `lower()` maps `A`–`Z` and nothing else, and a
  string that has been through Python's `str.lower()` contains no `A`–`Z`, so `name = lower(name)` holds for
  every value the write path can produce. That is a proof rather than a sample, which is what makes the
  constraint safe to impose on free-form text including non-ASCII.
- **It catches an un-normalised name only when one contains an ASCII capital.** A writer that skipped the
  normalisation and inserted `ΣΟΦΙΑ` satisfies the `CHECK`, because SQLite leaves every one of those
  characters alone. The constraint is therefore a cheap guard against the common mistake, not an enforcement
  of invariant 14 — that rests on the write path, which is where the test for it lives.

### Additive tables and the version gate

**`meta.schema_version` is not bumped for this table, and the rule that licenses it is stated here so the
next such change is decided by a rule rather than by convenience.**

> **The version gates compatibility, not content.** It is bumped when a binary at either version would use
> the store **wrongly** — an old binary reading a changed table, a changed index an invariant rests on, a
> changed meaning of an existing key, or a new invariant it would violate by writing; **or** a new binary
> writing something an old store's constraints refuse, which is the direction version 2 exists for
> (§"Migration posture"). It is **not** bumped for a table that no older code path reads or writes and that
> no existing invariant mentions: every read and write an older binary performs over such a store is exactly
> as correct as it was before.

`knowledge_bases` is the first change of that kind, and it stays one. Bumping for it would make every older
build refuse the store outright with `−32024 schema_incompatible` — the correct answer for a schema it
cannot read, and the wrong one for a schema it can — for a change that needs none of the
supported-range-plus-migration machinery §"Migration posture" now carries.

**What the rule obliges in exchange is a single idempotent creation statement.** A store created before
this table existed must still open and serve memory, so the table is created **by the first write that
needs it** — the first `knowledge_add`, or the indexer — with the `CREATE TABLE IF NOT EXISTS` above, on
the writer and so under `BEGIN IMMEDIATE`, for every store alike. It is deliberately absent from §Tables'
DDL block and from store creation: a second, eager creation path for fresh stores would buy nothing — the
idempotent one is needed regardless — and would give two copies of one statement room to disagree. It is
also what makes "a store predating this table opens and answers normally" true by construction rather than
by test, since the memory store's own open path is not touched at all.

**No read path writes DDL.** A registry read — `list`, `search`, `status`, `refresh`, `unlock`, and a
write's own lookup — reads `sqlite_master` for the table first, and on a store without it answers as an
empty registry: nothing to list or search, and `knowledge_base_unknown` for a name, never the driver's
*no such table*. `rename` and `remove` are writes but have nothing to act on without the table, so they
answer `knowledge_base_unknown` without creating it. A presence read followed by a `CREATE` on a read
connection would be a deferred read upgrading to a write, which another connection's commit refuses at
once — the stale-snapshot failure on the read path. So the steady-state cost of the registry is that one
read, and a knowledge read's `call` row is its only `memory.db` write on every store.

~~`CREATE TABLE IF NOT EXISTS` against a table that already exists takes no write lock — it succeeds
while another connection holds the writer lock — while the same statement against an absent table does
take it and blocks.~~ **Withdrawn on measurement**: on the long-lived connection the service holds,
the no-op form asks for the write lock and waits out the full `busy_timeout`, where the same statement
on a freshly opened connection to the same file does not
(`research/m33-registry-ensure-takes-the-write-lock.md`). When every knowledge verb ran that
statement first, each of them answered `store_unavailable` whenever any write had been in flight for
five seconds. Struck rather than replaced because a reader who met only the sentence above would
re-propose the unconditional `CREATE` as the simpler code.

**This table is outside every invariant in §"Invariants the code must hold".** Those are stated over the
memory store, and none of them mentions it; the knowledge index states its own (`knowledge-index.md` §13,
invariants 11, 14 and 15 covering this table). Said explicitly because an invariant list that silently
acquired a table would be the enumeration drift this corpus keeps convicting itself of.

## `meta` — the store-coupled values, and the initialization contract

**`meta` holds only what is coupled to the bytes already stored.** Operator preferences live in TOML — two
layers, resolved per store — and are specified in `architecture.md` §"Configuration" with their keys listed
in §"Configuration keys" below. The dividing rule, and it is the whole rule: **a value belongs in `meta` if
changing it would invalidate or fragment data already written.** Everything else expresses intent and is a
file key.

This split was made after the corpus review, when the user asked why configuration was in the database at
all. It was a genuine conflation: no config file existed anywhere in the design, so `meta` had absorbed every
setting by default rather than by decision. Nineteen of its twenty-four keys moved out outright. Of the five that remain, `schema_version` and
`store_id` are not configurable at all, while **`embed_model`, `embed_dim` and `chunk_max_tokens` are
dual-homed** — the file states intent and seeds them at creation, `meta` records what the existing index
was built with. The transient `reindexing` sentinel was never configuration.

Every key below is written at store creation from the **effective config** (`architecture.md`
§"Configuration"), so a fresh store is fully described and nothing reads a missing key. Values are stored
as text and parsed to the stated type. All five are **required** on open.

**Validation happens twice**, and both are required: on **store creation** (write the defaults) and on
**every store open** (parse and range-check every required key). A required key that is missing,
unparseable, or out of range on open is a **fatal store error**, not a fall-back-to-default — silently
substituting a default is how two deployments end up ranking differently while both look healthy. The
service refuses to serve, returns `−32023 bad_config` naming the key, and logs it.

**A configuration error is not something the degraded path can route around.** An earlier draft had the
degraded hook path re-validate the same keys a `bad_config` had just declared unusable, so it could attempt a
fallback read anyway — which meant re-deriving values the rule above forbids substituting a default for, or
ranking differently while looking healthy, which is the exact failure this rule exists to prevent. The hook no
longer attempts this at all: on `bad_config` it logs ~~the exact detail~~ **the failure kind and the
wire code, and only those,** to `hook.log` and exits 0 with a model-facing relay instruction on
stdout, uniformly with every other failure (`architecture.md` §"Degraded modes"). `hook/failure.py`
formats one line of `timestamp kind code`; the `{source, file, key, value, expected}` payload is
dropped during classification and never reaches the log call, **deliberately** — `architecture.md`
§"Filesystem security" requires `hook.log` to hold a fixed failure-kind label and an error code and
never prompt or memory content. **So the offending key is named in the service's rejection, not in
`hook.log`.** There is no validation for the degraded path to perform, because there is no read for
that validation to protect.

**Unknown keys are tolerated; a newer `schema_version` is not.** An unknown key on a *supported* version is
left alone ~~and logged once~~ **and not reported at all** — both `core/store/meta.py` and
`core/knowledge/meta.py` say "tolerated silently", and neither enumerates the keys it did not
read — so a newer writer's extra settings do not brick the store. That is deliberately
**not** a forward-compatibility claim, and reading it as one was a defect: an unknown key says nothing about
whether the tables, indexes, invariants, or the meaning of the *existing* keys changed under a newer writer.
v0 therefore supports **a stated range of `schema_version`, and nothing outside it**. A value above the
range is refused with a stable `−32024 schema_incompatible` naming what was found and the whole range that
is supported; a value below `1` or unparseable is `bad_config` by the range rule. Compatibility is asserted
by the version, never inferred from key tolerance. §"Migration posture" is normative for the range, for
which opener may move a store through it, and for why the range exists at all.

| Key | Type | Range | v0 default | Notes |
|---|---|---|---|---|
| `schema_version` | int | the supported range (§"Migration posture") | what this build creates | above the range ⇒ `−32024 schema_incompatible`, not `bad_config`. Inside it but below `CURRENT_SCHEMA_VERSION`, the store is opened as it is and migrated only by the service; below `1` is `bad_config` |
| `store_id` | uuid string | 36 chars, uuid4 | **minted at creation** | not user-configurable; `health()` returns it (`architecture.md` §"Store identity") |
| `embed_model` | string | non-empty | from the effective config at creation (`BAAI/bge-small-en-v1.5`) | **dual-homed with the config file, hard.** Seeded here at creation; authoritative thereafter, so a file that disagrees is *requesting* a change and the answer is invariant 11's forced reindex, never a silent switch |
| `embed_dim` | int | ≥1 | from the effective config at creation (`384`) | **dual-homed with the config file, hard.** Must equal the `vec0` column width, which is fixed at creation — so unlike `embed_model` a disagreement here cannot be reindexed in place at all |
| `chunk_max_tokens` | int | 64–8192 | from the effective config at creation (`450`) | **the dual key.** Records the budget the *existing* chunks were cut at. The config file governs **new** writes; a mismatch is **soft** — ~~logged,~~ **never detected, since nothing compares this row against the file** — store simply heterogeneous, never a refusal, because old chunks are valid vectors of valid text. `indexing.md`'s `token_count` and `truncated` instrumentation is the only thing that makes the heterogeneity visible. Contrast the hard `embed_model` case (invariant 11) |

**`reindexing` is a sentinel, not configuration, and is deliberately not in the table above.** It is a
transient key inserted when invariant 3's unavailable window opens and **deleted** when it closes; its value
is the ISO-8601 instant the window opened. Its **absence is the normal state**, so it is *exempt from
required-key validation* — an open that finds it absent proceeds, and an open that finds it **present**
concludes the previous process died mid-reindex and must finish or restart the reindex before serving
(`−32022 reindexing` until then). Listing it as a required key with default "absent" was a straight
contradiction of the paragraph above it; this is the correction. **Only the service checks it, and that is
sufficient:** the service is the only reader of the store, and a `reindexing` result from it produces the
same response from the hook as every other failure — one line to `hook.log` plus a model-facing relay on
stdout, never a read (`architecture.md` §"Degraded modes"). An earlier draft had the hook itself check this
sentinel before running a fallback query of its own; there is no fallback query left to guard.

**One setting deliberately does not live in `meta`: the consolidator's model.** D29 requires it to be a
config value, and the store is the wrong home for it — the store does not spawn the subagent, D10's skill
does, and the harness reads the model from the agent config. It is located, typed and defaulted in
`architecture.md` §"Distribution artefacts" instead. Named here so a reader looking for "the model setting"
in the config contract is not left concluding it does not exist.

**The three cosine cutoffs share one primitive, and it is directional.** Define, for an ordered pair of
memories:

> **`s(X → Y)`** = the *best* (maximum) cosine between **X's first chunk** embedding and **any chunk of Y**.

- This is the same rollup the dense arm already performs (`retrieval.md` §"The dense arm, precisely"), read in
  cosine rather than distance. X is the **querying** memory; Y is the **candidate**.
- **`s` is not symmetric, and every cutoff must therefore say which direction it takes.** X contributes one
  vector (its first chunk) while Y contributes its best of many, so on a pair where one memory is chunked and
  the other is not, `s(A → B) ≠ s(B → A)` in general. Writing a cutoff as `cos(A, B)` left that undefined and
  would change graph edges — and therefore groups — between two conforming implementations.

| Cutoff | Directed quantity thresholded | Why that direction |
|---|---|---|
| `anchor_cutoff` | `s(entry → record)` | the journal entry is the querying side; it searches the long-term tier for something to anchor to |
| `dedup_threshold` | `s(new row → candidate)` | the row being written is the querying side; it looks for what it may duplicate |
| `orphan_edge_cutoff` | `min(s(A → B), s(B → A))` | the only symmetric relation of the three, so it is symmetrized rather than directed |

*This table was **empty** — header, separator, blank line — from the commit that introduced it until
2026-09-22, while `consolidation.md` §Mechanism, `design/overview.md`'s D29 row and this document's own
§Configuration keys all pointed a reader at it for the answer. Two of them close a citation loop:
`consolidation.md` sends the reader here and §Configuration keys sends them back. Every direction above was
already stated in `consolidation.md`'s prose; nothing had to be decided, only transcribed. **A table nobody
filled is worse than no table, because three documents stop explaining what they point at.***

`min` rather than `max` or a mean, for the same reason the edge test already demands mutual top-K: an edge
should require agreement from both endpoints, and the conservative direction is the safe one here because
`consolidation.md` step 2 argues explicitly that over-splitting costs one extra call while under-splitting
manufactures a false record. The **cohesion pass consumes this same edge relation** and computes no score of
its own, so the definition applies there unchanged.

The rest of the arithmetic is shared by all three:

- `vec0` returns an **L2 distance** `d` over vectors normalized at write time, so
  `cos = 1 − d²/2` and `cos ≥ t` is implemented as `d ≤ sqrt(2(1 − t))`. At `t = 0.65` that is
  `d ≤ 0.8367`; at `t = 0.80`, `d ≤ 0.6325`. Stated as a formula so nobody thresholds the wrong quantity.
- Boundary semantics are **inclusive**: `cos ≥ cutoff` passes. Uniformly, for all three.
- Cutoffs are *not* thresholds on the fused RRF score, and that is deliberate. An RRF score is a function of
  ranks, so "one arm ranked it first, the other missed it" (`1/61 = 0.0164`) scores *below* "both arms ranked
  it fiftieth" (`2/110 = 0.0182`). That makes a fused score a poor similarity proxy — the same arm-agreement
  effect `retrieval.md` documents as the known fusion defect. So the hybrid decides *which* record is the
  candidate and the cosine floor decides *whether* it is close enough.

**What the three cosine seeds are worth: they are provisional heuristics, not measurements.**
`design/consolidation.md` §"Where the three cosine seeds come from" gives the reasoning
behind `anchor_cutoff` / `orphan_edge_cutoff` / `dedup_threshold` and states plainly that **no persisted
measurement backs their values.** A probe run during round-2 remediation is deliberately *not* quoted as
evidence: it scored whole-record vectors rather than the `s(X → Y)` quantity defined above, so it did not
measure this estimand, and it was never persisted. Every one of the three is a **config-file** key precisely so that
replacing a seed with a number is a measurement rather than a code change.

**Nothing measured locates any pair population on the `s` axis, in either direction.** Stated here as well as
in `consolidation.md` because a schema reader picking a threshold is exactly who would otherwise assume
someone had checked: the approved instrument
(`research/embedder-benchmark-results.md` §7) measured **query→passage** cosines — its probe is a bare
identifier token or the carrier sentence "Tell me about X." — not the similarity between two stored memories.
So its absolute cosine levels say nothing about where a duplicate pair or a version-twin pair sits relative to
`0.80`, and no duplicate population was measured at all. What the instrument *does* establish is about the
**signal**, not the threshold: with topic held constant, a near-miss identifier buys only about a fifth
(discrimination index **0.194–0.233**) of the separation the same model gets from a plainly distinct token. A
value moved on the strength of a level from that report would be moved on a misread.

## Configuration keys

**The taxonomy, without a running total — the table below is the count.** Nineteen keys moved out of
`meta` outright; three are **dual-homed** (`embed_model`, `embed_dim`, `chunk_max_tokens`), persisting
in `meta` as the record of what the existing index was actually built with; the
`knowledge_`-prefixed keys, whichever section they sit in, belong to the knowledge index rather than
to the memory store, which is why they carry that prefix inside a shared section; and later keys are
added without either figure moving.
Resolved from the two TOML layers per `architecture.md` §"Configuration". Ranges and defaults are unchanged
from when the nineteen lived in `meta`; only their home moved. The dual-homed three are the reason the file can be said to express *intent* while `meta` records
*what was done* — without a file key there would be no way to state the intent at all, and the
hard-mismatch path `architecture.md` documents would be unreachable.

**Key names are deliberately identical to the old `meta` names, including where that reads redundantly inside
a section** — `[dedup] dedup_threshold` rather than `[dedup] threshold`. These keys are referenced by
name across six documents, and renaming them would mean updating dozens of cross-references for cosmetics,
which is exactly the drift class the review kept catching. The TOML is a new *home*, not a new vocabulary.

Sections exist for readability only. Nothing nests deeper, and per `architecture.md` a section in the override
**amends** rather than replaces.

```toml
[embedding]
# Read at STORE CREATION to seed meta, and compared against meta on every later open.
# Editing either on an existing store does not switch embedder silently: it is the HARD
# mismatch of architecture.md "What the file may not change" -> forced reindex.
embed_model = "BAAI/bge-small-en-v1.5"
embed_dim   = 384
# query-side only -- documents receive no prefix under BGE's asymmetric convention,
# so changing this degrades retrieval quality but invalidates no stored vector.
embed_prefix_query = "Represent this sentence for searching relevant passages: "

[indexing]
chunk_max_tokens = 450       # also recorded in meta; see the dual-key note above
gist_max_tokens  = 64
# the knowledge index's per-file cap, seeded into each knowledge base's own meta
knowledge_max_file_bytes = 1048576
# how many chunks the knowledge indexer embeds per forward pass
knowledge_embed_batch    = 32

[retrieval]
chunk_overfetch        = 8
fusion_depth           = 50
rrf_k                  = 60
supersession_penalty   = 0.5
retired_penalty        = 0.5
supersession_max_depth = 32
fts_query_max_terms    = 64
# knowledge search only: how much of one file may fill a group, how long a
# returned fragment may be before it is cut at a line boundary, and how many of
# a group's results carry their fragment before the rest are named
knowledge_max_chunks_per_file = 2
knowledge_snippet_max_chars   = 1200
knowledge_whole_results       = 3
# seconds an agent's searches of documented modules go unreminded after a reminder
knowledge_reminder_interval   = 300

[dedup]
dedup_threshold = 0.80
dedup_max       = 3

[consolidation]
mutual_k           = 5
orphan_edge_cutoff = 0.65
anchor_cutoff      = 0.65
group_max          = 12
max_group_serves   = 3
run_lease          = 1800
spill_threshold    = 27000

[service]
idle_timeout = 1800

[signals]
signal_horizon_days = 30
```

| Section | Key | Type | Range | Default | Notes |
|---|---|---|---|---|---|
| `embedding` | `embed_model` | string | non-empty | `BAAI/bge-small-en-v1.5` | **dual-homed, hard.** Seeds `meta` at store creation, so it is how a *new* store picks an embedder; on an existing store `meta` is authoritative and a disagreement is invariant 11's forced reindex, never a silent switch |
| `embedding` | `embed_dim` | int | ≥1 | `384` | **dual-homed, hard.** Must equal the `vec0` column width; same creation-and-compare rule as `embed_model`, and a cross-dimension disagreement cannot be reindexed in place because `vec0` fixes its width at creation |
| `embedding` | `embed_prefix_query` | string | — | the BGE literal, **including its trailing space** | quoted verbatim from the model card via `research/embedding-models-technical-prose.md`; it is the exact string the benchmark measured, given as a literal because a paraphrase is a different measured pipeline. Empty string disables it. Query-side only, so it is a preference — but a footgun one: changing it invalidates the applicability of every figure in `retrieval.md` |
| `indexing` | `chunk_max_tokens` | int | 64–8192 | `450` | governs **new** writes; `meta` records what existing chunks were cut at. `indexing.md` preflight |
| `indexing` | `gist_max_tokens` | int | 8–256 | `64` | the one bound that can **reject** an agent's write. Lowering it below an existing gist's length does not revalidate stored rows, but that row's next `amend` will fail until the gist is shortened |
| `indexing` | `knowledge_max_file_bytes` | bytes int | 1–67108864 | `1048576` | the knowledge index's per-file size cap (`knowledge-index.md` §10), seeded into each knowledge base's own `meta` as `max_file_bytes` at creation. Over-cap files are skipped and counted, never truncated. Its **maximum** bounds the peak memory one file costs, since text detection decodes a candidate whole; its `StoreCoupling` is `none` because nothing about it is recorded in `memory.db` — the per-KB seeding is that document's concern, not this one's |
| `indexing` | `knowledge_embed_batch` | int | 1–256 | `32` | how many chunks the knowledge indexer embeds per forward pass (`knowledge-index.md` §4.5). It trades throughput against the peak memory one pass costs and changes no stored value, which is why it is not seeded per knowledge base like its neighbour above: **1** disables batching, and the maximum is the point past which a pass's memory stops being bounded by anything this project controls. A correct implementation's vectors do not depend on it — that is invariant 13 |
| `retrieval` | `chunk_overfetch` | int | 1–64 | `8` | KNN multiplier, `retrieval.md` |
| `retrieval` | `fusion_depth` | int | 1–500 | `50` | **per-arm** depth before fusion — the most memories one arm can contribute. 50 is the depth every quality figure in `retrieval.md` was measured at. Each arm probes `fusion_depth + 1` and discards the surplus; that row is a termination diagnostic only (invariant 20), never fused. Distinct from the output `limit` |
| `retrieval` | `rrf_k` | int | ≥1 | `60` | inherited from `~/Memory`, unchanged through the benchmark |
| `retrieval` | `supersession_penalty` | float | (0, 1] | `0.5` | multiplier on a superseded row's fused score |
| `retrieval` | `retired_penalty` | float | (0, 1] | `0.5` | multiplier on an outright-retired row's fused score, reachable only under `include_retired` |
| `retrieval` | `supersession_max_depth` | int | 1–1024 | `32` | chain-walk cap; hitting it is an error |
| `retrieval` | `fts_query_max_terms` | int | 1–512 | `64` | cap on quoted terms per lexical query (§Bounds, `retrieval.md` §"Query construction") |
| `retrieval` | `knowledge_max_chunks_per_file` | int | 1–20 | `2` | how many chunks of one file may appear in one knowledge-search group (`knowledge-index.md` §7.3), so a single large document cannot fill it. Its **maximum** is the cap on that call's own `limit_per_kb`: above 20 the key could never bind, and a range admitting values that cannot take effect is a range that misleads |
| `retrieval` | `knowledge_snippet_max_chars` | int | 80–24000 | `1200` | how long a returned fragment may be before it is cut at a line boundary and flagged (`knowledge-index.md` §8.3), counted in Unicode code points — which is why the **ceiling** is a sanity bound rather than a derivation: the response cap is in *bytes*, and 24,000 code points can be four times that many bytes, so this borrows that number as an order-of-magnitude limit past which a single snippet is undeliverable whatever the encoding. The **floor** still shows a line or two of context |
| `retrieval` | `knowledge_whole_results` | int | 1–20 | `3` | how many of a knowledge-search group's results carry their fragment; the rest are named entries — path, line range and the file's opening — that a reader acts on by reading the file (`knowledge-index.md` §8.3). Its **maximum** is the cap on `limit_per_kb`, as `knowledge_max_chunks_per_file`'s is, and at 20 every result is whole, which turns naming off |
| `retrieval` | `knowledge_reminder_interval` | seconds int | 0–86400 | `300` | after the hook reminds an agent that a search reached a documented module, how long that agent's next such searches go unreminded (`code-knowledge.md` §6); a user prompt ends it for the main session, and **0** reminds on every such search. The default is the operator's, set without a base rate; the ceiling bounds a typo rather than a use |
| `dedup` | `dedup_threshold` | float | [0, 1] | `0.80` | floor on `s(new row → candidate)` for D15's advisory near-duplicate list |
| `dedup` | `dedup_max` | int | 0–20 | `3` | how many near-duplicates `remember` hands back |
| `consolidation` | `mutual_k` | int | 2–50 | `5` | orphan-clustering top-K, both directions |
| `consolidation` | `orphan_edge_cutoff` | float | [0, 1] | `0.65` | floor on `min(s(A→B), s(B→A))` for an orphan edge, **and** required alongside mutual-K |
| `consolidation` | `anchor_cutoff` | float | [0, 1] | `0.65` | floor on `s(entry → record)` for anchoring a journal row to a long-term record |
| `consolidation` | `group_max` | int | 2–64 | `12` | shard size for an oversized cohesive group |
| `consolidation` | `max_group_serves` | int | 1–16 | `3` | maximum **deliveries** of one group per run, counting the first; a group that has had this many is `deferred` for the rest of the run (invariant 17) |
| `consolidation` | `run_lease` | seconds int | 60–86400 | `1800` | consolidation run lease |
| `consolidation` | `spill_threshold` | bytes int | 4096–1048576 | `27000` | the serialized size above which a consolidator tool result is written to a file and replaced by a pointer, where the harness can read one. A **proof, not a margin**, on both harnesses: a token spans at least one byte, so 27,000 bytes is at most 27,000 tokens, under the ≈29,923 Claude Code was observed to deliver (`research/claude-code-mcp-result-truncation.md`), and a character spans at least one byte, so it is at most 27,000 characters, under kiro's 30,000 (`research/kiro-v3-probe.md` §40, §51). Under kiro a value of 30,000 or above lets a result kiro cuts through unspilled, and kiro's preview arrives instead (`architecture.md` §"A result too large to deliver — the client spills it to a file") |
| `service` | `idle_timeout` | seconds int | 60–86400 | `1800` | service idle self-stop |
| `signals` | `signal_horizon_days` | int | 1–3650 | `30` | after this many days an unresolved joined pair in D30's two cross-event signals counts as **unresolved by definition** — see §"`signal_horizon_days`". A *reporting* parameter; it is not a retention rule and deletes nothing |

**The three cosine cutoffs remain provisional seeds, not measurements** — that was round 3's correction and
moving them to a file does not change it. What is not provisional is that `orphan_edge_cutoff` must exist,
which is combinatorial rather than empirical (`consolidation.md`). Their direction is in **this
document's own per-cutoff direction table**, under §`meta`; only `orphan_edge_cutoff` is symmetrized, being
the one undirected relation of the three. *This sentence pointed at `consolidation.md`, which points back
here — a two-document citation loop around a table that was blank at the time.*

Being file keys now makes `fusion_depth` and `rrf_k` in particular a **config sweep** rather than a schema
write, which is what `FINDINGS.md` open question 2 needs.

## The `event` log, per kind


`detail` is JSON with a **fixed shape per kind**. Untyped detail was the reason three of D30's six
signals were not reproducible. Every event carries `op_id`; one RPC call emits one `op_id`'s worth of
**semantic** events, **inside the same transaction as the mutation it describes** (invariant 10), so no
signal can observe a write that did not commit. A read's events have no mutation to share a transaction
with: built from the read's own transaction, they are committed by the service's event writer after it,
before the read answers. Two kinds sit outside that sentence by design: the access log's `call` row is
posted *after* the handler and commits in a later batch of the event writer's, and `knowledge_build`
answers to no RPC at all — §"`call` is an access log" and §"What is instrumented, what is not, and why".
Every event also carries `client_kind` straight from the request envelope, `knowledge_build` excepted,
whose writer has no envelope and mints its own label; that column is what makes cross-client session
linkage checkable rather than assumed (§"Linked sessions" below). It does **not** carry `label_source`:
that is a pure function of `session_id` (`^zk-` ⇒ `minted`, else `harness`), computed by whoever wants
it — `architecture.md` §"`label_source` is derived, not stored".

| `kind` | Cardinality | `memory_uuid` | `detail` |
|---|---|---|---|
| `surface_call` | **exactly one per `surface` call answered within its deadline — including when nothing was returned**; none for a call answered `deadline_passed`, which records nothing (`architecture.md` §"A push the agent never saw is never recorded as shown") | NULL | `{prompt_chars, limit, fusion_depth, dense_depth_reached, dense_stop_reason, lexical_depth_reached, lexical_stop_reason, query_tokens, query_truncated, lexical_skipped, n_returned, n_demoted, preamble_digest, occasion:'prompt'\|'instruction'}` — `preamble_digest` names the framing this build renders, so a row says which text its push carried and a period can be bounded without dating a deployment. Derived from the block's own constants, never written beside them; `research/injected-prose-log.md` maps it to the bytes. `occasion` is `prompt` for the main session's push and `instruction` for an agent's inside a session (`design/harness.md` §"Agent teams"); a row written before it holds none and reads as `prompt` |
| `surface` | one row per surfaced memory — five rows for a five-gist push, sharing the `surface_call`'s `op_id`; **zero rows when nothing was eligible** | the surfaced uuid | `{rank, fused_score, demoted, demotion:'superseded'\|'retired'\|null}` |
| `search` | one per call | NULL | `{query_chars, limit, fusion_depth, dense_depth_reached, dense_stop_reason, lexical_depth_reached, lexical_stop_reason, query_tokens, query_truncated, lexical_skipped, include_retired, n_returned, uuids:[...]}` |
| `fetch` | one per requested uuid | that uuid | `{version, found}` |
| `remember` | one per call | the new uuid | `{version, token_count, gist_tokens, n_chunks, truncated}` |
| `amend` | one per call | the amended uuid | `{from_version, to_version, token_count, gist_tokens, n_chunks, truncated}` |
| `retire` | one per call | the retired uuid | `{from_version, to_version, superseded_by}` |
| `merge` | **one row per row the call mutated** — one for the target, one per absorbed member, sharing one `op_id` | that uuid | `{group_id, run_id, role:'target'\|'absorbed', from_version, to_version, n_absorbed, token_count, gist_tokens, n_chunks, truncated}` — the size fields are present on the `target` row and null on `absorbed` rows |
| `promote` | **one row per row the call mutated**, and the two forms differ — see the cardinality rule below | that uuid | `{group_id, run_id, role:'created'\|'flipped'\|'absorbed', form:'in_place'\|'new_row', from_version, to_version, n_absorbed, token_count, gist_tokens, n_chunks, truncated}` — size fields on the `created`/`flipped` row only |
| `discard` | **one row per discarded member** | that uuid | `{group_id, run_id, reason, from_version, to_version, n_absorbed}` — `reason` is the verb's argument, stored **here** and nowhere else (D16 leaves the row's own prose untouched) |
| `dedup_offered` | one row per offered near-duplicate, all sharing the `op_id` of the `remember` that triggered them | the *offered* (pre-existing) uuid | `{created_uuid, cosine, rank}` |
| `version_conflict` | **one row per conflicting uuid** in the rejected call | the contested uuid | `{verb, expected_version, actual_version}` |
| `no_receipt` | **one row per uuid lacking a receipt** in the rejected call | the contested uuid | `{verb, version_presented}` |
| `group_served` | **one row per row whose prose this serve actually delivered** — one per member of the **served set** (`architecture.md` §"Serving": the group's members with `disposition IS NULL` after re-validation), one per candidate, and one for the anchor when an anchor was delivered. A serve-time-vacated member emits **none**; a vacated anchor emits none; a member dispositioned by an earlier call is not in the served set and so emits none on a re-serve | that uuid | `{group_id, run_id, role:'member'\|'candidate'\|'anchor', version_served, serve_count}` — `version_served` is **NOT NULL**, because the event exists only for a row that was delivered at that version; `serve_count` is the group's delivery count **including this delivery**, so the first delivery emits `1` (invariant 17) |
| `consolidate_run` | one per run transition | NULL | `{run_id, phase:'planned'\|'complete'\|'expired'\|'abandoned'\|'taken_over', n_groups, n_members, n_deferred}` |
| `call` | **at most one per dispatched RPC, succeeded or refused** — "at most", because the row is best-effort and a dropped one is a stated outcome; the exits that precede dispatch emit none, enumerated below. It carries **its call's own `op_id`**, so an `op_id` with a semantic row and no `call` row *is* a dropped access-log row. The rate is over **distinct `op_id`s**, not rows — a push writes six semantic rows under one, a `fetch` of *n* uuids *n* — or a dropped push would count six times a dropped `remember` and the figure would move with the mix of verbs — **bounded**, or it is not: every pre-schema-3 row qualifies, and so does every `knowledge_build` by construction. The query excludes `client_kind='indexer'` and starts at `event.id > (SELECT min(id) FROM event WHERE kind='call')`. That is a **floor** — the first post-migration calls may themselves have dropped — and a floor is accepted rather than adding a `meta` key, whose initialization contract and validation are more surface than an exact boundary is worth here. §"Retention"'s re-derivation takes the same bound | NULL | `{method, ok, error_code, duration_ms}` — `method` carries no `values`: it is closed by construction at its only call site, since `request.method` is a `METHODS` key by the time a row is attempted and `core/` cannot import that table. `error_code` is NULL when `ok`, else the **`wire_name`** of a member of `ErrorCode` **or** of `rpc.ProtocolErrorCode`, since a handler that raises what neither anticipated is answered `INTERNAL_ERROR` from the second. The name rather than the wire integer, so a signal query reads `'bounds'`. `error_code ∈ @ErrorCode.wire_name \| internal_error` — a marked **reference** the drift guard resolves rather than a set spelled out here, so `EventRow.build`'s membership check holds as for every other closed-set field; nullable per the table below; the seam's converter is typed `ErrorCode \| ProtocolErrorCode -> str` **in addition**, so `mypy` refuses a bare string at the call site (§"`call` is an access log"). `duration_ms` spans what the caller waited on that differs between calls — the handler, the wait for its connection, and for a `memory_surface` the parse of `deadline_at_ms` — but not envelope resolution, which every call pays alike; so a `store_busy` lasting about one budget is told from a slow handler by its figure. A **float**, from `time.perf_counter()`, because an integer field reads 0 for a `knowledge_list` and would make the cheapest calls indistinguishable from an unmeasured one. **No argument values**, per that section |
| `knowledge_build` | **at most one** per indexer build, whatever outcome its own code reaches — "at most" for the same best-effort reason as `call`, and because **a process killed or a foreground run interrupted writes none**: `KeyboardInterrupt` and `CancelledError` sit outside `except Exception` deliberately, and a row write on interrupt would hold Ctrl-C behind the write-lock budget | NULL | `{knowledge_base_id, spawned_by_op_id, full, rebuilt, ok, error_code, duration_ms, files_indexed}` — the registry **`id`**, not the name, since `knowledge_rename` exists and a history keyed by a renameable field breaks at one. `spawned_by_op_id` attributes the build to the verb that spawned it; **`full` is the flag the build was *asked* for and `rebuilt` says whether the encoder identity forced a whole-corpus reindex regardless** — null only on a failed build, beside `files_indexed`, and without it those minutes file under "incremental"; `duration_ms` is as `call`'s, spanning `build()` including the model load; `error_code ∈ @ErrorCode.wire_name \| @BUILD_ONLY_WIRE_NAMES \| build_failed`, nullable per the table below — recording a `KnowledgeError`'s own `wire_name`, a `ZikaronError`'s `code.wire_name`, or `build_failed`; **`files_indexed` is the corpus left behind, not what this build wrote** (`counters.py`), so a no-change rescan reports the whole corpus. §"What is instrumented, what is not, and why" is normative |

**`promote`'s two forms have two different cardinalities, stated because one physical row can hold two
roles.** In the `new_row` form the created record and the absorbed members are different rows, so the call
emits **one `created` event plus one `absorbed` event per absorbed member**. In the `in_place` form the sole
absorbed member *is* the row that gets flipped, and a singular `role` cannot say both — so that call emits
**exactly one event, `role:'flipped'`, `form:'in_place'`, `n_absorbed: 1`, and no `absorbed` event for that
uuid.** One mutated row, one event. Every query that counts affected rows or per-write sizes therefore counts
an in-place promotion once, and the `created`/`flipped` roles remain the complete set of authored-prose rows.

**`consolidate_run`'s three counts describe the run the transition is about, at the moment of the
transition** — not the run being created, where those differ. `plan_groups` closing a stale run emits that
run's `expired`/`abandoned`/`taken_over` event with *its* totals and then the new run's `planned` event
with the new
ones, so two events of one `op_id` legitimately carry different numbers. `n_groups` and `n_members` are the
run's own `consolidation_group` and `consolidation_group_member` row counts, which are fixed at plan time and
therefore identical on every later phase of that run; `n_deferred` is the count of its groups currently
`status='deferred'`, which is 0 on `planned` and is the only one of the three that can move. Stated because
"the counts" invites a reader to compute them over whichever run the *call* is about, and a `plan_groups`
that closes one run and opens another is about two.

**Each arm reports the depth it reached *and why it stopped*, because the depth alone does not say.**
`retrieval.md` claims both arms report the depth they actually reached; carrying only the *configured*
`fusion_depth` made a short or exhausted arm invisible, which is the opposite of the claim. So
`dense_depth_reached` and `lexical_depth_reached` are the count of **distinct eligible memories the arm
produced** — counted after the eligibility join and the consumer filter, **before the arm's cut**, and capped
at the arm's probe target of `fusion_depth + 1`. The range is therefore `0 … fusion_depth + 1`, and the arm's
actual contribution to fusion is `min(depth_reached, fusion_depth)`.

**Termination is recorded, never inferred — and the record is a measured surplus, not an equality test.** Two
earlier drafts failed here in the same way. The first said `depth_reached < fusion_depth` was *exactly* index
exhaustion and `== fusion_depth` meant the bound cut the arm; neither implication holds, because the dense
overfetch loop also stops after `4` doublings with the index unexhausted
(`retrieval.md` §"The dense arm's overfetch loop, and the three ways it can stop"), which produces a short depth
with eligible memories still outside the probe. The second replaced the inference with an explicit enum but
left the arm's stop test at `≥ fusion_depth`, which put a store holding *exactly* `fusion_depth` eligible
memories into `'depth_reached'` — a value defined as "the bound cut the arm and more may exist", when in fact
nothing was cut and nothing more exists. Round 6 removed the equality case instead of relabelling it: each arm
probes for **one more distinct eligible memory than it keeps**, so a cut is observed rather than assumed.

| Field | Values | Meaning |
|---|---|---|
| `dense_stop_reason` | `'depth_reached'` | the arm produced `fusion_depth + 1` distinct eligible memories; the surplus row **proves** the bound cut at least one memory, so more exists. Holds whether or not the probe covered the index |
| | `'index_exhausted'` | no surplus was found **and** the probe covered the whole chunk index (`n ≥` the chunk count, read in the probe's own transaction) — `depth_reached` is the true eligible total, nothing was cut, and **equality with `fusion_depth` lands here** |
| | `'probe_cap_hit'` | no surplus was found **and** the index was not covered — completeness is **unknown**; eligible memories may remain unprobed. Not an error, and the one value that means "tune something" |
| `lexical_stop_reason` | `'depth_reached'` \| `'index_exhausted'` | same two meanings. The arm is one `LIMIT fusion_depth + 1` statement over an ordered cursor, so returning the limit is a proven cut and returning fewer is a proven end-of-cursor — **equality included**. It has no probe cap, so `'probe_cap_hit'` is unreachable there |

The reasons are evaluated **surplus first, then coverage**, so exactly one applies. Coverage is consulted only
when there is no surplus, which is what keeps `'depth_reached'` from ever meaning "the arm happened to stop at
its budget". `n_returned` and the two depths keep their meanings; the reason is what "the arm exhausted early"
is read off, and `probe_cap_hit` is what a retrieval-parameter sweep watches, since it is the only signal that
`chunk_overfetch` or the cap is too small for the store's real length distribution — the distribution
`FINDINGS.md` open question 3 says we have not measured.

Null has one defined meaning per field, on both the depth and the reason: `lexical_depth_reached` and
`lexical_stop_reason` are **null iff `lexical_skipped`** (zero surviving terms, so the arm never ran), and the
two dense fields are null iff the dense arm never ran — which on the service path is unreachable in v0, so
that null is reserved rather than live. The hook's degraded path emits no semantic event on any failure:
the hook writes nothing itself, and the service commits a push's semantic events only with its block. A
transport or identity failure never reaches the service; a push refused `bad_config`, `reindexing` or for
contention commits nothing; and one answered `deadline_passed` withdraws its rows before any is written,
since nobody read it.
A push the service answered, refusal or not, can leave a `call` row; one that never reached it cannot
(§"Honest limit on the session denominator").

**Which `detail` fields may be null, in one place.** Nullability is stated above in three different forms —
inline in `surface`'s value set, as a clause on the `merge` and `promote` rows, and as the paragraph on the two
arms — and the `retire` case is stated only in §"D30's six signals, as queries". That is how a signal comes to
be written against a field whose null case was specified somewhere its author did not read. The table below
introduces **no new rule**: it is exactly the nulls this document already states, gathered so they can be read
and checked in one place. A field absent from it is one this document says nothing about, which is **not** the
same as one that cannot be null — the answer for such a field is a design question, not an inference.

| `kind` | `detail` fields that may be null | Why |
|---|---|---|
| `surface_call` | `dense_depth_reached`, `dense_stop_reason`, `lexical_depth_reached`, `lexical_stop_reason` | an arm that never ran reports neither a depth nor a reason. The lexical pair is null **iff** `lexical_skipped`; the dense pair is reserved rather than live, being unreachable on the service path in v0 |
| `surface` | `demotion` | the row was not demoted, so there is no demotion to name |
| `search` | `dense_depth_reached`, `dense_stop_reason`, `lexical_depth_reached`, `lexical_stop_reason` | the same two conditions as `surface_call` |
| `retire` | `superseded_by` | an outright retirement names no replacement, and the retire-count signal splits on exactly this null |
| `merge` | `token_count`, `gist_tokens`, `n_chunks`, `truncated` | the size fields describe authored prose, and only the `target` row authored any |
| `promote` | `token_count`, `gist_tokens`, `n_chunks`, `truncated` | as `merge`, except that the authoring row is the `created` or `flipped` one |
| `call` | `error_code` | null **iff** `ok`. A succeeded call names no refusal |
| `knowledge_build` | `error_code`, `files_indexed`, `rebuilt`, `spawned_by_op_id` | `error_code` null **iff** `ok`, as above. **`files_indexed` and `rebuilt` are null iff `ok` is false**: both are read off the `ScanResult` that `scan.run` returns only after it completes, so a build that was refused before the scan and one that died inside it alike have no corpus-left-behind to count and no settled answer to whether it rebuilt. **0 means a completed scan indexed nothing**, which is why neither defaults. `spawned_by_op_id` is null **iff** no spawning `op_id` was in the build's environment — which a build run by hand never has, since only a spawn sets it |

`group_served.version_served` and `knowledge_build.knowledge_base_id` are the detail fields this document
declares **NOT NULL** outright, and they are absent from the table above for that reason rather than by
omission. A build with no `id` resolved writes no row at all (§"What is instrumented"), which is what lets
that field be non-null and mean what it says.

**Serve-time vacating is recorded in state, deliberately not in the event log.** A member found no longer
`tier='journal' AND active=1` inside the serve transaction is not delivered, so it emits no `group_served` —
and that is what lets `version_served` in the event detail be non-null and mean what it says. The vacating is
not thereby lost: it is written to `consolidation_group_member.disposition = 'vacated'` with `disposed_at`,
which is durable, authoritative and queryable, and none of D30's six signals counts it. Two states are
distinguishable there, and the distinction is load-bearing for anyone reading the table:

- `version_served IS NULL AND disposition='vacated'` — **never delivered.** It vacated on the serve that would
  have delivered it.
- `version_served IS NOT NULL AND disposition='vacated'` — **delivered on an earlier serve, vacated on a later
  one.** `version_served` is the version whose prose was delivered on the most recent serve that delivered it,
  and it keeps that value.

So `consolidation_group_member.version_served` is NULL **iff** the member has never been delivered, and there
is exactly one `group_served` event per (serve, delivered row) pair.

### `call` is an access log, and every other kind is a semantic one

The kinds above answer *what happened to the store* — this memory was amended, this group was served.
`call` answers a different question, *what was asked of it*, including everything that was asked and
refused. Both are wanted and neither substitutes for the other: a refusal changes no state and so
appears in no semantic kind, while a `call` row says a mutation was requested without saying which row
moved.

**It is emitted at the seam rather than per verb, and that is the whole design.** `server.py`'s
`METHODS` merges the three dispatch tables into one mapping, so an event logged there covers every
method by construction — including one added later, which is in the table whether or not anybody
remembered the log. Per-verb instrumentation makes completeness a matter of discipline, and the
knowledge verbs are what that discipline already cost: all eight shipped dark.

**What `call` does not carry: argument values.** A `knowledge_search` query and a `memory_remember`
gist are user prose, and `write-policy.md`'s secrets boundary exists because this store is plaintext
on disk. Sizes and counts only — `search.detail` already records `query_chars` rather than the query,
and that is the precedent this follows.

**`error_code` keeps its membership check, and the layering problem does not force a weaker one.**
`EVENT_SPECS` is in `core/events.py` and `ProtocolErrorCode` in `service/rpc.py`, which
`coding-standards.md` §1 puts out of `core/`'s reach — so the *enum* cannot be imported. But a
`DetailField`'s `values` is a tuple of strings, not of enum members, and the reachable domain is
`ErrorCode.wire_name` — importable in `core/` — plus the single string `internal_error`. So the field
declares `values=tuple(code.wire_name for code in ErrorCode) + (…,)` with that one literal, and
`nullable=True`. **One literal is not a restated enumeration**; a test asserts it equals
`ProtocolErrorCode.INTERNAL_ERROR.wire_name`, which a test may do because it sits above both layers.
The seam's converter stays typed `ErrorCode | ProtocolErrorCode -> str` so `mypy --strict` refuses a
bare string at the call site, and `EventRow.build`'s runtime re-check holds here as everywhere
else.

**But the table has to state that set, and the drift guard has to learn how.**
`test_event_kinds.py::test_detail_value_sets_match_the_design_table` binds every declared `values` to
what its table cell states, treating a cell that states nothing as `()` — so a composed tuple is red
unless the cell declares it, and declaring it by spelling every `ErrorCode` member plus a literal into
one cell is the restated-enumeration defect this document exists to avoid, and would then fail
`test_the_closed_sets_are_enums_carrying_exactly_the_designs_values`, whose dictionary today holds
only enum-backed sets.

**So `parse_payload`'s beside-the-group form gains a reference, marked by `@`.** The bare token in
that form already means a *literal* — `architecture.md`'s error table has written
`reason ∈ not_authorized \| not_targetable` since before this milestone, and
`test_design_tables.py` pins it — so a reference must be marked rather than inferred, or every
existing use of that form changes meaning along with the parser test. **`@` appears in no `∈` span
this milestone did not write** — the pre-existing ones are `architecture.md`'s three error-table rows
and §"Migration posture"'s two, and none carries the marker. The `call` cell therefore
carries `` `error_code ∈ @ErrorCode.wire_name \| internal_error` `` and the build's
`` `error_code ∈ @ErrorCode.wire_name \| @BUILD_ONLY_WIRE_NAMES \| build_failed` ``: `@Enum.attr` maps
that attribute over the enum's members in order, `@NAME` is a module-level export, everything else is
a literal exactly as today.

**`parse_payload` returns a reference unresolved, and what resolves it imports nothing from the
package.** Every drift guard imports `design_tables.py`, so a resolver there that imported the package
would turn one broken import into a collection failure in each of them. The split: a package-free
`design_tables.resolve(fields, references)` raises `DesignTableError` on an `@name` the mapping lacks —
so a typo fails closed rather than surviving as a literal that merely compares unequal — and **the
mapping**, the one thing that must import `ErrorCode` and `BUILD_ONLY_WIRE_NAMES`, is built in
`test_event_kinds.py` and passed in. The enum guard's rule widens from *an enum* to *an enum, or a
tuple composed from one*.

**The cheaper route was to exempt these two fields by name in the first guard and check the
composition elsewhere, and it was rejected**: the table would then be the single declaration for every
detail set but two, which is precisely the property that guard exists to hold.

**The exits below precede dispatch and each emits nothing.** They are exclusions rather than gaps.
The test that covers them drives calls rather than reading `METHODS` — every method once well-formed
and once refused, each yielding one row on an uncontended store, and every exit below yielding none —
so the list is complete **as of that test's inputs**. An exit added later that fires on some other
input would be invisible to it, which is why this is stated rather than claimed by construction.

| Exit | Why it emits no `call` |
|---|---|
| `health()` | the unlabelled primitive (invariant 18). A client's start-if-absent sequence polls it while waiting for the service to become ready, so logging it would make this an index of liveness polling |
| an unparseable line | `parse_request`'s `PARSE_ERROR`, `INVALID_REQUEST` and `INVALID_PARAMS`, **or a line that is not UTF-8**, which answers `PARSE_ERROR` before `parse_request` runs — all raised in `_handle_line` before dispatch is entered at all. **Mechanically unloggable**: no `RpcRequest` exists, so there is nothing to attribute |
| a malformed envelope | **mechanically unloggable** for the same reason one rung later: resolution raised, so no `session_id`, `client_kind` or `op_id` exists, and every `event` row needs all three |
| an unknown method | a `ResolvedEnvelope` is in hand, but the name is not in `METHODS`, so nothing was dispatched and the wire already answers `METHOD_NOT_FOUND`. It reports a client defect, not a Zikaron surface |

**So one `ProtocolErrorCode` member can ever reach a `call` row: `internal_error`.** Every other is
decided by an exit above, before dispatch. The converter's type stays the union — that is what makes
`mypy` the check — but **the reachable domain is `ErrorCode.wire_name` plus `internal_error`**, and a
signal query written to expect `invalid_params` here would wait forever.

**`call` is exempt from invariant 10, and cannot be otherwise.** The seam sees a handler only once it
has committed or rolled back, so the event is posted afterwards and commits in a later batch of the
event writer's. A mutation can therefore commit while its `call` row does not, and where the two
disagree **the semantic kinds are the authority on what happened to the store**.

**Best-effort is a mechanism here, not an intention, and getting it wrong reintroduces M17.** Every
connection this store opens carries `PRAGMA busy_timeout = 5000` at open (`core/store/ddl.py`); once
the store is open its serving connections drop to zero and the transaction primitive polls for the
write lock for the same `BUSY_TIMEOUT_MS` (`architecture.md` §"The service's connections"), and the
seam returns its response line only after everything before the `return` completes. An access-log
write the response waited on, queued behind that lock and that budget, would put **five seconds of
the caller's latency** behind a lock it has no stake in. So the row is **posted**: handed to the
event writer, which commits it in its next batch, and nothing on the response path waits for it.

**Where the lock's wait lands differs by verb, and the difference decides what a test can prove.**

- **The memory read verbs wait for it in the handler.** `memory_surface` and `memory_search` answer
  only once their own rows have committed through the event writer, so a store held continuously by
  another writer fails **the handler** — at `store_busy`, or for a `surface` carrying
  `deadline_at_ms` at `deadline_passed` — and a test that merely holds the lock throughout proves
  nothing about the access log, and that is the trap.
- **The knowledge verbs that only read `memory.db` do not.** `knowledge_list`, `knowledge_status`
  and `knowledge_search` read the registry and write only a corpus database; `knowledge_refresh`'s
  plan and `knowledge_unlock` touch `memory.db` read-only, and `knowledge_remind` reads the registry
  and writes nothing. For those the `call` row is **the call's only `memory.db` write**, on every
  store, and a held lock isolates it exactly: no read path creates the registry table
  (§"Additive tables and the version gate").

  ~~`registry.ensure_table` records the measurement that makes this hold — `CREATE TABLE IF NOT
  EXISTS` against an existing table "takes no write lock at all".~~ **Withdrawn on measurement, and
  the withdrawal is load-bearing because it is the reason the property holds at all.** On the
  long-lived connection the service actually holds, that statement asks for the write lock and waits
  out the full `busy_timeout` behind an unrelated writer — where the same statement on a freshly
  opened connection to the same file does not
  (`research/m33-registry-ensure-takes-the-write-lock.md`). So when every knowledge verb ran it, each
  failed with `store_unavailable` whenever any write had been in flight for five seconds. A registry
  read now **reads `sqlite_master` and issues nothing**, so the five verbs above write nothing rather
  than writing cheaply, and the bullet holds by construction instead of by a claim about how SQLite
  locks a no-op. Stated rather than silently replaced because a reader who met only the new sentence
  would re-propose the unconditional `CREATE` as the simpler code.
- **The other three sit with the memory verbs.** `knowledge_add` inserts a registry row,
  `knowledge_remove` deletes one and `knowledge_rename` updates one, each on the writer under `BEGIN
  IMMEDIATE` — so a held lock fails them in the handler after the full budget, and a test built on one
  of them proves nothing about the access log.

What the access-log write contends with is therefore any writer holding the lock when its batch asks
for it — another process, the service's own writer, the knowledge writes — and a row waits for it,
dropped only when that hold outlasts its batch's budget. So:

- **Nothing the access-log write does reaches the response.** The response line is **encoded before
  the row is posted** and returned unchanged whatever happens to it, so the property holds by
  construction rather than by a guard somebody has to keep correct. The three post-dispatch branches
  — a result, a `ZikaronError`, an unhandled exception — therefore *assign* their line and share one
  write-then-return, rather than each returning its own: three copies of the write would be three
  places for the property to stop holding. **Two further exits are accepted as unlogged**, both
  leaving no line to assign so that no row is attempted: **either encoder raising** — `encode_result`
  on a result, or `encode_error` on a `data` value `json.dumps` will not take, which `_handle_line`'s
  outer guard answers `internal_error` for, a dispatched call with no `call` row carrying the one code
  that elsewhere means a handler crashed — and **a `CancelledError` escaping the handler** at
  shutdown, which `except Exception` deliberately does not catch. The first is a service defect; the
  second is ordinary teardown. Named so neither is read as a gap. This matters because the post
  sits after the handler has *committed*: a failure propagating from there would answer
  `internal_error` for a `memory_remember` that is durably in the store, the agent would retry, and
  the store would gain a duplicate. A row is dropped only when its batch fails — the lock held past
  the batch's budget, or any other **driver** error — and the service log says so **once per run of
  failures, until the next batch lands**: a full disk fails every batch, so one line per batch floods
  the log and one line ever hides the recovery. Contention is not silent, since a row waits for the
  lock and a lock that outlasts a whole budget is not routine. A payload the contract refuses is
  refused when the row is built, before it is posted, under a latch of the same shape. A connection
  `finalize` has closed is neither of those: it ends the event writer, which is the bullet below.
- **On the event writer's connection, opened with `busy_timeout = 0`.** On the store's writer, the
  row would queue behind the writer's lock — the lock that serializes every transaction on that
  connection (`architecture.md` §"The service's connections") — and so behind whatever write held it,
  and behind a writer wedged holding that lock with no transaction open; a connection of its own
  waits for SQLite's write lock alone. The connection is opened through
  `connection.open_connection`, never bare `sqlite3` — a handler calling `sqlite3` directly can hold
  the event loop for the whole of SQLite's retry, which that function exists to prevent. Its
  `busy_timeout` is set to zero **once, at open**, before the connection is used, so there is no
  toggle and therefore no window. It is opened in `ServiceContext` **after** `Store.open(migrate=True)`
  so it never meets a `CHECK` that would refuse its rows, and closed before the store — **including
  on `assemble`'s failure path**, which closes the store and re-raises, and would otherwise leak a
  connection opened moments before the construction that failed. It loads
  sqlite-vec that it will never use, because `open_connection` does: one extension load per service
  start is not worth a second opener variant, and a bare-`sqlite3` path to avoid it is the thing that
  function forbids.
- **If `finalize` closes that connection, the event writer's task ends and the service stops.**
  `transactions.finalize` closes a connection whose rollback failed and marks it closed; the batch
  that met it raises out of the task, and the task's watch stops the service with
  `reason=event_writer_failed` (`architecture.md` §"The model loads behind the socket"). Reopening on
  the next batch would retry against a store that could not be repaired; stopping is the same trade
  this layer takes everywhere — one noisy failure over one quiet wrong answer — and the fresh service
  start-if-absent spawns restores it. **An exception no layer below named takes the same exit**,
  since a failure nothing classified is not one to keep writing through; `ServiceContext.close`
  closes the connection on the way out rather than only dropping the reference, because on that
  cause it is still open and `aiosqlite`'s worker thread is not a daemon.
- **It sets `PRAGMA synchronous = NORMAL`, which the store's own connections do not.** `synchronous`
  is per-connection, and under WAL `NORMAL` syncs at checkpoint rather than at each commit — so a
  batch is a WAL append with no `fsync`, since its frames ride the store writer's next `FULL` sync at
  no measurable cost (`research/m33-access-log-cost.md` §"a page-cache reset"). The store's
  connections keep SQLite's default, `FULL` on all three tested interpreters (measured; the store sets
  none), and their durability. For a `call` row what that gives up is the last few rows after a power
  loss, which is already inside "best-effort". For `surface_call`, `surface` and `search`, which are
  not best-effort, it gives up no order a signal relies on: a `FULL` commit syncs every WAL frame
  before its own, so a durable `amend` never lacks the `surface` that preceded it, and what a power
  loss can take is the last pushes with nothing after them. What it avoids is an `fsync` per batch on
  the response path of every push in it, the class M30 measured at twice its idle figure under load,
  which is why it is a pragma rather than an afterthought.
  **`wal_autocheckpoint` keeps SQLite's default on the same connection**, because the event writer is
  the store's busiest committer and the pool's connections write nothing: with it off, a store taking
  pushes and no writes would grow its WAL until the store closed. A checkpoint then runs inside a
  batch, on the response path of the pushes waiting on it, which the margin covers (`architecture.md`
  §"A push the agent never saw is never recorded as shown"). The store's writer keeps the default too,
  so the WAL is checkpointed at whichever of the two connections' commits finds it past the page
  threshold, or at the store's close — a cost paid once per `wal_autocheckpoint` pages of WAL, never
  per batch.
- **What a second connection costs beyond the write itself, stated so it is not discovered.** It
  competes for the write lock with the service's own writes, so a batch waits behind the service
  serving another request, not only behind an outside writer, and a write waits behind a batch. And
  **committing at all costs the
  *next* handler its page cache**: a WAL reader that begins a transaction after another connection
  committed re-reads the pages it touches — a per-call cost inside the handler, scaling with that call's
  own footprint, that no placement of the row *on its own connection* moves
  (`research/m33-access-log-cost.md` §"a page-cache reset"). The write's own cost on the caller's
  response path sits outside this bullet: it is the idle per-call delta that note measures against an
  unlogged control.

**So the access log undercounts under contention, by construction.** A `STORE_BUSY` refusal is the
**likeliest** case — a lock held long enough to refuse the mutation is the one apt to outlast the
row's batch too — though the row waits a whole budget of its own from its batch's `BEGIN`, so a
`store_busy` row that lands is ordinary. A permanent limit rather than a defect to engineer away, and
not a guarantee that the value never appears.

### What is instrumented, what is not, and why

**The indexer is instrumented, and it is the one event no client emits.** A build is the most
expensive operation the product performs. It is a spawned process that opens `memory.db` directly
(`knowledge/scope.py`), so it has no envelope to take a label from and mints its own `session_id` and
`op_id` as the service does for a bootstrap envelope — which is what keeps invariant 18's closing
sentence true. `client_kind = 'indexer'` exists for it alone — **and the wire refuses it.**
Were `envelope.py` to derive the accepted set from
`ClientKind` itself, a client sending `client: {kind: "indexer"}` would be accepted the day `INDEXER`
landed, its writes filed under the kind reserved for a spawned build: excluded from the drop-rate query,
ignored by linkage, and advertised in
a `bounds` payload's `limit` as a value to send. The accepted kinds are therefore `ClientKind` **minus
`INDEXER`**, declared once beside the enum and read by `parse_envelope`, so the `CHECK` admits one
value more than any request may carry. A test sends that kind and asserts `bounds` on `client.kind`
with a `limit` that does not list it.

**`knowledge_build.error_code` shares `call`'s vocabulary, and the numeric codes stay at the
boundary.** `core/knowledge/errors.py` gives each class a **`wire_name` string and no numeric code** —
which is what that module's own docstring already argues for, since these classes describe a corpus
rather than anything a client asked for, and `dispatch_knowledge` remains *"the boundary that gives
them codes"*. So `DanglingKnowledgeBaseError` reports `knowledge_base_dangling` whether a
`knowledge_refresh` was refused or a build died on it, and **a test asserts that every class the
boundary maps to an `ErrorCode` carries that code's `wire_name`** — agreement enforced mechanically
rather than by discipline, without moving the wire contract into the layer that cannot know it is
being reached over one.

*(A table of class → `ErrorCode` in `core/` would make agreement impossible to break rather than
merely checked, and was rejected on that trade: it falsifies the stated rationale in two module
docstrings, and a design should not rewrite two arguments to save one test.)*

**What a row records is fixed per exception class:**

- **A `KnowledgeError` records its own `wire_name`**, so one condition keeps one name wherever it
  appears. Classes reachable only in a build — `CorpusRootMissingError` and the like — carry names no
  wire path maps. **`RegistryUnavailableError`'s is declared and unreachable**, since it refuses
  before a connection exists; declared anyway, because the alternative is a class this module holds
  that the vocabulary silently omits.
- **A `ZikaronError` records `code.wire_name`.** A build raises them itself and they are not
  "unexpected": `INDEX_FAILED` at the chunk, embed and index-write stages, `BAD_CONFIG` from a
  corpus's `meta`, `SCHEMA_INCOMPATIBLE` from a corpus file a newer build wrote. **This case fixes
  the set's shape.** Were those names outside `values`, `EventSpec.validate` would raise `ValueError`
  inside the row write — which no longer kills the build, since no row write is ever its reported
  outcome, but is worse than that: **the one failure worth recording would go unrecorded**, lost to a
  line on stderr, and precisely on the builds that failed.
- **Anything else records `build_failed`** — a driver error, an `OSError`, an exception no layer
  named. `internal_error` is not reused: it lives in `service/rpc.py`, and while `knowledge/scope.py`
  shows the indexer may import from `service/` — it takes `paths` — a wire code is the one thing that
  module is written not to hold.

**So `values` is declared, not walked over `__subclasses__()`**, which would make it depend on import
order. `core/knowledge/errors.py` exports `BUILD_ONLY_WIRE_NAMES` — the classes no wire path maps —
and `core/events.py` composes `values` as **every `ErrorCode.wire_name`, plus those, plus
`build_failed`**. Composing there rather than in `errors.py` keeps that module free of `ErrorCode`, so
its *"deliberately not `ZikaronError`"* docstring stands unamended. A test holds the build-only names
disjoint from every `ErrorCode.wire_name`, since a shared vocabulary is only useful if two conditions
cannot collide on one string.

**A second test makes the set complete rather than merely consistent**: every concrete
`KnowledgeError` subclass's `wire_name` must be in `knowledge_build.error_code`'s `values`.

**Why it is needed.** Without it the export is a hand-maintained list, and a class added later that
the boundary does not map and the export forgets records a name outside `values` —
`EventSpec.validate` raises inside the failure-path write, the line goes to stderr, and **the build's
own failure goes unrecorded**, the outcome the `ZikaronError` bullet above calls worse than a crash.

**Two things the test has to get right, or it does the opposite of its job.** It walks
`__subclasses__()` **transitively**, because that call returns direct subclasses alone: the hierarchy
is flat today, and an intermediate base added later would hide its children. And it **imports every
module under `zikaron/` first, the `__main__` entry points excepted**, with `walk_packages`' `onerror`
set to raise — because `__subclasses__()` sees only what has been imported, so a subclass declared
beside the code that raises it and imported by nothing is invisible; because three `__main__` modules
call `sys.exit(main())` at import and would run the program under pytest's argv; and because
`walk_packages` swallows `ImportError` by default, which would leave the walk green over the packages
it could not load. Those entry points declare no classes, so excluding them loses nothing.

**This does not contradict *"declared, not walked"***, which scopes composing `values` in `core/`,
where import state is the caller's. A test controls its own imports and sits above the layers.

**The relation to `call`'s `values` is overlap, not containment.** The two share every
`ErrorCode.wire_name`; `internal_error` is `call`'s alone, and **`BUILD_ONLY_WIRE_NAMES` plus
`build_failed`** are the build's alone — named as the export rather than by its members, so the
sentence stays true when a third build-only class lands.

**A spawn the service never made is not a build; a child that started and was then refused is.** The
service's own plan can refuse before spawning, and no process starts, so no `knowledge_build` row
exists. But the child re-establishes every refusal for itself — the check and the build are not one
transaction — so `builds.prepare` and `scan.run` can raise `IndexerBusyError`,
`DanglingKnowledgeBaseError` or `CorpusRootMissingError` **inside a process that started**. That is a
build with a row: `ok=false`, `error_code` the refusing class's `wire_name`, `files_indexed` null. An
agent's `refresh` racing an operator's foreground run is the ordinary way to reach it.

**The row is written inside `build()`, on the connection `open_store` yielded, before the exception
leaves that scope.** `scope.execute` renders a failure *after* `async with store` has exited, so a
write placed there would meet a closed connection — the `ValueError`-on-a-closed-connection class
§"`call` is an access log" already names. For an exception no layer named that means catching
`Exception` at that point, writing the row **inside its own guard**, and re-raising the original —
the write sits in the handler that exists to record somebody else's failure, so an unguarded one
would escape that handler and replace the very exception it was recording.
**`Exception` and not `BaseException`, deliberately**: a `KeyboardInterrupt` or a `CancelledError`
must not be made to wait out the write-lock budget so that its own death can be recorded. Such a
build writes no row, which is why a killed child is among the states §"the absence of the join proves
nothing" below says the log cannot tell apart.

**For every outcome reached after the corpus lock was taken, the row is written by `scan.run`'s
completion callback, before the lock's release** — on success, and on failure by `Exception` only.
`refresh --wait` watches the lock, so a row written after the release was not yet there when `--wait`
returned. The callback's whole body is guarded, payload construction included, because it runs inside
`scan.run`'s own `try`: a failure building a success payload there would otherwise enter the scan's
failure path and record a completed build `ok=false`. `build()`'s own site, its failure catch, writes
only when the callback never ran, which is a refusal before the lock, and is a no-op otherwise; a build
that completes has always settled through the callback, so it has no success site of its own. **One
latch is shared by both**, set when a row is *attempted* rather than when one commits, so every build
writes at most one row and a row dropped on contention is not attempted again after the release, which
would reopen the ordering the callback exists for. A
failure after the release — the corpus handle's close, the report's own reads — reaches `build()`'s
catch after the latch, so the build exits 1 over the `ok=true` row its scan earned: the row describes
the scan, which committed.

**No row write is ever the reason a build reports failure, on either path.** A non-contention failure
of either write goes to stderr and the build's own outcome stands — status 0 on the success path, and
on the failure path the *original* exception is what is re-raised, so `refused: a build is already
running …` stays that rather than becoming a chained driver error. The build's outcome is the answer;
the row is the audit. That is the trade `call` already takes — *losing an audit row is a measurement
gap, corrupting a caller's answer is not* — applied to both writers rather than one.

**And `build()` resolves the registry row itself, before `prepare`, or the refusals that owe a row
arrive with nothing to key it by.** `prepare` raises its refusal and returns the `KnowledgeBase` only
on success, and none of `IndexerBusyError`, `DanglingKnowledgeBaseError` or `CorpusRootMissingError`
carries an `id` — so at the catch site there is no id unless `build()` already holds one.
`registry.ensure(db)` and then a registry lookup supply it. The indexer's `ensure` is the one site
outside `knowledge_add` that creates the registry table (§"Additive tables and the version gate"); a
lookup on a store without it answers from the presence read — nothing registered under that name —
never from the driver's *no such table*.

**The rule is positional, and the catch reads no class at all.** `require` runs **outside the `try`
that guards the rest**, so nothing raised before it returns writes a row — no id exists — and
everything raised after it is written under the id it bound, whatever its class. `require`'s own two
documented refusals therefore write none, while **the same `UnknownKnowledgeBaseError` raised later**,
by `refresh`'s own resolution after a `remove` landed between the reads, *is* written, because by then
`build()` holds an id. A rule by class could not express that, and stating one would have a builder
re-raise the class inside the `try` and lose exactly the race this paragraph exists for.

**Nothing raised before an id or a connection exists writes a row** — instances rather than a closed
set, since the rule is positional. `require`'s two documented refusals land before an id. So does
`RegistryUnavailableError` from `scope.open_store`, before a build begins at all. And so does a
`ZikaronError` from `Store.open` itself — `schema_incompatible` on a store a newer service migrated,
`bad_config` on a missing `meta` key — which `open_store` passes through un-renamed, catching only
`aiosqlite.Error` and `OSError`. There is no corpus whose cost any of these is, and a row keyed by
nothing joins to nothing.

The record of such a child is only that a build was asked for: the spawning verb's `call` row, **which
names no corpus**, and in the race a `remove` row near it in time — and after that `remove` the
registry row is gone, so nothing in `memory.db` says which corpus it was. **For a run by hand the
operator's terminal names it; for a spawned child its build log does, while it lasts** — the
child's `refused: no knowledge base named …` reaches the log `detach.spawn` gave it
(`knowledge-index.md` §8.4), which a `remove` landing after the spawn deletes with the corpus, and
which one landing before it leaves behind under an id nothing in `memory.db` names. Both cases are
ordinary: a run by hand with a typo, and a corpus removed while a build for it was still resolving
its name — the window being *before* the child's `require`, since a `remove` landing after it is the
written case above.

**The absence of the join proves nothing, and that is worth stating before somebody queries it.** A
`refresh` or `add` `call` row at `ok=true` with no `knowledge_build` row carrying its `op_id` is what
**at least these** states look like: a per-corpus refusal that spawned nothing (below), a build still
running since the row is written at the end, a child that died before it held
an id, a row dropped under contention, and **a child killed before its catch ran** — the OOM killer on
an embedding batch, a `SIGKILL` clearing a stuck build, a foreground Ctrl-C. The `call` row holds no
argument and no result, so it cannot say which — it cannot even say the call spawned. **Only the
presence of the join is evidence.**

**Where `IndexerBusyError` is recorded differs by verb.** For **`refresh` and `add` the refusal
is a per-corpus outcome inside a *succeeding* call** — `dispatch_knowledge.knowledge_refresh` reports
it against that corpus so one unbuildable base never denies the others a build — so the `call` row
reads `ok=true`, and the refusal appears in **no event at all**. **`remove` and `unlock` raise it as
the call's own `knowledge_base_busy`** — and on *opposite* readings of the recorded pid: `remove`
refuses when the holder cannot be shown dead, `unlock` when it can be shown alive. Both land as the
same string in `call.error_code`, indistinguishable there.
**The `refresh`/`add` gap is accepted rather than overlooked**: a corpus that is *always* busy is a
real diagnosis and this log will not give it, which is a thing to know before reading a clean `call`
history as a clean build history.

**`spawned_by_op_id` travels in the environment, and every part of that is load-bearing.** Without the
edge nothing joins a build's cost to its requester, since the build mints a label of its own and only
the spawning `call` row knows whether an agent or a person asked. It is **not** on the argv because an
attribution token is not an input that changes what a build does — a person running the indexer by
hand sets none and gets the same build — so the command line is the wrong place for it
(`knowledge-index.md` §8.4). `spawn` passes `env` as a **per-spawn copy, never an assignment into the
service's own environment**: a long-lived service spawning many builds would otherwise attribute every
later one to the first caller, and the row would look complete while being wrong. **The copy omits the variable when no token is
passed**, rather than inheriting one, or a service started from a shell that exported it would
attribute every unattributed build to that value. `ZIKARON_SPAWNED_BY_OP_ID` is declared once in
`detach.py`, which already owns the argv, and read by the indexer's entry point.

**The three fields that describe the work are each ambiguous unless pinned, and each misreads a cost
history in the same direction.** `full` is the flag the build was *asked* for; an identity-forced
rebuild reindexes the whole corpus at `full=false` (`scan.rebuilt_identity`), so **`rebuilt` is a
separate field** and a query grouping cost by `full` alone files those minutes under "incremental".
`files_indexed` is `counters.py`'s reading — *the corpus the scan leaves behind*, explicitly not the
files this scan wrote, so a 0.26 s no-change rescan reports the same count as the full build before
it. Both live on the `ScanResult` that `scan.run` returns only on completion, which is why both are
null on a failed build rather than defaulted. And `duration_ms` spans `build()` **including the model
load**, because that is the elapsed cost somebody actually paid and the load is not a constant across
a cold and a warm cache; a work-only figure is not recoverable from either choice, so the one a person
would recognise wins.

**`files_indexed` also being in the base's own `meta` is not duplication.** `ScanCounters` resets per
scan, so `meta` answers *what does this corpus look like now* while only this log answers *what has
building it cost over time*, which is the question the kind exists for.

**The build decides by version rather than by catching the constraint, and `OpenStore` carries the
version for it.** `open_store` yields an `OpenStore` of project, directory, connection and config
today, and no `meta`; at M33 it gains `schema_version`, from the `meta` `Store.open` validated, so a
build attempts the row only when the store it opened is at 3 or above and writes nothing below that.

**The reason is not that catching hides a defect** — a row write's failure is now reported rather than
raised, so a caught `CHECK` hides no more than the stderr line does. It is that **a store below 3 is
an ordinary state for a direct run, not a failure to print**: a direct build never migrates (D37), so
catching would print *could not record build* on every foreground build against an unmigrated store,
and the version is in hand before the write.

**A payload spill is deliberately silent.** `mcp/spill.py` emits no event and `zikaron/mcp/` imports
no logger *by design*; reporting a spill would mean a new RPC on the one path that exists to keep
that client thin. The silence is affordable because the failure it would report is observable from
the store already: a payload the consolidator cannot be served leaves its group undispositioned, so
the group is re-served until `serve_count` reaches `max_group_serves` and its status becomes
`deferred`. **`consolidation.spill_threshold` is therefore judged by the groups that reach `deferred`
rather than by a spill count.** Anyone tempted to add the event should change this paragraph first,
not quietly break the no-logger property.

### Linked sessions — what makes a cross-client signal computable

> **Harness delta (D34).** The "by construction under kiro" guarantee below holds identically under Claude
> Code, reading `CLAUDE_CODE_SESSION_ID` instead — measured in both hook processes **and the MCP server**
> (`research/claude-code-harness-probe.md` §1) — so the expectation stays ~1.0 and a shortfall keeps its
> one-line diagnosis. **One case is invisible to this instrument and is not to be claimed otherwise:** a
> non-Claude-Code process tree — a kiro session, for instance — launched inside a Claude Code session
> inherits `CLAUDECODE` and a *stale* `CLAUDE_CODE_SESSION_ID`, while the reverse direction is measured
> **safe** (probe §1). Both clients then read the same stale value, they **agree**, coverage reads ~1.0, and that session's events are
> silently attributed to the outer session. Agreement-by-construction is exactly what hides it. The hook's
> payload-versus-environment tripwire in `design/harness.md` is the only evidence available.


Two of D30's six signals join events emitted by **different clients** under one session: a push comes from
`zikaron-hook`, while `remember`/`amend` come from `zikaron-mcp`. That join only works if both clients
resolved the *same* session label. They do, **by construction**: under Claude Code both read the session
variable out of their own environment, and under kiro, whose variable misses the MCP server, the MCP client
reads the label the hook relays through the agent server both share (`architecture.md` §"Both clients resolve
the same label"). The join is not resting on a derivation.

Linkage stays **observable rather than assumed**, because "by construction" is a conditional, and the condition
is exactly what an env-less client breaks:

- A session is **linked** iff at least one event with `client_kind='hook'` and at least one event with
  `client_kind='mcp'` share its `session_id`.
- **Link coverage** = linked sessions ÷ sessions with any `client_kind='hook'` event. It is reported alongside
  the two cross-client signals, every time.
- **The expectation is now ~1.0, and that changes how a low value reads.** Under the old three-rung ladder a
  shortfall meant *a derivation failed or lost a race* — an expected, tolerated, hard-to-diagnose event. Now a
  shortfall means **some client found neither a session variable nor a relayed label** — under kiro, an
  install whose hook command predates the relay's `exec` — so it fell to minting and minted a *different*
  label. That is a one-line diagnosis with a one-line check, and it is the only
  remaining way to be unlinked.
- `label_source` still says which happened — `harness` vs `minted`, derived from the label's prefix rather than
  read from a column — so a `minted`-heavy population is visible immediately. Two rungs, two values; the third
  value (`ancestry`) is gone with the rung.
- **`call` widens what counts as linked, and the widening is the instrument working rather than drifting.**
  Linkage is defined over `client_kind`, not over kind, so a session whose only `mcp` traffic was *refused*
  now qualifies where it previously contributed nothing. That is the right answer to the question this
  signal asks — the two clients did resolve the same label, which is all it measures — but it is a step in
  a reported rate, so **coverage is not comparable across the schema 3 boundary**. `client_kind='indexer'`
  enters neither side: a build shares no session with a hook. **A `label_source` population count is taken
  positively, over `client_kind IN ('hook','mcp')`** — the two clients this diagnosis is about. A build
  mints by construction, and a typed command mints legitimately from any shell no harness spawned, which
  is the ordinary operator case; counting either would read as *the harness variable was absent from some
  client's environment*, the one conclusion this instrument exists to support.
- The two cross-client signals are computed **over linked sessions only**. An unlinked writing session would
  otherwise be counted as a zero-write hook session — inflating exactly the under-writing rate D30 exists to
  measure, and in the direction that would confirm its prior. That is the worst available failure, which is
  why coverage is reported rather than assumed even now that it should be trivially satisfied.
**Why `surface_call` exists as a separate kind from `surface`.** `surface` is one row per *result*, which is
what gives the "surface then amend" signal a per-memory row to key on at all — the rows for one uuid are located
by `idx_event_uuid_at`, then grouped by `(session_id, memory_uuid)` and ordered by `event.id`
(§"D30's six signals, as queries"). But a push that
returned nothing — empty store, or nothing eligible — then emits no row at all, and a session that never
wrote and never surfaced anything would be invisible to the zero-write-session signal. `surface_call` is the
call, `surface` is the results, and the two share an `op_id`.

**Honest limit on the session denominator.** `surface_call` counts *sessions the service saw and answered in
time*, not sessions that existed. A session whose every push failed contributes no `surface_call`, because
the event commits only with a block the service answered: a transport or identity failure never reaches the
service, a push refused `bad_config`, `reindexing` or for contention commits nothing, and **one answered
`deadline_passed` withdraws its rows by design** — the push reached the service, which declined it past the
hook's deadline before any row was written, since nobody read the block. The hook's response to all of
them is identical: one line to its own `hook.log` plus a model-facing relay on stdout, never a read
(`architecture.md` §"Degraded modes"). So the
zero-write rate is conditional on the service having been reachable, **healthy, and answering within the
hook's deadline**. That is a stated limitation, not a fixed one — making the hook write would mean giving it
a writable store handle, which is a worse trade.

**An agent inside a session moves both sides of the session's own row, and that is why it creates no
artifact.** No spawn or prompt hook fires in a subagent session under either harness (`architecture.md`
§"Subagent sessions"). Under Claude Code an instruction push reaches a subagent or an in-process teammate
on a tool call (`design/harness.md` §"Agent teams"), and its `surface_call` carries the **top-level**
label, as an MCP client *inside* a subagent does for every write it makes — so both land on the parent
session's row, where the work was actually requested, and a session's signals count both occasions with no
filter. A tmux teammate is a session of its own: its push and its writes both carry its own label, so it
counts as a session like any other, where before the instruction push it was a writer with no
`surface_call`. The denominator and the numerator therefore move together, which is the property rounds
9–11 kept finding missing elsewhere: the alternative, letting subagent writes carry a label of their own
while their pushes did not, would have manufactured both a zero-write hook session *and* a write with no
session, in the same run. `occasion` slices any signal where the two kinds of push are wanted apart.

`dedup_offered` correlates to its `remember` two ways — the shared `op_id`, and `detail.created_uuid`.
Ordering within one `op_id` is `event.id`, which is monotonic under SQLite's single-writer rule; across
concurrent calls only `at` and `id` order events, and `id` is authoritative because `at` can collide.

**Rejected calls emit events too**, which is not a contradiction of the error table's all-or-nothing rule.
See `architecture.md` §"Errors" — a rejected call performs no **domain** mutation, and may still atomically
commit its audit events and, for a version conflict, the receipt for the record it returned. Without that,
`version_conflict` and `no_receipt` would be unobservable and D26's one-round-trip retry would be
impossible.

### D30's six signals, as queries

Each signal is stated as an explicit numerator and denominator so two implementations report the same number.

| Signal | Numerator | Denominator |
|---|---|---|
| **writes per session; zero-write sessions** | per `session_id`: `count(kind='remember')` and `count(kind='amend')`, reported separately **and** summed | `count(DISTINCT session_id)` over **linked** sessions (§"Linked sessions") — every session the service saw *through both clients*, whether or not it wrote. A linked session with a `surface_call` and no `remember`/`amend` is a zero-write session. Reported **with link coverage**; unlinked sessions are excluded rather than counted as zero-write, because an unlinked writing session would otherwise be miscounted as one. Two limits, both stated: "sessions the service saw" is the population, and only linked ones are countable. |
| **dedup offered → resolved?** | `dedup_offered(op_id=O, memory_uuid=X, detail.created_uuid=N)`, then classify: both bounded by `event.id > offer.id` **and** `event.at ≤ offer.at + signal_horizon_days`, let `A` = such an `amend` on `X` exists and `R` = such a `retire` of `N` with `detail.superseded_by = X` exists. **`A ∧ R` closes early as *fully resolved*** — it cannot be improved on, so waiting adds nothing. **Every other offer stays *pending* until `now >` the deadline**, which is what makes a classification permanent: an amend-only offer must not be published as a failure while an in-deadline `retire` could still complete it. At maturity all four combinations are named, so the states are exhaustive and mutually exclusive: `A ∧ ¬R` = **amended-but-duplicate-left-live**; `¬A ∧ R` = **duplicate-discarded-without-amend** (the agent deferred to the existing memory and threw its own new row away without folding the lesson in — a distinct behaviour, not a degenerate case); `¬A ∧ ¬R` = **ignored**. Five reported numbers: those four plus `pending`, with the rate taken over the four matured classes only (§"`signal_horizon_days`"). The unit is the `dedup_offered` **row** on both sides — one offer, one classification | `count(kind='dedup_offered')`. Single-client (all three kinds come from `mcp`), so linkage does not apply. |
| **amend after surface (does D11 fire?)** | `count(DISTINCT (session_id, memory_uuid))` over the **denominator's** pairs that also have an `amend` row on that uuid in that `session_id` whose `event.id` is strictly greater than the pair's **earliest** `surface` row **and** whose `at` is at or before that surface's `at + signal_horizon_days` — `event.id` order is what "followed by" means, the deadline is what makes the classification permanent, and pairs still inside their deadline with no `amend` are **pending** and excluded from the rate rather than counted as unrepaired | `count(DISTINCT (session_id, memory_uuid))` over `kind='surface'` rows **within linked sessions** — one *opportunity* per (session that was shown the memory, memory shown), in a session whose writes are attributable. Cross-client, so it carries the same coverage caveat. |
| **retire count** | `count(kind='retire')`, split by whether `detail.superseded_by` is null; consolidator retirements are **excluded** here and counted under `merge`/`discard`, because "the agent chose to retire" and "consolidation absorbed a row" are different behaviours | `count(kind='remember')` over the same window, so the ratio reads as retire-per-write. Single-client. |
| **write size distribution** | `detail.token_count` over **all** `remember`, `amend`, and the `target`/`created`/`flipped` rows of `merge`/`promote` — the per-write history. An in-place promotion contributes exactly one row (`role:'flipped'`), per the cardinality rule above | n/a (a distribution, not a rate). `memory.token_count` is only the current size of the current row and answers a different question: store composition now. |
| **version-conflict rate** | `count(DISTINCT op_id)` over `kind='version_conflict'`, and separately over `kind='no_receipt'` — **calls, not rows**, because the denominator counts calls; never summed, because a missing receipt means "wrote without reading" while a conflict means "read something stale" | **observable receipt-gated mutation calls** — the five verbs that name a **pre-existing row at a version**: `amend`, `retire`, `merge`, `promote`, `discard`. `count(DISTINCT op_id)` over `kind IN ('amend','retire','merge','promote','discard')` — the calls that committed — **plus** `count(DISTINCT op_id)` over `version_conflict` **plus** the same over `no_receipt`. **`remember` is excluded by construction, not by oversight**: it creates a row, so it presents no version and holds no receipt, and can never appear in either numerator. The three terms are disjoint, so each rate is a true fraction; not every *attempted* mutation is in it, and not every *mutation* is in it. All three points are stated below. Consolidator writes are in scope, which is what D30 requires. |

Two counting rules that the multi-row kinds make necessary, stated once: a **rate over calls** deduplicates
by `op_id`; a **count of affected rows** does not. Every query above says which it uses — and a rate must use
the **same unit on both sides**. Round 10 caught the version-conflict rate mixing them: `version_conflict` and
`no_receipt` commit **one row per offending uuid**, so a bare `count(kind=…)` numerator over a call-level
denominator let a single three-row conflicting `merge` report 3 / 1 and the "rate" exceed 100%. Both sides are
now calls. The row-level count remains available and is a **different quantity** — contested rows, not a rate —
and rows ÷ conflicted calls reads as "how many rows a conflicting call typically contests".

**A rate over pairs deduplicates by the pair, and round 11 caught the amend-after-surface signal with no unit
at all.** Its numerator was a *condition* — `surface(X)` then `amend(X)` in one session — with no aggregation,
against a denominator of distinct memories, so three readings were all defensible: qualifying `amend` calls,
distinct memories, or distinct session-memory opportunities. They disagree, and the first can exceed 100% — one
memory surfaced and amended in two linked sessions gives 2 over a denominator of 1. The unit is now the
**`(session_id, memory_uuid)` pair** on both sides. That is the unit the question is about: D11's opportunity is
*this session was shown this memory and could repair it*, so the same memory surfaced in two sessions is two
chances, a memory surfaced five times in one session is one, and two amends in one session are one — the signal
asks *whether* the loop fires, not how often. "Followed by" is **`event.id` order**, for the reason already
given above: `at` can collide across concurrent calls while `id` is monotonic under SQLite's single-writer rule.
`idx_event_uuid_at` is still the access path for "rows about this uuid"; the comparison is on `id`.

**Honest limit: this is D11's `amend` arm, not all repair.** A surfaced memory the agent repaired by `retire`
instead — legitimate under D11 and D16 — is counted by the retire signal and not here, so the rate is a floor on
repair rather than a measure of it. D30 names the six signals separately for exactly that reason; the pairing is
left to the reader of both.

**Why each rate is a true fraction.** The three denominator terms are mutually exclusive. A call is rejected at
the **first** rung holding any offender, and the version rung precedes the receipt rung in both ladders
(invariant 9, `architecture.md` §"Validation precedence"), so no call emits both kinds; and a rejected call
commits no mutation, so no call is both committed and rejected. A retry is a separate call with its own
`op_id`, which is the intent: each attempt counts once, and a conflict followed by a successful retry
contributes one to the numerator and two to the denominator.

**Honest limit: the denominator is every observable *receipt-gated* mutation call — not every attempted
mutation, and not every mutation.** Two exclusions, for two different reasons. (a) Only `version_conflict` and
`no_receipt` write an event when a call is rejected (`architecture.md` §"What a rejected
call does and does not change"), so mutation calls rejected as `bounds`, `not_found`, `inactive_row`,
`bad_supersession`, `not_in_group`, `bad_merge_target`, `group_unknown`, `group_complete`, `group_deferred`,
`group_expired`, `store_busy`, `index_failed` or `bad_config` are counted **nowhere** and are invisible to this
signal. So it measures concurrency among calls that got far enough to be audited — which is the population
D26's one-round-trip retry contract is actually about — and it does *not* measure malformed or unauthorized
write attempts. **`call` makes them countable, and it is counted separately from this signal rather than
folded into it** — this denominator stays receipt-gated mutation calls, because widening it would divide
contention by call volume and measure something else.

A one-per-call event was rejected when this signal was specified, on three grounds, and M33 took two of them
as costs rather than obstacles. It does put a store write on the cheapest rejection path — a `bounds` refusal
is decided before any state is read — and that is now the point, since an unrecorded refusal is what made a
session issuing three `remember` calls record one. It does need an exception to invariant 10, which that
invariant now states, because the seam sees a handler only after it has committed. **The third ground stands
as a bias rather than a bar**: a `store_busy` rejection is the one likeliest to lose its row, since a lock
held long enough to refuse the mutation is the one apt to outlast the row's batch too — though the row
waits a whole budget of its own and often lands — so `call` undercounts under contention, and by more for
that code than for any other (§"`call` is an access log").

(b) **`remember` is a committed, observable, logically-mutating call (invariant 2) and is deliberately not in
this denominator**, which round 11 caught the prose promising. It is excluded because it is not *receipt-gated*:
it names no pre-existing row, so neither ladder's version rung nor receipt rung applies to it
(`architecture.md` §"Validation precedence"), and it therefore cannot appear in either numerator. Admitting a
term that is structurally incapable of reaching the numerator would not measure contention better — it would
divide contention by **write volume**, which D30's *first* signal measures on purpose. A prompt change that made
agents write more would then appear to reduce contention while concurrency was unchanged: wrong in the direction
of our own prior, the failure the linked-session caveat already exists to prevent. The estimand is *of the calls
that had to present a version and a receipt, how many held a stale one* — the five verbs, named in full wherever
the population is named.

### Retention: `event` is not pruned

**Nothing in `event` is deleted on a schedule.** Measured: a full `surface_call` row costs **454 bytes**
including both indexes, so at ~1,000 events/day — a heavy single project at ~200 user messages — the table
grows about **200 MB/year** live (166 MB `VACUUM`ed, plus 20–30% for WAL and free pages). A normal project is
under 20 MB/year.
**That figure predates `call` and is a floor, not a current number.** Every dispatched RPC now adds a row: a
five-gist push is seven rows where it was six, a search two where it was one, a fetch of *n* uuids *n*+1 —
and the knowledge verbs, which contributed nothing, now contribute one apiece.
**Re-derived rather than scaled, since the multiplier depends on a project's mix of calls: `call` adds
22.4 MB/year at 463.7 bytes a row and 132 calls a day, which is 18.8% more rows than that log already
holds** — measured on a migrated snapshot of a heavy real project, and a **floor**, since the knowledge
verbs left no `op_id` in it to count. `research/m33-schema-three-and-call-volume.md`; re-derive with
`.venv/bin/python spikes/m33_schema_three_and_call_volume.py`. A derivation from a store's *own* history
instead should **bound itself at the first `call` row** the way the drop-rate query does: rows written
before the migration would otherwise drag the per-day figure toward a regime that no longer exists.
The store is per-directory (D8, D17), gitignored (D19), and **no hot path reads `event`**,
so a large table costs disk and slows only the signal queries in §"D30's six signals, as queries".

Age-pruning was considered and **rejected on two grounds**, the first of which is not about size at all:

1. **It would manufacture the conclusion D30 already expects.** Two of the six signals join across sessions
   (`dedup_offered → amend`, and `surface → amend` on a `(session_id, memory_uuid)` pair). Age-pruning cuts
   those pairs asymmetrically at the boundary, and the specific worst case is that pruning a session's
   `remember` rows while its `surface_call` survives makes that session read as a **zero-write session** —
   inflating the under-writing rate in exactly the direction `~/Memory`'s evidence predisposes us to believe.
   The artifact would be indistinguishable from the finding.
2. **`event.detail` is the input to the open fusion-tuning question**, not disposable diagnostics. The RRF `k`,
   arm-weighting and `fusion_depth` pass (`FINDINGS.md` open question 2 — **this store's**, and still open)
   needs historical distributions of `dense_stop_reason`, `lexical_stop_reason`, `probe_cap_hit` and
   `depth_reached`. Nulling `detail` past a horizon would destroy precisely the evidence that pass requires.
   *This parenthetical read "the largest known quality lever" until 2026-09-18, when the equivalent sweep on
   the knowledge index found no configuration beating the shipped one by more than 0.0069 MRR@10 **on the one
   query family measured valid** — against 48 cells clearing the bar on the pooled metric that sweep had
   preregistered (`research/m25-fusion-sweep.md`). That is a different store and does not refute open question
   2, which is about an embedder upgrade rather than a parameter — but the superlative was stated of fusion
   tuning in general, and the argument here never needed it.*

Not pruning also removes machinery rather than adding it: no schedule, no background job, no invariant to
police it, and `read_receipt` no longer needs an age-pruning exemption — it was only ever special because
age-pruning was assumed. `read_receipt` remains bounded **logically**, by invariant 9: a version bump deletes
every receipt for that uuid except the writer's own.

**The manual escape hatch, if disk ever does matter.** Documented as **SQL, not a tool and not a CLI** — the
same posture as the erasure procedure, since it is rare, operator-driven and dangerous to automate. It deletes
**whole sessions only**: every `event` row whose `session_id` has no activity at or after the cutoff, plus
sessionless rows older than it. Whole sessions are the unit because that is what makes a manual prune
structurally incapable of producing the zero-write artifact above. It names only `event`, so `read_receipt` is
untouched — required, since invariant 9 bounds it logically. Statements and caveats:
`design/write-policy.md` §"Pruning the event log, if it is ever necessary".

### `signal_horizon_days` — why the horizon is not a retention rule

Two signals ask an open-ended question — *was this `dedup_offered` ever followed by an `amend`?* — which has
no closing condition. Without a horizon the **same historical window reports a different rate depending on
when the query is run**, because a late `amend` retroactively resolves an old offer. That is a defect in the
estimand, not in retention, and it exists whether or not a single row is ever deleted.

`signal_horizon_days` (default **30**, range 1–3650) closes it, and the closing rule has to be a **deadline
measured from the earlier event**, not a test applied at query time. An earlier draft said "an unresolved pair
whose earlier event is older than the horizon counts as unresolved", which does not close anything: a day-31
`amend` stops that pair being *still* unresolved and so retroactively changes its classification — the exact
drift the key exists to prevent.

The rule, stated as the queries must implement it. For a joined pair whose earlier event `E` occurred at
`E.at`, define `deadline = E.at + signal_horizon_days`:

| State of `E` | Condition | Counted as |
|---|---|---|
| **resolved** | a qualifying follow-up exists with `event.id > E.id` **and** `event.at ≤ deadline` | resolved, permanently |
| **matured-unresolved** | `now > deadline` and no such follow-up | unresolved, permanently |
| **pending** | `now ≤ deadline` and no such follow-up | **neither** — excluded from the rate |

Three properties follow, and they are the point:

- **A follow-up after the deadline never changes a classification.** `event.at ≤ deadline` is part of the
  numerator condition, not a filter on when the query runs, so a matured pair's answer is fixed for good.
- **Pending pairs are excluded rather than counted as failures**, because counting them as *ignored* would
  make every rate depend on how recently the store was written to — a fresh offer would look like an ignored
  one. Each query therefore reports its matured classes **plus** `pending`, with the rate taken over the matured
  classes only: three numbers for amend-after-surface (amended, not-amended, pending) and **five** for
  dedup, whose four matured outcomes are enumerated in the query table — `A ∧ R` may close early, and
  every other offer stays pending until maturity precisely so no answer is published twice.
- **Both bounds are needed.** `event.id` order is what "followed by" means (`at` collides); `event.at ≤
  deadline` is what makes the classification final. Neither alone suffices.

For the dedup signal, *fully resolved* requires **both** the `amend` on the offered row and the `retire` of the
created duplicate, so **both** must fall inside the deadline; an `amend` inside it and a `retire` after it is
`amended-but-duplicate-left-live`, permanently. Both queries report the horizon alongside the rate so two runs
are comparable, and a run must state the horizon it used — the same numbers under two horizons are two
different estimands.

One honest imprecision. The two signals have different natural timescales: `surface → amend` is D11's repair
loop and normally fires within one session in minutes, while `dedup_offered → amend` can legitimately span
weeks. A single horizon is therefore set by the longer of the two and is generous for the shorter one, which
biases `surface → amend` toward *undercounting* repairs — the conservative direction. Splitting it into two
keys is a one-line change if the measured distributions ever justify it.

## Retrieval eligibility — one predicate, three row states

D25 says supersession **demotes rather than hides**. That is only true if the default query predicate lets
superseded rows through, so the predicate is defined once, here, and every read path uses it as its **base** —
push, pull, dedup, consolidation anchors, and orphan edges. Three of those five then add a filter on top; the
complete list is §"Consumer filters" below, and a path may not add one that is not in it. There are exactly
three row states:

| State | Rows | Default retrieval | `include_retired=true` |
|---|---|---|---|
| **live** | `active = 1` | eligible, no penalty | eligible |
| **superseded** | `active = 0 AND superseded_by IS NOT NULL` | **eligible, demoted** (D25) | eligible, demoted |
| **retired outright** | `active = 0 AND superseded_by IS NULL` | excluded | eligible, demoted |

An outright-retired row is demoted rather than ranked normally even when it was explicitly asked for,
because `include_retired` widens *what may appear*, not *what is currently true* — the agent asked to see
history, not to have it compete on equal terms with the present. **Both demoted states have a named
penalty**: `supersession_penalty` for superseded rows, `retired_penalty` for outright-retired ones, both
defaulting to 0.5. They are separate **config keys** with equal defaults, and the reason is honesty rather than
symmetry: nothing measured distinguishes the two cases, so they start equal and can diverge once something
does. The two states are mutually exclusive (`superseded_by` is either NULL or not), so the penalties can
never compound.

```sql
-- ELIGIBLE(include_retired):
--   include_retired = 0:  active = 1 OR superseded_by IS NOT NULL
--   include_retired = 1:  (all rows)
```

Two consequences worth stating because the old `active = 1` filter got them both wrong:

- **The push path needs no new argument.** Superseded rows are eligible by default, so they can reach the
  injected five, which is what D25's measurement requires. `include_retired` widens the predicate only to
  rows nobody replaced — the deliberate archaeology case — and stays on `search` alone.
- **"Retired" and "superseded" are not the same exclusion.** Invariant 5 already forbids assuming
  `active=0 ⇒ superseded_by NOT NULL`; this predicate is where that stops being advice.

The demotion itself — the two penalties, and the rule that a replacement always outranks the record it
replaced — is specified in `design/retrieval.md` §"Supersession: eligible, demoted, and labelled", because it
is a ranking rule rather than a storage rule.

### Consumer filters — the base predicate, plus exactly one named filter per read path
An earlier draft claimed the predicate had **one** documented narrowing. That was wrong, and it was wrong in
the dangerous direction: two consumers were being handed rows they could not legally act on. Dedup offered
inactive rows whose stated resolution (`amend`) rejects inactive rows, and orphan adjacency let superseded
journal rows consume top-K ranks even though group members are by definition *unconsolidated* journal rows.

So the contract is: **`ELIGIBLE` is the base for every read path, and each path adds at most one filter,
named here and nowhere else.** A filter that is not in this table does not exist.

| Consumer | Filter on top of `ELIGIBLE` | Why this filter |
|---|---|---|
| push (`surface`) | none | D25: superseded rows must be able to reach the injected five |
| pull (`search`) | none; `include_retired` widens the base | deliberate archaeology is the agent's call |
| `fetch` | not a predicate path at all — lookup by uuid, any state | a uuid is a handle; refusing to resolve it would strand an agent holding a `superseded_by` |
| **dedup candidates (D15)** | **`active = 1`**, and exclude the row just created | the offered resolution is "`amend` the older row", and `amend` rejects `active=0` (`−32003 inactive_row`). Handing back a row the agent is forbidden to amend is an offer it cannot take. A superseded row's replacement is active and will surface in its place if it is genuinely close |
| **consolidation anchor + candidates** | **`tier='long_term' AND active = 1`** | every long-term row shown is a row `merge` may be asked to *rewrite*, and rewriting a historical row is incoherent — `superseded_by` is immutable once set (invariant 6), so a retired row given fresh prose is neither current nor historical |
| **orphan adjacency (D29 step 2)** | **`tier='journal' AND active = 1`**, and exclude the querying row itself | this is exactly the definition of an unconsolidated journal row, i.e. of a group *member*. A superseded journal row cannot become a member, so letting it hold a top-`mutual_k` rank displaces a row that could |

Each filter is restated at its own site — `design/consolidation.md` steps 1 and 2,
`design/architecture.md` `zikaron_memory_remember` — because an undocumented divergence between read paths is
exactly the defect a shared predicate exists to prevent, and because the round-1 review found precisely that
defect. Note what the three filters have in common: each one is the *legality* condition of the action the
rows are being retrieved *for*. Retrieval for reading has no filter; retrieval for mutation is filtered to
what may be mutated.

## Bounds

Enforced at the tool/RPC boundary, so a rejection is an immediate, actionable error rather than silent
truncation. `design/architecture.md` §"Errors" carries the codes.

| Bound | Value | Why |
|---|---|---|
| `gist` | ≤ **64 tokens** (`gist_max_tokens`), non-empty | D13 wants triage-length prose, and `indexing.md`'s preflight must fit gist + separator + content + special tokens under the embedder's 512. Over-budget **rejects**; the agent still holds the text and can shorten it in the same turn. |
| `gist.characters` | ≤ **1024** code units, a fixed constant | Tokens bound neither characters nor bytes — the deployed WordPiece tokenizer maps an unbroken 4,000-character run to a single `[UNK]` — so the token bound above cannot make the injected block's size provable, and without a second bound the block can overrun any harness's injection budget. `harness.md` §"Injection budgets" carries the derivation; the number is chosen so a five-row block is **6,097 units, 61%** of Claude Code's 10,000. Under kiro's 3,000 the block can overrun the cut, and that section says when. *The figure is framing plus five gists, so any edit to the preamble moves it — which is why `tests/test_install_limits.py` recomputes it from `block.render` rather than trusting this sentence.* **The unit is UTF-16 code units, not code points**, matching the injection budget's own conservative count — the two halves of one argument must measure the same thing, or five astral-heavy gists satisfy the bound and overrun the budget it exists to prove. **Fixed, not configurable**: an output cap cannot be proven against a limit an operator can raise. **The trade it makes, stated because it is observable**: measured at 3.89–6.55 characters per token across prose styles, this binds above ~156 tokens of plain English, so it is *not* reachable at the default `gist_max_tokens` of 64 (worst case 363 characters) but *is* the binding constraint in the top of that key's 8–256 range. Admitting prose at the 256-token ceiling would need ≥1584, putting the five-row block at 89% of Claude Code's budget — a loud rejection naming the character count is the better failure than a block that fits by luck. |
| `content` | non-empty, **no upper limit** | D4 stores content untruncated. Length is handled by chunking, never by refusal. |
| `limit` on `search`/`surface` | 1–50, default 5 | The **output** budget: how many memories come back. It does *not* set retrieval depth. |
| `uuids` on `fetch` | 1–50 per call | The **bound** is all-or-nothing — a call naming 0 or >50 uuids is rejected whole and returns nothing. The **contents** are not: a well-formed call answers partially, returning every known record and reporting unknown uuids in `missing`, because a dead handle is something the agent needs told rather than a reason to fail the batch (`architecture.md` §`zikaron_memory_fetch`). All-or-nothing in the error table means *mutating* batches. |
| `paths` on `knowledge_remind` | 1–50 absolute paths per call | The `uuids` figure, since nothing about a search sets a number of its own. Never empty, because a search with no path covered its working directory and a command that runs no search asks nothing; the hook sends the first 50 of a longer list, so a `bounds` refusal is unreachable from what it builds (`code-knowledge.md` §6). |
| `regenerate` on `knowledge_add` | 1–500 code points, not all whitespace | Every `add` and `refresh` answer for the corpus repeats it, `refresh(None)`'s included. A parameter's bound and not the store's: a stored value is read as it is, so a corpus written under another bound still opens (`knowledge-index.md` §3.2, §8.4). |
| `absorb` on consolidator verbs | 1 row minimum, ≤ the group's member count | An empty list cannot complete a group, and a verb may never touch a row outside the group it was handed. |
| FTS5 query terms | ≤ `fts_query_max_terms` (**64**) quoted terms, deduplicated, longest-first | Bounds worst-case lexical cost on a pathological prompt or a long memory. A "term" is one maximal run of Unicode alphanumerics, quoted as an FTS5 string literal and handed to FTS5's **own** tokenizer — see `retrieval.md` §"Query construction". The tie-break for "longest-first" is `(−length, first occurrence)`, so the cap is deterministic |
| Internal lexical query | the querying memory's `gist + content`, through the same constructor and the same 64-term cap | An internal query (dedup, anchor, orphan edge) has no user text; its lexical side is the memory itself. The cap keeps the longest tokens, which for technical prose is where the identifiers are — `retrieval.md` §"Two kinds of query" |
| Dense query tokens | ≤ `512 − specials − prefix` under the deployed tokenizer | The query side of `indexing.md`'s preflight. Over-budget queries are head-truncated and the truncation is **recorded**, never silent — `retrieval.md` §"Query construction". |

## Invariants the code must hold

1. **`memory_vec.rowid == memory_chunk.chunk_id`.** The only link between a vector and its memory.
2. **Every logical mutation is exactly one SQLite transaction**, covering: the `memory` row(s), the
   `version` bump, explicit `memory_fts` maintenance, `memory_chunk` + `memory_vec` maintenance, any
   `read_receipt` change, and its `event` rows. This holds for `remember`, `amend`, `retire`, `merge`,
   `promote` (both forms) and `discard` — not just `amend`. A service killed mid-write must leave either
   the old state or the new one, never prose with a stale dense index. **Deletion order inside the
   transaction is vectors first, then chunks**: `memory_vec` is a virtual table with no foreign key, so
   deleting chunks first would orphan vectors if the statement sequence were interrupted.
3. **Reindex is build-and-swap or unavailable.** A full reindex (D20's forced case) either builds into
   shadow tables and swaps in one transaction, or marks the store `reindexing` in `meta` and fails reads
   with a defined error until it completes. A `vec0` dimension change **requires** the second form, since
   `vec0` tables cannot be altered — the table is dropped and recreated, and no read may see the gap.

   **"No read" has no exception to state, because the hook is never a reader.** An earlier draft had the
   degraded hook path read the store directly on any RPC failure, which put a second, unsupervised reader
   outside this invariant's own enforcement — the service could correctly refuse a read with `−32022
   reindexing` while the one path that bypasses the service read straight through the window this invariant
   declares unavailable. The hook no longer reads the store under any circumstance, on any failure, so this
   invariant's "no read may see the gap" is enforced entirely at the one place reads happen: the service
   itself. Full mechanism: `architecture.md` §"Degraded modes".
4. **Retire never deletes** (D16): `active=0` only. FTS5 and `vec0` rows stay, which is what keeps
   superseded rows retrievable under the eligibility predicate above and keeps outright-retired rows
   recoverable.
5. **Retire vs. superseded are distinct.** Retired-with-no-replacement is `active=0, superseded_by IS NULL`.
   Superseded is `active=0, superseded_by = <uuid>`. No query may assume `active=0 ⇒ superseded_by NOT NULL`
   — that exact assumption was a review BLOCKER in `~/Memory`.
6. **The supersession graph is a rooted converging forest, checked on write.** Precisely: **out-degree ≤ 1,
   in-degree unbounded, acyclic.** Each connected component is an in-tree whose root is the one row with
   `superseded_by IS NULL`, and whose other nodes are everything it replaced, transitively. A **chain** is only
   the special case where every in-degree happens to be 1. Convergence is deliberate and common:
   `zikaron_memory_merge` absorbing rows `A` and `B` into `C` writes `A→C` *and* `B→C`, so two rows share one
   replacement. Calling this "a forest of chains" was wrong, and it is what produced the impossible ranking
   rule the corpus review caught — see `retrieval.md` §"Supersession". Table CHECKs cover no-self-edge and
   `superseded_by IS NOT NULL ⇒ active = 0`.

   **A root is live or terminal, and both are legal.** A `active=1` root is the current record. A root that is
   `active=0 AND superseded_by IS NULL` is a **terminal component**: the whole lineage has been declared no
   longer true with nothing replacing it. That state is reachable by an ordinary legal write — `A→B` exists and
   the agent then calls `zikaron_memory_retire(B)` with no replacement — so the schema must define it rather than
   forbid it. Forbidding it was considered and **rejected**: it would force an agent to either leave a
   known-false row active or invent a replacement it does not have, and "this whole lineage is dead" is a
   thing tribal knowledge genuinely needs to be able to say. Invariant 7 defines what retrieval and `fetch`
   do with it.

   **Write-time preconditions, not preserved properties.** The three rules below are checked in the same
   transaction as the edge write. Two of them are permanent (a self-edge and a cycle can never appear later);
   the target-state rule is **a precondition only**, and the distinction is now explicit because conflating
   the two is what round 3 caught:
   - **Target exists and is not, *at the moment the edge is created*, retired-outright.** A replacement may be
     live, or may itself be superseded (that is how `A→B→C` arises); it may not already be
     `active=0 AND superseded_by IS NULL`. The reason is about the claim being made, not about the end state:
     `retire(A, superseded_by=B)` asserts "B replaces A", and if B is already known to be untrue that
     assertion is false at the instant it is made. B becoming untrue *later* is new information rather than a
     false claim, so the same shape is legal when it arises that way. Nothing re-checks this rule afterwards,
     and nothing should.
   - **No cycles**, permanently. Before writing `A→B`, walk `B`'s chain; if it reaches `A`, reject. The walk is
     capped at `supersession_max_depth` (default 32) and a walk that hits the cap is itself an error, so a
     corrupt store cannot hang a query. Acyclicity is preserved by every later write, because edges are
     immutable and each new edge is checked against the graph as it then stands.
   - **One outbound edge, immutable once set.** `superseded_by` is written once, by the `retire`/`merge` that
     creates it. Re-pointing it is not a supported operation; a correction of a correction adds a link to the
     chain instead. This is what makes the acyclicity check sufficient rather than merely hopeful.
   - **Any tier may supersede any tier.** A journal row can supersede a long-term record and vice versa —
     consolidation does exactly this.

   Acceptance tests: `A→B→C` traversal; two concurrent attempts to close a cycle; and **`A→B` followed by an
   outright `retire(B)`**, which must succeed and produce a terminal component rather than an error or a
   corrupted graph.
7. **Supersession semantics: immediate edge for storage, resolved root for display.** `superseded_by` is
   always the *immediate* replacement. Retrieval demotes on the immediate edge and does not chase the graph
   for ranking. `fetch` additionally returns **`superseded_by_latest`** — the component root, reached by
   walking `superseded_by` to a row with `superseded_by IS NULL`, capped as above — **and
   `superseded_by_latest_state`**, that root's own state (`live` | `retired`). The state field is not
   decoration: under the terminal-component case above, the root a chain resolves to may itself be retired
   outright, and an agent told only "replaced by `5d81…`" would fetch a row that is also no longer true. The
   walk is unambiguous because out-degree is ≤ 1, which is the property that makes "latest" well defined even
   though in-degree is not bounded. So an agent handed `A` in an `A→B→C` chain is told about `C` rather than
   being made to fetch twice, and two rows absorbed into one record both resolve to that record.

   **Eligibility deliberately does not consult the root's state**, and the cost is stated rather than hidden:
   a superseded row whose lineage ends in a terminal root is still eligible-and-demoted by default, so a dead
   lineage can still surface. Resolving root state per candidate would mean a graph walk per row in the fused
   pool, against invariant 7's own "does not chase the graph for ranking" rule and against the latency budget
   D22 sets. The chosen trade is: cheap ranking on the immediate edge, full truth on `fetch`.

   Demotion is by state, **not** by graph depth: a twice-superseded row is demoted exactly as much as a
   once-superseded one, because nothing measured says depth predicts harm.
8. **Version is monotonic and bumped on every mutation** (D26), including a `tier` flip and a
   `superseded_by` write, since both are writes another actor could race.
9. **A write requires a read receipt for every row it mutates** (D26, and see D26's corrected rationale in
   `overview.md`). `amend`, `retire`, `merge`, `promote` and `discard` each require a
   `read_receipt(session_id, client_kind, uuid, version)` matching the version they present, for **every**
   affected uuid.
   Receipts are minted by `fetch`, by `next_group` (which delivers full content), by a conflict payload
   (which returns the current full record — this is what keeps D26's "re-decide in one round trip" promise
   true), and by a successful write (`own_write`: the caller authored that exact prose). On a version bump
   of uuid `U`, every receipt for `U` is deleted except the one minted for the writer at the new version —
   which bounds the table and makes a stale receipt unusable rather than merely wrong.
   **Minting is idempotent**: it is an upsert on `(session_id, client_kind, memory_uuid, version)` that refreshes `at` and
   `source`. Required, not cosmetic — a re-served consolidation group delivers the same rows at the same
   versions to the same session, and a plain insert would violate the primary key.
   **The receipt is scoped to `(session, client kind)`, never to a process**, and the `client_kind` half of
   that was added on 2026-08-01 to close a hole the shared label opened. Every client of one kiro session now
   shares one `session_id` — a subagent's MCP client takes the *parent* session's label
   (`architecture.md` §"What the shared label affects") — so on the old `(session_id, …)` key a receipt minted
   by `next_group`'s serve would have satisfied this invariant for the **primary agent** on that row, letting it
   amend a memory it never fetched. Lost-update protection never depended on the receipt (the version must
   still match), but D6's read-before-amend would have decayed from *this agent read it* to *some client of
   this session did*. With `client_kind` in the key it does not: the consolidator mints and spends
   `kind='consolidator'` receipts, `fetch` and `amend` both run as `kind='mcp'`, so each verb still consumes
   only receipts its own class of client earned. **Process-level scoping remains deliberately absent** — two
   MCP clients of one session do share receipts, which is the same latitude the design has always granted a
   session and is why the scope is named here rather than left to be inferred.
   **The version check runs before the receipt check.** That ordering is load-bearing, not incidental: the
   two rules interlock, because a version bump revokes receipts, so checking receipts first would turn every
   ordinary lost-update race into `no_read_receipt` and destroy the one-round-trip retry the same invariant
   promises.
   **For the four consolidator verbs, group authorization runs before *all* of that.** A conflict payload
   returns a full record and mints a receipt, so if version came first a consolidator could name any uuid it
   liked with a deliberately wrong version and be handed that row's prose — turning `merge` into the `fetch`
   D32 withheld on purpose. Authorization against `consolidation_group_member` and
   `consolidation_group_candidate` therefore precedes existence, version and receipt, and its error payloads
   name uuids only, never state or prose. The full precedence ladder for every mutating verb, primary and
   consolidator, is `architecture.md` §"Validation precedence".
10. **Events commit with their mutation** (see §"The `event` log, per kind"). No **semantic** event outside
    the transaction it describes, where that transaction is a mutation: the invariant binds a mutation's
    events, and a read mutates nothing, so the `surface_call`, `surface` and `search` rows that record a
    read are built from its transaction's results and committed by the event writer after it, before the
    read answers (`retrieval.md` §"One read is one transaction"). A **rejected** call commits no domain
    mutation but does commit its audit events and, for a version conflict, the receipt for the record it
    returned — enumerated in `architecture.md` §"Errors".
    **`call` is exempt, and `knowledge_build` falls outside rather than violating.** The access log is
    written at the seam, which sees a handler only after it has committed or rolled back, so a `call` row
    is posted afterwards and commits in a later batch of the event writer's; where it and a semantic kind
    disagree, the semantic kind is the authority. A build describes no `memory.db` mutation to share a
    transaction with — it writes its corpus's own database, which this log does not describe. Neither
    exemption weakens the invariant's purpose, which is that no signal may observe a write that did not
    commit: both kinds are counted **per call or per build**, never joined to a memory, and
    `names_memory` is false for each.
11. **`embed_model` / `embed_dim` are checked against `meta` on open.** A mismatch means a full reindex, not
    a best-effort continue — D20 established that same-dimension model swaps corrupt `vec0` silently with no
    schema protection.
12. **Every active memory has at least one chunk.** Enforced by the non-empty `content` CHECK plus
    `indexing.md`'s preflight. A memory with zero vectors would be invisible to the dense arm while looking
    perfectly healthy.
13. **FTS5 is unchunked; `vec0` is chunked.** Easy to break by reflex; D28 explains why the asymmetry is
    correct (BM25 already length-normalizes).
14. **`uuid` is the only handle ever exposed *to the primary agent*.** `rowid`, `chunk_id` and `event.id`
    are internal to every client. `group_id` and `run_id` are exposed to the **consolidator** only, and
    naming `run_id` internal here without that carve-out contradicted `architecture.md`
    §`zikaron_memory_next_group`, whose payload has stated `{group_id, run_id, …}` since the lifecycle was written.
    The carve-out is safe because neither id is a *handle*: `group_id` is the only one any verb accepts, and
    **no verb accepts `run_id` at all** — it is a correlation id, so that ~~a consolidator's own log line, and~~
    the `merge`/`promote`/`discard`/`group_served`/`consolidate_run` events it caused can be joined to the
    run that produced them. **The `event` join is the whole of it**: no Zikaron log line carries a
    `run_id`, `service/log.py` having four writers and none of them concerning a run, and neither
    `core/consolidation/` nor `mcp/consolidator.py` imports a logger at all.
    It reaches no row of `memory` and authorizes nothing.
15. **One *effectively-active* consolidation run per store at a time** — `status='active' AND
    expires_at ≥ now`. A stored `'active'` row past its lease constrains nobody, including its owner
    (invariant 17). Enforced by that predicate rather than by `status` alone; the lifecycle, including
    same-owner lease recovery and crash takeover, is in `architecture.md` §"Consolidation lifecycle".
16. **A group completes only when every member is dispositioned — and a group whose members are all
    dispositioned is never left open.** `consolidation_group.status='complete'` requires zero rows in
    `consolidation_group_member` with `disposition IS NULL` for that group. `'vacated'` counts as
    dispositioned — the row left the journal by another path, so the group has nothing left to decide about it.

    The converse is the half an earlier draft omitted, and omitting it left a group permanently uncloseable.
    Stated as a closure property that holds **at every transaction boundary**:

    > **No committed group is `pending` or `served` with zero undispositioned members.**

    Two producers can reach zero, so completion has two producers rather than one: the **write verb** that
    dispositions the last member, and the **serve transaction**, when serve-time vacating dispositions the last
    one (`architecture.md` §"What serving re-validates"). Before the closure rule, a group all of whose members
    vacated at serve — or whose last surviving member vacated on a re-serve — left zero undispositioned rows
    with no write verb having run: no transition applied, so the group stayed `served`, was re-served empty
    until `serve_count` hit `max_group_serves`, and became `deferred`. That contradicted this invariant's own
    completion condition, burned the re-serve budget on an empty group, and delayed `{done: true}`. Invariant
    17 carries the transitions.

17. **The group and run state machines are closed, and every transition has exactly one named cause.**
    "One producer per transition" was the earlier phrasing and it was too strong: `→ complete` has two causes.
    The contract is that the enumeration below is **exhaustive** and each row names its cause, so no
    implementation invents a transition and no reachable state is left without an exit.

    **Group:**

    | From → to | Cause | Notes |
    |---|---|---|
    | `pending → served` | a `next_group` that delivers it | **sets `serve_count = 1`.** The counter counts *deliveries*, and the first delivery is one — see the counting rule below |
    | `pending → complete` | the **serve transaction**, when serve-time vacating dispositions *every* member | the group is never delivered and never counts as served: re-validation runs *before* the serve is committed, so `serve_count` stays 0 and no `group_served` event is emitted. `next_group` continues to the next group rather than returning an empty one |
    | `served → served` | a re-serve, incrementing `serve_count` | |
    | `served → complete` | (a) the write verb that dispositions the last member, **or** (b) the serve transaction, when re-serve-time vacating dispositions the last remaining member | both in the same transaction as the disposition, per invariant 16. In case (b) `serve_count` is **not** incremented, for the same reason as `pending → complete` |
    | `served → deferred` | a `next_group` whose re-validation left ≥1 undispositioned member **and** which finds `serve_count` already **equal to** `max_group_serves` | the two tests are ordered: completion beats deferral, so a group whose last member just vacated closes `complete` even at the cap rather than being deferred with nothing left to do (`architecture.md` §"Serving") |

    **The counted quantity is fixed here, because two readings were reachable and they differ in observable
    behaviour.** `serve_count` is **the number of times this group's prose was delivered in this run,
    including the first delivery** — not the number of re-serves. So at the default `max_group_serves = 3` a
    group is delivered at most **three** times per run: the first delivery sets 1, two re-serves take it to 3,
    and the next `next_group` that reaches it defers it. The alternative reading — initial delivery leaves 0,
    each re-serve increments, defer at 3 — would allow **four** deliveries from the same configuration, which
    is why the column comment, the `meta` note, the parameter's description in `consolidation.md`, the
    `group_served` payload and this table all had to be made to say one thing. A delivery that does not happen
    does not count: both `→ complete`-by-vacating rows leave the counter alone because nothing was delivered.

    No other transition exists; in particular a group never returns to `pending`, and `deferred` is terminal
    for the run. `deferred` groups leave their members undispositioned, so the next run plans them again and
    D29's never-lose guard is untouched.

    **Run:**

    | From → to | Cause |
    |---|---|
    | — → `active` | `plan_groups` |
    | `active → complete` | whichever transaction first observes that no group of the run is `pending` or `served` — either the write verb that completed the last group, or the `next_group` that finds nothing servable left |
    | `active → expired` | `plan_groups`, closing a pre-existing `active` run whose `expires_at < now` |
    | `active → abandoned` | `plan_groups`, closing a pre-existing `active` run whose lease has **not** passed, called by that run's **own** `(session_id, pid)` owner |
    | `active → taken_over` | `plan_groups`, closing a pre-existing `active` run whose lease has **not** passed, called by a **different** owner |

    `expired`, `abandoned` and `taken_over` are therefore the *same* producer discriminated by two tests, which
    removes an earlier ambiguity: `plan_groups` closes any `active` run, the lease decides whether the status is
    `expired`, and ownership decides which of the other two it is. The third value exists because a takeover is
    a **supported operation** rather than a fault (`architecture.md` §"Consolidation lifecycle": no evidence
    inside the store distinguishes a dead consolidator from a slow one, so a human reinvoking the consolidation
    skill, or the skill's loop acting on the holder's own final report, is the evidence), and folding it into
    `abandoned` would make the two indistinguishable in the one case that matters — a user retrying in one kiro
    session produces the same `session_id` and only a different pid. Under kiro the skill's loop produces it
    too, and discards nothing, so `taken_over` says a run was displaced, not that work was lost.

    **How a model relates to this transition, stated precisely, because the loose version is wrong.** A human
    invoking the skill, or the skill's loop spawning the next consolidator, supplies a fresh consolidator
    client, and that client — not the model — calls explicit `plan_groups` when the model first requests a
    serve, at most once successfully per process. So a model confined to the configured tool surface cannot
    *request* this transition: `plan_groups` is in neither tool set, and `next_group`, which is in one,
    refuses a foreign unexpired run with `{busy: true}`. It can
    nonetheless *reach* the transition indirectly, since asking for a serve is what causes the client's own
    call. Saying "no model can reach this transition" would therefore be false — what holds is that none can
    ask for it.
    Every transition is written as a guarded update (`... WHERE status='active'`) so it is idempotent under a
    retry.

    **Expiry is a derived condition on the read side and a stored status only at plan time**, and that split
    is load-bearing rather than tidy-minded. An earlier draft had "any call that finds its own lease passed"
    also perform the transition, which contradicted the rule that a **rejected** call writes nothing but its
    audit events (`architecture.md` §"What a rejected call does and does not change") — a `group_expired`
    rejection would have had to mutate `consolidation_run.status`. So: every reader treats
    `status='active' AND expires_at < now` as **effectively expired**; the stored status catches up when some
    session next calls `plan_groups`. The observable consequence is that a store can hold an `active` row whose
    lease has passed. That is not drift: it is a lazily-collected tombstone, every reader already computes the
    same answer from `expires_at`, and the alternative was a write on a rejection path.

    **An effectively-expired run is treated as absent by `next_group`, for every caller including its owner.**
    This is the second half of the derived-expiry rule and leaving it out stranded the owner. Because
    `next_group` replans only when the caller has no active run, an owner whose own lease lapsed would find its
    own run, be served a group from it, and be rejected `group_expired` — forever, since `plan_groups` is a
    service RPC and **not** one of D32's four consolidator tools, so the owner had no reachable way to replan.
    The rule is therefore uniform: `next_group` looks for a run that is `active` **and** unexpired; finding
    none — no run at all, or only a lapsed `active` row, whoever owns it — it calls `plan_groups` implicitly,
    which closes the lapsed row `expired` and creates a fresh run owned by the caller. Only an `active` **and
    unexpired** run belonging to a **different `(session_id, pid)` owner** yields
    `{busy: true, holder_session, holder_pid, expires_at}`. The **pair, never the session alone**: since
    2026-08-01 every client of one kiro session shares a `session_id` and two consolidators of that session
    also share `client_kind='consolidator'`, so a session-only predicate here would silently reintroduce the
    session-only implementation that `architecture.md`'s lifecycle, validation ladder, error table and RPC
    surface all reject. Crash recovery and same-owner
    lease recovery are then one code path, and neither needs an operator. Lifecycle detail:
    `architecture.md` §"Consolidation lifecycle".
18. **`session_id` is never NULL for a live request** — meaning the **normalized** envelope, the one every
    method, `event` write and receipt mint sees. A client may send `session_id: null` in the bootstrap form; the
    service mints `zk-<uuid4>` and normalizes the envelope to it before rung 1 of either validation ladder
    (`architecture.md` §"The request envelope" and §"Validation precedence"). So `read_receipt.session_id` can
    be `NOT NULL` and `fetch` can keep its unconditional promise to mint a receipt. One method carries **no
    envelope at all** and so falls outside this rather than violating it: `health()`, the unlabelled primitive
    (`architecture.md` §"Service RPC surface"); it emits no event and mints no receipt. The bootstrap null
    is a **wire state, never a stored one** — no table and no event can hold it. The `memory.session_id`
    and `event.session_id` columns stay nullable only to leave room for a future import that genuinely has
    no session; nothing in v0 writes NULL there.
    **The indexer has no envelope either, and mints rather than omits.** A build is a spawned process
    reaching the store directly, not a request, so nothing normalizes an envelope for it; it mints its own
    `zk-` label and `op_id` before writing `knowledge_build`. That is what keeps the sentence above true —
    a NULL would be the first stored one — and it holds the `op_id` rule every RPC follows: one unit of
    work, one `op_id`, here one build.
19. **Shard identity is persisted, complete, and consistent within a subgroup.** The shards of one cohesive
    subgroup are the rows of a run sharing an `order_key`, and for any such set:

    > every row has the same `shard_count = N`; the multiset of `shard_index` values is exactly
    > `{1, …, N}`; and `N` equals the number of rows in the set.

    `order_key` identifies the subgroup because it is the pre-shard subgroup's `earliest_created_at|min_uuid`
    and cohesive subgroups are disjoint member sets, so two subgroups in one run cannot share a minimum uuid.
    The per-row `CHECK`s catch a malformed row; this invariant is the set-level condition the planner must
    hold, and it is what makes `shard: {index, of}` reconstructible from state alone after a restart. The
    count is asserted rather than *used* as the source of `of` — a `deferred` or `complete` sibling still
    counts, so the two must agree; if they ever disagree the planner is at fault, and the persisted
    `shard_count` is the value served.

    Group status is deliberately **not** part of this: shards are dispositioned independently, so one shard
    may be `complete` while its siblings are `pending`.

20. **Arm termination is self-evidencing: the reason is derivable from the recorded depth.** On every `search`
    and `surface_call` event, for each arm `A ∈ {dense, lexical}`, `A_depth_reached` is NULL iff
    `A_stop_reason` is NULL, and when both are non-NULL:

    > `0 ≤ A_depth_reached ≤ fusion_depth + 1`; and
    > `A_stop_reason = 'depth_reached'` **iff** `A_depth_reached = fusion_depth + 1`; and
    > `A_stop_reason ∈ {'index_exhausted', 'probe_cap_hit'}` **iff** `A_depth_reached ≤ fusion_depth`; and
    > `lexical_stop_reason ≠ 'probe_cap_hit'`.

    This is what the probe target of `fusion_depth + 1` buys (`retrieval.md` §"The dense arm's overfetch loop,
    and the three ways it can stop"): no event can claim a cut it did not make, and an analysis reading the log
    never has to trust the writer's classification against the count printed beside it. The **only** distinction
    the depth cannot settle is `index_exhausted` versus `probe_cap_hit` — both carry `depth_reached ≤
    fusion_depth` and differ on probe coverage, which is not an event field. That is deliberate: coverage is a
    property of a transaction that has ended, so the arm records the conclusion it drew rather than the
    evidence, and the two values exist precisely because that conclusion is not recoverable later. The
    `fusion_depth` the comparison is against is on the same event row, so the check holds across a **config**
    change.

21. *(withdrawn 2026-08-01.)* This was **label provenance is recorded where it is resolved, and every use agrees
    with that record** — a join between `event.label_source` and a `session_client` row. Both sides are gone:
    the measurement that collapsed the label ladder to two rungs made `label_source` a **pure function of
    `session_id`** (`^zk-` ⇒ `minted`, else `harness`), so there is nothing to record and nothing for two copies
    to disagree about. The number is retired rather than reused, so that every `invariant N` reference written
    across the corpus during the design review keeps pointing at what it pointed at. **v0 holds invariants 1–20.**
    Rationale: `architecture.md` §"`label_source` is derived, not stored".

## File permissions
The store is durable, unencrypted, plain-text knowledge about a project. `.zikaron/` is mode **0700** and
`memory.db`, its `-wal` and `-shm`, **every `knowledge/<uuid4>.db` and its `-wal`/`-shm`** (the
`knowledge/` directory itself 0700), each corpus's build log `knowledge/<uuid4>.log`, and each of
`service.log`, `warmup.log` and `hook.log` are mode **0600**, created with an explicit umask or mode
rather than inherited. `design/architecture.md` §"Filesystem security" carries
the full rule, including the socket and the `/tmp` fallback, because those live outside the store directory.

**Erasing a row is not a `DELETE FROM memory`.** `memory_fts` is an external-content FTS5 table, so deleting
the content row leaves its terms searchable; `memory_vec` has no foreign key, so deleting chunks first
orphans vectors; and `memory.superseded_by`, `consolidation_group.anchor_uuid` and
`consolidation_group_member`/`_candidate` hold **four** `ON DELETE RESTRICT` references that will
refuse the delete outright. There is no agent-facing hard delete by design (D16), but an operator who must
erase a leaked secret needs the exact transaction — it is in `design/write-policy.md` §"Inspection,
deletion", together with the WAL/log residue that survives it.

## Deliberately absent

- `commit_sha`, `file_paths`, `originating_command`, `cwd` — rejected in D27, with reasons.
- A `tokens` column and a custom `tokenchars` tokenizer — rejected in D24 by its own factorial ablation.
- `surface_count` / `last_surface_seq` / `cooldown_seq` / `surface_weight` — `~/Memory`'s
  recurrence-triggered online revision. Not ported: it costs an extra LLM call per firing, which D2
  forbids on the hot path, and its trigger is salience rather than wrongness. The `event` log records
  surfaces, so this stays reconstructible if we ever want it.
- Power-law recency as a ranking multiplier — rejected in the D27 discussion. Age does not predict truth
  for tribal knowledge the way it does for episodic memory. Recency survives only as a journal-local
  tiebreak.
- A **`session_client` table** and an **`event.label_source` column** — both existed from round 7 to
  2026-08-01, and both are deleted rather than deferred. They were the durable record of *which rung of the
  label ladder* produced a session label, needed only because a `/proc`-ancestry rung produced labels
  byte-identical to harness-supplied ones. Measurement removed that rung (`architecture.md` §"Both clients
  resolve the same label"), leaving two rungs the reserved `zk-` namespace already separates, so
  `label_source` became a pure function of `session_id` and a stored copy became a second source of truth.
  Invariant 21 went with them. Nothing is reconstructible-if-wanted here and nothing needs to be: the
  function is total.

## Migration posture
**`meta.schema_version` is a range, not a number.** `zikaron.core.store.store` declares
`CURRENT_SCHEMA_VERSION` — what a store this build creates records — and `SUPPORTED_SCHEMA_VERSIONS`, every
version it will open. `zikaron.core.store.migration.MIGRATIONS` holds one ordered step per version above the
first, and `test_store.py` asserts that the last step produces `CURRENT_SCHEMA_VERSION` and that the steps
cover the range exactly — no gap, no repeat — so the two declarations cannot move apart.

| Found on open | this build does | Why |
|---|---|---|
| `CURRENT_SCHEMA_VERSION` | opens | the version whose tables and invariants it implements |
| inside the range but below it | opens at that version; **migrated only if the opener asked** | an older store is readable as it is. Making it a flag day would mean a binary refusing stores it can read perfectly well |
| above the range | refuses, `−32024 schema_incompatible` `{found, supported}` | a newer writer may have changed tables, indexes, invariants or the meaning of an existing key. Opening it and ignoring the unknown keys would be reading an unknown schema as if it were this one |
| `< 1`, non-integer, missing | refuses, `−32023 bad_config` | ordinary required-key range failure |

`supported` is the **whole range**, not its maximum: a build that opens only version 3 and one that opens 1
through 3 would otherwise send an identical payload while offering a caller different answers about
downgrading.

**Exactly one opener migrates: the service.** `Store.open` takes `migrate`, and `service/context.py` is the
only call site that passes it — the one opener holding the store at startup with write intent, before the
socket is bound, so no client can be mid-call while the schema moves. The indexer and the MCP identity read
open an older store at the version it is and **never move it**. A knowledge base's own database is a
separate file, brought forward on other terms (`knowledge-index.md` §"7.7.1 The corpus database moves to
schema 4").

**So the indexer can meet a store whose `CHECK` refuses `knowledge_build`, and a build must not fail
for it.** A build reached through `zikaron knowledge` is spawned by the service, which has therefore
already migrated; a build run directly — `python -m zikaron.knowledge.indexer`, by hand — has no
such guarantee. **The build therefore decides from `meta.schema_version`, which `OpenStore` carries
for it, and attempts no row below version 3** — rather than writing one and catching the constraint,
which would report an ordinary state as a failure on every build run by hand against an unmigrated
store.

**A build waits for its row where `call` refuses to, and the asymmetry is the point.** `call` declines to
wait because a caller is holding a response; a build has no latency budget — it has just spent minutes — and
that row is the only record of the minutes. So the build's write polls for the write lock for the
primitive's whole budget, `ddl.BUSY_TIMEOUT_MS`, and swallows contention only after it, dropping the row
only under five continuous seconds of contention rather than whenever the service happens to be
mid-write. Written on the store's writer, whose
transactions open `BEGIN IMMEDIATE`, so the attempt waits for the lock rather than failing at once on a
snapshot another process's commit left stale. And written before the corpus lock is released
(§"What is instrumented, what is not, and why"), so while the service's writer is busy the corpus lock —
and `refresh --wait` watching it — is held up to that budget longer.

**A migration runs as one transaction across every pending step**, and writes `meta.schema_version` inside
it. A store interrupted partway would otherwise sit at a version no build implements, which is a state
worse than either schema.

**A step's DDL is a historical artifact, frozen in the step.** It must produce the schema of the version
it names, not whatever `ddl.py` says today — otherwise the first later change to a rebuilt table makes an
earlier step build the *newer* one and then fail copying an older store's rows into it, so every store
still at that older version stops migrating. Each step therefore carries its own literal text, and a test
holds that literal against what `ddl.py` creates now: while the step's version is the newest the two
agree, and **the day that test fails is the day the table moved** — at which point the literal stays put
and a new step is written.

### When the version moves

**The version moves when a binary at *either* version would use the store wrongly.** Two directions, and
both are binding:

- **An old binary over a new store** — a changed table, a changed index an invariant rests on, a changed
  meaning of an existing key, or a new invariant it would violate by writing.
- **A new binary over an old store** — anything it will write that the old store's constraints refuse.

**The second direction is easy to read past, and versions 2 and 3 are entirely that case.** Each widens a
`CHECK` on `event`: version 2 admits `client_kind = 'cli'`, version 3 admits the `call` and
`knowledge_build` kinds and `client_kind = 'indexer'`. An old binary reading a widened store reads every row
correctly and would never write the new values, so on the first direction alone none of this qualifies — and
a reader applying only that half would conclude, wrongly, that a widening needs no version. What makes it one
is that a *new* binary meeting a store still carrying the narrow `CHECK` has no way to know, and the first
row it writes with a new value fails at insert time on a constraint nothing warned it about. **The version is
how a binary knows which shape it is holding.**

**Why not introspect the schema on every open instead.** It costs a `sqlite_schema` read per start, and
worse, it makes *has this store been brought forward* a derived fact with no record: a migration that was
never applied and one that was applied and then partly undone look identical. A recorded version is a
statement the store makes about itself.

**A knowledge-base database's schema moving moves this version too** (operator, 2026-10-13), and
version 4 is entirely that case: it changes nothing in `memory.db`, and marks a store last opened by
a service that brings corpus databases to schema 4 (`knowledge-index.md` §"7.7.1 The corpus database
moves to schema 4"). The store is one unit to a binary — `memory.db` and the corpora its registry
names live in one directory and are served by one service — so a binary that cannot read the corpora
refuses the store whole, at its version, rather than opening it and failing on its corpora one at a
time. **The two are one version line: a corpus schema version is the version of this store that
introduced its shape** (operator, 2026-10-13), so corpora have only the versions their shape changed
at — 1, then 4 — and **a corpus is never ahead of its store**, because a step to corpus version N
runs only for an opener whose `memory.db` is at N or later. So a version-3 store never holds a
schema-4 corpus — even when an old service, still running after an upgrade, spawns a build from the
new code. It also keeps `design/distribution.md` §3's rule literal: a minor release is exactly a
move of this number. **A corpus database still carries its own `schema_version`**, because it is a
separate file migrated on its own terms — when something next opens it, not when the service starts
— so a version-4 store can hold schema-1 corpora for a while, and only each file can say which shape
it is. A store version that changes nothing in the corpora moves no corpus.

**Adding a table still does not move the version, and §"The knowledge-base registry" carries that rule.** A
table no older code path reads or writes leaves every older read and write exactly as correct as it was, so
it is created idempotently at the first *write* that needs it — which is why `knowledge_bases` arrived
without a version change and why `event`'s `CHECK` could not.

**Unknown-key tolerance is scoped to supported versions only.** It buys nothing across a version bump and
must not be mistaken for doing so.

**Downgrade is not offered.** A store above a binary's range is refused, which is the gate working. Nothing
walks `MIGRATIONS` backwards, and a step is not required to be reversible.
