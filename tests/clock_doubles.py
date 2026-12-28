"""A clock and a socket that a test moves by hand, for code whose deadlines are read off `time`.

A test substitutes `SteppedClock` for the `time` name the module under test looks up —
`monkeypatch.setattr(module, "time", clock)` — which reaches that module alone, where patching
`time.monotonic` itself reaches every thread in the process. The clock moves only when the code
sleeps or a double moves it, so a deadline is reached after an exact number of steps whatever the
host's load (`design/coding-standards.md` §4).
"""

import math

import pytest


class SteppedClock:
    """`time` as one module sees it: a monotonic clock, and a wall clock far from it, that move
    only when moved, and that fail the test once read, slept or moved past `limit`.

    The failure is the watchdog for code that would spin on this clock: nothing can interrupt a
    loop that never yields, so the clock itself has to refuse to go on. It is `pytest.fail`, which
    an `except Exception` in the code under test cannot swallow, as it would an assertion.
    """

    def __init__(self, *, limit: float = math.inf) -> None:
        self.now = 0.0
        self._limit = limit

    def monotonic(self) -> float:
        self._check()
        return self.now

    def time(self) -> float:
        return 1_800_000_000.0 + self.now

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        self.now += seconds
        self._check()

    def _check(self) -> None:
        if self.now > self._limit:
            pytest.fail(f"went on past its deadline, to {self.now}s")


class DribblingSocket:
    """A peer that answers one byte per read, each read taking `step` of `clock`, and never a
    newline: the timeout set before each read is recorded, and a read past the clock's limit fails
    the test."""

    def __init__(self, clock: SteppedClock, *, step: float) -> None:
        self._clock = clock
        self._step = step
        self.timeouts: list[float] = []
        self.reads = 0

    def settimeout(self, seconds: float) -> None:
        self.timeouts.append(seconds)

    def sendall(self, _data: bytes) -> None:
        pass

    def recv(self, _size: int) -> bytes:
        self.reads += 1
        self._clock.advance(self._step)
        return b" "
