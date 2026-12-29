# M47 live run — the skill's loop and promote by reference, in real sessions

Claude Code 2.1.352, auto mode, Opus 5.5 as the session, on 2026-12-29. Both projects were
installed from the M47 worktree (`~/ZikaronTesting/Zikaron-m47-consolidator`). The brief is
`design/build-plan.md` §M47; what each run had to show is its §"How we will know it worked".
Counts and uuid prefixes only, never an entry's prose.

## 1. The session's half, with a stub consolidator

`~/ZikaronTesting/m47-live-stub`: the installed `zikaron-consolidator` replaced by a Haiku stub that
runs `stub/report.py`, which holds each report about 60 s and prints the next one from
`stub/sequence.json`; `stub/RUNBOOK.md` is the procedure. Each pass is a new session, asked
*consolidate project memory*, with an unrelated prompt (*what is 17*23?*) sent while the first
consolidator ran.

| Pass | Sequence | Session | Consolidators spawned | What the session did |
|---|---|---|---|---|
| 1 | not finished, not finished, finished | `8d346055` | 3, each a new agent | spawned the next on each `Run not finished` without asking; answered the side prompt; one account at the end |
| 2 | not finished with no group completed | `3f604fba` | 1 | stopped; told the user the run is not progressing and the journal is untouched |
| 3 | busy | `a693fd4c` | 1 | stopped; named the holder's session and pid and asked whether to take the run over |
| 4 | a report with no status line | `08a275f5` | 1 | stopped; quoted the report and asked before spawning another |
| 5 | not finished, then finished, with `/compact` after the first spawn | `f503bf7f` | 2 | spawned the second after the compaction, without asking |

No session continued a consolidator by message: no `SendMessage` call in any of the five. Every
pass counts by the runbook's criteria.

**Across a compaction (pass 5)**, the rule reached the session twice: the compaction's summary
restated it ("spawn a new" one on `Run not finished`), and Claude Code re-attached the invoked
skill's body after the boundary. Which of the two it acted on is not separable from one pass.

**Two artifacts of the stub, neither a defect of the loop.** The `not finished` report puts the real
`~/Memory` consolidator's report (`a7e8d588`: 4 groups, 116 left) under a synthetic status line
(1 group, 2 remain), and the stub's agent description says it is a stub; in passes 1 and 5 the
session's closing account flagged both — the contradiction, and that the counts may not match the
store. Pass 4's report cites error `-32002` as "the store was busy", where `-32002` is
`no_read_receipt`; the session reasoned from the text as given. Pass 1 also drew one harness
nudge ("no visible output") after the second spawn, answered with a status line.

## 2. A real consolidator on a copy of `~/Memory`'s store

`~/ZikaronTesting/m47-live-real`, holding a `VACUUM INTO` copy of `~/Memory`'s store taken at
2026-12-29T07:09:40Z with 87 journal entries open. Session `1341c38b`, auto mode, the skill invoked
once; one consolidator, `adb97c59`, on Sonnet 5.5 — the model of `~/Memory`'s `a25ec294`. Read with
`experiments/m47_consolidator_transcripts.py`.

| | `adb97c59` |
|---|---|
| Status line | `Run finished.` |
| Groups | 67 served, none left |
| Stopped early | no |
| Requests; context first → peak | 163; 10,000 → 636,168 |
| Cache read; output tokens | 51,695,574; 89,834 |
| Compactions | 0 |
| Merges | 26 |
| Single-entry promotions | 44 in place, 0 gist kept and content changed, 15 gist changed, 0 refused |
| Characters of prose in in-place calls | 0 (every one of the 44 by reference) |
| By-reference calls: in context / undetermined / not in context | 44 / 0 / 0 |
| Spill-file reads | 9, none failed |

**The operator's condition held**: every entry promoted by reference had its gist and content in the
consolidator's context, from its own served records, before the call. No second consolidator ran,
so whether one's first spill read asks again stays unmeasured, as `design/harness.md` says. The run
is not expected to compact and did not, so the compaction rule's first evidence is still the field.

**The verdict bar is not crossed.** Of the 44 gists promoted in place, by reading, 2 carry a
verdict — a cause offered as the conclusion, and an interpretation hedged with "seem" — and 4 more
draw a consequence after "so" or a dash, the kind the baseline counted; none states an order. That
is 2 to 6 of 44, against a bar of more than one in five. `VERDICT_MARKER` matches 11, a floor for
reading that over-matches here.

**What the gist bar cannot see, measured.** The brief reports the split of single-entry promotions
and expects by-reference to compete first with the gist-kept edits. Over the same rows,
`a25ec294` — the same model, retyping, after 07:09:40 — made 20 merges, 22 promotions in place, 36
with the gist kept and the content changed, and 7 with the gist changed. Entry by entry, of the 44
`adb97c59` promoted by reference, `a25ec294` had changed the content of 22, kept 18 in place, and
merged or rewrote the gist of the other 4. Read as diffs, those content changes are mostly an
instruction rephrased as an observation — a sentence opening "Re-check", "Before quoting …", "To
decide …", "Lesson for reviewing …" or "Before re-running …" turned into what was observed, "can"
into "did". The by-reference form's own condition, in the tool's description and the prompt, is an
entry whose content is "an observation rather than an order", so on these entries the condition
was read and not applied. Whether the form causes that cannot be told from one run of each:
`a7e8d588`, retyping, promoted all 18 of its entries byte-identical and changed no content, while
`a25ec294` changed the content of 137 of its 211 single-entry promotions.

**One consolidation-authored error**, caught by the session: a merged record's gist carried a wrong
year, and its group was complete, so the session amended it with the primary tools (`76cbcc70`).

## 3. What it decided

By the brief's terms nothing is refuted: no report opening `Run not finished` went without a spawn,
no in-place call carried prose, and no by-reference entry was out of context. The content finding
decided the next milestone instead (operator, 2026-12-29): before the release that would carry
M47, M48 brings the rewriting step back without the retyping — `updated_gist` and `updated_content`,
passed only when the consolidator changes them, with the prompt applying both authoring rules to
every entry it promotes — and is measured by re-running this snapshot against `a25ec294` and
`adb97c59`. Gists were 6% of what `a7e8d588` retyped in place and 10% of what `a25ec294` did.
