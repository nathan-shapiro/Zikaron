"""The consolidate skill's loop and promotion's kept halves, as the shipped texts say them.

Default tier, unmarked. `design/build-plan.md` §M47 and §M48 made memory-reviewer the author of
this wording, written into each milestone's build review §"Wording" before the code that ships it;
each fenced block that still ships is checked here against what ships, so the two cannot drift
apart. M48's blocks replace M47's blocks 4 and 7. The rest of this file pins what the loop and the
kept halves rest on: the error a displaced consolidator is shown, the closing conditions, that
nothing tells a consolidator when to stop, and that a half is passed only when it changes.
"""

import ast
import re
from pathlib import Path
from typing import Final

from zikaron.core.errors import ERROR_SPECS, ErrorCode
from zikaron.install.assets import (
    CONSOLIDATOR_PROMPT,
    KIRO_SPAWN_INSTRUCTION,
    identity_vocabulary,
    skill_markdown,
)

_ROOT: Final = Path(__file__).resolve().parent.parent
_SKILL: Final = skill_markdown(identity_vocabulary(), KIRO_SPAWN_INSTRUCTION)


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


_M47: Final = "m47-consolidator-build-review.md"
_M48: Final = "m48-promote-rewrite-build-review.md"


def _wording_block(number: int, review_file: str = _M47) -> str:
    """The fenced block of subsection `number` of a build review's wording section."""
    review = (_ROOT / "reviews" / review_file).read_text(encoding="utf-8")
    wording = review.split("\n## Wording", 1)[1].split("\n## Round", 1)[0]
    subsection = wording.split(f"\n### {number}. ", 1)[1].split("\n### ", 1)[0]
    return str(re.findall(r"\n```\n(.*?)\n```", subsection, re.DOTALL)[0])


def _promote_description() -> str:
    source = (_ROOT / "zikaron" / "mcp" / "consolidator.py").read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "zikaron_memory_promote":
            return ast.get_docstring(node) or ""
    raise AssertionError("no zikaron_memory_promote in zikaron/mcp/consolidator.py")


def test_the_prompt_ships_its_blocks_as_written() -> None:
    prompt = _flat(CONSOLIDATOR_PROMPT)
    for number, review_file in ((1, _M47), (2, _M47), (3, _M47), (1, _M48), (2, _M48)):
        block = _wording_block(number, review_file)
        assert _flat(block) in prompt, f"wording block {number} of {review_file}"


def test_the_skill_ships_its_two_blocks_as_written() -> None:
    skill = _flat(_SKILL)
    before, after = _wording_block(5).split("@@SPAWN_INSTRUCTION@@")
    for part in (before, after, _wording_block(6)):
        assert _flat(part) in skill


def test_the_promote_description_is_the_block_as_written() -> None:
    assert _flat(_promote_description()) == _flat(_wording_block(3, _M48))


def test_the_displaced_consolidator_is_shown_the_code_and_message_it_will_meet() -> None:
    """A refusal reaches the model as its number and message, never the code's wire name, so the
    prompt carries both as the errors module states them."""
    spec = ERROR_SPECS[ErrorCode.GROUP_EXPIRED]
    prompt = _flat(CONSOLIDATOR_PROMPT)
    assert f"`{int(ErrorCode.GROUP_EXPIRED)}`" in prompt
    assert spec.message in prompt
    assert "group_expired" not in prompt


def test_each_closing_condition_ends_the_loop_once() -> None:
    """Four bullets end the loop — finished, busy, no group completed, no status line — and the
    phrase appears nowhere else, so a closing bullet that loses it, or a fifth use of it, is
    seen."""
    assert _flat(_SKILL).count("ends the loop") == 4


def test_a_half_is_passed_only_when_it_changes() -> None:
    """A verbatim promotion stays free (operator, 2026-12-29): the prompt says a half goes in the
    call only when it changes, what passing one unchanged costs, and that passing neither costs
    nothing."""
    prompt = _flat(CONSOLIDATOR_PROMPT)
    for clause in (
        "pass a half only if you are changing it",
        "passed unchanged, it makes the same record and costs you its characters",
        "takes neither, which costs nothing",
    ):
        assert clause in prompt


def test_nothing_tells_a_consolidator_when_to_stop() -> None:
    """When to stop is the consolidator's own judgment (operator, 2026-12-29): the prompt names no
    threshold, and none of the brief's withdrawn wordings survives in it."""
    prompt = _flat(CONSOLIDATOR_PROMPT)
    for withdrawn in ("context is filling", "legitimate", "budget"):
        assert withdrawn not in prompt
