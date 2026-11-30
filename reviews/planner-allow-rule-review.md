# Review — the planner's allow rule and the escaped document name

Artifact: branch `planner-allow-rule` in `/home/nathan/Zikaron-planner-allow`, uncommitted against
`main` at `43d34fc`. Reviewed files: `zikaron/core/code_knowledge/layout.py`,
`zikaron/core/code_knowledge/plan.py`, `zikaron/code_knowledge/apply.py`,
`zikaron/install/entries.py`, `zikaron/install/targets.py`, `zikaron/install/main.py`,
`zikaron/install/code_knowledge.py`, `design/code-knowledge.md` §3.2/§3.4/§5.2,
`design/harness.md` (gates, install rows), `README.md`, `FINDINGS.md`,
`research/planner-allow-rule.md`, `experiments/planner_permission_decisions.py`, and the tests
`tests/test_code_knowledge_plan.py`, `tests/test_install_targets.py`,
`tests/test_install_claude_live.py`.

## Round 1 — 2026-11-29

### Summary judgment

Both fixes are small, land where the failure arises, and are correct as code: the rule names the
one path the orchestrator actually runs, follows `--no-trust-tools` with an absence-conditioned note
exactly as the primary grant does, and the preview path unpacks the new tuple; the escape is a
superset-exact mirror of Claude Code's check (its `.md$` is always true for a document and its
anchor is what the leading-underscore allowance preserves), `source_for` is injective by
construction — the stripped and unstripped candidates cannot both round-trip, since `_*` absorbs
the extra underscore — and the migration of a pre-escape document falls out of the existing move
rule with no new code. The live run and the mutation list are the right evidence. What remains is
documentation drift: one wrong section pointer and one stale lead sentence in the normative
`code-knowledge.md`, a shipped skill sentence that is false under `--no-trust-tools`, and a
denominator in `FINDINGS.md` that nothing re-derives. All cheap; none blocks.

### Findings

1. **[IMPROVEMENT] `design/code-knowledge.md` §3.2 (line 183) points the unescaped-name move at
   the wrong section.** "a document at an unescaped name is an orphan, moved by §3.5's rule to the
   escaped one" — §3.5 is "What it prints"; the move rule ("A moved source moves its document
   instead of regenerating it") is in §3.4, line 238. Change `§3.5's rule` to `§3.4's rule`. The
   pointer test checks that a section exists, not that it is the one meant, so nothing in the gate
   catches this.

2. **[IMPROVEMENT] `design/code-knowledge.md` §3.4 (lines 205–206) still states the identity
   mapping the escape broke.** "judged against the source its own location derives: its path under
   `<documents>` with `.md` removed." That is no longer how the location derives the source:
   `_report.py.md` derives `report.py`, and `report.py.md` derives nothing. §3.2 says so, but §3.4
   is the table's lead sentence and the section `tests/test_code_knowledge_plan.py` cites as
   normative. Suggested text: "judged against the source its own location derives: its path under
   `<documents>` with `.md` removed and §3.2's leading underscore undone, where that mapping gives
   the location back — so a document at a name §3.2 escapes derives no source and is an orphan."

3. **[IMPROVEMENT] The shipped Claude Code skill asserts the planner's rule unconditionally.**
   `zikaron/install/code_knowledge.py` line 593 (and the snapshot
   `tests/fixtures/installed/claude-code/skills/zikaron-document-code/SKILL.md` line 61): "the
   planner's is allowed by the install's own rule". The skill body does not vary with
   `trust_tools`, so a `--no-trust-tools` install ships a prompt stating a grant it withheld — the
   installer's note says one thing and the skill the session reads says the other. Cheapest fix,
   one clause: "the planner's is allowed by the install's own rule, unless the install was made
   with `--no-trust-tools`", then re-render the snapshot with
   `.venv/bin/python -m tests.install_snapshots`. (`README.md` line 818 has the same sentence, but
   line 516 qualifies it for the flag two screens up, so the README is fine as it stands.)

4. **[IMPROVEMENT] `FINDINGS.md` line 79 quotes a denominator nothing re-derives, and the research
   note overclaims the record it rests on.** FINDINGS: "the first refusal in 258 such calls across
   this machine's transcripts." `research/planner-allow-rule.md`'s table sums to 77 planner
   `--apply` calls (1 + 32 + 10 + 34), and `experiments/planner_permission_decisions.py` tallies
   only calls whose `user` record carries a `permissionDecision`. So either 258 counts calls
   without a recorded decision — in which case the note's "Claude Code records on each tool result
   a `permissionDecision`" is false for most of them, and "without a rule every planner call is
   the classifier's" is a claim about the 33 that carry one — or the number is from a count that
   is not in the note. Fix both ends: in FINDINGS drop the number ("the first refusal among the
   planner `--apply` calls in this machine's transcripts, `research/planner-allow-rule.md`"), and
   in the note say which calls carry the record (by Claude Code version, if that is the split) and
   have the experiment print the undecided count beside the decided one, so the denominator is
   re-derivable by the command the note names. `CLAUDE.md`: "Name the quantity before quoting a
   number about it", and a measured fact in FINDINGS carries the command that re-derives it.

5. **[IMPROVEMENT] Two spellings of the planner rule are presented as one rule, and the research
   note's table conflates them.** The installer writes `Bash(<venv>/bin/zikaron code-knowledge
   plan *)`; the headless instructions in `README.md` line 826, `design/code-knowledge.md` §5.2
   line 733 and `research/m40-toy-run.md` §18 give `Bash(<venv>/bin/zikaron code-knowledge
   plan:*)`, and §5.2 line 735 then calls that "the install's own allow rule". Both forms are
   measured to match (M40-6 headless for `:*`, the `~/Memory` live check for ` *`), but
   `research/planner-allow-rule.md` line 17 says M40-6 was "given `--allowedTools` with the
   planner's rule" and line 21 says "The rule's text is the one the installer now writes" — the
   row's rule was the `:*` spelling. Minimal fix: the note's row 4 names its spelling
   (`plan:*`), and §5.2 line 735 reads "the planner's rule — in Claude Code's prefix spelling,
   which matches what the installed `plan *` matches — and `mcp__zikaron` being the install's own
   allow rules". A reader copying the installed rule out of `settings.local.json` into
   `--allowedTools` should not have to wonder whether the different string is a different rule.

6. **[NITPICK] `design/code-knowledge.md` §3.2 line 181: "so the unescaped name could never be
   written by a documenter."** True under Claude Code only; a kiro documenter could write it, which
   is exactly why the brief makes the escape harness-independent. Add "under Claude Code", or
   "could never be written by a documenter there".

7. **[NITPICK] `README.md` line 605, the `--no-trust-tools` row:** "so every Zikaron tool call and
   planner call asks permission" — the planner half is Claude Code's; under kiro the planner is
   decided by the agent's `shell` rule whatever the flag says, and the flag's own help text
   (`install/main.py` line 108) already says "under Claude Code". Add the same qualifier here.

8. **[NITPICK] `design/harness.md` line 603:** "the count being the entries, three since the
   planner's rule" states a number the quoted observation ("pre-approves 2 tool permissions")
   predates and nothing re-observed, and that is one under `--no-trust-tools`. "the count being
   the `permissions.allow` entries" says the mechanism without the tally.

9. **[NITPICK] `README.md` lines 803–805** simplify the escape to "gets a leading underscore,
   `_report.py.md`". A user looking for `_Report.py`'s document will look for `_Report.py.md` and
   find `__Report.py.md`. "one more leading underscore than the source, in any case" costs five
   words.

### What I checked and did not flag

- The pre-escape migration of a corpus written under kiro: `report.py.md` → orphan → moved by hash
  to `_report.py.md`; an old `_report.py.md` for `_report.py` → derives `report.py` → orphan where
  `report.py` is absent, moved by hash to `__report.py.md`; where `report.py` is present too it is
  `invalid` (wrong source) and both are rewritten. Defined and sane; the both-present case is the
  operator's "crazy edge".
- The rule's reach: a prefix rule allows any `--project`, including another directory; the planner
  removes and moves only link-declaring documents under that project's documents directory
  (§3.4, §3.7), which is the blast radius the flag already trades on. Not raised.
- `_merged_permissions` returning a tuple: the preview at `targets.py` line 589 takes `[0]`, and
  `sorted(wanted - present)` makes the appended order deterministic.
- `_moves` requires `movable`, and `relinked` to the same source is a no-op on the link line, so
  the escape move spends no documenter turn, as §3.4 promises.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-11-29

### Summary judgment

All nine round-1 findings are applied as described, and each landed where it was asked: §3.2 →
§3.4 pointer, §3.4's lead sentence now states the mapping the code implements, the skill and its
snapshot carry the `--no-trust-tools` clause, `FINDINGS.md` carries no denominator, the experiment
tallies `unrecorded` by version and the note's arithmetic closes (87 + 115 = 202; 1 + 9 + 33 + 10 +
34 = 87), the two rule spellings are named as one rule, and the README and `harness.md` nits are
fixed. The code is unchanged from round 1 and still correct; the orchestrator passes the planner's
`document` path to each documenter and the README-writer's prompt states the `_` rule, so no agent
derives an unescaped path. What remains is two precision defects the round-1 fixes exposed rather
than introduced — a sentence in normative §5.2 (and the note) that the note's own table refutes,
and a `FINDINGS.md` section that now contradicts the in-progress block about which `.venv`
`~/Memory` runs — plus nits. Close, not shippable as-is.

### Findings

1. **[IMPROVEMENT] `design/code-knowledge.md` §5.2 (lines 713–720) and
   `research/planner-allow-rule.md` line 22 claim more than the table supports.** §5.2: "it let
   every planner `--apply` in this machine's transcripts through until … it refused one" — the
   classifier decided 34 of the 202 calls (33 accepted, 1 refused); 34 were `mode`'s under
   `bypassPermissions` and 115 record nothing. And line 719, "without one every planner call on
   this machine that records what decided it was the classifier's", is false for the 34 `mode`
   decisions, which had no rule either. The note's line 22, "every one without a rule was the
   classifier's", has the same gap against its own row 5. Concrete edits: §5.2 line 714 → "it let
   through every planner `--apply` it decided in this machine's transcripts until, in `~/Memory`
   on 2026-11-29, it refused one as destructive"; line 719 → "where without one every planner call
   on this machine outside `bypassPermissions` that records what decided it was the classifier's";
   note line 22 → "every one without a rule, outside `bypassPermissions`, was the classifier's".
   One more on the same axis: `FINDINGS.md` line 79's "the first refusal among the planner
   `--apply` calls in this machine's transcripts" is re-derived by nothing — the script tallies
   decisions, not outcomes, so the 115 unrecorded results are not checked for a refusal. Either
   narrow it to "among the calls that record what decided them", or have the script also key
   `unrecorded` rows by the result's `is_error`, so a refused-but-unrecorded call would show.

2. **[IMPROVEMENT] `FINDINGS.md` §"Where the stores are" (lines 146–149) contradicts §"Current
   state" step 6 (lines 100–103).** The section says `~/Memory` runs "this repository's `.venv`",
   so an uncommitted edit *here* is live there; step 6 says it has run the worktree's `.venv` since
   the live check. A fresh session resuming to apply this review in `~/Zikaron-planner-allow` would
   read the durable section and conclude the worktree is the safe place to edit code — the opposite
   of the current fact, and exactly the breakage the operator's 2026-11-09 worktree rule exists to
   prevent. One clause at line 147: "run this repository's `.venv` — `~/Memory` the
   `~/Zikaron-planner-allow` worktree's until the planner-allow merge (§"Current state") — an
   editable install …". Remove it when step 6's re-install happens.

3. **[NITPICK] `README.md` lines 516–519** say that under `--no-trust-tools` "a run asks in your
   session per Zikaron call and per planner call", while lines 821–822 say under auto mode the
   classifier decides the command and nothing is put to you. Under the default mode the planner call
   neither asks nor is guaranteed: "and, outside auto mode, per planner call — under auto mode the
   classifier decides it, and has refused it".

4. **[NITPICK] `README.md` troubleshooting table (lines 1064–1079)** has no row for the symptom
   this change exists for. The intentional "stale rule left in place" is only safe if a user can
   diagnose it. Suggested row: "the documentation run reports the planner's command refused |
   Claude Code: `permissions.allow` in `settings.local.json` must carry
   `Bash(<venv>/bin/zikaron code-knowledge plan *)` naming the `zikaron` beside `.mcp.json`'s
   `zikaron-mcp`; an install made with `--no-trust-tools`, or one whose venv has since moved,
   leaves none that matches — re-run the installer".

5. **[NITPICK] `design/code-knowledge.md` §3.2 line 179** states Claude Code's refusal with no
   version, while `tests/test_code_knowledge_plan.py` line 39 pins the regex to 2.1.326 and the
   project's rule is that harness versions are recorded. Add "(Claude Code 2.1.326)" after "named
   so", and one clause naming what detects a widened list: "a name it comes to refuse that this
   list does not escape surfaces as a source reported by name after three attempts (§5.2)". That is
   the freshness story for this claim, and it is already true — only unstated.

6. **[NITPICK] `FINDINGS.md` lines 89 and 98**, "three mutations caught" (twice): process
   narration `CLAUDE.md` §"Project memory" sends nowhere, and the block will be archived whole.
   Drop both phrases.

### What I checked and did not flag

- `install/code_knowledge.py` lines 140–142 and 288 state the `_` rule to the README writer, and
  the spawn block (line 433) hands each documenter `Document: <root>/<document>` from the planner's
  item, so no prompt derives a document path from a source name on its own.
- `design/kiro-gaps.md` needs no row: under kiro the planner is already the agent's `shell` rule,
  and the escape applies on both harnesses.
- The experiment's command filter (`"code-knowledge plan" in command and "--apply" in command`)
  would also count a `grep` whose arguments hold both strings, plausible in this repository's
  transcripts; it could inflate row 3's 33 but changes no decision the note supports, so per the
  operator's line on research notes it is not raised as a finding.
- `_merged_permissions` under `--no-trust-tools` with the rule already present (hand-added, as in
  `~/Memory` before the install) emits no note, which is right: nothing was withheld.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-11-29

### Summary judgment

All six round-2 findings are applied as asked and the prose now agrees with the evidence it cites:
§5.2 and the note claim only what the table's classifier rows support (34 decided by the
classifier, 33 let through, 1 refused; the 34 `mode` decisions and 115 unrecorded results
excluded by "it decided" and "outside `bypassPermissions`"), `FINDINGS.md`'s refusal sentence is
scoped to the calls that record their decider, §"Where the stores are" and step 6 now say the same
thing about `~/Memory`'s `.venv`, the README's `--no-trust-tools` passage distinguishes the
ask-outside-auto-mode case from the classifier's, the troubleshooting table has the row, §3.2
records the harness version and names what surfaces a widened list, and the two "three mutations
caught" phrases are gone. No file under `zikaron/` or `tests/` moved since round 2 and the code is
still correct for every case I could construct — the escape is a complete mirror of Claude Code's
check (any base name the harness refuses starts with one of the four words, and every such source
name matches `_*word` and is shifted), `source_for` is injective, the pre-escape orphan is moved by
hash with no new code, and the re-run test at `tests/test_install_targets.py:1733` covers the
planner note's absence condition since both notes share the `was **not** added` phrase it asserts
is absent. One user-facing imprecision remains, trivial.

### Findings

1. **[NITPICK] `README.md` lines 804–806 state the escape's trigger without "leading underscores
   aside", so the `_report.py` case reads as unescaped.** "a file whose name begins `report`,
   `summary`, `findings` or `analysis`, in any case, gets one more leading underscore than the
   file has — `_report.py.md` for `report.py`". `_report.py` does not *begin* `report`, so a user
   reading this looks for `_report.py.md` and finds `__report.py.md`; §3.2 and the documenter's
   prompt both carry the qualifier. Edit: "a file whose name, leading underscores aside, begins
   `report`, `summary`, `findings` or `analysis`, in any case, gets one more leading underscore
   than the file has — `_report.py.md` for `report.py`, `__report.py.md` for `_report.py`".

### What I checked and did not flag

- `judge` (`core/code_knowledge/plan.py:162`), `_moves` (:184, :199) and `_item` (:212, :294)
  all route through `Layout.source_for`/`document_for`; nothing in `plan.py`, `apply.py` or the
  prompts derives a document path from a source name on its own, so the escape has one owner.
- `tests/test_code_knowledge_plan.py:337` asserts every escaped name fails the mirrored Claude
  Code regex, and the parametrize includes `my_report.py`, `report/x.py` and `__init__.py` as the
  unescaped controls, so dropping a word from `_REFUSED_NAME` or widening it to a substring match
  both fail a case.
- `zikaron doctor` does not check `permissions.allow` for the planner's rule. The install re-adds
  it on any re-run and the troubleshooting row names the symptom and the fix; a doctor check would
  be a `design/distribution.md` change for a stale-venv case the operator's line discounts. Not
  raised.
- The escape routes a legitimate documentation write around a harness heuristic aimed at subagents
  that write reports instead of returning them. It is a design-time naming rule the planner
  applies, not a per-call dodge by the subagent, the `Edit` route was declined for the right
  reason, and §3.2, the README and the note all say what is done and why. The operator chose it
  ("fold option 3 into the PR"); nothing further to add.
- The §5.2 "until … it refused one" sentence is chronological and the note's table is not dated
  per row; the 33 accepted classifier decisions are in projects whose runs predate 2026-11-29, so
  the sentence holds, and the note's command re-derives the counts.
- `design/kiro-gaps.md` and `design/overview.md`'s D39 row need nothing: the rule is an installer
  value behind the seam with kiro's equivalent already the `shell` rule, and the escape is a naming
  detail of `design/code-knowledge.md` §3.2 rather than a decision.

VERDICT: APPROVED
