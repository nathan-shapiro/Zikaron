"""What each RPC method is to the dispatcher: its handler, and which connection it gets.

`architecture.md` §"The service's connections" is normative. The classification decides which
connection a request gets: a read leases a pool connection for its handler's span; a write runs on
the writer, whose transactions the primitive serializes; and a recorded read — the two memory read
verbs — is handed no connection, since it leases one for its read transaction alone and commits its
events through the event writer afterwards. A method is a write if it can write `memory.db` other
than the event rows it emits about itself, whatever its name suggests — `memory_fetch` mints
receipts.

Declared beside each handler in its dispatch module's table, so a method cannot arrive unclassified.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, ClassVar

from zikaron.core.errors import ZikaronError
from zikaron.core.store.deadline import Deadline
from zikaron.service.envelope import ResolvedEnvelope
from zikaron.service.params import Handler
from zikaron.service.serialize import RpcResult

if TYPE_CHECKING:
    from zikaron.service.context import ServiceContext


class Access(Enum):
    """Which connection a method's handler runs on."""

    READ = "read"
    WRITE = "write"
    RECORDED_READ = "recorded_read"


def _service_budget(_params: dict[str, object]) -> Deadline:
    return Deadline.budget()


#: How a method names a failure to obtain its connection that is a fact about the filesystem: the
#: wire error it becomes, or `None` to answer it `internal_error` as a memory verb does.
type StoreFailure = Callable[[str, OSError], ZikaronError | None]


def _unnamed(_method: str, _error: OSError) -> None:
    return None


#: What a method changes in the service's own state the moment its request arrives, before its
#: deadline is read or its connection obtained — so it holds whatever the request then answers.
#: It must not raise: it runs ahead of the parameters' validation, so it reads them raw.
type Receipt = Callable[["ServiceContext", ResolvedEnvelope, dict[str, object]], None]


def _nothing(
    _ctx: "ServiceContext", _envelope: ResolvedEnvelope, _params: dict[str, object]
) -> None:
    return None


#: A recorded read's handler: given no connection, and the request's deadline in its place.
type RecordedHandler = Callable[
    ["ServiceContext", ResolvedEnvelope, dict[str, object], Deadline], Awaitable[RpcResult]
]


@dataclass(frozen=True, slots=True)
class Method:
    """One dispatch-table entry for a handler that runs on the connection the dispatcher obtains.

    `deadline` reads the request's own deadline from its parameters, before any connection is
    obtained, so the wait for that connection is bounded by a value validation has accepted. A
    method that takes its caller's deadline names it; every other takes the service's budget.
    """

    handler: Handler
    access: Access
    deadline: Callable[[dict[str, object]], Deadline] = _service_budget
    store_failure: StoreFailure = _unnamed
    on_receipt: Receipt = _nothing

    def __post_init__(self) -> None:
        if self.access is Access.RECORDED_READ:
            raise ValueError("a recorded read is a RecordedRead, whose handler takes no connection")


@dataclass(frozen=True, slots=True)
class RecordedRead:
    """One dispatch-table entry for a memory read verb, whose handler leases its own connection.

    A type of its own rather than a `Method` with another `Access`, because its handler's signature
    differs — no connection, the deadline instead — and one type per shape is what lets the type
    checker refuse a handler classified under the wrong one.
    """

    access: ClassVar[Access] = Access.RECORDED_READ
    handler: RecordedHandler
    deadline: Callable[[dict[str, object]], Deadline] = _service_budget
    store_failure: StoreFailure = _unnamed
    on_receipt: Receipt = _nothing
