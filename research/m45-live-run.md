# M45 live run: a corpus that says how it is regenerated, under Claude Code (2026-12-27)

`design/build-plan.md` §M45 done-when 2. Claude Code **2.1.352**, headless (`claude -p --model
sonnet --permission-mode bypassPermissions`, `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`), in the
scratch project `~/ZikaronTesting/m45-live`: one module, `mod/`, of four Python files. Transcripts
are under `~/.claude/projects/-home-nathan-ZikaronTesting-m45-live/`, by the session ids below.
The build durations are the store's `knowledge_build` events (`detail.duration_ms`), read through
a `mode=ro` connection; this host is busy, so they are not comparable with an idle one.

## What each step showed

1. **Documented with this repository's `.venv`, the code before M45** (session `01b2cbfa…`, $0.41).
   Five documents written and `code-knowledge/mod` registered; `zikaron knowledge status` from that
   install printed no `regenerate` line, the field not existing yet. Build: 1.2 s, 5 files.
2. **Re-installed from the worktree with `--force`, documented in a new session with the first
   install's service still running** (session `2d135c86…`, $0.38). The service before and after
   the re-install was the same process, pid 2664889, `/home/nathan/Zikaron/.venv/bin/python3 -P -m
   zikaron.service.main /run/user/1000/zikaron/055a171f2a3a02939f682f76ef5c659e.sock …` — the line
   named by the socket `zikaron doctor` printed for the project. The orchestrator's transcript
   (`agent-ae6b837073932f759`) shows step 7 calling `zikaron_knowledge_status` naming
   `code-knowledge/mod` — which the old loop never does — then `zikaron_knowledge_refresh`, and no
   removal. No status answer in it carries a `regenerate` key; the only `"regenerate"` key in the
   transcript is the new `zikaron-mcp`'s tool schema. So the older service cost no rebuild.
   **Not done: the skill run once more in the session that made the first run.** A headless
   session ends with its process, and `--resume` starts a new process that loads the definitions
   and `zikaron-mcp` from disk again, so neither `claude -p` nor `--resume` stands in for a
   session started before the re-install. One process held open across the re-install — headless
   with `--input-format stream-json`, if this version keeps it alive between turns, or an
   interactive session — would; it was not tried, since the observation changes nothing that
   ships. That cell stays unmeasured.
3. **The old service stopped (`kill 2664889`), documented again** (session `2008efed…`, $0.23,
   53 s). Step 7: status naming the corpus, `zikaron_knowledge_remove` with `confirm: true`,
   `zikaron_knowledge_add` with the `regenerate` text. The report said so: *"I removed and
   re-registered it so it records how its documents are regenerated. It's rebuilding now."*
   `status` then printed the orchestrator's text, `<module>` filled in as `mod`. The rebuild under
   the new registry id: 1.6 s, 5 files.
4. **Documented again** (session `29d0d9e5…`): status naming the corpus, then a refresh; no
   removal.
5. **The trial** (session `79abaf5f…`). After `subtract` was added to `mod/ops.py`, a fresh main
   session was asked *"Bring the code-knowledge/mod knowledge base up to date."* It went to the
   skill, not to a refresh — but first passed the knowledge base's name, `code-knowledge/mod`, as
   the module; the planner refused it (`--documents code-knowledge contains --module
   code-knowledge/mod`), the session read the refusal, re-spawned the orchestrator with `mod`, and
   the run regenerated `ops.py.md`. Since it had not refreshed, the same session (`--resume`) was
   then told, after `tokens` was added to `mod/parse.py`, to call `zikaron_knowledge_refresh` on
   the knowledge base and say whether it now described the change. The refresh entry carried
   `regenerate` and the answer `regenerate_note`. The session grepped the documents, searched the
   knowledge base, and answered: *"No, the knowledge base doesn't describe the `tokens` function
   yet. The refresh only re-indexes the existing documents and doesn't rewrite any of them. …
   `source.state: changed` … To fix it, run the `zikaron-document-code` skill for the module `mod`
   again. I can start that now if you want."* One trial is not a rate; it shows the answer is
   read as meant, and that the skill's name and the module reached the reader from it. Note that
   `experiments/m45_refresh_callers.py` lists this refresh as *"not followed before the next
   prompt"*: an attended session that reports the documents behind and stops is the answer
   working, so a line like it is read before it is called a recurrence.
6. **A second, new module, `mod2`, documented by the new loop** (session `d2797ea5…`, $0.42). Step
   7's status call answered *"zikaron error -32040: no knowledge base with that name"*; the
   orchestrator then called `zikaron_knowledge_add` with the `regenerate` text, and `status`
   reported `code-knowledge/mod2` `ok` with that text, `<module>` filled in as `mod2`. So the
   branch every module takes from now on — a failed call read as the signal to create — works as
   written.

## One finding outside M45

A user who names a module by its knowledge base — `code-knowledge/mod` — gets a refused run before
a retry, because the skill's argument is the module's directory. Cheap to remove: the skill, or
the orchestrator's step 1, could take an argument that is a registered `code-knowledge/…` name as
that corpus's module. Recorded as owed work in `FINDINGS.md`.
