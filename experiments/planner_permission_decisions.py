"""What decided each code-knowledge planner `--apply` call in this machine's Claude Code transcripts.

Claude Code records on a tool result's `user` record a `permissionDecision` — `decision` and
`reasonType`: `classifier` where auto mode's classifier judged the call, `rule` or
`subcommandResults` where the session's allow rules settled it. Each planner `--apply` call is
tallied by project and by that pair, or as `unrecorded` with the Claude Code version that wrote no
decision. Results: `research/planner-allow-rule.md`.

    .venv/bin/python experiments/planner_permission_decisions.py
"""

import collections
import json
from pathlib import Path

PROJECTS = Path.home() / ".claude" / "projects"


def _decisions(path: Path) -> collections.Counter[tuple[str, str]]:
    commands: dict[str, str] = {}
    tally: collections.Counter[tuple[str, str]] = collections.Counter()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "code-knowledge plan" not in line and "tool_result" not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        content = (record.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                commands[block["id"]] = str((block.get("input") or {}).get("command", ""))
        decision = record.get("permissionDecision")
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            command = commands.get(str(block.get("tool_use_id")), "")
            if "code-knowledge plan" not in command or "--apply" not in command:
                continue
            if isinstance(decision, dict):
                tally[str(decision.get("decision")), str(decision.get("reasonType"))] += 1
            else:
                tally["unrecorded", f"Claude Code {record.get('version')}"] += 1
    return tally


def main() -> None:
    totals: dict[str, collections.Counter[tuple[str, str]]] = collections.defaultdict(
        collections.Counter
    )
    for path in PROJECTS.rglob("*.jsonl"):
        totals[path.relative_to(PROJECTS).parts[0]] += _decisions(path)
    for project, tally in sorted(totals.items()):
        for (decision, reason), count in sorted(tally.items()):
            print(f"{project:<60} {decision:<7} {reason:<18} {count}")


if __name__ == "__main__":
    main()
