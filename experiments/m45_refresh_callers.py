"""Who calls `zikaron_knowledge_refresh`, on which corpora, and what a main session does next.

Usage:
    .venv/bin/python -I experiments/m45_refresh_callers.py ~/.claude/projects/-home-nathan-Memory ...

For `design/build-plan.md` §M45. Each argument is one project's transcript directory. A caller is
`main` for the session's own transcript and the subagent's `agentType` from the `.meta.json` beside
a subagent transcript; a call that names no corpus refreshes every one. Only `assistant` records
are read for calls, and each tool call is counted once by its id: an `api-request-blob` record
replays the messages sent, and a forked session's transcript copies its parent's history, so
counting every record counts one call two or three times. Claude Code prunes transcripts, so a
count describes what survives, not everything a project ever ran.

For every main-session refresh that names a code-knowledge corpus, it prints whether the
`zikaron-document-code` skill or a `zikaron-code-orchestrator` spawn follows before the session's
next prompt, and after how many tool calls: one followed by neither is a recurrence of what M45
addresses, unless the session's next words say the documents are behind — an attended session
that reports this and stops is the answer working. A main-session refresh naming no corpus is
listed apart as a candidate, since this script cannot see whether the store held a code-knowledge
corpus then.

The window ends at a prompt a person wrote. A `user` record is not one when it is a tool's result,
when it is marked `isMeta` (a skill's text, a relayed agent message) or `isCompactSummary`, or
when its text opens with `<task-notification>` or `<teammate-message>`, the envelopes the harness
writes for a subagent's report and a teammate's message: a main session directing subagents
receives those within minutes of any call. A local slash command typed during a run (`/context`,
`/model`) leaves a `user` record opening `<local-command-stdout>` that still ends the window; each
line names its corpus and its transcript, so such a case is quick to dismiss.
"""

import collections
import json
import sys
from dataclasses import dataclass
from pathlib import Path

TOOL_SUFFIX = "zikaron_knowledge_refresh"
CODE_KNOWLEDGE = "code-knowledge"
SKILL = "zikaron-document-code"
ORCHESTRATOR = "zikaron-code-orchestrator"
HARNESS_ENVELOPES = ("<task-notification>", "<teammate-message>")


@dataclass(frozen=True, slots=True)
class _Call:
    id: str
    name: str
    arguments: object


#: One transcript in order: a tool call, or `None` for a prompt the session received.
type _Events = list[_Call | None]


def _caller(transcript: Path) -> str:
    if "subagents" not in transcript.parts:
        return "main"
    meta = transcript.with_suffix(".meta.json")
    try:
        agent_type = json.loads(meta.read_text()).get("agentType")
    except (OSError, ValueError):
        return "subagent (type unknown)"
    return str(agent_type) if agent_type else "subagent (type unknown)"


def _corpus_kind(arguments: object) -> str:
    name = arguments.get("name") if isinstance(arguments, dict) else None
    if not name:
        return "every corpus"
    if name == CODE_KNOWLEDGE or str(name).startswith(f"{CODE_KNOWLEDGE}/"):
        return "a code-knowledge corpus"
    return f"other: {name}"


def _is_prompt(record: dict[str, object]) -> bool:
    """A user record that is a prompt a person wrote."""
    if record.get("type") != "user" or record.get("isMeta") or record.get("isCompactSummary"):
        return False
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        if any(isinstance(block, dict) and block.get("type") == "tool_result" for block in content):
            return False
        content = " ".join(
            str(block.get("text", "")) for block in content if isinstance(block, dict)
        )
    return isinstance(content, str) and not content.lstrip().startswith(HARNESS_ENVELOPES)


def _events(transcript: Path) -> _Events:
    events: _Events = []
    with transcript.open(errors="replace") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            if _is_prompt(record):
                events.append(None)
                continue
            if record.get("type") != "assistant":
                continue
            message = record.get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, list):
                continue
            events.extend(
                _Call(str(block.get("id")), str(block.get("name", "")), block.get("input"))
                for block in content
                if isinstance(block, dict) and block.get("type") == "tool_use"
            )
    return events


def _regenerates(call: _Call) -> bool:
    arguments = call.arguments if isinstance(call.arguments, dict) else {}
    if call.name == "Skill":
        return arguments.get("skill") == SKILL
    return call.name in {"Agent", "Task"} and arguments.get("subagent_type") == ORCHESTRATOR


def _follow_up(events: _Events, after: int) -> str:
    """What regenerates the documents after the refresh at `after`, before the next prompt."""
    calls = 0
    for event in events[after + 1 :]:
        if event is None:
            break
        calls += 1
        if _regenerates(event):
            return f"followed by {event.name} after {calls} tool calls"
    return f"not followed before the next prompt ({calls} tool calls)"


def main() -> int:
    for project in map(Path, sys.argv[1:]):
        callers: dict[str, tuple[str, str]] = {}
        follow_ups: dict[str, str] = {}
        for transcript in sorted(project.rglob("*.jsonl")):
            caller = _caller(transcript)
            events = _events(transcript)
            for index, event in enumerate(events):
                if event is None or not event.name.endswith(TOOL_SUFFIX):
                    continue
                kind = _corpus_kind(event.arguments)
                callers.setdefault(event.id, (caller, kind))
                if caller == "main" and not kind.startswith("other:"):
                    arguments = event.arguments if isinstance(event.arguments, dict) else {}
                    named = arguments.get("name") or "no name"
                    follow_ups.setdefault(
                        event.id,
                        f"{kind}: {_follow_up(events, index)} — {named}, {transcript.name}",
                    )
        counts = collections.Counter(callers.values())
        print(f"## {project.name}: {sum(counts.values())} refresh calls")
        for (caller, kind), count in sorted(counts.items()):
            print(f"  {count:5}  {caller:28}  {kind}")
        named = sorted(line for line in follow_ups.values() if line.startswith("a code"))
        unnamed = sorted(line for line in follow_ups.values() if line.startswith("every"))
        sections = (("named, a recurrence if not followed", named), ("unnamed, candidates", unnamed))
        for heading, lines in sections:
            if lines:
                print(f"  main-session refreshes of code knowledge — {heading}:")
                for line in lines:
                    print(f"    {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
