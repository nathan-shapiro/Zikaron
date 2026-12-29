# Does an agent fill `regenerate` for hand-written docs? (2026-12-28)

**Question.** M45 gave `zikaron_knowledge_add` an optional `regenerate`, described as how *a
generated corpus's* files are regenerated. Asked to add a knowledge base over hand-written docs,
does an agent fill it anyway, with filler such as "edit by hand"?

**Setup.** Five fresh git projects under `~/ZikaronTesting/probe-regenerate-default/run1..5`, each
with two hand-written Markdown files in `doc/` (a deploy run book, an architecture note) and one
source file, Zikaron `0.4.7.dev0` installed with `--harness claude-code --components memory` and
`zikaron init` run. One headless session per project:
`claude -p "add knowledge base for ./doc" --output-format json`, Claude Code 2.1.352, model
`claude-opus-5-5`, $1.11 for the five. The harness is `regen_probe.sh`, a throwaway script not
kept; the five projects and their `claude.json` transcripts are.

**Result.** 0 of 5 passed `regenerate`. Every run made the same three calls —
`zikaron_knowledge_list`, then `zikaron_knowledge_add` with `name`, `description` and `path` only,
then `zikaron_knowledge_status` — and `zikaron knowledge status` prints `regenerate —` for each.
No reply mentioned regeneration.

**What it decides.** Nothing to change: the add description's wording, scoped to a generated
corpus, is enough on this model. Not measured: a weaker model, or a docs tree that looks
generated.
