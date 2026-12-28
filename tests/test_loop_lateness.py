"""The two lateness meters in `tests/loop_lateness.py`, which the suite's subtracting wall-clock
ceilings rest on.

That a block is counted is a lower bound on real time, which a stall of the process only raises.
That a wait is not counted is a claim about scheduling rather than time: the meter goes on ticking
while the code waits off the loop or with the GIL released, so no tick sleeps through the wait.
Those tests wait for the meter's own ticks, counted by a stopped clock, under a watchdog that
catches only a hang, so no verdict here rests on two threads being scheduled alike.
"""

import asyncio
import threading
import time
from collections.abc import Callable

from tests.loop_lateness import loop_lateness, thread_lateness

_BLOCK_SECONDS = 0.3
_COUNTED_AT_LEAST = 0.25
#: Ticks after the read at entry, so the meter is shown ticking throughout the wait and not once.
_TICKS = 5
_WATCHDOG_SECONDS = 10.0


class _StoppedClock:
    """A clock that never moves and calls `reached` on its `reads`-th read, so a test learns that
    the meter ticked by counting rather than by timing it."""

    def __init__(self, reads: int, reached: Callable[[], None]) -> None:
        self._remaining = reads
        self._reached = reached

    def __call__(self) -> float:
        self._remaining -= 1
        if self._remaining == 0:
            self._reached()
        return 0.0


async def test_a_block_of_the_loop_is_counted() -> None:
    async with loop_lateness() as lateness:
        await asyncio.sleep(0.05)
        time.sleep(_BLOCK_SECONDS)
        await asyncio.sleep(0.05)
    assert lateness.seconds >= _COUNTED_AT_LEAST, lateness


async def test_a_block_that_ends_as_the_meter_exits_is_counted() -> None:
    """The tick in flight at exit: nothing after the block lets the meter's own tick run."""
    async with loop_lateness() as lateness:
        await asyncio.sleep(0.05)
        time.sleep(_BLOCK_SECONDS)
    assert lateness.seconds >= _COUNTED_AT_LEAST, lateness


async def test_the_loop_meter_ticks_through_an_awaited_wait() -> None:
    """The property every ceiling that subtracts it rests on: what the code waited for is left."""
    reached = asyncio.Event()
    async with loop_lateness(_StoppedClock(1 + _TICKS, reached.set)):
        await asyncio.wait_for(reached.wait(), _WATCHDOG_SECONDS)


def test_the_thread_meter_ticks_through_a_wait_that_releases_the_gil() -> None:
    reached = threading.Event()
    with thread_lateness(_StoppedClock(1 + _TICKS, reached.set)):
        assert reached.wait(_WATCHDOG_SECONDS), "the meter did not tick while the caller waited"


def test_a_call_that_holds_the_gil_is_counted_on_the_thread_meter() -> None:
    """A C call that never releases the GIL stalls every other thread, the meter's included. One
    call for the whole hold, and the bar its own length, so neither rides on how fast the host is:
    a stall lengthens both sides."""
    with thread_lateness() as lateness:
        started = time.monotonic()
        sum(range(20_000_000))
        held_for = time.monotonic() - started
    assert held_for >= 0.05, f"too short a hold to tell from jitter: {held_for:.3f}s"
    assert lateness.seconds >= held_for - 0.05, (lateness, held_for)
