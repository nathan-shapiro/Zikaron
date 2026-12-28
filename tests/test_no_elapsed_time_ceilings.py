"""No test bounds an elapsed time from above, which `design/coding-standards.md` §4 forbids.

A ceiling on elapsed time is a verdict a loaded runner can flip, and subtracting a lateness meter
does not rescue it, since one thread of a process can be descheduled while another runs. So this
parses every `.py` file under `tests/` and fails on an `assert` whose comparison bounds an elapsed
time from above, each pair of a chained comparison judged on its own.

A **clock reading** is a call to `monotonic`, `perf_counter` or `time`, or to their `_ns` forms,
with no arguments, on any object — or a name bound in the same function to one. An **elapsed time**
is a clock reading minus anything but a number (a reading less a number is an instant moved into
the past, and a lower bound on it is allowed); a name bound in the same function to an elapsed
time; or an elapsed time plus, minus, times or divided by anything. A pair is a ceiling when its
bounded side — left of `<` or `<=`, right of `>` or `>=` — is an elapsed time, or is a clock reading
compared against a reading plus a number. **It passes as a watchdog** when the bound is a number of
at least 5 — a literal, or a name bound to one and to nothing else, at module level or in the
function itself — or a reading plus such a number, or a name bound to that.

**What it cannot see**, which §4 governs all the same: a bound implicit in a patched deadline, a
formatted age or two timers' order; a count taken over a span of real time; an elapsed time a
helper or a nested coroutine returns; a timeout argument under 5 s; a scaled value whose bound
reads as seconds (`elapsed_ms < 500`); and a bound outside an `assert`, such as a polling helper's
`if time.monotonic() > deadline: pytest.fail(…)`.
"""

import ast
from collections.abc import Iterable
from pathlib import Path
from typing import Final

import pytest

_TESTS: Final = Path(__file__).resolve().parent
_CLOCKS: Final = frozenset(
    {"monotonic", "perf_counter", "time", "monotonic_ns", "perf_counter_ns", "time_ns"}
)
_WATCHDOG_SECONDS: Final = 5


def _numbers(statements: Iterable[ast.AST]) -> dict[str, float]:
    """The names `statements` bind to a numeric literal, and to nothing else."""
    numeric: dict[str, float] = {}
    otherwise: set[str] = set()
    for node in statements:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            literal = value.value if isinstance(value, ast.Constant) else None
            if (
                len(targets) == 1
                and isinstance(literal, int | float)
                and not isinstance(literal, bool)
            ):
                numeric[target.id] = float(literal)
            else:
                otherwise.add(target.id)
    return {name: number for name, number in numeric.items() if name not in otherwise}


class _Scope:
    """What one function binds: readings, elapsed times, and readings plus a number."""

    def __init__(
        self, function: ast.FunctionDef | ast.AsyncFunctionDef, module_numbers: dict[str, float]
    ) -> None:
        # In source order, which `ast.walk`'s breadth-first order is not: a reading bound inside a
        # `with` block and subtracted after it would otherwise be met after the subtraction.
        assignments = sorted(
            (node for node in ast.walk(function) if isinstance(node, ast.Assign | ast.AnnAssign)),
            key=lambda node: (node.lineno, node.col_offset),
        )
        self.numbers = {**module_numbers, **_numbers(assignments)}
        self.readings: set[str] = set()
        self.elapsed: set[str] = set()
        self.deadlines: set[str] = set()
        self.watchdog_deadlines: set[str] = set()
        for node in assignments:
            if isinstance(node, ast.Assign):
                names = {t.id for t in node.targets if isinstance(t, ast.Name)}
                self._bind(names, node.value)
            elif node.value is not None and isinstance(node.target, ast.Name):
                self._bind({node.target.id}, node.value)

    def _bind(self, names: set[str], value: ast.expr) -> None:
        if _is_clock_call(value):
            self.readings |= names
        elif self.is_elapsed(value):
            self.elapsed |= names
        elif self.is_reading_plus(value):
            self.deadlines |= names
            if self.is_watchdog_deadline(value):
                self.watchdog_deadlines |= names

    def is_reading(self, node: ast.expr) -> bool:
        return _is_clock_call(node) or (isinstance(node, ast.Name) and node.id in self.readings)

    def is_number(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Constant):
            return isinstance(node.value, int | float) and not isinstance(node.value, bool)
        return (
            isinstance(node, ast.Name) and node.id in self.numbers and node.id not in self.readings
        )

    def is_elapsed(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.elapsed
        if not isinstance(node, ast.BinOp):
            return False
        if isinstance(node.op, ast.Sub) and self.is_reading(node.left):
            return not self.is_number(node.right)
        if isinstance(node.op, ast.Add | ast.Sub | ast.Mult | ast.Div | ast.FloorDiv):
            return self.is_elapsed(node.left) or self.is_elapsed(node.right)
        return False

    def is_reading_plus(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.deadlines
        return (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Add)
            and (self.is_reading(node.left) or self.is_reading(node.right))
        )

    def is_watchdog_value(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Constant):
            value = node.value
            return (
                isinstance(value, int | float)
                and not isinstance(value, bool)
                and value >= _WATCHDOG_SECONDS
            )
        return isinstance(node, ast.Name) and self.numbers.get(node.id, 0.0) >= _WATCHDOG_SECONDS

    def is_watchdog_deadline(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.watchdog_deadlines
        return (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Add)
            and any(self.is_reading(side) for side in (node.left, node.right))
            and any(self.is_watchdog_value(side) for side in (node.left, node.right))
        )

    def is_ceiling(self, bounded: ast.expr, bound: ast.expr) -> bool:
        if not (
            self.is_elapsed(bounded) or (self.is_reading(bounded) and self.is_reading_plus(bound))
        ):
            return False
        return not (self.is_watchdog_value(bound) or self.is_watchdog_deadline(bound))


def _is_clock_call(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in _CLOCKS
        and not node.args
        and not node.keywords
    )


def ceilings(source: str) -> list[int]:
    """The line of every `assert` in `source` that bounds an elapsed time from above."""
    tree = ast.parse(source)
    numbers = _numbers(tree.body)
    found: set[int] = set()
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        scope = _Scope(function, numbers)
        for node in ast.walk(function):
            if not isinstance(node, ast.Assert):
                continue
            for compare in ast.walk(node.test):
                if isinstance(compare, ast.Compare) and _bounds_from_above(scope, compare):
                    found.add(node.lineno)
    return sorted(found)


def _bounds_from_above(scope: _Scope, compare: ast.Compare) -> bool:
    operands = [compare.left, *compare.comparators]
    for left, op, right in zip(operands[:-1], compare.ops, operands[1:], strict=True):
        if isinstance(op, ast.Lt | ast.LtE) and scope.is_ceiling(left, right):
            return True
        if isinstance(op, ast.Gt | ast.GtE) and scope.is_ceiling(right, left):
            return True
    return False


def test_no_test_bounds_an_elapsed_time_from_above() -> None:
    found = [
        f"{path.relative_to(_TESTS.parent)}:{line}"
        for path in sorted(_TESTS.rglob("*.py"))
        for line in ceilings(path.read_text(encoding="utf-8"))
    ]
    assert not found, (
        "a test bounds an elapsed time from above, which a loaded runner can cross whatever the "
        f"code did (design/coding-standards.md §4): {found}"
    )


_FLAGGED = {
    "an elapsed name under a bound": """
def test() -> None:
    started = time.monotonic()
    elapsed = time.monotonic() - started
    assert elapsed < 0.5
""",
    "an inline subtraction": """
def test() -> None:
    started = time.monotonic()
    assert time.monotonic() - started < 2.0
""",
    "arithmetic on an elapsed name": """
def test() -> None:
    started = time.monotonic()
    elapsed = time.monotonic() - started
    assert elapsed - lateness.seconds < bound
""",
    "one pair of a chain": """
def test() -> None:
    started = time.perf_counter()
    elapsed = time.perf_counter() - started
    assert 0.25 < elapsed < 2
""",
    "the bound on the left": """
def test() -> None:
    started = loop.time()
    assert 1.0 > loop.time() - started
""",
    "a computed bound": """
def test() -> None:
    started = time.monotonic()
    elapsed = time.monotonic() - started
    assert elapsed < ddl.BUSY_TIMEOUT_MS / MS_PER_SECOND
""",
    "a reading against a reading plus a number": """
def test() -> None:
    deadline = time.monotonic() + 1.0
    assert time.monotonic() < deadline
""",
    "a nanosecond reading": """
def test() -> None:
    started = time.monotonic_ns()
    assert time.monotonic_ns() - started < budget_ns
""",
    "an age under the watchdog": """
def test() -> None:
    assert time.time() - stamp < 2.0
""",
    "readings bound inside a block": """
async def test() -> None:
    async with meter():
        started = time.monotonic()
        await request()
        finished = time.monotonic()
    elapsed = finished - started
    assert elapsed < 0.5
""",
    "a bound inside a larger assertion": """
def test() -> None:
    started = time.monotonic()
    refused = request()
    assert refused is not None and time.monotonic() - started < 0.5
""",
    "a bound named as another function names a watchdog": """
def other() -> None:
    budget = 20

def test() -> None:
    started = time.monotonic()
    budget = budget_ms / 1000
    assert time.monotonic() - started < budget
""",
    "a reading whose name another function binds to a number": """
def other() -> None:
    started = 0.0

def test() -> None:
    started = time.monotonic()
    assert time.monotonic() - started < 0.5
""",
}

_PASSED = {
    "a lower bound": """
def test() -> None:
    started = time.monotonic()
    assert time.monotonic() - started > 1.0
""",
    "a literal watchdog": """
def test() -> None:
    started = time.monotonic()
    assert time.monotonic() - started < 30.0
""",
    "a named watchdog": """
_WATCHDOG_SECONDS = 10.0

def test() -> None:
    started = time.monotonic()
    assert time.monotonic() - started < _WATCHDOG_SECONDS
""",
    "a watchdog named in the function": """
def test() -> None:
    watchdog = 10.0
    started = time.monotonic()
    assert time.monotonic() - started < watchdog
""",
    "a watchdog deadline": """
_REPORT_SECONDS = 30.0

def test() -> None:
    deadline = time.monotonic() + _REPORT_SECONDS
    assert time.monotonic() < deadline
""",
    "an instant moved into the past": """
def test() -> None:
    long_ago = time.time() - 600.0
    assert stamp > long_ago
""",
    "an age read through a call": """
def test() -> None:
    tracker = ActivityTracker(last_activity=time.monotonic())
    assert tracker.idle_for() < 1.0
""",
    "a count on a double built from a reading": """
def test() -> None:
    deadline = Counting(at=time.monotonic() + 1.0)
    assert deadline.attempts_after <= 1
""",
    "the bracket": """
def test() -> None:
    started = time.monotonic()
    seen_at = time.monotonic()
    assert started + budget <= handed.at <= seen_at + budget
""",
    "a renewed stamp at half its aging": """
def test() -> None:
    assert time.time() - lock.stat().st_mtime < 300.0
""",
}


@pytest.mark.parametrize("source", _FLAGGED.values(), ids=_FLAGGED.keys())
def test_it_flags(source: str) -> None:
    assert ceilings(source), source


@pytest.mark.parametrize("source", _PASSED.values(), ids=_PASSED.keys())
def test_it_passes(source: str) -> None:
    assert ceilings(source) == [], source
