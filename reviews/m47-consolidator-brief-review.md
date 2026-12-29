# Review — M47 brief: the skill spawns the next consolidator, and an unchanged entry is promoted by reference

Artifact: `design/build-plan.md` §"M47 — A consolidator stops partway through a large backlog: …"
(lines 10384–10513, to the line before §"Standing notes for whoever picks this up"). Tree: the
`m47-consolidator` worktree at `1b9e40d`. Reviewer: memory-reviewer.

## Round 1 — 2026-12-29

### Summary judgment

Both fixes are the right things to build for the case named, and by-reference is sound against the
ladder: rungs 2–6 are untouched, the form becomes decidable from the arguments alone, and every
failure direction of the status line is the safe one — a missing or wrong line stops the loop or
costs one spawn, never a row. Two things keep it from being built from as written. The loop is
specified with Claude Code's run mechanics only; under kiro each next consolidator takes the
previous one's run over and replans, which the brief does not say, does not carry into the
normative text that calls a takeover the evidence of a human's second invocation, and does not
close for a consolidator that was displaced. And the done-when's live run can be met without the
skill ever spawning a second consolidator, on a backlog that is being consumed as this is written.
Every fix below is a few sentences of the brief; none asks for new machinery.

**What was and was not checked.** This agent has no shell, so nothing was run. Read: the section;
`zikaron/core/consolidation/{verbs,authorization,serving,planning}.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/service/params.py`,
`zikaron/mcp/{consolidator,spill}.py`, `zikaron/install/assets.py`,
`zikaron/core/indexing/{writes,encoder}.py`, the error specs in `zikaron/core/errors.py`;
`design/architecture.md` §§"Consolidator tool surface", "Consolidation lifecycle", "Errors",
"Validation precedence", "Service RPC surface", "What the shared label affects";
`design/harness.md` §§"Tool gating", "Consolidation ownership under a shared MCP process";
the pins in `tests/test_mcp_tool_descriptions.py` and `tests/test_install_assets.py`; §M34, §M45
and §M46 of the build plan. From transcript `a7e8d588` I read only the `gist` arguments of its
single-`absorb` promote calls, for finding 4's count; none is quoted here.

### Findings

1. **[BLOCKER] The loop is specified with Claude Code's run mechanics. Under kiro it is a takeover
   per consolidator, which the brief does not state, does not carry into the normative text, and
   does not close.**
   `build-plan.md:10432-10435` gives the reason for one-at-a-time as "Two consolidators of one
   session are served the same run (`design/harness.md` §"Consolidation ownership under a shared
   MCP process")", `:10430-10431` says "a fresh consolidator continues where it stopped", and
   `:10441` concludes "Both harnesses share the skill body and the prompt, so neither gains a gap."
   The cited section is Claude Code's alone. Under kiro a consolidator's server is a process of its
   own (`architecture.md:2019-2031`), so its `_PlanBridge` starts `UNPLANNED` and calls
   `memory_plan_groups` before its first serve (`mcp/consolidator.py:103-182`). That call "takes
   the run over, whoever holds it and whether or not the lease has passed" (`architecture.md:1934`),
   closes the stopped consolidator's unexpired run `taken_over` because the pid differs
   (`planning.py:43-54`), and plans from scratch. So under kiro N consolidators are N runs, N plans
   and N−1 `taken_over` closes. No row is at risk either way. What is missing:

   a. **Normative text this makes false, none of it matched by the sweep's predicate at
      `:10482-10484`.** `architecture.md:2019-2029` — the bridge "buys what it claims only if the
      consolidator's MCP client starts **once per skill invocation**, so that one startup means one
      human action", and its bound means "at most one per human action"; `:1950-1954`, `:1232-1236`
      and `:2501-2503` — "a human invoking the skill again is the only available evidence that its
      holder has stopped"; `:2044-2048` and `planning.py:46-50` — a `taken_over` run is a displaced
      worker that "discarded work in progress", the likeliest case "a user retrying the skill".
      After M47 the likeliest `taken_over` under kiro is the loop's next consolidator closing a
      finished worker's run, nothing discarded, no human involved.
      *Edit*: in "What ships" item 1, replace the sentence at `:10433-10435` with both mechanics —
      "Under Claude Code the next consolidator is served the same run (`design/harness.md` §…).
      Under kiro its client takes the stopped one's run over and replans what is left
      (`design/architecture.md` §"Consolidation lifecycle"), recorded `taken_over`. On both, the
      session that waits is what keeps two from overlapping." Add `design/architecture.md`
      §"Consolidation lifecycle" and `planning.py`'s docstring to the Normative line, and to the
      done-when sweep a second predicate: "or that a takeover is evidence of a human's second
      invocation, or that a consolidator's client starts once per invocation". The skill body is
      shared, so its sentence to the session must be true on both or give no mechanism.

   b. **Under kiro the respawn is itself a takeover, so a displaced consolidator must not be able to
      report `Run not finished` — and today nothing tells it what to do.** A consolidator whose run
      another session's consolidator took learns it as `group_expired` on its next write: "that
      group's consolidation run is not active for this caller" (`core/errors.py:234-242`), with no
      recovery in the message, none added by `mcp/errors.py`, and no mention of `group_expired`
      anywhere in `CONSOLIDATOR_PROMPT` (`assets.py:70-219`). Of the three status lines at
      `:10425-10428` a consolidator that stops there, having handled a group, has only `Run not
      finished` to write, and `:10435-10436` then spawns the next. Under kiro that takes the other
      session's live, human-invoked run over with nobody behind the decision — what
      `serving.py:369-373` and the skill's own §"If a run reports `busy`" exist to prevent — and
      that session's loop does the same back. Under Claude Code the respawn is told `busy` (its
      bridge is `READY`) and the cost is one spawn. Likelihood is low — two sessions consolidating
      one store under kiro — and the fix is one sentence, which is why it is worth taking.
      *Edit*: add to the prompt bullets at `:10425-10431` — "On `group_expired` it calls
      `zikaron_memory_next_group` once more and reports by that answer. `{"busy": true}` at any
      point is `Run busy`, whatever was handled before it; `Run not finished` is only for a stop the
      consolidator chose between groups." Add it to the pinned-prose invariant at `:10476-10477`.

   c. **Three consequences to state, so the build does not meet them as surprises.** Under kiro
      `<n>` at `:10427` is the closed run's count, not the next plan's. Each kiro spawn pays a plan
      (12.2 s per 284 rows, `architecture.md:1893`). And `serve_count` starts over at each
      takeover, so `max_group_serves` no longer bounds a group's redelivery across the loop there;
      the "handled no group" closure at `:10437-10438` is what does.

   d. **Evidence.** The live run at `:10485-10489` is Claude Code's. For kiro, name the hermetic
      test — two consolidator-mode clients in sequence against one service, the second's first
      `next_group` closing the first's run `taken_over` and serving only the rows the first left
      undispositioned (§M12's takeover test may already be it; say so) — or say that kiro's loop is
      not run live and why.

2. **[BLOCKER] The done-when's live run can be met without the skill spawning anything.**
   `:10488-10489`: "It is stopped once a second consolidator has finished a group, or at `Run
   finished`." A first consolidator that reports `Run finished` satisfies that, and item 1 — whose
   only possible evidence is a live session reading a report and spawning — has then been shown
   nothing. A consolidator stops only when its context fills, so the run needs a backlog that fills
   one: the observed one took four groups of 22–70k characters. The copy is of `~/Memory`'s store,
   where consolidators are being re-run against that backlog now (`:10402-10403`), so a copy taken
   at build time may hold none of it, and the next one that size is days of journal away.
   *Edit*: "…on a `VACUUM INTO` copy of `~/Memory`'s store **taken while a backlog is open — today,
   kept under `~/ZikaronTesting/`, its journal row count and the first `remaining_groups`
   recorded** … **It counts only if at least one report opening `Run not finished` was followed by
   a spawn the session made unprompted**; a run whose first consolidator reports `Run finished`
   shows nothing and is repeated on a larger backlog." The observed consolidator handled four
   groups, so ten or more open leaves room. Record each consolidator's status line verbatim.

3. **[IMPROVEMENT] "What closes the operator's condition" claims more than the ladder proves, in
   the regime this milestone is about.** `:10418-10419`: "naming the entry correctly requires
   having read that payload". What the ladder proves is that the entry was *served* to this
   consolidator at that version: a receipt exists (`serving.py:215-236`). In the observed run every
   payload was spilled, so the serve delivered a pointer and reading was a paged `Read` the prompt
   asks for (`assets.py:262-268`). Every write response lists `remaining_uuids` — the members not
   yet decided, read or not — and a never-amended entry's version is 1 (`ddl.py:70`). So a
   consolidator can name `{uuid, expected_version: 1}` for an entry on a page it never read, or
   whose text is no longer in its context, and pass every rung. Today that is impossible for an
   in-place promotion, because retyping the text is itself the proof it was in context; it is
   possible for `discard`, which has always rested on exactly this evidence.
   That is not a reason against building it. It is a reason to state the claim at its width, since
   the operator's approval at `:10395-10397` is conditional on it — *edit* `:10415-10420`: "the
   ladder proves the entry was served to this consolidator at its current version, by the serve or
   by a conflict response, which is what `discard` has always rested on; that its text was read is
   the prompt's, and the retyping that proved it is what this form gives up" — and to measure it
   rather than argue it, since the live run and the prediction already read transcripts. *Edit*
   `:10485-10489` and `:10494-10497`: "and, for every by-reference call, whether the entry's text
   was in that consolidator's context before the call, in the inline payload or in a `Read` result
   covering it." One count; any miss is the finding the operator's condition asks about.

4. **[IMPROVEMENT] "What would show a cost" has no baseline, no bar and no owner, and its
   contingency names a refusal with no predicate.** `:10497-10501`.
   - The in-place share is 18 of 20 at baseline, so it cannot rise enough to show anything. Report
     it; do not list it as an indicator.
   - The marked share among in-place promotions has a baseline available now. By my reading of the
     18 calls' `gist` arguments against `VERDICT_MARKER`, 2 of 18 match, both on its dash
     alternative — re-derive it by running the regex over them, and state it beside M34's 4 of 33
     kept (`:4504`).
   - `FINDINGS.md` §"How the next review should be briefed": "Size a preregistered bar to the
     decision it forces." This one forces one — `:10500-10501` — so give it a bar and an n. A
     consolidation with 20 or more groups open yields on the order of a hundred in-place
     promotions; M34's amended bar fits as it stands: read every in-place-promoted gist, and more
     than one in ten carrying a verdict, or any carrying an order (which the regex cannot match,
     `:4505-4507`), triggers the follow-up.
   - "the condition moves from description to refusal": refusal by what test? `VERDICT_MARKER` is
     "a floor for reading, not a classifier" (`experiments/m34_gist_replay.py:35-37`) and D2 bars a
     model on that path. Say what a refusal would check, or leave the follow-up open. The likelier
     one is the cost this milestone itself creates: after it, keeping a gist costs about a hundred
     characters and correcting one still costs the whole content retyped, about 3,200, where today
     the two cost the same. A new-record promotion that takes the gist and leaves the content by
     reference would remove that asymmetry, and `:10443-10445` refuses exactly that shape as
     `bounds`. Name it in the scope fence as declined or deferred, so the refusal is a decision.
   - Owner and falsifier, as §M46 gave its own (`:10366-10368`): "on landing, `FINDINGS.md` §"Owed
     work" gains an entry — once `~/Memory` is re-installed and next consolidates with 20 or more
     groups open, read its transcripts for …". And say what refutes the prediction at
     `:10494-10497`, since "or on one of its stated conditions" admits nearly any ending: a report
     opening `Run not finished` with a group handled that no spawn followed, or an in-place call
     carrying prose to a server of this release.

5. **[IMPROVEMENT] Tokens and characters are mixed, and the cost of one invocation after the
   change is not stated.** `:10400` gives the stop at 139k *tokens*; `:10408-10409` and
   `:10507-10508` account for 219k *characters*, on the order of 60–70k tokens (my estimate; the
   transcript's usage fields have the figure). So payloads and retyping are about half of that
   context, and the 57k characters by-reference removes about a tenth of it. Say it in tokens —
   output tokens saved per consolidator, and that share of the 138,645 — so nobody reads
   by-reference as what lets a consolidator go further; `:10502-10503` half-says it.
   And one invocation now runs the whole backlog unattended: at the observed four groups a
   consolidator, about thirty consolidators for 120 groups. State what `a7e8d588` cost from its
   usage totals, times that, and the wall time, since the invoking session waits throughout. The
   operator asked for this loop, so it is a figure to state, not a cap to add. The skill's "A large
   journal may take several minutes and many tool calls" (`assets.py:375`) is then false and
   belongs with what the skill body restates.

6. **[IMPROVEMENT] The stored-gist refusal is a `bounds` decided from store state after the
   receipt is spent; settle its rung, its payload and its retry here rather than in the build.**
   `:10449-10456`.
   - *Rung.* "after the row is loaded and version-checked" leaves it before or after rungs 5 and
     6, and "the order is part of the contract" (`architecture.md:2257`). Proposed: last — after
     rung 6, immediately before the mutation — so no other rung's answer depends on the spelling,
     and the token count is disclosed only to a caller that passed the receipt check.
   - *Retry.* It is the first `bounds` a consolidator verb raises inside its transaction, after
     `receipts.spend` (`authorization.py:192-213`). `in_one_transaction` rolls back all but the two
     carve-out codes, so the receipt should survive, and "so the consolidator authors a shorter gist
     in the new-record form" (`:10453`) depends on it. Add the invariant: "a by-reference call
     refused for the stored gist changes nothing, and the new-record call that follows at the same
     `expected_version` succeeds."
   - *Payload.* The prompt is to teach that a refusal "for a missing `gist` or `content`" is an
     older server (`:10461-10462`), whose `require_str` answers `bounds` with `field: 'gist'`
     (`params.py:61-66`). The stored-gist refusal is `bounds` on `gist` too, with the opposite
     remedy. Have the brief require that the two are told apart by the limit each names.
   - *Which bounds.* `prepare` enforces two on a gist, characters first (`writes.py:163-166`).
     Say whether by reference holds the stored gist to `GIST_MAX_CHARACTERS` too, so "in both
     spellings" (`:10449`, `:10473`) is true of both bounds or names the one it means.
   - *The shape rule.* Both omitted with an empty `absorb` is `bounds` here, where an empty list is
     `not_in_group` today and "this ladder does not re-decide" it (`architecture.md:2302-2303`).
     Right as a rung-1 rule; but that sentence and the error table's `bounds` and `not_in_group`
     rows are then the build's to rewrite, and none matches the sweep's predicate. Name them.

7. **[IMPROVEMENT] The brief does not say whose wording the three shipped texts are.**
   `:10386-10389` lists the prompt, the skill body and the description as "written by the build".
   Every earlier brief that touched a shipped prompt says whose — §M34 `:4458-4459`; §M40-4 `:7213`,
   "as every shipped prompt's is"; §M45 `:9732` — or records the exception (§M40-6 `:7621`).
   *Edit*: "This brief specifies what each text must carry. The final wording of the prompt's
   additions, the skill's loop and the description is memory-reviewer's, written into the build
   review before the code that ships it" — or the exception, stated.
   Three existing sentences contradict a legitimate stop and are not on the list at `:10429-10431`:
   the spawn prompt both harnesses give, "Work through every group until … `{"done": true}`"
   (`assets.py:385-386`, `:405-406`), which `:10436` says is reused unchanged; "you exit when it is
   done" (`:72`); and "When the run is done, report" (`:216`).

8. **[IMPROVEMENT] "so the tree stays at `0.4.7.dev0`" (`:10391-10392`) is not this tree.**
   `pyproject.toml:11` at `1b9e40d` reads `0.4.6`, and this worktree's `FINDINGS.md:70-71` says
   "the next change moves the tree to `0.4.7.dev0`". If M47 is that change its commit moves the
   version; if not, it branches after the one that does. Built as written from this worktree it
   lands code on a tree reporting a released number, the hazard `CLAUDE.md` names.
   *Edit*: "No schema version moves, so the next release is a patch: the tree is at `0.4.7.dev0`
   when this lands, and this commit moves it there if it still reads `0.4.6`."

9. **[NITPICK] Give the loop's decision a precedence.** `:10435-10440` lists the closing
   conditions as alternatives: a consolidator answered `{"done": true}` on its first call both
   "handled no group" and reported `Run finished`. Say the status line is read first and "handled
   no group" qualifies `Run not finished` only. Say whether "handled" means a group completed or
   any member dispositioned. And `Run not finished: 0 groups remain` — stopped after the last
   group without the closing call — costs one more spawn; accept it in a clause or tell the
   consolidator the closing call is cheap.

10. **[NITPICK] `:10412-10413`, "a single byte copied wrong silently turns a promotion in place
    into a new record": say whether it was observed.** The 18 calls' `promote` events, or each
    response's `uuid` against its `absorb` uuid, answer it, and "none of the 18 did" is worth as
    much as a count.

11. **[NITPICK] By reference, the first encoder call is the token count inside the write
    transaction.** Today `prepare` has always touched the encoder before `BEGIN`. After a service
    restart inside a run that count waits on a model load under the write lock, which is why
    `next_group` waits on `encoder_load.failure` before taking the writer
    (`dispatch_consolidation.py:198-199`). It needs a restart mid-run, so it is unlikely; the same
    one line in the promote handler closes it, and `verbs.py`'s module docstring on the preflight
    is being rewritten here anyway.

VERDICT: NEEDS_CHANGES

## Round 2 — 2026-12-29

### Summary judgment

Round 1's eleven findings are each applied, and I checked the applications against the code rather
than against the summary of them: both harnesses' mechanics, the last-rung stored-gist check and
the rollback that leaves its receipt, the `not_in_group` deviation, the pinned copy, the version
sentence. The brief is buildable, and every failure direction I traced is still the safe one. Two
things keep it short of shipping. The operator's condition is now stated at its true width —
served, not read — but no shipped text is required to carry the read condition for this form, the
check that measures it has no pass condition, and its failure has no consequence. And the one new
prompt sentence that can multiply the loop's cost, that stopping between groups is legitimate, has
no check for over-firing, with the number that would show it explicitly set aside. Both are a few
sentences of the brief. The rest are nits.

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10598); `zikaron/core/consolidation/{verbs,authorization,serving,planning,runs}.py`,
`zikaron/service/{dispatch_consolidation,params}.py`, `zikaron/mcp/consolidator.py`,
`zikaron/install/assets.py`, the gist bounds in `core/indexing/chunking.py`, the carve-out in
`core/store/transactions.py`; `design/architecture.md` §§"What the shared label affects",
"Consolidator tool surface", "Consolidation lifecycle", "Errors", "Validation precedence";
`design/harness.md`'s table, §"Subagents" and §"Consolidation ownership under a shared MCP
process"; `design/schema.md` invariant 17's prose; §M34 of the build plan; the test names in
`tests/test_consolidation_planning.py` and the promote pin in
`tests/test_mcp_tool_descriptions.py`; `VERDICT_MARKER`. From transcript `a7e8d588` I matched
`gist` arguments only, to see which alternative of the regex the two hits are on; none is quoted
here.

### Findings

1. **[IMPROVEMENT] The operator's condition is measured, but nothing that ships asks for it, the
   measurement has no pass condition, and its failure has no consequence.**
   `build-plan.md:10433-10444`, `:10509-10513`, `:10537-10538`, `:10551-10554`, `:10565-10568`.

   a. **"That the text was read stays the prompt's" (`:10442`) — in which sentence?** Item 2's two
      text bullets require the description to keep the authoring-rules condition, and the prompt to
      teach omitting both and the older-server fallback. Neither is required to say that by
      reference is for an entry whose gist and content the consolidator has read in full. The only
      sentence that bears on it is the spill guidance's "to its end" (`assets.py:266-268`,
      `:300-303`), written when retyping enforced it. And this milestone is what puts pressure on
      it: the prompt says never to stop inside a group (`assets.py:88-90`) and "when in doubt,
      keep" (`:120`); item 1 tells a consolidator its context is filling; every write lists
      `remaining_uuids`; and after item 2, naming one of those at version 1 costs a hundred
      characters and finishes the group. The project has measured where such a condition binds —
      `tests/test_mcp_tool_descriptions.py:136-139`: "Stated only in the prompt's authoring
      section, the condition did not bind … The description is read as the call is built, so it
      carries both the fact and the condition."
      *Edit* `:10509-10511`: "…keeps the condition the test pins and adds a second — by reference
      only for an entry whose gist and content it has read in full; a uuid known from
      `remaining_uuids` alone is not one — within the 1,900-character budget." The description is
      about 1,300 characters today by my count of its docstring, so there is room. Add to the
      pinned list at `:10537-10538`: "the read condition of the by-reference form, on the
      description and in the prompt".

   b. **The live run records the check and says nothing about a miss.** `:10551-10554` — "It
      records … whether the entry's text was in that consolidator's context before it". Recording
      is not a criterion. *Edit*: "Any by-reference call whose entry's text was not in context
      stops the build and goes to the operator: the condition failed before anything shipped."

   c. **Refutation 3 ends at "the operator's condition, failed" (`:10567-10568`).** The bar beside
      it either names its follow-up or says why none is chosen; this says neither, and
      `CLAUDE.md` §"Project memory" asks that a defect carry the fix. Proposed, to state and not
      to build: "Then the by-reference spelling comes out of the prompt and the description — the
      server goes on accepting it — until reading is checkable from the call: a short per-record
      value the payload carries after each entry's content and the call echoes, which a uuid from
      `remaining_uuids` cannot supply." A plain withdrawal is the other answer; name one.

   d. **Define "in context" so two readers get the same count.** `:10439-10440` names "whose text
      has left its context" as a case, and the check as worded cannot see it. *Edit*: "in context:
      the entry's gist and content appear in a tool result of that consolidator's own transcript
      before the call, and after its last compaction if it compacted."

   e. **The Decisions line (`:10404-10407`) quotes the approval with its parenthesis, "I think in
      current flow we know that it did".** The brief's own finding is that the current flow knew it
      by the retyping this form removes. If the operator has since accepted "served, with reading
      asked for and measured", record that in his words on that line. If not, it is his to answer
      before item 2 is built — one question, not a redesign.

2. **[IMPROVEMENT] The stop sentence can over-fire, and the number that would show it is set
   aside.** `:10454-10456` makes stopping legitimate "when its context is filling"; `:10427-10431`
   prices the loop at four groups a consolidator. The loop's cost is inversely proportional to how
   far each consolidator goes, and under kiro each stop is also a replan and a `taken_over` close.
   The one new sentence can move that: a consolidator that reads it as permission stops at a third
   of the context the observed one reached, and thirty consolidators become ninety.
   `:10577-10579` sets groups per consolidator aside because "payload size moves [it] more than
   retyping did" — true of item 2, and silent about item 1. Context at stop does not depend on
   payload size, has a baseline (138,645, `:10421`) and is already recorded by the live run
   (`:10551-10552`). `FINDINGS.md`: "Size a preregistered bar to the decision it forces" — and
   this forces one, the wording going back.
   *Edit*, done-when: "A consolidator that stops by choice, having completed a group, with its
   context under half of `a7e8d588`'s 138,645 tokens sends the stop sentence's wording back to
   memory-reviewer before the build ships." And in "What would show a cost": the same reading at
   `~/Memory`'s next consolidation, opening a wording fix. Another fraction is fine; what matters
   is that one is written before the run.

3. **[NITPICK] The `group_expired` rule names one cause of three and has no answer for a served
   group.** `:10456-10458`: "On `group_expired` — its run was taken over — it calls
   `zikaron_memory_next_group` once more and reports by that answer." The code is raised for a
   closed run, a foreign owner, or a lapsed lease (`architecture.md:2403`), and on a lapsed lease
   the owner's next `next_group` replans and **serves a group** (`serving.py:375-377`;
   `architecture.md:2081-2084`, `:2206-2210`), which no status line fits. Thirty idle minutes makes
   it rare and the outcome is harmless, so this is wording. *Edit*: "On `group_expired` it calls
   `zikaron_memory_next_group` once more and goes on by the answer: a group is worked as any other,
   `{"busy": true}` is `Run busy`, `{"done": true}` is `Run finished`."

4. **[NITPICK] "so the loop never takes over a run some other session is driving" (`:10485-10487`)
   is wider than what the rule gives.** Under kiro the next consolidator's bridge plans
   unconditionally (`mcp/consolidator.py:134-182`). A consolidator displaced after its last call
   learns nothing, reports `Run not finished`, and its successor takes the other session's run.
   The window is seconds, the cost is reasoning in flight on one group, and that session's loop
   then closes on `Run busy`, so nothing oscillates — **no mechanism is wanted**. But the sentence
   goes into `architecture.md`. *Edit*: "so a loop whose consolidator learned it was displaced
   stops. One displaced after its last call cannot learn it, and its successor takes the run back
   — accepted: it needs two sessions consolidating one store under kiro within seconds of each
   other, and costs reasoning in flight, never a row."

5. **[NITPICK] The status line and the closing conditions, `:10449-10470`.**
   - The loop decides on two things, the line and "completed at least one group", and only one is
     in the line. Put the count there — `Run not finished: <k> groups completed, <n> remain.` — so
     the decision reads from one pinned line and not from the report's prose.
   - A consolidator stopped by a tool error it can describe (`store_busy` past its patience, a
     `failed` bridge) still writes a report, and none of the three lines is its. Say that such a
     report opens with no status line, or give it a fourth. Both are safe; unsaid, it will pick
     `Run not finished`.
   - "a report with no status line — an error ended that consolidator" has a second cause: a
     session begun before the re-install still holds the old definition, whose report has none.
     One clause, so the skill does not tell the user of an error that did not happen. The same
     clause in the prediction (`:10562-10563`) and the owed entry (`:10580-10582`):
     "re-installed, in a session started after it" — otherwise "the operator re-invokes nothing"
     fails for a reason the design does not own.

6. **[NITPICK] The bar's baseline is in the regex's unit and the bar in reading's,
   `:10571-10574`.** 2 of 18 is already over one in ten, so the two sentences read as a bar tripped
   before the change. State how many of the 18 carry a verdict, and how many an order, by reading;
   they are in hand.

7. **[NITPICK] The live run, `:10547-10557`.**
   - "is repeated on a larger backlog": `~/Memory`'s is being consumed and the copy is pinned, so
     name where a larger one comes from — `experiments/m34_gist_replay.py` seeds a journal from a
     store's remembered rows, and can take the copy as its source.
   - Say who invokes it. The consolidator's first `Read` of a spill file asks
     (`design/harness.md`'s "Reading a spilled payload" row, left live on purpose), a headless run
     refuses an ask, and the observed payloads all spilled. §M34 named the operator.

8. **[NITPICK] The owed entry's trigger is an event nobody watches, `:10580-10582`.** Give it the
   query that says whether it has fired — `consolidate_run` `planned` events in `~/Memory`'s store
   with `n_groups` of 20 or more, after the re-install — or a date, as §M46's entry had.

9. **[NITPICK] Three lists.**
   - The invariants (`:10518-10538`) have no line for the encoder-load wait of `:10507-10508`;
     `tests/test_service_dispatch.py` already drives a loading encoder.
   - The Normative line (`:10391-10392`) lists §"Errors"' `not_in_group` row, which
     `:10491-10492` leaves as it is.
   - What a `taken_over` run means is also stated in `core/consolidation/runs.py:51-55`,
     `core/events.py:160-165` and `design/schema.md:1837-1841`. The sweep's predicate reaches
     them; `planning.py`'s being the only one named reads as the list.

VERDICT: NEEDS_CHANGES

## Round 3 — 2026-12-29

### Summary judgment

Round 2's findings are each applied, and I checked them in the section rather than from the list:
the read condition is on both surfaces and pinned, both stop-the-build results are written, the
status line carries its count, the baseline is by reading, the owed entry's trigger is a stored
event. One of them carries a wrong pointer that was mine (finding 3). The brief still cannot ship,
for a reason neither earlier round found because both read one consolidator: **the transcript the
brief cites holds a second consolidator, spawned thirty seconds after the first one's report, that
took the rest of that backlog — about 116 groups — in one context to roughly 966k tokens, was
compacted once by the harness, inside a group, and reported the run finished.** So the first one
stopped at about a seventh of the window it had; the backlog cost two consolidators and 45
minutes, not thirty and two hours; and the stop sentence, its bar and the live run's counting rule
are written for a consolidator whose context fills after four groups, which is not what happened.
Item 1's loop and item 2 both survive that — the stop still waited on a person, and the retyping is
still waste — but what the stop sentence is *for* is now a choice the brief has to state, and it is
the operator's, since his approvals were given on "its context overfills".

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10629); `zikaron/install/assets.py`, `zikaron/mcp/{consolidator,spill}.py`,
`zikaron/core/consolidation/{verbs,authorization}.py`,
`zikaron/service/{dispatch_consolidation,params}.py`; `design/architecture.md`'s promote entry,
the takeover and bridge paragraphs and the consolidator ladder; `design/harness.md`'s "Reading a
spilled payload" row, §"Subagents" and §"Consolidation ownership under a shared MCP process";
`design/code-knowledge.md` §5.2; `design/schema.md`'s event rows;
`experiments/m34_gist_replay.py`'s `seed`; `tests/test_install_takeover.py` and the two tests that
set `encoder_load`. From `~/Memory`'s transcripts I matched structural fields only — tool names,
`usage` counters, `remaining_groups`, `group_complete`, timestamps, record origins, the two
consolidators' `.meta.json`, and the opening of the second one's report. No memory's prose is
quoted, and every figure below names the pattern that re-derives it. **Not established**: whether
`a7e8d588` was shown its token usage; the quality of what `a25ec294` decided at high context; and
whether the text of the entry it promoted after the compaction survived in the summary.

### Findings

1. **[BLOCKER] The cited transcript's second consolidator contradicts "What was found", the cost
   figure, the stop bar and the live run's counting rule.**
   `build-plan.md:10413-10435`, `:10462-10464`, `:10574-10583`, `:10605-10607`.

   **The evidence**, all in
   `~/.claude/projects/-home-nathan-Memory/86be0e2c-6337-4ac5-a19d-83b5b42589ee/`:
   - `subagents/agent-a25ec294b4d1116c6.meta.json`: `agentType` `zikaron-consolidator`,
     `description` "Consolidate the memory journal, run 2", `model` `claude-sonnet-5-5` — as
     `a7e8d588`'s. Launched 06:43:49Z.
   - The session's notification for it (session transcript line 128025):
     `<subagent_tokens>574004</subagent_tokens><tool_uses>411</tool_uses><duration_ms>2437333</duration_ms>`
     — 40.6 minutes. `a7e8d588`'s reads `139593`, `27`, `218486`.
   - `\"remaining_groups\":N` in its tool results runs from 115 down to 0, and its report opens
     "Consolidation run finished: `zikaron_memory_next_group` answered `{done: true}`" and counts
     "roughly 120 groups across two run ids".
   - Its last request before the boundary carries `cache_creation_input_tokens` 9,895 and
     `cache_read_input_tokens` 956,072 (its transcript, line 1434): a context of about 966k
     tokens. Line 1440 is `"subtype":"compact_boundary"`, 07:11:38Z; the next request carries
     89,590 and 7,752.
   - **The boundary fell inside a group.** Line 1429 asks for one; two merges (1435–1439) each
     answer `group_complete: false` with a uuid still in `remaining_uuids`; then the boundary; the
     first call after it is a promote answered `version: 1`, `group_complete: true` (line 1503) —
     a new record authored for the member that was undecided when the context was replaced.
   - 244 lines name a `next_group` call and 63 a `Read` (each call is recorded more than once), so
     most of its payloads arrived inline. `a7e8d588`'s four groups were the heavy ones.

   **What it changes:**

   a. **The diagnosis (`:10413-10430`).** `a7e8d588` did not run out of context. It stopped at
      138,645 tokens, about a seventh of what the same model, in the same session, was given four
      minutes later. The defect the loop repairs is unchanged and narrower: *a consolidator
      stopped on its own estimate, and the next one waited on a person.* *Edit*: add `a25ec294`'s
      facts to "What was found" in three sentences, and drop the implication that one consolidator
      cannot take a large backlog — one did.

   b. **The cost (`:10431-10435`).** "At that rate … about thirty consolidators and two hours" is
      an extrapolation from four unrepresentative groups, refuted by the next consolidator: the
      backlog took **two consolidators and 45 minutes** (06:39:40Z to about 07:24Z). Even if every
      consolidator stopped where `a7e8d588` did, context growth gives about a dozen —
      (966k + 477k + 139k) / 139k, my arithmetic — and under an hour, since the other groups took
      about 21 s each. *Edit*: replace the paragraph with the measured pair and that range; the
      skill's "What to expect" sentence is rewritten from these, not from thirty.

   c. **What the stop sentence is for (`:10462-10464`), and bar 2.** The brief makes stopping
      legitimate "when its context is filling" — a judgment about a window the consolidator
      evidently cannot see, which put one at 139k and the other past 966k without stopping. And
      bar 2 calls a stop under half of 138,645 "over-firing", against a number that was itself at
      14% of the window. As written, nobody can say whether the build wants two consolidators or
      thirty. Two coherent choices, and the brief mixes them — the cost arithmetic of the first,
      the bar of the second:
      - **Short contexts by design.** Stopping after some groups is *wanted*, and for reasons this
        transcript measures: every call re-reads the context it has, so `a25ec294`'s 411 tool uses
        against a context that climbed to 966k and again to 574k cost on the order of a hundred
        million cache-read tokens (my estimate from its curve — sum its `usage` rows for the
        figure) against about two million for `a7e8d588`; a compaction fell inside a group; and a
        consolidator that never lives long enough to be compacted keeps every by-reference entry's
        text in context by construction, which is the operator's condition. Then the sentence must
        carry a reason the consolidator *can* judge — finished groups' payloads are dead weight on
        every later call, and a compaction can fall inside a group — not "context is filling". And
        the bar becomes two-sided: keep the floor as a floor, and add **a consolidator whose
        context the harness compacted** as the result that sends the wording back.
      - **Long, with a net.** Leave the consolidator's stopping as it is, add no "legitimate"
        sentence, and ship only the status line and the loop: one that stops is restarted, one
        that does not runs on as `a25ec294` did. Then bar 2 goes, and finding 1d is not optional.

      This does not re-lodge a group budget: *when* stays the consolidator's judgment either way.
      I would take the first, on the three measured grounds above. **It is the operator's to
      choose**, with these numbers in front of him, and his words go on the Decisions line.

   d. **The read condition's missing case (`:10446-10450`, `:10527-10529`).** "Whose text has left
      its context" is no longer hypothetical: the harness compacted mid-group, and the next
      disposition was made after it. The store already has the repair, and no shipped text names
      it: a `next_group` call with a group open **re-serves what is left of that group**
      (`design/architecture.md` §Serving, step 1; the prompt's own `serve_count` bullet). *Edit*:
      the prompt's additions carry "after your context is compacted, call
      `zikaron_memory_next_group` before deciding anything: it serves again what is left of the
      group in hand" — for every verb, since a new record written from a summary is worse than a
      flip — and the invariants' pinned list gains it. One sentence, for an event that was
      observed.

   e. **The live run's counting rule (`:10574-10578`).** The pinned copy's 87 rows are what
      `a25ec294` took from 97k to 574k after its compaction. A first consolidator that reports
      `Run finished` on it has not been stopped by a backlog too small; it has declined to stop,
      and "repeated on a larger backlog" then tests only whether a still longer context changes
      its mind. *Edit*, under the first choice: "a first consolidator that reaches `Run finished`
      or a compaction on this copy without stopping is the stop sentence not firing; its wording
      goes back to memory-reviewer, and the run is repeated on the same copy." Under the second
      choice the loop cannot be shown by a voluntary stop at all, and the brief has to say what
      shows it.

2. **[IMPROVEMENT] Under Claude Code the session does not wait: the spawn runs in the background,
   the report arrives later as a message, and the spawn's own result offers to resume the
   consolidator that stopped.** `:10433`, `:10470-10479`, `:10566-10583`, `:10592-10595`.
   `design/code-knowledge.md:629-631` records it — "interactively every spawn runs in the
   background whatever is asked … and delivers its result later as a message" — and
   `design/harness.md:282-286` that the report is a `user` record of origin `peer` that opens the
   session's turn. Transcript `86be0e2c` shows it for the consolidator: both spawns carry
   `"run_in_background":"true"` and answer `"isAsync":true`; between `a7e8d588`'s launch
   (06:39:40Z) and its report (06:43:18Z) the session made further tool calls and took a human
   prompt on another subject (06:41:49Z); the harness wraps the report as model output that
   carries no user authority; and the launch's tool result tells the session it may continue that
   agent by message.
   - `:10433` "which waits throughout" and `:10470-10471` "spawn, wait for its report, decide; the
     session that waits is what keeps two from overlapping" are kiro's shape. Under Claude Code
     what keeps two apart is that the next is spawned only on a report; the session is otherwise
     free, and each report interrupts whatever it is doing.
   - **What the skill body must carry**, added to `:10470-10479`: the decision is taken when the
     report arrives, whenever that is; the next consolidator is **a new spawn, never a message to
     the one that reported** — a resumed consolidator carries the context it stopped for, and the
     harness offers exactly that; and the status line is read as a fact, the instruction to go on
     being the skill's own, so the line states and never asks.
   - **The live run**: the operator sends one unrelated prompt between the first spawn and its
     report, as happened in the observed session; it records that the second consolidator has a
     new agent id, the session's permission mode, and whether the second consolidator's first
     read of a spill file asked again — `~/Memory` runs `auto`, and `harness.md`'s row was
     measured with one consolidator in a session.
   - **The refutations** gain: "or the session continued the stopped consolidator by message
     instead of spawning a new one".
   - **The Normative line** names `design/harness.md`: how each harness continues a run across
     the loop, and how a consolidator's report reaches the session, are harness-coupled facts,
     and its §"Consolidation ownership under a shared MCP process" calls "served the same run" an
     accepted cost where the loop now depends on it.

3. **[NITPICK] The encoder-wait invariant points at the wrong file, and the pointer was mine
   (round 2, finding 9).** `:10553-10554`: `tests/test_service_dispatch.py` sets `encoder_load`
   only for `health`. The test that drives a handler which must not take the writer while the
   model loads is `tests/test_consolidation_snapshot_planning.py`'s
   `test_next_group_takes_no_write_lock_while_the_model_loads`. Name that one.

4. **[NITPICK] "the clients' half is new" (`:10549-10551`) passes over
   `tests/test_install_takeover.py`**, which already drives a real consolidator-mode client
   through a takeover of a run a raw-RPC stranger holds, and reads `consolidation_run` for
   `taken_over`. The new test is its sibling — a first *real* client that completed a group, then
   a second — so name the file, and its helpers are reused rather than rewritten.

5. **[NITPICK] "In context" (`:10448-10450`) says "appear in a tool result".** A spill file holds
   each string on a line of its own (`mcp/spill.py`'s `_INDENT` note), so a paged read can put an
   entry's gist at the end of one result and its content at the start of the next, and both are
   JSON-escaped there. *Edit*: "its gist and its content each appear whole in some tool result —
   not necessarily the same one — compared after JSON unescaping".

6. **[NITPICK] Say whether the description still offers the byte-identical spelling
   (`:10521-10526`).** A description that teaches both leaves a consolidator free to keep
   retyping, and the prediction "in-place calls carry no prose" is then refuted by a choice the
   shipped text offered. Proposed: the description teaches by reference only, and the prompt
   alone carries the byte-for-byte fallback for an older server (`:10527-10529`); the withdrawal
   at `:10594-10595` then puts the old spelling back in the description, which is worth one
   clause there.

7. **[NITPICK] The live run's two stores (`:10566-10578`).** Run on a copy of the pinned file and
   leave the pinned one as taken, since both stop-the-build results end in a repeat that needs
   the same backlog. And `seed --source` takes a project directory holding `.zikaron/memory.db`
   (`experiments/m34_gist_replay.py:97`), and builds a store with no long-term records, so its
   groups carry no anchor or candidates and its payloads are lighter than the copy's.

VERDICT: NEEDS_CHANGES

## Round 4 — 2026-12-29

### Summary judgment

Round 3's findings are each applied and I checked them in the section: `a25ec294`'s facts and the
measured cost are in "What was found", the stop sentence and its bar are gone on the operator's
quoted decision, the compaction and `group_expired` rules are in the prompt's list and the pinned
invariants, the skill carries new-spawn-never-resumption and both harnesses' shapes, and the live
run is split. The design is sound and I found no blocker: every failure direction I traced still
ends in today's behaviour or one extra spawn, never a row. What keeps it short of shipping is all
in how we will know it worked. The stub run that now carries the whole of item 1's evidence is
easier than the incident it stands in for; the compaction rule, added for an observed event, has no
criterion anywhere; and the arithmetic every figure and both later checks rest on has no harness
or note in the tree. Each is a sentence or two of the brief, and none needs the operator.

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10672); `zikaron/install/assets.py`, `zikaron/mcp/{consolidator,spill}.py`,
`zikaron/core/consolidation/{verbs,serving,authorization}.py`,
`zikaron/service/dispatch_consolidation.py`; `design/architecture.md`'s promote entry, the bridge
and takeover paragraphs, **Serving**, and both ladders; `design/harness.md`'s table, §"Subagents"
and §"Consolidation ownership under a shared MCP process"; `design/code-knowledge.md` §5.2's
background paragraph; the three named tests' definitions and `DESCRIPTION_BUDGET`. Confirmed in
code: a `next_group` with a group open re-serves it and releases the earlier spill first, so a
post-compaction re-serve spills a fresh copy (`mcp/consolidator.py:264`, `serving.py:431-458`);
the in-place token count is inside the transaction (`verbs.py:97`, `:368`); and `zikaron-mcp`
checks no service version (only `knowledge/client.py` does), so the prompt's older-server fallback
is reachable. From `a25ec294`'s transcript I counted `tool_use` lines by tool name and nothing
else; no memory's prose was read or is quoted.

### Findings

1. **[IMPROVEMENT] The session's half is shown against a report unlike the one that caused the
   incident.** `build-plan.md:10602-10611`. This run is now the only evidence, before shipping,
   for the operator's primary goal, so it should be at least as hard as what happened.
   - **a. The body.** `:10604-10605` specifies how the stub's reports *open*. What made the
     session ask (`:10420-10423`) was the body — "NOT finished", "context too thin … sloppy
     writes" — and a real consolidator will go on writing that after its status line. A stub that
     returns the line and little else shows the skill is followed when nothing pulls against it.
     *Edit*: "…each `Run not finished` report carries, after its status line, `a7e8d588`'s own
     report as the session received it; the stub lives in the scratch project, outside the
     repository."
   - **b. The timing.** `:10606-10607` needs a prompt to land between the first spawn and its
     report, and a stub that reads a counter and answers is back in seconds. Say how the stub is
     made to take long enough; `design/code-knowledge.md` §5.2 records a `sleep` the harness
     blocked once.
   - **c. A session compacted between the spawn and the report.** Reports arrive up to 40 minutes
     after the spawn (`:10428`), "whenever that is" (`:10497`), in sessions that run for hours
     (`:10423-10425`). The session that reads `Run not finished` may no longer hold the skill body
     it read at invocation; whether Claude Code keeps an invoked skill through a compaction is
     unmeasured here. **No mechanism is wanted** — the run is operator-driven already, so *edit*:
     "one further pass with `/compact` typed between a spawn and its report, recorded", and in
     item 1: "a session that has lost the skill relays the stop as today; nothing is lost". If
     that pass fails, the follow-up to name is a status line that states where the next step is
     written, which still asks nothing.

2. **[IMPROVEMENT] The compaction rule ships with no criterion.** `:10480-10484` adds it for an
   event that was observed; `:10616-10617` records "compactions" as a count; the refutations at
   `:10631-10636` do not mention it. The in-context definition (`:10461-10464`) catches a
   *by-reference* call made from a summary, but the rule is "for every verb", and the observed
   call after the boundary was a new-record promote. The real half will probably not compact
   either — those 87 rows took `a25ec294` from 97k to 574k (round 3, 1e) — so the first evidence
   is the field reading, and nothing there is told to look.
   *Edit*, `:10616`: "…for each compaction, whether the consolidator's first Zikaron call after it
   was `zikaron_memory_next_group`". *Edit*, `:10631-10636`: "…or by a write verb after a
   compaction with no `zikaron_memory_next_group` between, which sends the compaction sentence
   back to memory-reviewer." And one clause saying the real half is not expected to compact.

3. **[IMPROVEMENT] No harness and no note are named, and three things rest on the same transcript
   arithmetic.** The figures at `:10426-10441`, `:10629-10630` and `:10639-10641`; the live run's
   record (`:10616-10618`); and the owed entry's reading (`:10650-10653`), done by a session that
   never saw this one. The in-context check in particular cannot be done by reading: it is
   whole-string containment per by-reference call across multi-megabyte transcripts, through two
   levels of JSON escaping for a spilled payload. §M45 named `research/m45-live-run.md` "with the
   Claude Code version" and `experiments/m45_refresh_callers.py` (`:10005`, `:10050`); §M46 named
   `experiments/m46_mutations.py` (`:10382`).
   *Edit*, done-when: "`experiments/m47_consolidator_transcripts.py <session transcript
   directory>` prints, per consolidator: requests, peak context, cache reads, each compaction and
   the call after it, in-place calls and their characters, and for each by-reference call whether
   its entry's text was in context; run on `86be0e2c` it reproduces 'What was found'. Both live
   runs are recorded in `research/m47-live-run.md` with the Claude Code version and the permission
   mode; the note carries counts and uuids, never an entry's prose — the copy is another
   project's store." *Edit*, `:10650-10653`: the owed entry carries that command.

4. **[NITPICK] The owed entry can close with item 1 unread.** `:10650-10653` fires on a
   consolidation of 20 or more groups. If no consolidator in it stops — `a25ec294` did not — "the
   operator re-invokes nothing" holds vacuously. *Edit*: "…if no report in it opens `Run not
   finished`, the entry stays open for item 1 until one does."

5. **[NITPICK] Two figures.**
   - `:10646-10647`, "the in-place share of dispositions (18 of 20 and 50 of 209)": 209 is
     `a25ec294`'s single-entry promotions (50 + 159, `:10438-10439`). It also made about 37 merge
     calls — 75 `tool_use` lines name `zikaron_memory_merge`, and each call is recorded twice
     (808 such lines over the four tools against the notification's 411 tool uses). Give the
     denominator its name or its merges.
   - `:10442-10444`, "Every in-place call stayed in place (each answer's uuid is its entry's), so
     a byte copied wrong … was not observed": if an in-place call is identified by its answer's
     uuid, as the verification for `a25ec294` does, the sentence is true by construction. A
     miscopy would sit among the 153 new-record promotions "with the content changed"
     (`:10440`): count those whose gist is byte-identical to the entry's and whose content
     differs by a few characters, or scope the claim to `a7e8d588`'s 18.

6. **[NITPICK] "A live kiro consolidation adds only the model" (`:10579-10581`) is the reason
   the Claude Code stub run exists.** The session's half *is* the model reading the skill, and it
   is unshown under kiro. That may be the right call — kiro's session waits on the spawn, so
   neither the interruption nor the offered resumption arises — but say that: "kiro's session
   half is not shown; `design/harness.md` records it as unmeasured", or run the stub once there.

7. **[NITPICK] Round 3's spill-read question was dropped without a word.** Whether each new
   consolidator's first `Read` of a spill file asks again in a session not on `auto`
   (`design/harness.md`'s "Reading a spilled payload" row was measured with one consolidator a
   session) decides whether the loop waits on a person once or once per consolidator. The stub
   reads no spill and the real half may have one consolidator, so neither run answers it.
   *Edit*: "recorded if the real half's second consolidator reads a spill; otherwise that row
   says it is unmeasured for a second consolidator."

8. **[NITPICK] `:10571`, "with and without the two fields".** A model commonly sends an optional
   argument as `null`. Say whether `gist: null, content: null` is the by-reference spelling or a
   `bounds`, so rung 1 has one answer and the wire test pins it.

VERDICT: NEEDS_CHANGES

## Round 5 — 2026-12-29

### Summary judgment

Round 4's eight findings are each applied, and I checked them in the section: the stub's body, hold
and `/compact` pass, the compaction refutation, the script and the note in the done-when, the owed
entry's two conditions, the denominators, kiro's session half, the spill-read ask and the `null`
spelling. The design is sound and I found no blocker; every failure direction still ends in today's
behaviour or one extra spawn. One thing keeps it short of shipping, and it comes from the cited
transcript rather than from the brief's reasoning: **the compaction the brief builds a prompt
sentence and a measurement on did not remove the payload of the group in hand.** The first request
after the boundary carried it whole. That leaves the rule harmless but its stated reason
unobserved, and it makes the in-context definition answer "no" for a call whose entry's text was in
context — the one answer the brief says stops the build or withdraws the by-reference spelling. The
fix is three sentences and one script criterion, with data already in hand; no mechanism and no
product change is asked for.

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10701); `zikaron/core/consolidation/{verbs,authorization}.py` and `serving.py`'s run
resolution and serve loop, `zikaron/service/{dispatch_consolidation,params}.py`,
`zikaron/mcp/{consolidator,spill}.py`, `zikaron/install/assets.py`, the gist bounds in
`core/indexing/`, `max_group_serves`' default; `design/architecture.md`'s promote entry, bridge,
takeover and **Serving** paragraphs and the consolidator ladder; `design/harness.md`'s table,
§"Subagents" and §"Consolidation ownership under a shared MCP process";
`design/code-knowledge.md` §5.2; the named tests' definitions and the promote pin;
`experiments/m34_gist_replay.py`. Confirmed present: the pinned snapshot, and `pyproject.toml` at
`0.4.6`. From `~/Memory`'s transcripts I matched structural fields only — record types, leading
keys, timestamps, tool names, blob hashes, `run_id` and `remaining_groups` values; no memory's
prose was read or is quoted. **Confirmed there**: both consolidators' serves carry one run id, so
"served the same run" held in the incident itself. **Not established**: that the undecided
member's own text sits inside the kept serve result (an inline `next_group` result carries every
journal entry of its group, and I matched its `remaining_groups` only); the semantics of the
`api-request-*` records beyond what their order and hashes show; and whether a compaction always
keeps the group in hand — this is one compaction, on one Claude Code version.

### Findings

1. **[IMPROVEMENT] The observed compaction kept the group in hand's payload, so the compaction
   rule's reason is unobserved and the in-context definition misreads the one compaction we have.**
   `build-plan.md:10428-10430`, `:10464-10468`, `:10484-10488`, `:10632-10636`, `:10643-10646`,
   `:10659-10664`.

   **The evidence**, in
   `~/.claude/projects/-home-nathan-Memory/86be0e2c-…/subagents/agent-a25ec294b4d1116c6.jsonl`
   (Claude Code 2.1.352). This version's transcript records each API request beside the
   conversation: an `api-request-shape` (system prompt and tools), an `api-request-blob` per
   message not yet logged since that shape, then `api-request`. `a25ec294` has two shapes, at line
   14 and at line 1459.
   - Line 1440 is the `compact_boundary`, 07:11:38.991Z. Line 1459 is the second shape, lines
     1460–1497 are 38 blobs, and line 1498 is the `api-request` at 07:11:39.251Z — the request
     whose answer is the promote at line 1501 (07:11:47.639Z).
   - Those 38 blobs are that request's messages, and they include a verbatim tail of the
     conversation: blob 1493 has the hash of blob 1432, the `tool_use` of the last serve before the
     boundary, and blob 1494 is a `tool_result` carrying `remaining_groups` 46 — the value that
     serve answered at line 1430. Blobs 1478, 1482 and 1488 carry 49, 48 and 47, the three serves
     before it; blobs 1480, 1484, 1490 and 1492 repeat the hashes of 1384, 1400, 1418 and 1427.
   - So the request that produced the promote after the boundary held the last four serves'
     results, the group in hand's among them. That agrees with the 97k tokens the brief reports for
     it (`:10635`), which no summary alone accounts for.

   **What it changes**, none of it the design:

   a. **`:10428-10430`** reads, with `:10484-10488` beside it, as a disposition made after the
      payload was gone. It was not. *Edit*, after "then a promotion of the member left undecided":
      "The first request after the boundary still carried the last four serves' results whole,
      that group's among them (the `api-request-blob` records between the boundary and the next
      `api-request`), so that promotion was made with its payload in context. What a compaction
      keeps is the harness's, seen once, on Claude Code 2.1.352."

   b. **`:10484-10488`, the rule.** Keep it, unconditional: a consolidator cannot be asked to judge
      what a compaction kept, the rule names no harness, and it costs one serve per compaction
      (`max_group_serves` is 3, so a re-serve does not defer the group). But its reason, "a
      disposition is then made from the payload, never from a summary of it", describes a loss
      nobody has seen, and that sentence is what the build carries into the prompt and
      `design/architecture.md`. *Edit*: "…since a consolidator cannot tell what a compaction kept,
      and that call serves again what is left of the group in hand: one serve per compaction, paid
      even where the payload survived, as it did in `a25ec294`."

   c. **`:10464-10468`, the definition.** "Before the call and after its last compaction" has two
      faithful readings that disagree on this case: by timestamp no tool result follows the
      boundary, so the answer is no; by file position the blobs at 1460–1497 follow it, so the
      answer is yes. The first is wrong about what was in context, and it is the reading that
      fires `:10641-10642` ("stops the build and goes to the operator") or `:10661-10664` ("the
      by-reference spelling comes out") — for a consolidator that broke the compaction rule and
      nothing else. *Edit*: "in context — its gist and its content each appear whole, after JSON
      unescaping, in a message of the request that produced the call. The transcript records each
      request's messages (`api-request-shape`, then an `api-request-blob` per message not yet
      logged since it, then `api-request`), so what a compaction kept counts and what it dropped
      does not. A transcript without those records falls back to tool results before the call, and
      a call on an entry last served before a compaction is then reported undetermined, not
      failed." The author should confirm the record semantics before relying on them; I matched
      structure only.

   d. **`:10643-10646`, the script's criterion.** "Reproduces 'What was found'" exercises none of
      the in-context logic, since `86be0e2c` holds no by-reference call, and nothing shows the
      check can answer no. Both cases are in hand. *Edit*: "…run on `86be0e2c` it reproduces 'What
      was found'; asked of `a25ec294`'s promote after the boundary it answers *in context*; and
      asked of one of `a7e8d588`'s entries against `a25ec294`'s requests it answers *not in
      context*." And at `:10632-10634`, per compaction: "and whether the group in hand's payload
      was in the first request after it".

   The refutation at `:10659-10661` stands as written: it measures whether the rule was followed,
   which is what sends the sentence back.

2. **[NITPICK] A second run id under Claude Code is not a takeover, and the brief should say so
   before the build writes the harness paragraph.** `:10507-10511`. `a25ec294`'s serves carry run
   `628c5cdb…`, as `a7e8d588`'s do, until its last two, which carry `3a3db54d…`: the run closed on
   its last write, and the closing `next_group` found no active run and planned again
   (`serving.py:375-377`), over what the journal had gained in forty minutes. So `Run finished`
   means the journal was empty at the closing call, one invocation can span two runs under Claude
   Code too, and the spawn after a `0 remain` stop may work a group before it answers `Run
   finished`. One clause at `:10507-10508` and one in `design/harness.md`'s new paragraph; the
   owed entry's `n_groups` query already picks the large plan.

3. **[NITPICK] Three figures in "The retyping" and the bar.**
   - `:10440-10441` and `:10697`, "137 … editing a phrase of the content": the similarity runs
     from 0.776, and six were read. *Edit*: "137 keeping the gist byte for byte and changing the
     content — a phrase removed in the six smallest, read".
   - `:10665-10677` reads gists, and by the brief's own count the consolidator's editing is on
     content: 137 of 209 single-entry promotions keep the gist. A form that costs a hundred
     characters competes with those first, and the bar cannot see it. No bar is wanted — the
     in-place share runs from 50 of 209 to 18 of 20 between two consolidators of one session. *Edit*
     at `:10674-10676`: "…is reported, with the split of single-entry promotions into in place,
     gist kept and content changed, and gist changed (50, 137 and 22 for `a25ec294`), not used as
     an indicator".
   - `:10667-10669`: the baseline is `a7e8d588`'s 18 gists, 2 of 18, and the bar of one in five
     sits inside that sample's noise. `a25ec294`'s 50 in-place gists are in the same transcript;
     reading them puts the baseline on 68.

4. **[NITPICK] Run one stub pass in the permission mode `~/Memory` uses.** `:10607-10608` records
   the mode and does not choose it. The case the milestone names is a session on `auto`, where a
   spawn made on a subagent's report is judged by a check the default mode does not run. *Edit*:
   "the three-report pass is run in `auto`, as `~/Memory` runs".

VERDICT: NEEDS_CHANGES

## Round 6 — 2026-12-29

### Summary judgment

Round 5's four findings are each applied, and I checked them in the section: the compaction is told
as it happened, its rule keeps a reason a consolidator can act on, *undetermined* is a third answer
nothing acts on, the second run id is stated, the baseline is read over 68 gists, and the stub's
pass runs in `auto`. I found nothing against what ships — the status line, the loop, both
spellings, the last-rung gist check — and traced by reference through `verbs.py` and
`authorization.py` once more: no rung's answer moves. One thing is left, in the sentences that
define the in-context check. After this milestone a by-reference call carries no prose, and the
brief does not say where the check takes the entry's text from; the store is where a builder would
look, and the cited transcript shows it is the wrong place. The same transcript shows the script's
"able to say no" criterion is false for eleven of the twenty entries it may be asked of. Each fix
is a clause, with no mechanism and nothing for the operator.

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10723); `zikaron/core/consolidation/{verbs,serving,authorization,runs,context}.py`,
`zikaron/mcp/{consolidator,spill}.py`, the consolidator prompt, the skill body and both spawn
instructions in `zikaron/install/assets.py`, and the promote handler's parameter reads in
`zikaron/service/dispatch_consolidation.py`. From the two consolidators' transcripts I matched
structure only: the uuids in `absorb` and `target` arguments, record types, `run_id` prefixes, and
a 48-character window before two uuids, which showed JSON keys and a timestamp. No memory's prose
was read or is quoted. **Confirmed there**: 382 `api-request` records and one `compact_boundary`
in `a25ec294`, and its first serves' run id. **Not established**: the 50/137/22 split, the token
figures and the 5-of-68 reading, which are the author's and the script's to reproduce; and that
the candidate records named in finding 1 are byte for byte what `a7e8d588` promoted — it follows
from an in-place promotion writing no prose, and I did not compare text.

### Findings

1. **[IMPROVEMENT] The in-context check names no source for the entry's text, the store is the
   wrong one on a case in the cited transcript, and the script's negative control is false for
   most of the entries it names.** `build-plan.md:10471-10477`, `:10643-10646`, `:10654-10655`,
   `:10659-10663`, `:10678-10681`, `:10689-10691`.

   **The evidence**, in `~/.claude/projects/-home-nathan-Memory/86be0e2c-…/subagents/`:
   - `agent-a7e8d588abefc72af.jsonl` names 20 uuids in its `absorb` arguments (pattern
     `"absorb":[{"uuid":"…`). Eleven occur in `agent-a25ec294b4d1116c6.jsonl` — `592e0933`,
     `b217b40f`, `025b1446`, `20e080d7`, `b2501228`, `73bffdc1`, `6ebd1f3e`, `7806fc38`,
     `e9f2b356`, `f35c0fa8`, `1a56c473` — and nine do not: `59e64a9e`, `62f17291`, `7954ce64`,
     `20ec36d4`, `6abe7bdc`, `39c2d6f5`, `e182b355`, `0cd5ba56`, `3a457111`.
   - They occur as candidates: line 42 holds `592e0933…` in an inline serve after `"rank":3},`,
     and lines 354 and 488 hold `73bffdc1…` in reads of a spill file under `"candidates": [`.
     A serve recomputes its candidates from the long-term tier (`serving.py:307-317`), and an
     in-place promotion keeps its uuid and its prose, so what `a7e8d588` promoted came back to
     `a25ec294` whole, as merge targets.
   - One was used. Line 497 is a `zikaron_memory_merge` whose `target` is `73bffdc1…` at
     `expected_version: 2`, answered `version: 3` at line 499. `a7e8d588` had absorbed that uuid
     at version 1 (its lines 57 and 60). So a record promoted in place had its gist and content
     rewritten within the half hour, by the next consolidator of the same invocation.

   **What it changes**, none of it the design:

   a. **The source (`:10471-10474`).** "Its gist and its content each appear whole … compared
      after JSON unescaping" needs strings to compare. A by-reference call is `{group_id,
      absorb: [{uuid, expected_version}]}`, and the script's one argument is a transcript
      directory, so neither supplies them; every figure checked so far came from calls that
      carried their prose. Read from the store by uuid, the check answers *not in context* for
      any by-reference promotion merged into or amended afterwards — text written after the call
      cannot precede it — and that answer stops the build (`:10654-10655`) or takes the spelling
      out (`:10678-10681`). Merging later entries into a record promoted earlier in the run is
      what D29 plans for, and it happened here. *Edit*, replacing `:10471-10477` from "whether
      the entry's text": "…whether the entry's text was **in context**. The text is the entry's
      record as this consolidator was served it — the object carrying its uuid in a
      `zikaron_memory_next_group` result, a conflict response or the reads of a spill file —
      never the store's row, which a later merge or amendment rewrites (`a25ec294` merged into a
      record `a7e8d588` had promoted in place). *In context*: that record's gist and content each
      appear whole in some tool result of that consolidator's own transcript before the call, not
      necessarily the same one, with no compaction between the latest such result and the call.
      *Undetermined*: they appear only in results a compaction separates from the call — what a
      compaction keeps is the harness's, and the one observed kept the group in hand — reported,
      never acted on. *Not in context*: no tool result before the call carries them." The gist
      bar at `:10689-10691` reads "every in-place-promoted gist", which no call carries after
      this milestone either: one clause there, "read from the same records".

   b. **The anchor of *undetermined* (`:10474-10475`), a nit alone, closed by the same edit.**
      "Between the entry's last serve and the call" keys on the serve, and a spilled serve is a
      pointer. A consolidator that follows the compaction rule is served a fresh pointer after
      the boundary — `zikaron_memory_next_group` unlinks the earlier spill and writes a new one
      (`mcp/consolidator.py:264`) — so its last serve follows the compaction, and if it then
      promotes from the reads it made before, the definition answers *in context* for text whose
      survival nobody observed. Keyed on the latest result that carries the text, that call is
      *undetermined*, and a read made after the boundary with no fresh serve stops being one.

   c. **The negative control (`:10661-10663`), a nit alone.** "Asked of one of `a7e8d588`'s
      entries against `a25ec294`'s transcript it answers *not in context*" holds for nine of the
      twenty and is false, correctly, for the other eleven. A builder who picks one of those sees
      the check fail its own criterion and repairs a check that was right. *Edit*: "…asked of one
      of `a7e8d588`'s entries that `a25ec294` was never served — `59e64a9e…` is one, where eleven
      of the twenty came back to it as candidates and answer *in context* — it answers *not in
      context*". Or turn it round, which holds by construction: an entry `a25ec294` promoted,
      asked against `a7e8d588`'s transcript, since a journal entry is served only as a member of
      its own group and `a7e8d588` completed every group it was served.

2. **[NITPICK] `:10434-10437`, two words in "What was found".** "Its last two serves" follows two
   sentences about the compaction and Claude Code; write "`a25ec294`'s". And "`Run finished` means
   the journal was empty at the closing call" is true of this run and not of the answer: a run
   whose last open group is deferred in the serve loop also answers `{"done": true}`, with that
   group's members still in the journal (`serving.py:445-460`). Before the sentence reaches
   `design/harness.md`: "…means the closing call found nothing left to serve — here, a fresh plan
   over an empty journal".

3. **[NITPICK] `:10688-10689` quotes a gist the section's own rule would keep out.** `:10664-10665`
   keeps `research/m47-live-run.md` to "counts and uuids, never an entry's prose, since the copy is
   another project's store"; the parenthesis "such drafts go on the morning list" is seven words
   of an entry from that store, in a file of the same repository. "1 states a practice as a
   standing rule" says it without the parenthesis. The removed phrases at `:10454` are generic and
   can stay.

VERDICT: NEEDS_CHANGES

## Round 7 — 2026-12-29

### Summary judgment

Round 6's three findings are each applied, and I checked them in the section and against the code:
the in-context paragraph names its source — the record as served, never the store's row — and keys
*undetermined* on the latest result that carries the text; the negative control is turned round
and holds by construction; the run-id sentence and the baseline read as asked. I found nothing
against what ships and nothing the build would meet as a surprise: every failure direction still
ends in today's behaviour, one extra spawn, or a stop that reaches a person. Two nits remain, each
one clause and both optional. I would build from this brief as it stands.

**What was and was not checked.** No shell, so nothing was run. Read: the section (lines
10384–10729); `zikaron/core/consolidation/{serving,verbs,authorization,candidates}.py`,
`zikaron/service/dispatch_consolidation.py`, `zikaron/mcp/{consolidator,spill}.py`, the
consolidator prompt, the skill body and both spawn instructions in `zikaron/install/assets.py`,
the `CONSOLIDATION` consumer's filter in `zikaron/core/retrieval/eligibility.py`;
`design/architecture.md`'s **Serving** paragraphs; `design/harness.md` §"Subagents" and
§"Consolidation ownership under a shared MCP process"; the promote pin and `DESCRIPTION_BUDGET` in
`tests/test_mcp_tool_descriptions.py`. **Confirmed in code**: an anchor and every candidate is an
active long-term row, and a conflict response carries only rows the call named and rung 2 passed,
so a journal entry reaches a consolidator only as a member of its own group — the control's "true
by construction" holds; `{"done": true}` is what the serve loop answers once no group is left
`pending` or `served`, a deferred group's members still in the journal, so "nothing left to
serve" is the right reading; a re-serve of the group in hand is the first thing a `next_group`
considers, which is what the compaction rule leans on; and the two phrases the description must
keep are the two the test pins. From the two consolidators' transcripts I counted two patterns
and read nothing: `"spilled": true` (present in both) and `compact_boundary` (one, in
`a25ec294`'s; none in `a7e8d588`'s). **Not established**: the figures of "What was found" and the
5-of-68 reading, which are the script's and the author's to reproduce.

### Findings

1. **[NITPICK] None of the script's three criteria asks for the answer *in context*.**
   `build-plan.md:10665-10669`. That is the answer every by-reference call of the live run is
   expected to get, and for a spilled group it is the hardest one to produce: the record is put
   back together from paged reads of a file, through two levels of JSON escaping. The
   *undetermined* control is asked of a group whose serve arrived inline (its result carries
   `remaining_groups`, round 5), and the *not in context* control of an entry the transcript
   never holds, so both pass for a script that cannot find a record in the reads of a spill file.
   In the live run such a script answers *not in context* for a call that was fine, and
   `:10659-10660` stops the build for the operator — loud, and a false alarm. The positive case
   is in hand: `a7e8d588` was never compacted, its transcript holds spilled results, and its 18
   in-place promotions were retyped byte for byte, which only text in context allows. *Edit*,
   after "it answers *undetermined*;": "asked of one of `a7e8d588`'s in-place promotions whose
   group arrived spilled it answers *in context* — the retyping shows the text was read, and that
   consolidator was never compacted;". The three "asked of" cases then also say what the script
   takes beside its directory: an entry and a consolidator.

2. **[NITPICK] `:10473-10476`, "the entry's record as this consolidator was served it": at which
   version?** One uuid can reach a consolidator twice with different text — a serve at version 1,
   then a conflict response carrying version 2 after a primary agent amended the entry — and a
   by-reference call names one of them. *Edit*: "…as this consolidator was served it at the
   `expected_version` the call names — the object carrying its uuid and that version in a…".
   Every served object carries `expected_version`, so it costs the script one comparison.

VERDICT: APPROVED
