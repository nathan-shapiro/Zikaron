"""What each consolidator of one session did, read from its Claude Code transcript.

Usage:
    .venv/bin/python -I experiments/m47_consolidator_transcripts.py <session transcript directory>
    .venv/bin/python -I experiments/m47_consolidator_transcripts.py <directory> \
        --entry <uuid prefix> --consolidator <agent id prefix>
    .venv/bin/python -I experiments/m47_consolidator_transcripts.py <directory> \
        --reference <M47's run directory> <the retyping run's directory>

For `design/build-plan.md` §M47 and §M48. The directory is a session's own, as
`~/.claude/projects/<project>/<session id>/`, whose `subagents/` holds one transcript per subagent
beside a `.meta.json` naming its `agentType`; every `zikaron-consolidator` there is read. Each tool
call is counted once by its id, and each request once by its message id, since a transcript records
a block more than once.

Per consolidator it prints its requests, peak context and token totals, each compaction and the
first Zikaron call after it, the `remaining_groups` it was first and last served, its merges, how
many spill files it read that could not be put back together and how many transcript lines did not
parse, and its single-entry promotions split by what each passed — neither (by reference); the
gist alone; the content alone; both, each changed; a half passed byte-identical to the served
record's, beside one changed or alone; both unchanged; a call spelled with M47's names, which M48's
tool refuses at its boundary; refused by the ladder; and record not found — with the characters
each carried. A call's halves are read under either spelling, `updated_gist` and
`updated_content` or `gist` and `content`. For every call that landed and omitted a half —
whatever row it is counted in, a half passed unchanged beside an omitted one and an entry never
served included — it answers whether the entry's text was **in context**, by M47's definition:
the entry's record as this consolidator was served it at the call's `expected_version` — taken
from its own `zikaron_memory_next_group` results, conflict responses and reads of spill files,
never from the store — has its gist and its content each appear whole, after JSON unescaping, in
some tool result before the call, with no compaction between the latest such result and the call.
There are three answers: *in context*; *undetermined*, where a compaction separates them from the
call; and *not in context*, where no tool result before the call carries them — said with its
reason when this consolidator was never served a record of that entry at that version, the case of
an entry named from `remaining_uuids` alone. A call the ladder refused wrote nothing, so it is
counted and not answered: only a call that landed can fail the condition.

With `--reference`, it derives M48's reference set from two session directories — entries M47's
run promoted by reference that the retyping run promoted alone with the gist kept byte for byte and
the content changed — and prints its uuid prefixes and, for each consolidator read and then for
the run over all of them, its size, how many of the set were promoted alone, and how many of those
kept the content byte for byte, by prefix.

With `--entry` and `--consolidator`, it asks that question of one entry in one consolidator's
transcript, through the same function: at the first write call naming the entry there, at that
call's version, else at the transcript's end, at the latest version that consolidator was served.
It prints counts and uuid prefixes only, never an entry's prose, so its output can go into a
research note about another project's store.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

CONSOLIDATOR = "zikaron-consolidator"
WRITE_VERBS = ("zikaron_memory_promote", "zikaron_memory_merge", "zikaron_memory_discard")
_LINE_NUMBER = re.compile(r"^\s*\d+\t", re.MULTILINE)
_REMAINING = re.compile(r'"remaining_groups":\s*(\d+)')


@dataclass
class Call:
    position: int
    name: str
    arguments: dict[str, object]
    result: str = ""
    failed: bool = False


@dataclass
class Transcript:
    agent_id: str
    calls: list[Call] = field(default_factory=list)
    results: list[tuple[int, str]] = field(default_factory=list)
    compactions: list[int] = field(default_factory=list)
    unparsed_lines: int = 0
    requests: int = 0
    peak_context: int = 0
    cache_read: int = 0
    output: int = 0


def _tool_name(name: str) -> str:
    return name.rsplit("__", 1)[-1]


def _text_of(content: object) -> str:
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    return str(content)


def read_transcript(path: Path) -> Transcript:
    transcript = Transcript(agent_id=path.stem.removeprefix("agent-"))
    seen_calls: dict[str, Call] = {}
    seen_messages: set[str] = set()
    seen_results: set[str] = set()
    # `split("\n")`, not `splitlines()`: a JSON line may hold U+2028 or U+0085 raw inside a string.
    for position, line in enumerate(path.read_text(errors="replace").split("\n")):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            transcript.unparsed_lines += 1
            continue
        if record.get("subtype") == "compact_boundary":
            transcript.compactions.append(position)
        if record.get("type") not in ("user", "assistant"):
            # An `api-request-blob` replays a message into a later request, with some results
            # elided to "[Result not shown]"; read as a result of its own, it would put text after
            # a compaction that the conversation itself never received there.
            continue
        message = record.get("message") or {}
        usage = message.get("usage") or {}
        if usage and message.get("id") and message["id"] not in seen_messages:
            seen_messages.add(message["id"])
            context = sum(
                usage.get(key) or 0
                for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            )
            transcript.requests += 1
            transcript.peak_context = max(transcript.peak_context, context)
            transcript.cache_read += usage.get("cache_read_input_tokens") or 0
            transcript.output += usage.get("output_tokens") or 0
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use" and part["id"] not in seen_calls:
                call = Call(position, _tool_name(part["name"]), dict(part.get("input") or {}))
                seen_calls[part["id"]] = call
                transcript.calls.append(call)
            elif part.get("type") == "tool_result" and part.get("tool_use_id") not in seen_results:
                seen_results.add(part.get("tool_use_id"))
                text = _text_of(part.get("content"))
                transcript.results.append((position, text))
                if part.get("tool_use_id") in seen_calls:
                    seen_calls[part["tool_use_id"]].result = text
                    seen_calls[part["tool_use_id"]].failed = bool(part.get("is_error"))
    return transcript


def _harvest(value: object, into: dict[tuple[str, int], tuple[str, str]]) -> None:
    if isinstance(value, dict):
        uuid, version = value.get("uuid"), value.get("expected_version", value.get("version"))
        gist, content = value.get("gist"), value.get("content")
        if isinstance(uuid, str) and isinstance(version, int) and isinstance(gist, str):
            if isinstance(content, str):
                into[(uuid, version)] = (gist, content)
        for inner in value.values():
            _harvest(inner, into)
    elif isinstance(value, list):
        for inner in value:
            _harvest(inner, into)


Records = dict[tuple[str, int], tuple[str, str]]
NOT_SERVED = "not in context (no record of this entry at this version in this transcript)"


def served_records(transcript: Transcript) -> tuple[Records, int]:
    """Every record this consolidator was served, by `(uuid, version)`, and how many spill files it
    read that could not be put back together — each one records this count cannot see, so a
    nonzero count says a *not in context* may be this script's and not the consolidator's."""
    records: Records = {}
    pages: dict[str, dict[int, str]] = {}
    for call in transcript.calls:
        if call.name.startswith("zikaron_memory_"):
            try:
                _harvest(json.loads(call.result), records)
            except json.JSONDecodeError:
                pass
        elif (
            call.name == "Read"
            and not call.failed
            and "zikaron" in str(call.arguments.get("file_path", ""))
        ):
            offset = int(call.arguments.get("offset") or 0)
            pages.setdefault(str(call.arguments["file_path"]), {}).setdefault(offset, call.result)
    unparsed = 0
    for parts in pages.values():
        body = "".join(_LINE_NUMBER.sub("", text) for _, text in sorted(parts.items()))
        try:
            _harvest(json.loads(body), records)
        except json.JSONDecodeError:
            unparsed += 1
    return records, unparsed


def _escaped(text: str) -> tuple[str, str]:
    """`text` as a JSON string body, both ways a result may hold it: a spill file keeps non-ASCII
    characters as they are, and an inline result may escape them."""
    return json.dumps(text, ensure_ascii=False)[1:-1], json.dumps(text)[1:-1]


def in_context(transcript: Transcript, gist: str, content: str, position: int) -> str:
    """M47's answer for one record at one point of one consolidator's transcript."""
    latest: list[int] = []
    for needles in (_escaped(gist), _escaped(content)):
        found = [
            where
            for where, text in transcript.results
            if where < position and any(needle in text for needle in needles)
        ]
        if not found:
            return "not in context"
        latest.append(max(found))
    if any(min(latest) < boundary < position for boundary in transcript.compactions):
        return "undetermined"
    return "in context"


def answer(transcript: Transcript, records: Records, key: tuple[str, int], position: int) -> str:
    """The one answer `report` and `ask` both give, from this consolidator's own records."""
    served = records.get(key)
    if served is None:
        return NOT_SERVED
    return in_context(transcript, *served, position)


def _first_zikaron_call_after(transcript: Transcript, boundary: int) -> str:
    for call in transcript.calls:
        if call.position > boundary and call.name.startswith("zikaron_memory_"):
            return call.name
    return "none"


#: A call M48's tool refused at its boundary for naming `gist` or `content`, which it no longer
#: has: FastMCP's validation answers `Unexpected keyword argument` before any request is sent.
_OLD_NAMES = re.compile(r"unexpected_keyword_argument")

KINDS = (
    "by reference",
    "gist alone",
    "content alone",
    "both, each changed",
    "a half passed unchanged",
    "both unchanged",
    "old names",
    "refused",
    "record not found",
)


@dataclass
class Promotion:
    """One single-entry `zikaron_memory_promote` call, classified by what it passed."""

    uuid: str
    version: int
    position: int
    kind: str
    characters: int
    landed: bool
    content_kept: bool
    keeps_stored: bool


def _halves(arguments: dict[str, object]) -> tuple[object, object]:
    """A call's gist and content under either spelling — M48's `updated_*`, or M47's names."""
    return (
        arguments.get("updated_gist", arguments.get("gist")),
        arguments.get("updated_content", arguments.get("content")),
    )


def promotions(transcript: Transcript, records: Records) -> list[Promotion]:
    """Every single-entry promotion this consolidator made, against the record it was served."""
    found: list[Promotion] = []
    for call in transcript.calls:
        absorb = call.arguments.get("absorb")
        if call.name != "zikaron_memory_promote" or not isinstance(absorb, list) or len(absorb) != 1:
            continue
        uuid, version = str(absorb[0]["uuid"]), int(absorb[0]["expected_version"])
        gist, content = _halves(call.arguments)
        characters = len(str(gist or "")) + len(str(content or ""))
        landed = '"uuid"' in call.result and '"conflict"' not in call.result
        served = records.get((uuid, version))
        old_keys = "gist" in call.arguments or "content" in call.arguments
        if call.failed and old_keys and _OLD_NAMES.search(call.result):
            kind = "old names"
        elif not landed:
            kind = "refused"
        elif gist is None and content is None:
            kind = "by reference"
        elif served is None:
            kind = "record not found"
        else:
            unchanged = [
                given == own for given, own in zip((gist, content), served) if given is not None
            ]
            if all(unchanged) and len(unchanged) == 2:
                kind = "both unchanged"
            elif any(unchanged):
                kind = "a half passed unchanged"
            elif len(unchanged) == 2:
                kind = "both, each changed"
            else:
                kind = "gist alone" if gist is not None else "content alone"
        content_kept = landed and (
            content is None or (served is not None and content == served[1])
        )
        keeps_stored = landed and (gist is None or content is None)
        found.append(
            Promotion(
                uuid, version, call.position, kind, characters, landed, content_kept, keeps_stored
            )
        )
    return found


def reference_set(m47_run: Path, retyping_run: Path) -> set[str]:
    """M48's reference set: entries M47's run promoted by reference that the retyping run
    promoted alone with the gist kept byte for byte and the content changed."""
    by_reference: set[str] = set()
    for transcript in map(read_transcript, consolidator_transcripts(m47_run)):
        records, _ = served_records(transcript)
        by_reference |= {
            p.uuid for p in promotions(transcript, records) if p.kind == "by reference"
        }
    content_changed: set[str] = set()
    for transcript in map(read_transcript, consolidator_transcripts(retyping_run)):
        records, _ = served_records(transcript)
        for p in promotions(transcript, records):
            served = records.get((p.uuid, p.version))
            if p.landed and served is not None and not p.content_kept:
                call = next(c for c in transcript.calls if c.position == p.position)
                if _halves(call.arguments)[0] == served[0]:
                    content_changed.add(p.uuid)
    return by_reference & content_changed


def report(transcript: Transcript, reference: set[str] | None = None) -> dict[str, bool]:
    """Print one consolidator's figures, and return, for each entry of `reference` it promoted
    alone, whether the content was kept byte for byte."""
    records, unparsed = served_records(transcript)
    remaining = [int(value) for _, text in transcript.results for value in _REMAINING.findall(text)]
    print(f"consolidator {transcript.agent_id[:8]}")
    print(
        f"  requests {transcript.requests}, peak context {transcript.peak_context:,}, "
        f"cache read {transcript.cache_read:,}, output {transcript.output:,}"
    )
    first, last = (remaining[0], remaining[-1]) if remaining else (None, None)
    print(f"  remaining_groups first {first}, last {last}")
    for boundary in transcript.compactions:
        print(f"  compaction; first Zikaron call after it: {_first_zikaron_call_after(transcript, boundary)}")
    merges = sum(1 for call in transcript.calls if call.name == "zikaron_memory_merge")
    found = promotions(transcript, records)
    print(
        f"  merges {merges}; spill files read but not parsed {unparsed}; "
        f"transcript lines not parsed {transcript.unparsed_lines}"
    )
    print("  single-entry promotions, by what was passed: count (characters)")
    for kind in KINDS:
        of_kind = [p for p in found if p.kind == kind]
        print(f"    {kind}: {len(of_kind)} ({sum(p.characters for p in of_kind):,})")
    for p in found:
        if p.keeps_stored:
            verdict = answer(transcript, records, (p.uuid, p.version), p.position)
            print(f"  {p.kind} {p.uuid[:8]}: {verdict}")
    alone = {p.uuid: p.content_kept for p in found if p.landed and p.uuid in (reference or ())}
    if reference is not None:
        _print_reference(reference, alone, "  ")
    return alone


def _print_reference(reference: set[str], alone: dict[str, bool], indent: str) -> None:
    kept = sorted(uuid[:8] for uuid, was_kept in alone.items() if was_kept)
    print(
        f"{indent}reference set {len(reference)}: promoted alone {len(alone)}, "
        f"content kept byte for byte {len(kept)}: {' '.join(kept)}"
    )


def consolidator_transcripts(directory: Path) -> list[Path]:
    found = []
    for meta in sorted((directory / "subagents").glob("*.meta.json")):
        if json.loads(meta.read_text()).get("agentType") == CONSOLIDATOR:
            found.append(meta.with_name(meta.name.removesuffix(".meta.json") + ".jsonl"))
    return found


def ask(transcripts: list[Transcript], entry: str, consolidator: str) -> str:
    target = next(t for t in transcripts if t.agent_id.startswith(consolidator))
    records, _ = served_records(target)
    key: tuple[str, int] | None = None
    position = max(where for where, _ in target.results) + 1
    for call in target.calls:
        absorb = call.arguments.get("absorb")
        if call.name in WRITE_VERBS and isinstance(absorb, list):
            named = [row for row in absorb if str(row.get("uuid", "")).startswith(entry)]
            if named:
                key = (str(named[0]["uuid"]), int(named[0]["expected_version"]))
                position = call.position
                break
    if key is None:
        known = sorted(k for k in records if k[0].startswith(entry))
        if not known:
            return NOT_SERVED
        key = known[-1]
    return answer(target, records, key, position)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--entry")
    parser.add_argument("--consolidator")
    parser.add_argument(
        "--reference",
        nargs=2,
        type=Path,
        metavar=("M47_RUN", "RETYPING_RUN"),
        help="the session directories M48's reference set is derived from",
    )
    arguments = parser.parse_args()
    transcripts = [read_transcript(path) for path in consolidator_transcripts(arguments.directory)]
    if arguments.entry and arguments.consolidator:
        print(ask(transcripts, arguments.entry, arguments.consolidator))
        return 0
    reference = reference_set(*arguments.reference) if arguments.reference else None
    if reference is not None:
        print("reference set: " + " ".join(sorted(uuid[:8] for uuid in reference)))
    run: dict[str, bool] = {}
    for transcript in transcripts:
        run |= report(transcript, reference)
    if reference is not None and len(transcripts) > 1:
        print("the run, over every consolidator read")
        _print_reference(reference, run, "  ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
