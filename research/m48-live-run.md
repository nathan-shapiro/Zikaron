# M48 live re-run — `updated_gist` and `updated_content` on M47's snapshot

Claude Code 2.1.352, auto mode, on 2026-12-29. Project `~/ZikaronTesting/m48-live-real`, installed
from the M48 worktree, holding a backup of `~/ZikaronTesting/m47-memory-store-copy/memory.db` (87
journal entries open). Session `bcd84a8a`, the skill invoked once; one consolidator, `a5c219f7`, on
Sonnet 5.5, the model of both runs it is read against. Read with
`experiments/m47_consolidator_transcripts.py <run> --reference 1341c38b 86be0e2c`. Counts and uuid
prefixes only. The brief is `design/build-plan.md` §M48.

## 1. The figures

| | M48 (`a5c219f7`) | M47 (`adb97c59`) |
|---|---|---|
| Status line | `Run finished.` | `Run finished.` |
| Groups; stopped early; compactions | 67; no; 0 | 67; no; 0 |
| Requests; peak context | 111; 636,403 | 163; 636,168 |
| Cache read; output tokens | 32,239,838; 85,841 | 51,695,574; 89,834 |
| Merges | 27 | 26 |
| By reference (characters) | 46 (0) | 44 (0) |
| Gist alone; content alone | 4 (687); 6 (8,301) | — |
| Both changed; a half passed unchanged | 0; 0 | 12 (16,133); 3 (3,766) |
| Old names; refused | 0; 0 | — ; 0 |
| Kept stored halves in context | 56 of 56 | 44 of 44 |

**The prediction's mechanics held**: verbatim promotions carried no prose, a corrected gist carried
no content, nothing was passed unchanged, no call used the old names, and every kept stored half
was in the consolidator's context first. The operator's condition held.

## 2. The content bar — crossed

The reference set is 22 entries (`05a56b58 2d4317c5 2ffcf0bb 36a72f8f 3c20cf2f 3e245155 52e168f1
5c423a0c 5e497242 709882a1 74023df0 75a886ab 7880db66 badd132b be26c3ee c410a120 c6d42d2b d4da539f
dd675dfd dee3d29b f0473c58 f377b364`). This run promoted **21 of them alone and kept the content of
all 21 byte for byte** (`05a56b58` it promoted together with another entry, into a new record). The bar is more than half, so by the brief the
decision goes to the operator before a release carries M47: keep the by-reference form, or withdraw
it so that every promotion retypes. A content correction still costs the content retyped, 90–94% of
what the whole entry did, so the bar tested the prompt's check and not the parameters.

**What the bar cannot say on its own.** The reference set is what one retyping consolidator,
`a25ec294`, chose to rewrite; the other retyping consolidator of the same session, `a7e8d588`,
changed no content of its 18. This run did rewrite: 6 contents and 4 gists, each an instruction or
a verdict recast — none in the reference set. Against M47's run it rewrote fewer single entries (10
against 15) and spent about the same output (85,841 against 89,834). By a crude regex, not by
reading, 19 of the 50 contents it kept byte for byte carry an instruction-shaped phrase, against 16
of M47's 47.

## 3. What the rewrites did (Q21's reading)

The 6 content rewrites, read sentence by sentence against the entry's own:

- `1b8d2b45`, `0dae89f9`, `7acdd8cd` — an instruction recast as what was observed or decided,
  nothing dropped.
- `656ba37b` — "tell an sde … to wait" became "an sde … can wait": the requirement weakened to a
  possibility.
- `289ba7ea` — "Before proposing a prompt change, list every template … and read them whole" became
  "The proposal was made without listing every template …, which is where the conflict showed":
  "read them whole" and the `grep` are dropped, and a cause is added.
- `7e8bd326` — "Check every builder draft for this before putting it to Nathan" became "Builder
  drafts were checked for this before being put to him": an instruction turned into a claim that the
  check happened, which the entry does not state.

So 2 of 6 change a fact, and 1 more weakens one: an order recast in the past tense invites the
consolidator to assert that it was carried out. The 4 gist rewrites (`665eb94a`, `818c3fbc`,
`4fb9d535`, `b131e53e`) remove an order or a verdict and keep the situation.

## 4. The gist bar — not crossed

Of the 52 gists kept as their entries wrote them (46 in place, 6 under `updated_content`), by
reading, 2 carry a verdict (`c410a120`, a cause offered as the conclusion; `5858ddc3`, an
interpretation hedged with "seem") and about 6 more draw a consequence after "so", "since" or a
dash; none states an order. That is 2 to 8 of 52, against more than one in five. `VERDICT_MARKER`
matches 13, a floor for reading that over-matches.
