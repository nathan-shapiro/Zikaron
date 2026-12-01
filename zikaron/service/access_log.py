"""The `call` event: one row per dispatched RPC, posted where nothing waits for it.

`schema.md` §"`call` is an access log" is normative. The semantic kinds answer *what happened to the
store*; this answers *what was asked of it*, including everything that was asked and refused, and
it is emitted at the dispatch seam so that a method added later is instrumented because it is in
the table rather than because somebody remembered.

**It is best-effort, and that is a mechanism rather than an intention.** A row is posted to the
event writer after its handler has returned, and nothing waits for it to commit: it lands with the
writer's next batch, behind a held write lock if need be, and is dropped only when that batch fails.
The semantic kinds remain the authority on what happened to the store.

**Nothing this module does may reach a caller's answer.** The seam encodes its response line before
it posts the row, so the property holds by construction — which matters because the row describes a
handler that has already committed: a failure propagating from here would answer `internal_error`
for a `memory_remember` that is durably in the store, the agent would retry, and the store would
gain a duplicate.
"""

import logging
from dataclasses import dataclass

from zikaron.core.errors import ErrorCode
from zikaron.core.events import CallDetail, EventOrigin
from zikaron.core.records.memory import EventRow
from zikaron.service.event_writer import EventWriter
from zikaron.service.rpc import ProtocolErrorCode

_LOGGER = logging.getLogger("zikaron.service")


@dataclass(slots=True)
class AccessLog:
    """A store's access log, posting to its event writer, or a stopped one that writes nothing."""

    _events: EventWriter | None
    #: Whether a refused payload has already been logged since a row was last queued: one line per
    #: run, so a defect that refuses every row does not flood the log.
    _reported: bool = False

    def record(
        self,
        *,
        origin: EventOrigin,
        method: str,
        refused: ErrorCode | ProtocolErrorCode | None,
        duration_ms: float,
    ) -> None:
        """Post one `call` row, or drop it. No failure of it reaches the caller.

        `refused` is typed over both error enums rather than over the name it becomes, which is what
        makes `mypy --strict` refuse a bare string here: `CallDetail.error_code` is `str | None`,
        because `ErrorCode` is an `IntEnum` whose `str()` is its wire integer and a member stored
        there would be refused by the row's own validation and the row dropped — leaving an access
        log that holds no refusal at all. So the conversion happens once, here, off a parameter no
        string satisfies.
        """
        if self._events is None:
            return
        detail = CallDetail(
            method=method,
            ok=refused is None,
            error_code=None if refused is None else refused.wire_name,
            duration_ms=duration_ms,
        )
        try:
            row = EventRow.build(ctx=origin, detail=detail, memory_uuid=None)
        except (TypeError, ValueError):
            if not self._reported:
                self._reported = True
                _LOGGER.exception("refused a call event's own payload")
            return
        self._reported = False
        self._events.post(row)
