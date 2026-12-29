# Zikaron

[![PyPI](https://img.shields.io/pypi/v/zikaron)](https://pypi.org/project/zikaron/)
[![CI](https://github.com/nathan-shapiro/Zikaron/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/nathan-shapiro/Zikaron/actions/workflows/check.yml)
[![Coverage](https://codecov.io/gh/nathan-shapiro/Zikaron/branch/main/graph/badge.svg)](https://codecov.io/gh/nathan-shapiro/Zikaron)
[![Downloads](https://img.shields.io/pypi/dm/zikaron)](https://pypi.org/project/zikaron/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-strict-2a6db2.svg)](https://mypy-lang.org/)
[![License: MIT](https://img.shields.io/github/license/nathan-shapiro/Zikaron)](LICENSE)


**Zikaron** (Hebrew/Yiddish זיכרון — "memory, remembrance") gives a coding agent the two kinds of
knowledge a project holds that are not in its source code.

**Tribal knowledge — memory.** What nobody wrote down, because it was learned by living through the
work: how to build and test it, which step fails silently, which env vars the integration tests need,
which API is not safe to use yet and why, what was already tried and how it failed. Agents write
this as they go and read it back in later sessions.

**Institutional knowledge — knowledge bases.** What the project *did* write down, indexed and made
searchable: a docs tree, a directory of run books, design records, a vendored dependency's manual.
The agent searches a named corpus and gets fragments back with real line ranges, quoted verbatim —
the best few in full and the rest named, to read when it wants them.

The two differ in where they come from and therefore in who maintains them. Memory accumulates
without anybody curating it, and goes stale when the code moves under it — so the agent that a memory
misleads is the one expected to correct it. A knowledge base is a view onto files somebody else owns,
and it goes stale when those files change — so you refresh it, and a result from a file that has
changed since it was indexed comes back marked as such.

The test for whether something belongs in **memory**: *could you learn it by reading the code?* If
yes, it is out of scope. That store is for what cost somebody time to discover, and would otherwise
be discovered again by the next agent, at full price. A knowledge base has no such test — it is
whatever corpus you point it at.

**And, on request, guards** — deterministic hooks, independent of both stores. One refuses two
kinds of command: a find-replace edit to an authored file (`sed -i`, an inline script, a heredoc
into the file), pointing the agent at the harness's read and edit tools, and a `pgrep -f` or
`pkill -f` whose pattern matches the shell running it. Under Claude Code a second reminds the
agent, after each edit, to re-read what it changed; kiro offers no route for such a reminder. See
[Guards](#guards-on-request); a project may install the memory store, the guards, or both.

It runs entirely on your machine: SQLite databases under `.zikaron/`, a local embedding model, and a
small background service on a Unix socket. **Zikaron reaches the network for exactly one thing** —
the embedding-model download described under [Install](#install), pinned to one revision and
verified against a SHA256 set it ships. That download repeats only if the cache it lands in is
cleared, or if a file in it fails verification. There is no account to create.
What it retrieves still reaches your model, since that is the point: the gists a hook injects and
the groups a consolidator is handed travel to it the way the rest of your session does.

---

## How it works

The two halves share a substrate — the same store directory, the same embedding model, the same
service, the same hybrid retrieval — and differ in everything above it. Memory is described first
and at greater length because it is the half with a write path, a policy and a consolidation step;
knowledge bases are the simpler half and are covered under
[Knowledge bases](#knowledge-bases-searching-what-the-project-wrote-down) below.

**Memories are short records** — a one-line *gist* and a longer *content* body. The gist exists to let
a future agent decide whether to read further; the content carries the detail. Records live in two
tiers: new ones land in a **journal**, and consolidation later folds the journal into **long-term**
records, merging what belongs together and retiring what does not.

**Reading happens two ways.** Before every message you send, a hook injects the few most relevant
gists into the agent's context, so recall costs no tool call and no decision; under Claude Code a
subagent or an agent-team teammate is given the same with its first tool call after each task or
message it receives. When the agent wants
more, it calls `zikaron_memory_search` for a wider look or `zikaron_memory_fetch` for a full record. Retrieval is
hybrid: a vector search over a local embedding model and a full-text search over the same corpus,
their rankings fused, so an exact identifier and a vague description both find their record.

**Writing is the agent's own judgment.** Nothing summarizes your session behind your back and no extra
model runs on the write path. A policy injected when the agent starts tells it what is worth recording;
it then calls `zikaron_memory_remember`, `zikaron_memory_amend` or `zikaron_memory_retire` itself. Near-duplicates are
detected at write time and handed back to the agent to resolve rather than silently dropped, and
nothing is ever hard-deleted — a retired record stops surfacing but stays auditable.

**Consolidation is manual and runs as a separate agent.** You ask for it; a subagent with the four
consolidation verbs and no way to search or fetch is handed groups of related entries that code
selected for it, and decides for each whether to merge, promote or discard. Keeping it separate
means a fresh context, and it cannot write outside the group it was handed — every verb refuses a
uuid that was not served to it. It is also granted a file-reading tool, because a group too large
to return is handed to it as a file instead. Under kiro its own rules hold that read to the directory
the file is written to and refuse every other read and search; under Claude Code the grant cannot be
restricted to one path in subagent config, so what keeps it off everything else is its prompt.

**No agent can put its own words into the text a knowledge base searches.** The searchable content
comes only from the files on disk: an indexer walks the tree you pointed it at, chunks them, and
stores the text with its line ranges. What an agent *does* write is the corpus's **definition** —
the name, description, root and filters it passes to `zikaron_knowledge_add`, of which
`zikaron_knowledge_rename` changes the name alone, and the name and description come back on every
search as the label on each group — plus a build's own metadata and the search counters
described under [Files and logs](#files-and-logs). A definition may also carry `regenerate`, the
creator's word on how the corpus's documents are regenerated: stored verbatim beside the index,
reported by `status`, repeated by every refresh under a note that a refresh regenerates nothing,
never run by Zikaron, and erased only by removing the knowledge base, so no place for a credential.
The agent reaches knowledge bases through `zikaron_knowledge_search` and a handful of management
verbs — every tool name carries its subsystem, `zikaron_memory_*` or `zikaron_knowledge_*`, so a
model choosing between the two stores reads which one it is addressing before it reads a
description. Consolidation never touches them.

### The pieces

| | What it is |
|---|---|
| **core** | The library: the store, retrieval, chunking, consolidation, and the knowledge index. No process concerns, no transport. |
| **service** | A long-running process per project. Holds the embedding model in memory and the databases open, and answers requests over a Unix socket. Starts itself when needed and stops itself when idle. |
| **MCP server** | Translates the agent's tool calls into requests to the service. One process per agent instance; loads no model. |
| **hook** | A single-shot executable your agent runs on start, before each message, and — under Claude Code — when it spawns a subagent and before an agent's first tool call after a task or message. Deliberately tiny; loads no model and never touches the databases directly. |
| **guard** | Installed on request: a single-shot executable the harness runs before each shell call — `Bash` or `Monitor` under Claude Code, `execute_bash` under kiro — and, under Claude Code, after each edit. Regular expressions over the call, plus one bounded read of a script the call runs from a scratch directory — no model, no service, no store. |
| **indexer** | A detached process started per knowledge-base build — by the service on every `add`/`refresh`, whether an agent asked or you did, or by you running it by hand. One the service started writes what it prints to the build log `zikaron knowledge status` names. It outlives the call that started it, loads a model, saturates a core for a minute or more, and exits when the build finishes. If you see one in `ps`, that is a corpus building, not a runaway. |

The service exists for one measured reason: loading the embedding model costs about **780 ms**, and
retrieval sits on the path of every message you send. Keeping the model resident turns that into a
**~7 ms** embed and a **~9 ms** round trip. (The indexer pays that same load cost once per build, in
its own process, which is why it is detached rather than run inside the service.) The hook stays
thin for the same reason — it runs once per message, and it costs about **50 ms** end to end.

If the service is not running, the hook starts it and moves on. If anything fails, the hook writes one
line to a log, tells the agent to mention it to you, and exits cleanly — it never blocks your message
and never fails your turn.

---

## Requirements

- **Linux, or macOS on Apple Silicon.** The transport is a Unix domain socket and the paths assume a
  POSIX filesystem.
  **Linux x86_64 and macOS arm64 are verified; Linux arm64 is supported but not verified** — CI runs
  the full hermetic gate on both of the first two and nothing has ever run on the third. What is
  verified on macOS is that gate: no harness binary exists on a CI runner, so nothing there
  exercises a real session pushing or searching. **Intel Macs and Windows are not supported**:
  Intel Macs would mean pinning a year-stale `onnxruntime` on two of the three interpreters and a
  hard install failure on the third, and Windows needs a second RPC transport rather than a flag.
  `design/distribution.md` §1 has the detail.
- **Python, one of the tested versions: 3.12, 3.13, 3.14.** Each is tested on every change and
  supported equally. 3.15 does not install yet: `onnxruntime`, which runs the embedding model,
  publishes no 3.15 build.
- **A supported harness installed: `kiro-cli` 2.35.1 or newer, on its V3 agent engine, or Claude
  Code.** V3 is kiro-cli 3.0's default; on 2.35, start kiro with `--v3`. Under kiro's older V2
  engine the shipped agents' first tool call asks for permission with nobody to answer it, and
  the installer refuses a kiro-cli older than 2.35.1. Zikaron installs hook and MCP
  entries whose only reader is that harness's own binary, so the installer checks it is on your
  `PATH` and **refuses if it is not** — writing those files where nothing reads them would exit 0
  and leave you with no Zikaron tools and no error to search for. Pass `--print-only` to see exactly
  what would be written without writing it, which is how to provision a machine before its harness.

  **The installer itself is an ordinary program and does not need a harness *running* in order to
  execute.** Run it from any shell — a terminal, an ssh session, a container build. It works out
  which harness a project is for from the project itself (a `.claude/` or a `.kiro/` directory),
  falls back to the `CLAUDECODE` marker when the project says nothing, and **refuses — telling you
  to name the harness — when the project names both, or when neither the project nor the marker
  says**. `CLAUDECODE` reaches the processes a session spawns, so a **Claude Code** agent asked to
  run the installer is detected; kiro exports no marker, so there it is a `.kiro/` in the project or
  nothing. A person running it from a terminal outside a session, into a project that has not been
  set up yet, is the case where nothing says anything and `--harness` is required.

  Under kiro it additionally validates the shipped agents' model id against the binary, because kiro
  replaces an unknown model with its default; Claude Code refuses one itself, at spawn, so no such
  check is needed there.

## Install

**Two supported paths, and the first is recommended for a reason worth reading.**

```bash
# Recommended. `--managed-python` is not optional; "Why `uv` is recommended" below says why.
uv tool install --managed-python --python 3.14 zikaron
```

```bash
# The same, from the repository rather than PyPI — for a version that has not been released.
uv tool install --managed-python --python 3.14 git+https://github.com/nathan-shapiro/Zikaron.git
```

Both of those need [`uv`](https://docs.astral.sh/uv/) and **no Python**, which is the point; the
`git+` form also needs `git` on `PATH`, which `uv` calls rather than bundles. `uv`'s own installer is
`curl -LsSf https://astral.sh/uv/install.sh | sh`, and on a stripped-down image you may have to
install `curl` and `ca-certificates` before that line will run.

```bash
# Alternative — a source checkout on a Python you already have.
git clone https://github.com/nathan-shapiro/Zikaron.git
cd Zikaron
python3 -m venv .venv
.venv/bin/pip install -e .
```

**Why `uv` is recommended.** Zikaron's vector search is a loadable SQLite extension, and whether an
interpreter can load one at all is decided when *that interpreter* was compiled — and it is reported
off in some widely used builds, python.org's macOS installer and conda-forge among them. The
interpreters `uv` fetches were **measured** here and have it; those two were not, so treat them as a
reported risk rather than a verified failure. A host Python may well work; it is simply the path
where "it installed fine and then retrieval does not work" is possible.

**And that is why `--managed-python` is in the command.** Without it, uv falls back to a host
interpreter whenever it has not already downloaded one of its own — which is the case right after you
install uv. Measured, running both forms against empty uv directories: **with** the flag, uv
downloaded its own CPython and built the tool environment on it; **without** it, uv used
`/usr/bin/python3.12` and downloaded nothing. So the plain command hands you the host build on a
fresh machine, which is the outcome the recommendation exists to avoid.

**`--python 3.14` names the newest supported version, not the only one.** `--python 3.12` and
`--python 3.13` are supported equally. The flag is there because without it uv builds on the newest
CPython it can download, and that can be a version Zikaron's dependencies do not support yet. Today
that version is 3.15, where the install fails with a resolver error about `onnxruntime`. Zikaron
cannot prevent this itself: uv ignores the upper bound of a package's `requires-python`.

**`uv` is used at install time only.** Zikaron never invokes `uv run` or `uvx` when it runs: the hook
executes once per message you type, and a resolver in that path costs about 20 ms every time. What
gets installed is ordinary console scripts with a fixed interpreter.

**First use downloads a 64 MB embedding model** from Hugging Face, so the very first search is slow
and needs the network. Everything after it is local, and the download survives a reboot: it is
cached per user, under `$XDG_CACHE_HOME/zikaron/models` (or `~/Library/Caches/zikaron/models` on
macOS), and `$FASTEMBED_CACHE_PATH` overrides that if you already set it. It is outside your project
either way, so no `.gitignore` entry helps.

**The download is pinned and verified.** Zikaron fetches one named revision of one Hugging Face
repository and checks every file **it downloads** against a SHA256 it ships, so an upstream change or
a damaged transfer is refused rather than used, and it re-fetches once before giving up. A file that
goes bad on disk *afterwards* is `zikaron doctor`'s to find rather than startup's — checking all
64 MB on every start costs more of the push hook's budget than it is worth, which is measured in
`design/distribution.md` §"Model acquisition". `zikaron doctor` reports which state your cache is in.

Then install into the project you want Zikaron in, naming the harness:

```bash
cd /path/to/your/project
zikaron install --project . --harness claude-code    # or: --harness kiro
```

`--components` adds the [guards](#guards-on-request), or installs them alone — under kiro
with `--agent` too; without it you get the memory store only, exactly as before:

```bash
zikaron install --project . --harness claude-code --components both     # memory and guards
zikaron install --project . --harness claude-code --components guards   # guards only
```

Installing one later keeps the other: an install touches only what it was asked for.

**Name it on a first install, rather than leaving it to be detected.** Detection looks for a
`.kiro/` or `.claude/` directory in the project and for `CLAUDECODE` in the environment, and it
refuses rather than guessing when neither says. Running from an ordinary terminal, a first install
is exactly the case where neither says anything: a Claude Code project has no `.claude/` yet —
neither the trust dialog nor an ordinary tool use creates one — and `CLAUDECODE` is exported into
the processes a session spawns, not into a terminal outside one. (Ask a *Claude Code* agent to run
the installer and detection does succeed, because `CLAUDECODE` reaches it; kiro exports no marker,
so there it is a `.kiro/` in the project or nothing.)

Under **kiro**, also name the config for the agent you actually work in:

```bash
zikaron install --project . --harness kiro --agent .kiro/agents/<your-agent>.json
```

That config has to be one kiro's V3 engine reads. One `kiro-cli agent create` writes is; one written
for V2 — `allowedTools` or a non-empty `toolsSettings`, and no `permissions` block — is refused, because V3 refuses
it, and the refusal names `kiro-cli agent upgrade <dir>`, which converts it. **A headless run needs
`--require-mcp-startup`**: kiro starts a session's first turn without waiting for its MCP servers, and
`zikaron-mcp` takes about two seconds to start, so without the flag that turn has no Zikaron tools. The
flag does not make an interactive session wait, even one given its first prompt on the command line, so
there a first prompt may find no Zikaron tools, as it may under Claude Code.

If `zikaron` is not on your `PATH` — a source checkout whose virtualenv you have not activated —
three commands have a module form you can run with that virtualenv's interpreter, and the spelling
is not uniform:

| command | module form |
|---|---|
| `zikaron install` | `python -m zikaron.install` |
| `zikaron knowledge` | `python -m zikaron.knowledge` |
| `zikaron init` | `python -m zikaron.project` |

`zikaron doctor` and `zikaron --version` have no such form; both are new with the `zikaron` command.

Omitting `--harness` falls back to the detection described under [Requirements](#requirements), which
refuses rather than guessing when it cannot tell. `--agent` is kiro-only, and passing it under Claude
Code is refused rather than ignored — there its entries go into fixed project files instead. To see
exactly what would be written without writing anything, pass `--print-only`; it previews past an
absent harness binary or an unvalidated model, and says so — but it still has to know *which*
harness, so pass `--harness` alongside it exactly as a real install would.

**Re-run the installer after you upgrade the package.** Upgrading replaces the code, not what an
earlier version wrote into your project, and a release can change a merged entry — `alwaysLoad` is
one such change. On both harnesses re-running upgrades those entries in place and needs no
`--force`; it refuses only where another Zikaron install owns something, or, under Claude Code,
where you have added a hook of your own inside Zikaron's group (both below), which is what `--force`
exists for. **Under kiro it also refuses an agent config still in V2's shape** — every config an
install made before Zikaron supported kiro's V3 engine merged into, unless kiro has converted it
since. Run `kiro-cli agent upgrade <dir>` over that config's directory, then re-run the installer.
`zikaron doctor` afterwards says whether a Claude Code project's Zikaron entries carry
`alwaysLoad` — the one thing about `.mcp.json` it judges.

**What upgrading the package does not do by itself:**

- **A service already running keeps the old code** until it idles out (`idle_timeout`, below) or is
  stopped — `pkill -f '[z]ikaron.service.main'`, bracketed so that, run from a script or by an
  agent, it does not match the shell running it. Until then `zikaron init` and every
  `zikaron knowledge` verb refuse it, naming both versions and the service's pid: if the command is
  the newer install, stop that process and the next command starts one that matches; if the service
  is newer, run the command from the install that started it — the one the project's hook and
  `.mcp.json` name. The hook and the agent's MCP tools go on using whichever service is running.
- **A store moves forward, never back.** The first time a newer service opens a project's store it
  migrates it in one transaction, without saying so, and an older Zikaron then refuses that store —
  `0.1.0` cannot open one `0.3.0` has opened. If more than one environment serves the same project,
  upgrade them together. That includes the install a project's `.mcp.json` names: once a newer
  service has moved the store, an agent session running an older `zikaron-mcp` is refused the store
  (`schema_incompatible`) and loses its memory and knowledge tools until that install is upgraded
  and the session restarts its MCP server.

Finally, if the project is a git repository, tell git to ignore everything the install wrote.
**None of it works without a local install**: the subagents call Zikaron's tools, which a clone has
no server for, and the skills run the `zikaron` beside the `zikaron-mcp` your MCP configuration
names. A committed copy would show up in a clone-mate's agent and skill lists and fail when used,
and would pin your Zikaron version's text against theirs. Each clone runs the installer, which
writes its own. Under Claude Code:

```bash
cat >> .gitignore <<'EOF'
/.zikaron/
/.mcp.json*
/.claude/settings.local.json*
/.claude/agents/zikaron-*
/.claude/skills/zikaron-*/
EOF
```

and under kiro:

```bash
cat >> .gitignore <<'EOF'
/.zikaron/
/.kiro/agents/zikaron-*
/.kiro/agents/*.json.bak
/.kiro/skills/zikaron-*/
EOF
```

**Every line starts with `/`, so each matches only at the project's top**, where the install writes.
A `.zikaron/` anywhere else is a store some session made in the wrong directory, and is better
seen in `git status` than hidden.

**The agent config you named under kiro is your own file**, so it is not on the list; the hook and
`mcpServers` entries the install merged into it name your virtualenv by absolute path too. **Nor is
`code-knowledge/`**: the documents are plain Markdown, readable without Zikaron, and whether you
commit them is yours ([Code knowledge](#code-knowledge)).

**The `*` and the `.bak` lines cover the installer's backups** — `.mcp.json.bak`,
`.claude/settings.local.json.bak` and, under kiro, `<your-agent>.json.bak`, each the file as it
stood before the first merge into it (the backup rule is below); a refreshed agent's or skill's own
`.bak` falls under the `zikaron-*` lines. Each holds the same absolute
paths, and whatever the entry held at the time, an `env` included, and it is where `--force` sends
you to look for a key it dropped.

**`.mcp.json` is the awkward one.** Claude Code intends that file to be committed and shared — that
is what "project-scoped" means — but the entries Zikaron writes into it name absolute paths inside
*your* virtualenv, so a clone-mate gets a server that cannot start, plus an approval prompt for it.
This is the same objection that keeps the hook entries out of the checked-in `settings.json`; the
difference is that `settings.local.json` exists as an untracked sibling and `.mcp.json` has no
equivalent. With no per-project, machine-local MCP scope to move it to, the choice is yours: ignore
the file, or accept that each clone re-runs the installer. Re-running is safe — an entry naming a
*different* virtualenv is exactly what the installer refuses loudly rather than merging over, which
is the clone-mate case.

The installer does not edit `.gitignore` for you; appending to it is not a decision an installer
should make silently. But it matters and is easy to forget: without it the memory database and its
write-ahead log, every knowledge base's index, the service logs and the installed agents and
skills all show up as untracked, and a routine `git add -A` commits the lot. None of it is useful
to anyone else, and none of it is reproducible from your repository.

What it writes under **kiro**, relative to the project:

| Path | What |
|---|---|
| `.kiro/agents/zikaron-consolidator.json` | the consolidation subagent: its model, its four tools and a file read held by its rules to the directory a too-large group is written to, the rules allowing them, its prompt |
| `.kiro/skills/zikaron-consolidate/SKILL.md` | how to run a consolidation, and how to recover a stuck one |
| `.kiro/agents/zikaron-documenter.json` | the documentation subagent: its model and effort, its four file tools and `@zikaron` with its own `mcpServers` entry, the rules allowing reading, writing and Zikaron's tools, its prompt ending with the write policy |
| `.kiro/agents/zikaron-code-orchestrator.json` | the subagent your session spawns, and waits for, to run a code-documentation run: its model and effort, its tools, the rules allowing them, its prompt ending with the write policy |
| `.kiro/skills/zikaron-document-code/SKILL.md` | how to document a module of your code ([Code knowledge](#code-knowledge)) |
| the agent config you named | hooks for session start and each message, an `mcpServers` entry, `@zikaron` in `tools`, two rules in `permissions.rules` — Zikaron's tools, and loading a skill — and both skills in `resources`; on a config that also carries `allowedTools`, as one `kiro-cli agent create` writes does, `@zikaron` there too and Zikaron's three agents in a `toolsSettings.crew.availableAgents` that already lists agents |

With `--components guards` a kiro install writes into the agent config you named alone, and in it
only two hooks: a session-start hook carrying a short note about the guards, and the guard itself,
before each `execute_bash` call. No agent, no skill, no server and no rule, and `--agent` is
required unless you pass `--print-only`, since without it nothing would be written. With
`--components both` you get all of the
above together, the note in a session-start hook of its own beside the write policy's, since kiro
cuts each hook's output at 3,000 characters.

and under **Claude Code**:

| Path | What |
|---|---|
| `.claude/agents/zikaron-consolidator.md` | the consolidation subagent, as frontmatter plus its prompt |
| `.claude/skills/zikaron-consolidate/SKILL.md` | how to run a consolidation, and how to recover a stuck one |
| `.claude/agents/zikaron-documenter.md` | the documentation subagent, as frontmatter plus its prompt |
| `.claude/agents/zikaron-code-orchestrator.md` | the subagent your session spawns, in the background, to run a code-documentation run |
| `.claude/skills/zikaron-document-code/SKILL.md` | how to document a module of your code ([Code knowledge](#code-knowledge)) |
| `.claude/settings.local.json` | hooks for session start, each message, each subagent start and stop, each teammate's idle, each tool call behind a shell check that starts the hook only while a task or message is waiting to be pushed, and each search ([Code knowledge](#code-knowledge)), plus both approval keys, `enabledMcpjsonServers` and `permissions.allow`, the second also allowing the code-documentation planner's command |
| `.mcp.json` | both servers: `zikaron` for your own tools, `zikaron-consolidator` for the consolidation verbs — each marked `alwaysLoad` so their descriptions are in context from the start rather than fetched per tool |

With `--components guards` the install writes `.claude/settings.local.json` alone, and in it only
hooks: the session-start and per-subagent hooks, which carry a short note about the guards, and the
two guard hooks — before each `Bash` or `Monitor` call, after each edit. No server, no approval
key, no subagent and no skill. With `--components both` you get all of the above together, and
the start hooks carry the write policy and the guards' note.

**`settings.local.json`, not `settings.json`**, and it matters if you commit your settings: the hook
entries name absolute paths inside *your* virtualenv, so they are meaningless in anyone else's clone.
The subagent hooks have no kiro counterpart — they hand the write policy to each subagent you spawn
and push it memories on its first tool call after each task. kiro has no hook for a subagent's
start, so there Zikaron's documenter and orchestrator carry the policy at the end of their prompts,
and a subagent of your own gets neither.

It backs up any file it merges into (`<file>.bak`, and the first backup wins), leaving one that
already carries every entry untouched, backup included, and **refreshes a shipped file whose
contents are not what this version ships** — after backing it up, and saying so.
That is what makes upgrading work, and the cost is that a hand-edit to a shipped file is reverted on
the next install rather than kept. **Under Claude Code the same holds inside a file it *merges*
into**: a Zikaron hook entry whose command is this install's but whose `timeout` or matcher you
changed is rewritten, and the install names the trigger so you can re-apply it. Otherwise a new
default timeout could never reach an existing install. What refuses is an entry naming a *different*
Zikaron install — or a Zikaron hook group you have added your own second entry to, since the
installer replaces a group wholesale rather than merging inside one, so refusing is the only way not
to drop your entry silently. `--force` overrides that, and then says which command of your own it
dropped.

`.mcp.json` is merged **per key**: a key you added to Zikaron's own entry is kept and named in the
output, a value this install writes — `alwaysLoad` in particular — is set to this install's and
named too, whether it was missing or different, and only a different `command` or `--mode` refuses. `--force` is the exception: it
replaces the entry whole, says which of your keys that dropped, and points you at the `.bak` beside
the file. It does not say whether the backup has them, because it cannot know — the first backup
wins, so the `.bak` on disk may have been written before or after you added the key.

Under kiro the same rules hold inside the agent config you name: the `mcpServers` entry merges per
key, a Zikaron hook entry whose command is this install's is rewritten and its trigger named, and
only an entry naming a different install's command, or another `--mode`, refuses. That includes an
entry `kiro-cli agent upgrade` converted from an older Zikaron install, under the upgrader's own
names and triggers: it is recognized and rewritten, not doubled. A hook of Zikaron's on a trigger
this install does not write is left alone, and so are the other selection's hooks: a memory install
leaves the guards' alone and the reverse, telling the memory store's session-start hook from the
guards' by the arguments each runs with. Hooks are written in the array form V3 reads; a config
whose `hooks` are in the older object form is rewritten if they are all Zikaron's, and refused,
showing your entries in the array form, if any is yours. Kiro's install also validates each shipped
agent's model id, because an unknown model would otherwise be replaced by the harness's default.

`@zikaron` has to be in `tools` or Zikaron's tools are simply absent: the `mcpServers` entry
*configures* the server and `tools` is what *selects* from it — unless `tools` is `["*"]`, which
selects everything already. A rule allowing Zikaron's tools goes into `permissions.rules` too, so the
agent can record without interrupting you. That is deliberate rather than lax — the whole design leans
on the agent writing freely, and a permission prompt per write both suppresses that and trains you to
click through prompts. What it trusts is still narrow, but it is not only rows. The memory tools read
and write rows in a local database. The knowledge tools additionally **read a directory tree you
name, which may sit outside the project** — a docs tree or a vendored dependency is a legitimate
corpus, so only degenerate roots (the filesystem root, your home directory itself) are refused — and
copy its text into an index, in a detached process that works a core for minutes. No network either
way **once the model is cached** — the only fetch Zikaron makes is the embedder download described
above, which a cleared cache directory can make the indexer pay again — and nothing is written
into your project outside `.zikaron/`. A mistaken memory write is *recoverable* rather than
undoable: `zikaron_memory_retire` withdraws a record from ordinary retrieval and leaves it
auditable, while an amend overwrites prose that nothing restores. A mistaken
`zikaron_knowledge_remove` destroys that corpus's index, which is rebuildable from the files it was
built from but not instantly. The second rule lets the agent load a skill without asking; without it
either skill asks before it loads, and a headless run loads neither. Pass `--no-trust-tools` if you
would rather approve each one: it withholds both rules.

**That trust stops at the primary agent's tools.** Spawning the consolidator is a separate grant — a
subagent with its own model invocation, four mutation verbs and a file read — and the installer
does not make it for you. **Under kiro an agent your session spawns may do only what your agent's
rules allow** — its own allow rules add nothing to them, and only a deny in its own config narrows
them — so the rules your agent carries decide what Zikaron's agents may do. The consolidation skill
spawns the consolidator, and the documentation skill the code orchestrator, through the `subagent`
tool, which takes `subagent` in `tools` and a `{"capability": "subagent", "effect": "allow"}` rule;
the same rule decides the orchestrator's spawns of `zikaron-documenter`, one per file, and without it
kiro asks before each spawn. The orchestrator runs the planner as a shell command, which takes a
`{"capability": "shell", "effect": "allow"}` rule, and `shell` need not be in your `tools`. A
documenter writes its document only if your agent allows that write —
`{"capability": "fs_write", "match": ["./code-knowledge/**"], "effect": "allow"}` was measured to be
enough — and reads its source, and the consolidator a group too large to deliver inline, only if
your agent allows reads; the `./**` read rule `kiro-cli agent create` writes covers both. Their reach
is much wider than Zikaron's own tools, so those grants stay yours, and the installer says which is
missing. Claude Code has no such grant to make: the shipped skills are ordinary project files, and
their agents are spawned through whatever subagent tool the harness already gives your agent.

**Keys under kiro only.** If your config also carries kiro's older `allowedTools`, as one
`kiro-cli agent create` writes does, `@zikaron` goes there as well, and if it restricts which agents
may be spawned (`toolsSettings.crew.availableAgents`), the installer adds `zikaron-consolidator`,
`zikaron-documenter` and `zikaron-code-orchestrator` to that list — kiro documents rebuilding a converted config's permission rules
from those fields, so they carry Zikaron's grant too. If the list is empty it is left alone — an empty
list means *every* agent is available, and writing entries into it would restrict you to just these.
Both skills are also declared in the agent's `resources` unless something there already covers them.
Skills normally arrive by inheritance, so those entries are usually redundant — but they are the only
thing that makes the skills loadable if you have set `chat.disableInheritingDefaultResources`, and
declaring a resource does not disable inheritance, so it can only help.

**Installing into a clone of the Zikaron repository itself** finds none of the files an install
ships already tracked, under either harness: the repository keeps a snapshot of them under
`tests/fixtures/installed/`, outside both harnesses' dot-directories, and no installed copy.

### What to know under Claude Code

**There are three approval gates and the install answers two of them.** `enabledMcpjsonServers`
decides whether a project-scoped `.mcp.json` server **loads** at all; `permissions.allow` decides
whether each tool **call** goes through without a prompt. Both are written into
`settings.local.json`. The one it does not answer comes first: Claude Code's own folder-trust
dialog, on first entry to a directory, which is yours to answer — and it reads the
`permissions.allow` entries back at you as a warning that this folder pre-approves tool permissions.
If Zikaron's tools are missing after a fresh install, check `/mcp` for a server pending approval
before looking anywhere else — an unapproved server is simply absent, with nothing saying why. If
they are present but every write interrupts you, it is `permissions.allow` that did not take.

**`permissions.allow` also allows one shell command**, the code-documentation planner's:
`Bash(<venv>/bin/zikaron code-knowledge plan *)`, naming the `zikaron` beside the install's
`zikaron-mcp`. Under auto mode a background subagent's shell command is the classifier's to
decide, and it has refused the planner's `--apply`, which removes and moves documentation files.

**A fourth prompt is deliberately left live.** The first time a consolidation meets a group too
large for the harness to deliver, the group is written to a file and Claude Code asks whether the
consolidator may read from the runtime directory. Allow it for the session — and expect it again in
the next one, because session scope is the only scope that grant has. It is not pre-answered on
purpose: Claude Code cannot restrict a file-reading tool to one path in subagent config, so this
prompt is the only point at which that grant is put to you as a question.

`--no-trust-tools` withholds both written keys for *your* tools, and the planner's command. It
withholds them from the code-documentation run as well, whose orchestrator and documenters call
the same server, so under that flag a run asks in your session per Zikaron call and, outside auto
mode, per planner call — under auto mode the classifier decides the planner's, and has refused it.
It does not withhold them for the
consolidator's: a subagent has nobody to answer a permission prompt, so an unapproved **MCP** tool
there does not ask, it fails at the moment consolidation needs it. The file read above is the
exception — that one prompts.

**A subagent that sets its own `tools:` list cannot see Zikaron at all.** Registering a server in
`.mcp.json` makes it available project-wide, but an agent whose frontmatter carries an explicit
`tools:` allowlist gets exactly that list — the registration does not add to it. So a correct
install, a running service and a subagent doing the work can still produce zero memories, with
nothing anywhere saying why. The install names any such agent it finds and tells you to add
`mcp__zikaron` to its `tools:`, and `zikaron doctor` reports the same. Your allowlist is a
deliberate grant, so neither one edits it for you.

**Your own agent can see the four consolidation verbs**, and that is not a misconfiguration. A server
has to be registered for the whole session before any subagent can reach it, so registering the
consolidator's server exposes it to you too. Under kiro the two tool sets are separated mechanically;
here it is the prompt that keeps them apart. Nothing in the store is at risk from it — the never-lose
guard, the receipts and the lease are untouched — but an unauthorized consolidation would spend
tokens and could write a poorly-judged long-term record. `permissions.deny` is **not** the fix: it is
global and unregisters the tool, after which the consolidator itself refuses to start.

### Guards (on request)

`--components guards` (or `both`) installs deterministic hooks that hold an agent to three rules,
with no model and no store behind them (`design/guards.md`) — two hooks under Claude Code, and under
kiro one, carrying the two refusals alone:

- **A find-replace edit to an authored file is refused** — `sed -i`, `perl -pi`, an inline Python
  or node script that writes a file, a heredoc or `echo` redirected into one, and a script in
  scratch that the command runs and that does any of these. The refusal reaches the
  agent as the tool's result and tells it to use the harness's read and edit tools — `Read` and
  `Edit`, or `Write` for a new file, under Claude Code; `read_file` and `str_replace`, or
  `fs_write`, under kiro. Paths under `/tmp`, `/var/tmp`, `$TMPDIR` and a Claude Code background
  job's `$CLAUDE_JOB_DIR/tmp` are exempt, and so is a command carrying the override the refusal
  itself describes, for the files whose bytes a program owns.
- **After each edit, the agent is reminded** that the file has not been re-read, and asked for one
  re-read of the edited material once that file's editing is done. A Bash command gets no such
  reminder, so when the agent overrides a refusal, the guard's acknowledgement names what the
  command changes and asks for that re-read instead. **Claude Code only**: no output a kiro hook
  gives after a tool runs reaches the model, so under kiro there is no reminder and no
  acknowledgement, and the refusal itself says that an accepted override is not acknowledged and
  asks for the re-read once the command has run.
- **A `pgrep -f` or `pkill -f` whose pattern matches its own command is refused.** Each harness
  runs a command inside a shell whose command line carries the command's text, so on Linux such
  a pattern matches that shell: `pkill` kills it, and `pgrep` always finds it, so a check for a
  process that has exited never sees it gone. The refusal shows where the pattern matched and gives
  the fix: `-A`, where `pgrep` has it, or a bracketed character (`[m]onth_monitor.py`). On macOS,
  whose `pgrep` already leaves out the shell, only `-a` brings it back.

Under Claude Code both refusals judge `Bash` and `Monitor` commands alike. An install made by an
earlier version judges `Bash` alone; re-running it with the same `--components` adds `Monitor`.
Under kiro they judge `execute_bash`, its shell tool, and the subagents your session spawns are
judged by your session's hook, so they meet a refusal too, though no subagent sees the session-start
note that comes first in a session.

They are not a security boundary: a script the guard reads is one run from a scratch directory,
and a script anywhere else — one of the project's own programs — is never read, by design. A guard
that fails for any reason allows the call.

They write no log and no store record: a refusal, an override and its reason are in the session's
own transcript. `zikaron doctor` does not report on them. To see the refusal without a model in
the loop, hand the guard the payload Claude Code would send it, from the project directory — run
from a scratch directory such as `/tmp`, the same command is exempt and prints nothing:

```bash
printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":"'"$PWD"'","tool_input":{"command":"sed -i s/a/b/ README.md"}}' | zikaron-guard
```

It prints the deny the agent would read as the command's result. Kiro's install runs the guard as
`zikaron-guard --harness kiro`, which takes `"tool_name":"execute_bash"`, prints the deny to stderr
and exits 2, the one way a kiro hook refuses a call. Asking an agent to run `sed -i`
usually shows something else: told the rule when its session starts, it reaches for `Read` and
`Edit` without trying.

### Options

| Flag | Effect |
|---|---|
| `--project <dir>` | the project to install into. Also where the store lives (default: the current directory) |
| `--harness {auto,kiro,claude-code}` | which harness to install for. `auto` reads the project, then the `CLAUDECODE` marker; it refuses when the project has **both** dotdirs, and when neither source says |
| `--agent <path>` | **kiro only.** Merge the hook and MCP entries into that config, after backing it up; required by a guards-only install, unless `--print-only` |
| `--print-only` | print what would be written and write nothing at all |
| `--model <id>` | the model of every agent Zikaron ships whose own flag below is not given — the consolidator, the documenter and the code orchestrator. Each defaults to the same model on both harnesses, as Claude Code names it by alias and kiro by id: `sonnet` / `claude-sonnet-5.5` for the consolidator, `haiku` / `claude-haiku-5.5` for the documenter, `opus` / `claude-opus-5.5` for the orchestrator |
| `--consolidator-model <id>` | the consolidator's model, over `--model` |
| `--documenter-model <id>` | the code documenter's model, over `--model` |
| `--orchestrator-model <id>` | the code orchestrator's model, over `--model` |
| `--no-trust-tools` | do not pre-approve Zikaron's own tools or, under Claude Code, the code-documentation planner's command, so every Zikaron tool call and planner call asks permission |
| `--components {memory,guards,both}` | what to install: the memory store (the default), the guards above, or both; every model flag is refused with `guards`, which ships no agent |
| `--force` | replace a symlink at a shipped path, and overwrite entries wired to a different Zikaron install that would otherwise be refused. It also stops merging: a server entry — `.mcp.json`'s, or kiro's `mcpServers` — is replaced **whole**, so a key you added to Zikaron's own entry goes, and under Claude Code a Zikaron hook group is replaced whole, so a hook of your own inside it goes too. Both are named in the output |

A model id is the harness's own: under kiro, one `kiro-cli chat --list-models` lists, which the
install checks; under Claude Code, an alias such as `sonnet` or a full id, which Claude Code itself
refuses at spawn if it does not know it. An install is for one harness, so a project set up for
both installs twice, each run with that harness's ids.

## Verify

**Start with `zikaron doctor`**, which answers the questions that decide whether Zikaron can run on
this machine at all — and names what to change for each one it answers badly, rather than leaving you
a traceback:

```console
$ zikaron doctor
ok   sqlite extension loading              available
ok   sqlite FTS5                           available
ok   sqlite-vec                            loads, and registers vec0
ok   model cache (BAAI/bge-small-en-v1.5)  present at 52398278842ec682c6f32300af41344b1c0b0bb2 under /home/you/.cache/zikaron/models, 5 files verified
ok   socket path length                    /run/user/1000/zikaron/2eb0b9c22f39e097ac31aa6adfe7fba7.sock fits 108 bytes
--   sqlite version                        3.45.1 linked by Python 3.12.3
```

That is real output with the home directory replaced; everything else is verbatim, including the
full revision and socket path the command prints.

It exits non-zero if any check fails. **A model cache that is not there yet is not a failure** — there
is no prefetch at install time, so a first run reports it as fetched on first use and exits 0. The
last row reports rather than checks: the linked SQLite version varies between interpreter builds on
one machine and there is no correct value to compare against, so stating it is the whole point.
Some rows appear only where a project gives them something to check: under Claude Code, whether
the Zikaron servers in `.mcp.json` carry `alwaysLoad` — an older install lacks it, and a re-install
fixes that — and which of your subagents cannot reach Zikaron's tools.
`zikaron doctor --project <dir>` checks another project.

**`zikaron --version` names the version you installed**, which is the first thing to put in a bug
report; `doctor` reports on the machine and leaves the version to this. A PyPI install reports a
release. A `git+` install or a source checkout between releases reports a `.dev` version — a `.dev0`
suffix means "working toward that number, not released" — so it never impersonates a release, but it
does span every commit until the next bump, and a bug report from one needs the commit as well.

Then start a session with the agent you installed into. On start you should see nothing unusual — the
write policy goes into the model's context, not to your terminal. Then, from the project directory:

```bash
# a service should be running for this project after your first message
pgrep -af '[z]ikaron.service.main'

# one line per hook failure, missed cold start, write-policy-override note, or session/environment mismatch; absent means none happened
cat .zikaron/hook.log
```

Ask the agent to remember something, then start a fresh session and ask about it. If the memory comes
back, the whole loop works: write through MCP, injection through the hook, retrieval in between.

## Using it

**Writing.** Say "remember that" when you want something kept, or leave it to the agent — the injected
policy tells it what is worth recording. Its bias is toward recording, because the common failure is an
agent that records nothing.

**Reading.** The relevant gists arrive before every message you send. The agent fetches full records
when it wants the detail, and can search when the injected few are not enough.

**Consolidating.** Ask the agent to consolidate project memory once the journal has built up — after a
stretch of real work, or at the end of a task. It loads the shipped skill and spawns the consolidator.
A consolidator may stop before the journal is done — on a large backlog it decides that itself — and
the session then spawns the next one, without asking, until the run is finished, and tells you once
at the end. If a run ever seems stuck, ask again: a second invocation takes the abandoned run over and
replans.

### Knowledge bases: searching what the project wrote down

Memory holds the **tribal** knowledge agents learned by working here. A **knowledge base** is the
**institutional** half: a named, indexed corpus of text files the project already has — a docs tree,
a directory of run books, a vendored dependency's documentation. The agent searches it and gets back
fragments with line ranges, quoted verbatim, so it can read further or quote them as they stand —
the best few in full, and the rest by path and line range, to read when it wants them.

Ask the agent to create one and it will, without leaving the session: *"index the docs directory as
a knowledge base called design docs"*. It has tools to list, create, rename, refresh, inspect and
remove them. The same verbs are available at a shell, for when no agent is running:

```bash
zikaron init                         # once per project; safe to run twice
zikaron knowledge list
zikaron knowledge add "design docs" --path ./design \
    --description "Architecture and design records"
zikaron knowledge refresh            # every corpus; name one to narrow it
zikaron knowledge status "design docs"
```

**`init` comes first because every `knowledge` verb refuses a project with no store**, and it is the
only command that creates one. In a project your agent has already opened there is a store
already, and `init` will say so and exit 0 — so putting it at the top of a provisioning script
costs at most the service start the next command would pay anyway. The **first** `init` — the one
that creates the store — can outlast the deadline on a cold model cache and exit 1 while the
service keeps fetching the model; running it again succeeds when the service was only slow, and the
command points at `.zikaron/service.log` for when it was not.

**They act on the project you run them in.** The directory is resolved as `--project` if you pass
it, else the harness's own project directory if it exports one, else the directory you are standing
in — so a command typed a few levels down is a different project from the one your agent uses, and
saying so is the whole point of the refusal. It names the store it found above you, if there is one,
and never acts on it.

Three more things are worth knowing before you point a knowledge base at a directory.

**Building takes minutes and runs in the background.** `add` and `refresh` start a build and return.
A **first** build answers nothing at all while it runs: the corpus reports `reindex_required` for
its whole duration, and only becomes searchable when the build completes. A later `refresh` keeps
answering from what is already indexed while it works — as does a `--full` one — with the exception
of a rebuild forced by a changed embedding model, which empties the corpus before it starts and so
answers nothing until it finishes. `status` says how far it has got.

In a script or a CI step, use `zikaron knowledge refresh --wait`: it reports progress and returns
once every build against those corpora has let go of its corpus — including one an earlier `add`
started, which it waits for rather than stepping past — exiting non-zero if any build left its corpus
unusable, and naming the build log of each one that did, or that never started. By then each build's
record of what it cost has been written to `memory.db`, or dropped if the store stayed locked; the
indexer process itself may still be exiting, and still writing the last lines of that log. Without
`--wait` the step can finish while an indexer is still running, and whatever kills the step kills the
build too.

**Nothing updates an index on its own.** There is no watcher and no schedule: a corpus drifts from
its files until somebody refreshes it. A search says so when it can — a result whose file has
changed since it was indexed comes back marked `stale`.

**A document can say which file it was written from, and a search then says whether that file has
moved since.** A summary of a long document, a translation, a description of a source file: open it
with a front-matter block naming the file and the hash of the version you wrote from —

```markdown
---
zikaron-source: src/billing/invoice.py
zikaron-source-blob: 3f2a9c0d41e7b8a65c1d2e3f4a5b6c7d8e9f0a1b
---
# What invoice.py does
```

— and every result from that document carries `source: {path, state}`, where `state` is `fresh` (the
file is still the version you wrote from), `changed`, `missing`, or `unverifiable` (it could not be
checked). The path is relative to the project directory — the one holding `.zikaron/` — whichever
directory the document is in, may climb out of it with `..`, and is at most 1,024 characters. The
hash is git's object id, what `git hash-object` prints for the file's real path, run from the
project directory; outside a repository the same command still gives the right answer. The block
must close within the document's first 4,096 characters, and any other keys it carries are ignored.
A block that names a link and gets it wrong — one key without the other, a hash in capitals — comes
back `unverifiable` rather than looking unlinked. `zikaron knowledge status` counts the linked files and how often a
search met a source that had moved. **A refresh does not bring a `changed` document up to date** — it
re-reads the document as it is — so whoever generates such documents can say how they are
regenerated when adding the knowledge base, with `--regenerate <text>` or the tool's `regenerate`,
and `status` and every refresh of it repeat that text.

**An index holds the text of every file in it.** Do not point one at a directory holding
credentials. The databases are `0600`, the same as `memory.db`, and they are under `.zikaron/`, so
the `.gitignore` line above already covers them — but what is *in* one is searchable by every agent
working in this project.

### Code knowledge

An agent new to a codebase searches it by keyword to find where to start. **Code knowledge** gives
it a corpus to search instead: one document per source file — what the file is for, every class and
function it declares with its declaration, its non-trivial behavior, and the files it depends on —
written by agents, kept as files in your project, and indexed as an ordinary knowledge base. Ask
for it in plain words — *"create code documentation"*, *"document `src/billing`"* — or with the
installed skill, naming directories of your code, or none:

```
/zikaron-document-code                               # every documented module, or the whole project
/zikaron-document-code src/billing
/zikaron-document-code src/billing --slice 20       # just twenty files, to see what it costs
/zikaron-document-code services/api --exclude '*_generated.go'
```

With no directory named it updates every module you have documented, or, where you have documented
none, documents the whole project, into one knowledge base of its own; globs and `--slice` need
one module. Your session spawns the `zikaron-code-orchestrator` subagent to run it. **Under Claude
Code it runs in the background**, so your session stays free while it works and receives its report
when it ends; under kiro your session waits for it, busy until the run ends. Either way it runs a
**planner**, `zikaron code-knowledge plan`,
which decides from hashes which documents are missing, out of date or malformed, removes the ones a
deleted or renamed source left behind — moving a renamed file's document instead of rewriting it —
and lists the rest. It then spawns a `zikaron-documenter` subagent per listed file, and runs the
planner again until it reports the module up to date; the module's `README.md` is written last,
an overview of the module from its documents, listing no files. Run it again after the code has
moved and only what moved is rewritten. The planner never starts the service and changes nothing
outside the documents directory but the list of role lines it hands the README's writer, under
`.zikaron/`; without `--apply` it changes nothing at all, so you can run it yourself to see where a
module stands:

```bash
zikaron code-knowledge plan --module src/billing --limit 10
```

**Pass the same `--include` and `--exclude` every time** you document a directory: they are part of
what it is, and a narrower set makes the planner remove the documents it no longer admits. So a
directory documented with globs is updated by naming it with them: the plain update passes none and
documents such a directory in full — its report says `globs: none` — and the next run naming it with
its globs removes what the update added.

The documents go under `code-knowledge/`, mirroring your tree —
`code-knowledge/src/billing/invoice.py.md` describes `src/billing/invoice.py`, and a file whose name,
leading underscores aside, begins `report`, `summary`, `findings` or `analysis`, in any case, gets
one more leading underscore than the file has — `_report.py.md` for `report.py`, `__report.py.md`
for `_report.py` — since Claude Code refuses a subagent a
Markdown file named so — and **each module
is a knowledge base of its own**: the skill registers `code-knowledge/src/billing/` as the knowledge
base `code-knowledge/src/billing`, or refreshes it, so a search can keep to one module, and gives
it a `regenerate` naming the skill. A module documented before a release that added that field is
registered again once, at its next documentation run, after the installer has been re-run in the
project — which rebuilds its index once, and a search naming it answers nothing until that build
completes. A directory inside one you have documented, or containing one, is refused, since its
documents would be indexed twice. **Whether you commit them is yours to decide**: each corpus is
created with `git_mode: off`, so a document is searchable whether it is committed, uncommitted, or
fetched from somewhere a build published it to.

**What a run needs.** The documenter can read files, write one and correct it in place, and use
Zikaron's tools — the project's memory, which it may search and add to, and its knowledge bases,
which it may search, code knowledge's own excepted since a document there can be stale, and
changes none of — and nothing else; it has no shell. Under Claude Code the background run's
permission prompts appear in your session, naming the subagent asking: you are asked to approve the
shell command the orchestrator finds the project root with — the planner's own is allowed by the
install's rule — and each document a documenter writes, unless you allow edits for the session.
Under auto mode, the interactive default since Claude Code 2.1.283, neither is put to you: the
classifier decides the command, and an edit inside the project is approved outright. One run at a time in a session: a
second request while a run is out waits, and your session starts it when the first run reports. A
headless run asks nothing and so is refused unless you give it the permission up front:
`--permission-mode bypassPermissions`, best kept to a copy of the project, or `--allowedTools`
naming the planner command by the path the orchestrator runs it with —
`Bash(<venv>/bin/zikaron code-knowledge plan:*)`, the `zikaron` beside the install's
`zikaron-mcp`, never a bare `zikaron`, which it does not use — then `Bash(pwd:*)` and
`Bash(cat:*)` — the orchestrator has found the project root with `pwd -P && cat .mcp.json` in
every measured run, and a run without them writes nothing — `Agent`, `Skill`, the file tools
`Read`, `Grep`, `Glob`, `Write` and `Edit`, and `mcp__zikaron`, since a headless run in a folder you never trusted interactively does not read the
install's own allow rule — and `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, without which a headless
run that waits ten idle minutes on background work is stopped. **Under kiro your agent's rules
decide what the orchestrator and its documenters may do**, since an agent your session spawns may
do only what your session's rules allow, whatever its own say. So the agent you run needs
`subagent` among its tools, to spawn the orchestrator, and allow rules for `subagent`, `shell`,
`fs_read`, and `fs_write` over `./code-knowledge/**`; it need not hold `shell` or `write` as tools. Unless the `subagent` rule
covers `zikaron-code-orchestrator` and `zikaron-documenter` — one with no `match`, or a `match` naming
them — you are asked before each spawn; without the `shell` rule, before each planner run; without
the `fs_write` rule, before each document write, and a headless run writes none. The installer says
which is missing.

**Using it.** Ask for it in your prompt, naming the module's knowledge base to keep to one module:

> Answer the following question using the knowledge tool, and then verify it against the actual
> code: …

Under Claude Code, a search of a documented module — `grep`, `rg` or `git grep` in a shell, or the
`Grep` and `Glob` tools — is followed by one line naming the knowledge bases that document it: on
the first such search after each prompt you send, and then at most once every five minutes for
each agent by default (`retrieval.knowledge_reminder_interval`). It reminds an agent that is already
searching; it does not make one use the documents, so the instruction in your prompt stays the way
to have it do that. Kiro has no reminder: no output a kiro hook gives after a tool runs reaches the
model.

**Read every result as a lead, not as a fact.** Each one carries `source.state`: `fresh` means the
file has not changed since its document was written — not that the document is right, since a
document can be wrong from the day it was written — and `changed` means the file has moved since,
so the document still says roughly where to look and its particulars are suspect. `missing` means
the file is gone, and `unverifiable` that it could not be checked. Either way the answer rests on
the code. `design/code-knowledge.md` is the design, and why the code decides.

---

## Configuration

Entirely optional — every key has a working default. Two TOML files, later wins per key:

```
~/.config/zikaron/config.toml     applies to every project
<project>/.zikaron/config.toml    this project only
```

An unknown key or a value of the wrong type is **fatal rather than ignored**, so a typo cannot silently
leave you on a default. Values are range-checked when the service starts.

```toml
[retrieval]
fusion_depth = 50          # how many candidates each arm contributes before fusion
rrf_k = 60                 # the rank-fusion constant; larger flattens the ranking

[consolidation]
group_max = 12             # members per group before it is split
run_lease = 1800           # seconds a consolidation run holds the store

[service]
idle_timeout = 1800        # seconds of inactivity before the service stops itself
```

### Everything that is tweakable

| Section | Key | Default | Range | What it does |
|---|---|---|---|---|
| `embedding` | `embed_model` | `BAAI/bge-small-en-v1.5` | any model your embedder can load | which embedding model to use. **Store-coupled (hard)** |
| `embedding` | `embed_dim` | `384` | ≥ 1 | that model's vector width. **Store-coupled (hard)** |
| `embedding` | `embed_prefix_query` | a retrieval instruction | free text | the prefix prepended to a query before embedding |
| `indexing` | `chunk_max_tokens` | `450` | 64–8192 | how large a chunk may get before a record is split. **Store-coupled (soft)** |
| `indexing` | `gist_max_tokens` | `64` | 8–256 | the longest gist a write may carry |
| `indexing` | `knowledge_max_file_bytes` | `1048576` | 1–67108864 | **knowledge bases:** the largest file an indexer will read; bigger ones are skipped |
| `indexing` | `knowledge_embed_batch` | `32` | 1–256 | **knowledge bases:** how many chunks an indexer embeds per batch |
| `retrieval` | `chunk_overfetch` | `8` | 1–64 | how many extra chunks the vector arm reads to cover its candidates |
| `retrieval` | `fusion_depth` | `50` | 1–500 | how deep each arm goes before the two are fused |
| `retrieval` | `rrf_k` | `60` | ≥ 1 | the rank-fusion constant |
| `retrieval` | `supersession_penalty` | `0.5` | >0.0–1.0 | how far a replaced record is demoted rather than hidden — the score is multiplied by it, so zero is refused because it would hide the record rather than demote it |
| `retrieval` | `retired_penalty` | `0.5` | >0.0–1.0 | the same, for a retired record when one is asked for |
| `retrieval` | `supersession_max_depth` | `32` | 1–1024 | how far a chain of replacements is followed |
| `retrieval` | `fts_query_max_terms` | `64` | 1–512 | the largest full-text query built from one prompt |
| `retrieval` | `knowledge_max_chunks_per_file` | `2` | 1–20 | **knowledge bases:** how many fragments one file may contribute to a result set |
| `retrieval` | `knowledge_snippet_max_chars` | `1200` | 80–24000 | **knowledge bases:** how much text a single returned fragment carries, counted in code points |
| `retrieval` | `knowledge_whole_results` | `3` | 1–20 | **knowledge bases:** how many of each corpus's results come back as fragments; the rest are named by path, line range and how the file opens, for the agent to read when it wants them. 20 returns every result as a fragment |
| `retrieval` | `knowledge_reminder_interval` | `300` | 0–86400 | **code knowledge, Claude Code:** seconds an agent goes unreminded after a search of a documented module reminds it; `0` reminds on every such search |
| `dedup` | `dedup_threshold` | `0.8` | 0.0–1.0 | how similar a new record must be to be offered back as a near-duplicate |
| `dedup` | `dedup_max` | `3` | 0–20 | how many near-duplicates are handed back at once |
| `consolidation` | `mutual_k` | `5` | 2–50 | how many neighbours each entry considers when grouping |
| `consolidation` | `orphan_edge_cutoff` | `0.65` | 0.0–1.0 | how close two entries must be to group without a shared anchor |
| `consolidation` | `anchor_cutoff` | `0.65` | 0.0–1.0 | how close an entry must be to a long-term record to be anchored to it |
| `consolidation` | `group_max` | `12` | 2–64 | members per group before it is split into shards |
| `consolidation` | `max_group_serves` | `3` | 1–16 | how many times one group may be re-served before it is abandoned |
| `consolidation` | `run_lease` | `1800` | 60–86400 | seconds a consolidation run holds the store |
| `consolidation` | `spill_threshold` | `27000` | 4096–1048576 | bytes past which a consolidator tool result is written to a file instead of returned inline — beside the socket under Claude Code, in `.zikaron/spill/` under kiro. Under kiro a value of 30,000 or above lets a result kiro cuts through unspilled, and the consolidator gets kiro's preview of its two ends instead |
| `service` | `idle_timeout` | `1800` | 60–86400 | seconds of inactivity before the service stops itself |
| `signals` | `signal_horizon_days` | `30` | 1–3650 | the window the write-policy instrumentation reports over |

**Three keys are coupled to what is already stored, at two severities.** The file says what you
want; the store records what was actually done, and a file that disagrees is *requesting* a change
rather than making one.

- **Hard — `embed_model`, `embed_dim`.** They describe the vectors already on disk, so changing
  either means reindexing. The two stores say so differently. The **memory store** refuses: the
  service will not start rather than serve a store whose configuration disagrees with its contents.
  **Every knowledge base** seeds the same two keys into its own metadata when it is created and
  **degrades instead of refusing** — a corpus whose recorded encoder no longer matches reports
  `reindex_required`, answers searches with no results, and is rebuilt whole by the next `refresh`.
  A corpus's own database is opened per call and never at startup, so one in this state does not
  keep the service down.
- **Soft — `chunk_max_tokens`, and only in the memory store.** There the file governs **new** writes:
  nothing refuses, nothing needs rebuilding, and the store simply ends up holding chunks cut at more
  than one size. A **knowledge base** seeds this key at creation like the other two and then ignores
  later changes to it, so changing it affects only corpora you add afterwards — an existing corpus is
  re-chunked at the value it was created with, even by a full `refresh`.

**Three further keys are frozen into a knowledge base alone**, by the same mechanism and with no
equivalent in the memory store: `rrf_k`, `fusion_depth` and `knowledge_max_file_bytes` are recorded
in a corpus when it is created and read from there afterwards — the first two on every search, the
third on every build — so changing them in the file affects only corpora you add afterwards.
`knowledge_max_file_bytes` can also be set per corpus when you add it. They carry no marker in the
table above because the severities are a property of the *memory* store, which these do not touch.

**The write policy can be overridden per project.** Put your own text at `.zikaron/write-policy.md`
and the session-start hook prints that instead of the shipped policy. An absent override is the
ordinary case and is silent. If one is there but is unreadable, empty, a symlink, not a regular
file, or sits in a store directory that is not yours alone — owned by another user, or carrying any
group or other permission at all — the shipped text is used and one line lands in `hook.log` saying
which. An override **too large for the harness's injection budget is
printed anyway**, with a line in `hook.log` — the harness truncates in silence, and a policy the
model received part of is worse than one you were told about. The policy print is the one path that
is never allowed to fail.

---

## Files and logs

Almost everything Zikaron writes for a project *while it runs* lives in one directory, and all of
it is `0600` or `0700`. The **installer** also writes harness config — the files tabled under
[Install](#install), plus a `.bak` beside anything it replaces.

```
<project>/.zikaron/
  memory.db          the store itself — never commit this
  memory.db-wal      SQLite's write-ahead log; part of the store
  memory.db-shm      SQLite's shared-memory index; part of the store
  knowledge/         one database per knowledge base, named by a generated id, and beside
                     each the log of the last build the service spawned for it.
                     Absent until you create one
  code-knowledge/    the list of role lines the planner hands a module README's writer, one
                     directory per module. Present only while that README is owed
  config.toml        your per-project overrides, if you wrote any
  spill/             under kiro, a consolidation group too large to deliver, while the
                     consolidator reads it
  service.log        the background service: startup, resolved config, errors, why it stopped,
                     any request running longer than 30 s, and the stack dumps below
  hook.log           one line per hook failure, missed cold start, write-policy-override note, or
                     session/environment mismatch. Absent means none happened. Not every line is a
                     failure: `starting` is a message that arrived while the service was still
                     starting, and an override that is used but exceeds the injection budget is
                     printed anyway and logged
  warmup.log         the small helper that warms the service when a session starts
  write-policy.md    your policy override, if you wrote one
```

**Two things the running system writes live elsewhere, and both have to.**

The first is the embedding model, which is **per user rather than per project**: one 64 MB artefact
shared by every project you use Zikaron in, under `$XDG_CACHE_HOME/zikaron/models` —
`~/Library/Caches/zikaron/models` on macOS, or wherever `$FASTEMBED_CACHE_PATH` points if you set it.
A copy inside each project would duplicate it for bytes that are identical by construction, since the
version fetched is pinned. Removing a project does not remove it; [Uninstall](#uninstall) says how.

The second is the service's Unix socket. It sits in `$XDG_RUNTIME_DIR/zikaron/` — or
`/tmp/zikaron-<uid>/` where that variable is unset, which is every Mac — named by a hash of the
store's path, `0600` inside a `0700` directory, beside two lock files: one clients take while they
start the service, and one the service holds while it has the store open. A socket belongs on a
runtime filesystem rather than in your project. **Under Claude Code**, an over-large consolidator
result also spills to a file beside them, carrying that group's record prose verbatim and named by
the same store hash; it is deleted when the consolidator asks for its next group — or, if that
process is killed first, by the next one that starts. It is the one copy of memory text that lives
outside `.zikaron/`, which is why the erasure procedure under [Secrets](#secrets) removes it by hand.
**Under kiro** the same file goes to `.zikaron/spill/` instead, the one directory the consolidator's
rules let it read, and is released and swept the same way; deleting `.zikaron/` reaches it.

**What `service.log` tells you about a service that stopped, or stopped answering.** A clean stop
writes one `stopping: reason=…` line: `idle`, `store_replaced`, `socket_lost` (its socket file was
removed, so nothing could reach it), `encoder_failed`, `event_writer_failed` (the task that records
pushes, searches and the access log ended; the line before it says why), or `sigterm` / `sigint`
when it was asked to stop. A start that found another service already holding the store writes
`not starting: reason=another_service` and exits, leaving that one to serve it. A request still
running after the 30 s idle poll is logged as
`long request: method=… session=… age=…` on every poll until it ends — `session=unresolved` if it
never got that far. Two signals write a dump without stopping the service: `kill -USR2 <pid>` writes
the requests in flight and every asyncio task's stack, and `kill -USR1 <pid>` writes every thread's
stack, which is the one that still works when the service's event loop itself is stuck. The second is
raw text, without the timestamp and `pid=` every other line carries.

Two notes on reading the rest. `memory.db` can look implausibly small while `memory.db-wal` is large —
that is normal for a database held open by the service, since recent writes live in the log until a
checkpoint; the files together are the store. And `hook.log` records only fixed labels and an error
code, never your prompt or a memory's text, so it cannot hold a leaked secret.

There is one more log that is not a file: an event table inside `memory.db`. It records what happened
on every **memory** read and write — used to measure whether the write policy is working, and kept in
the database because those rows must commit alongside the change they describe. It also holds an
access log, best-effort: a `call` row for each request the service answers — which method, how long
it took, and what it refused, if anything — and a `knowledge_build` row for each corpus build.
Neither carries text. A knowledge base's own database has no event log: it keeps **search**
counters in its metadata — searches, empty searches, results returned, results stale, and, of the
results from linked documents, how many there were and how many had a source that had changed, had
gone or could not be checked — which `zikaron_knowledge_status` reports beside the last build's own
file, byte and skip-reason counts.

---

## When something is wrong

Zikaron is built to fail quietly rather than get in your way. A hook that cannot reach the service
when you send a message prints a short note asking the agent to tell you, writes one line to
`hook.log`, and exits cleanly. It never blocks your message, and it never reads the store directly.
The reminder after a search says nothing when no service is running and starts none; one that
reaches a service and fails writes a `hook.log` line marked `remind` after its kind.

The service stops itself after a stretch of idleness, and the next message starts it again. That
message waits a few seconds longer — the hook allows a start more time than a running service — and
if the start still is not finished, the message goes without memories and the agent is told so, without
being asked to report it. `hook.log` records that as `starting`, followed by what the hook was still
waiting on — `lock` or `poll` before the service answered, or the lateness of its answer after — and
memories return once it has started, usually with the next message. A run of `starting` lines means
starts are slower than the hook allows, not that the service is broken; a start that never finishes is
reported as `transport` once it has gone a minute without a sign of life — which a first run still
fetching its model over a slow link can also do, until it finishes.

**Run `zikaron doctor` first for anything that smells environmental** — no search results at all, a
service that will not start, an MCP server that dies on contact. It checks the things about this
machine that can stop Zikaron working and names what to change for each. The table below is for
symptoms it cannot see.

| Symptom | Where to look |
|---|---|
| nothing searchable works at all | `zikaron doctor` — extension loading, FTS5 and `sqlite-vec` are the three that fail this way, and all three are properties of the interpreter rather than of your project |
| the MCP server starts and immediately dies | `zikaron doctor` — an over-long `$XDG_RUNTIME_DIR` makes the socket path exceed what the platform allows, and this is the only channel that says so |
| no memories are being injected | `.zikaron/hook.log`, then `pgrep -af '[z]ikaron.service.main'` |
| kiro: a session has none of Zikaron's hooks or tools, and nothing says why | kiro's V3 engine skipped your agent config and ran its default agent. Either the config is still in V2's shape — what an install made before Zikaron supported V3 left, and what kiro-cli 3.0's update finds — so run `kiro-cli agent upgrade <dir>` and then re-run the installer; or, interactively, the folder was not trusted at kiro's trust screen, which loads no workspace agent, hook or MCP server until it is |
| the agent has no `zikaron_*` tools | kiro: `/tools`, and check `@zikaron` is in the agent's `tools`. Claude Code: `/mcp`, and check neither server is pending approval — then check whether that agent's own frontmatter sets `tools:`, which overrides the project-wide registration entirely (below) |
| every Zikaron tool call asks permission | kiro: the agent's `permissions.rules` lacks the `mcp` rule over `zikaron/*` — re-run the installer without `--no-trust-tools`, or add `{"capability": "mcp", "match": ["zikaron/*"], "effect": "allow"}` yourself. Claude Code: it is `permissions.allow` in `settings.local.json` that did not take |
| Claude Code: a documentation run reports the planner's command refused | `permissions.allow` in `settings.local.json` must carry `Bash(<venv>/bin/zikaron code-knowledge plan *)` naming the `zikaron` beside `.mcp.json`'s `zikaron-mcp`; an install made with `--no-trust-tools`, or one whose venv has since moved, leaves none that matches — re-run the installer |
| a knowledge search returns nothing, or too little | `zikaron_knowledge_status` (or `zikaron knowledge status <name>`) — a corpus **refreshing** answers from what is already indexed, but one building for the first time answers nothing until it finishes. `reindex_required` means it has no usable index **right now**: never built, or a rebuild emptied it and was interrupted before it finished, or its database is gone, or the configured embedding model changed since it was built. `refresh` rebuilds it — and if it does not, the `log` line of `zikaron knowledge status <name>` names where that build wrote why |
| knowledge results look wrong for the file on disk | the index has drifted; nothing refreshes it on a schedule. A result whose file changed since indexing is marked `stale` — run `refresh` |
| a result's `source.state` is `changed` | the document is behind the file it describes, and a `refresh` does not fix that: it re-reads the document as it is. Regenerate the document — for code knowledge, `/zikaron-document-code <module>`; for any other corpus, what its `regenerate` in `zikaron knowledge status <name>` says |
| `zikaron init` or `zikaron knowledge` refuses: "this project's service … runs …", or "… is older than this command … and names no version" | the running service is another version than the command — usually one started before an upgrade. Do what the message says: stop that process if the command is the newer install, or run the command from the install the project's hook and `.mcp.json` name |
| "Agents not available for crew stages: zikaron-consolidator" | a profile that still carries kiro's `toolsSettings.crew.availableAgents` restricts which agents spawn: add `zikaron-consolidator`, `zikaron-documenter` and `zikaron-code-orchestrator` there yourself. The installer adds them only on a profile that also carries `allowedTools` beside `permissions`, the shape `kiro-cli agent create` writes, and leaves `toolsSettings` alone on any other |
| consolidation seems stuck | ask to consolidate again — that takes the run over |
| the service will not start | `.zikaron/service.log`; a change to a **hard** store-coupled key (`embed_model`, `embed_dim`) is the usual cause. A soft one never refuses **over what is already stored** — but any key set outside its range refuses at startup, whatever its coupling |
| the service is running but stops answering | `.zikaron/service.log`'s last `long request:` lines name the request it is stuck in; `kill -USR2 <pid>` adds the requests in flight and every task's stack, and `kill -USR1 <pid>` every thread's stack if the loop itself is blocked (`pgrep -af '[z]ikaron.service.main'` gives the pid). A `memory_plan_groups` or `memory_next_group` under five minutes is a plan, not a wedge. `hook.log` says which kind it is: **`transport`** on every push, though the socket connects, is a blocked loop; **`deadline_passed`** — or `unanswered`, when the answer lost the race to the hook's deadline — on every push while writes answer `store_busy` is a request or another process holding the store's write lock, and the same run while writes succeed is every read connection taken; **`unanswered`** alone is a push whose own request hangs. One kind looks healthy in `hook.log`: pushes succeed while every write answers `store_busy` after about five seconds — the writer's lock held with nothing running — and the `long request:` line names that one too |
| Zikaron's tools are listed but arrive name-only, or the agent's first calls are refused for argument shape | Claude Code: an install predating `alwaysLoad`, which `zikaron doctor` reports. Upgrade Zikaron where the project was installed from and re-run the installer there; the entry upgrades in place and needs no `--force` |
| a hook command "not found" | the config names a different virtualenv than the one you installed from; re-run the installer with `--force` |
| a memory looks half-written when injected | an over-long gist; see the note below |

**One known limit, now narrow.** kiro cuts a hook's output at 3,000 characters and marks the cut
to the model alone; Claude Code cuts at 10,000, loudly. Gist length is bounded in *tokens*, and
tokens bound neither characters nor bytes — a single unbroken 4000-character string counts as one
token — so a pathologically long gist could once push the injected block past a cut and lose the
tail of it. **New writes are bounded:** a gist over 1,024 characters is rejected outright, which
keeps a five-row block inside Claude Code's budget. Under kiro a block fits while its five gists stay
within 404 characters each — every gist in the stores this was measured on does, the longest being
246 — and an overrun is recorded as `push_oversize` in `.zikaron/hook.log`. (Emoji and other characters outside the common
range count as two each, so a gist made mostly of them is capped nearer 512 — the matching count
rather than a conservative one, because the injection budget was measured to count them the same
way.) Only records written before that bound existed can still be over-long. If you see a
truncated-looking block, find that gist with `zikaron_memory_search` and amend it; the amend is
rejected until the gist is shortened.

### Secrets

**Both stores are plaintext on disk**, and retiring a memory does not erase it. The policy tells
agents never to record secrets, but nothing enforces that — treat the store as readable by anything
that can read your home directory.

**A knowledge base is the larger plaintext surface, and it works differently.** A corpus holds the
verbatim text of every file indexed into it. A secret that reaches Zikaron inside an indexed *file*
was never recorded by an agent and is not in the memory store, so neither remedy below applies:
`zikaron_knowledge_remove` destroys that corpus's index, and the file itself is yours to fix.

**If a secret does get recorded in a memory, do not just delete the row.** The full-text index does
not hold its own copy of the text, so deleting a content row on its own leaves that row's terms
behind: the index then returns hits for a row that no longer exists, and the next write against it
can corrupt the database. Two safe options, in order of preference:

1. Stop the service, delete the whole store, **and delete the spill files, which are not in it**:
   `pkill -f '[z]ikaron.service.main'; rm -rf .zikaron; rm -f "${XDG_RUNTIME_DIR:-/tmp}"/zikaron*/*.json`.
   You lose every memory **and every knowledge base**; the store rebuilds itself empty on the next
   session.
   **The separator is `;` rather than `&&` deliberately**: the service stops itself after
   `service.idle_timeout`, so it is usually *not* running, and `pkill` exits 1 when nothing
   matched — which with `&&` skips the deletion silently, leaving the store you believe you
   just erased.
   **The third command is the one that is easy to miss.** Under Claude Code a consolidator group
   too large to return is written to the runtime directory rather than into your project, with the
   record prose in it verbatim, so `rm -rf .zikaron` does not reach it and a record erased from the
   store can survive there until the next reboot. That glob takes every store's spill files rather
   than only this one's, which is recoverable rather than free: a consolidation still in flight
   fails its next read loudly and is re-served the group with a fresh copy. Under kiro the group is
   written to `.zikaron/spill/`, which `rm -rf .zikaron` already reaches.
2. Follow the ordered procedure in `design/write-policy.md` §"The emergency erasure procedure,
   exactly", which removes the index terms and vectors before the content row.

Either way the secret is probably still live in its own original home — rotate it rather than only
deleting the copy.

## Uninstall

From the project directory, first the part that is the same on both harnesses:

```bash
pkill -f '[z]ikaron.service.main'   # or just let it idle out
rm -rf .zikaron                     # the memory store, every knowledge base, the logs, kiro's spill
rm -f "${XDG_RUNTIME_DIR:-/tmp}"/zikaron*/*.json   # Claude Code only: spilled consolidator groups
```

The third line is there for the reason [Secrets](#secrets) gives: under Claude Code spill files sit
outside the project, so `rm -rf .zikaron` does not reach them; under kiro it does.

Then the harness's own artefacts. Under **kiro**:

```bash
rm -rf .kiro/skills/zikaron-consolidate .kiro/skills/zikaron-document-code
rm .kiro/agents/zikaron-consolidator.json .kiro/agents/zikaron-documenter.json
rm .kiro/agents/zikaron-code-orchestrator.json
mv .kiro/agents/<your-agent>.json.bak .kiro/agents/<your-agent>.json
```

The last line restores the backup the installer made. If you would rather keep later edits to that
config, remove the `hooks`, `mcpServers` and `@zikaron` entries by hand instead.

Under **Claude Code** the artefacts are project files rather than one merged config:

```bash
rm .claude/agents/zikaron-consolidator.md .claude/agents/zikaron-documenter.md
rm .claude/agents/zikaron-code-orchestrator.md
rm -rf .claude/skills/zikaron-consolidate .claude/skills/zikaron-document-code
```

and then remove Zikaron's `hooks`, `enabledMcpjsonServers` and `permissions` entries from
`.claude/settings.local.json`, and its two servers from `.mcp.json`. Both files are edited rather
than deleted, because both hold settings that are not Zikaron's. **All three settings keys, because
the install writes three** — leaving `enabledMcpjsonServers` behind names two servers that no longer
exist, which loads nothing and breaks nothing but is not an uninstall.

**The guards**, under Claude Code, live in `.claude/settings.local.json`: remove the `PreToolUse`
and `PostToolUse` hook groups whose command is `zikaron-guard`, and the `SessionStart` and
`SubagentStart` groups whose command is `zikaron-hook`. To keep the memory store and drop only the
guards, re-running the installer will not do it — an install never removes a selection — so delete
the two guard groups and the `--components …` arguments from the two start groups' command. Under
kiro they are the two `hooks` entries named `zikaron-guards-SessionStart` and
`zikaron-guards-PreToolUse` in the agent profile you passed as `--agent`; delete those two, and the
memory store's two stay.

Note that `rm -rf .zikaron` takes the knowledge bases with it. They are rebuildable — an index is a
view onto files you still have — but rebuilding one takes minutes per corpus.

Documents the code-documentation skill wrote stay where it wrote them — `code-knowledge/` by
default — since they are your project's files; `rm -rf .zikaron` above already removed their index.

**The embedding model is not in your project and survives all of the above.** It is per user, not per
project, so it is deliberately left alone by a single project's uninstall — another project using
Zikaron still needs it. Remove it only when you are done with Zikaron everywhere:

```bash
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}"/zikaron          # Linux
rm -rf ~/Library/Caches/zikaron                           # macOS
```

That is the 64 MB the first search downloaded. If you set `$FASTEMBED_CACHE_PATH` yourself, it is
there instead. Finally, `uv tool uninstall zikaron` — or delete the virtualenv, if you installed from
a source checkout.

## Design and development

The full design record is in [`design/`](design/README.md) — start with `design/overview.md`, which
carries the decision table and the reasoning behind every choice above.
`design/coding-standards.md` is binding for contributions. `./check.sh` is the per-edit gate and the
definition of done for a change — formatter, linter, `mypy --strict`, and the hermetic test suite
under a coverage floor, with three marker tiers (`manual`, `integration_kiro`, `integration_claude`)
deselected by default and run by name. `./check-matrix.sh`, which runs all of that once per tested
Python version, is additionally required before a milestone lands.

**CI is not a third thing to run.** `.github/workflows/check.yml` asserts the matrix's claim —
every tested version green on one tree — against a commit, by running `check.sh` once per version. So a
pull request needs nothing you would not already run locally. The macOS job is **required** on the same
terms as the Linux ones. `design/distribution.md` explains what it can and cannot prove — the short
version being that a CI runner has no harness binary, so a green macOS run is a statement about the
hermetic gate rather than about a live install.
