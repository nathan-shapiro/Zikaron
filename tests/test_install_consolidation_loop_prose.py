"""The consolidate skill's loop and the by-reference promotion, as the shipped texts say them.

Default tier, unmarked. `design/build-plan.md` §M47 made memory-reviewer the author of this wording,
written into `reviews/m47-consolidator-build-review.md` §"Wording" before the code that ships it;
each fenced block there is checked here against what ships, so the two cannot drift apart. The
rest of this file pins what the loop rests on: the error a displaced consolidator is shown, the
closing conditions, and that nothing tells a consolidator when to stop.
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


def _wording_block(number: int) -> str:
    """The fenced block of subsection `number` of the build review's wording section."""
    review = (_ROOT / "reviews" / "m47-consolidator-build-review.md").read_text(encoding="utf-8")
    wording = review.split("\n## Wording", 1)[1].split("\n## Round", 1)[0]
    subsection = wording.split(f"\n### {number}. ", 1)[1].split("\n### ", 1)[0]
    return str(re.findall(r"\n```\n(.*?)\n```", subsection, re.DOTALL)[0])


def _promote_description() -> str:
    source = (_ROOT / "zikaron" / "mcp" / "consolidator.py").read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "zikaron_memory_promote":
            return ast.get_docstring(node) or ""
    raise AssertionError("no zikaron_memory_promote in zikaron/mcp/consolidator.py")


def test_the_prompt_ships_its_four_blocks_as_written() -> None:
    prompt = _flat(CONSOLIDATOR_PROMPT)
    for number in (1, 2, 3, 4):
        assert _flat(_wording_block(number)) in prompt, f"wording block {number}"


def test_the_skill_ships_its_two_blocks_as_written() -> None:
    skill = _flat(_SKILL)
    before, after = _wording_block(5).split("@@SPAWN_INSTRUCTION@@")
    for part in (before, after, _wording_block(6)):
        assert _flat(part) in skill


def test_the_promote_description_is_the_block_as_written() -> None:
    assert _flat(_promote_description()) == _flat(_wording_block(7))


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


def test_nothing_tells_a_consolidator_when_to_stop() -> None:
    """When to stop is the consolidator's own judgment (operator, 2026-12-29): the prompt names no
    threshold, and none of the brief's withdrawn wordings survives in it."""
    prompt = _flat(CONSOLIDATOR_PROMPT)
    for withdrawn in ("context is filling", "legitimate", "budget"):
        assert withdrawn not in prompt
