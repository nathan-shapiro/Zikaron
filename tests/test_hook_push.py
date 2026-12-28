"""`zikaron.hook.push.run`: suppression, the single connect attempt, the `surface` RPC, and the
failure-relay path (`hook.log` plus a model-facing stdout instruction, always at exit 0 —
`architecture.md` §"Degraded modes" holds the measurement behind that shape).

`architecture.md` §"Degraded modes" and §"Subagent sessions" are normative.
"""

import json
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest

from tests.clock_doubles import SteppedClock
from zikaron.core.errors import ErrorCode
from zikaron.core.store import ddl
from zikaron.harness.spec import CLAUDE_CODE, KIRO, HarnessSpec
from zikaron.hook import connect, failure, push, rpc, tripwire
from zikaron.service import paths

pytestmark = pytest.mark.usefixtures("generous_hook_deadlines")


class _FakeSurfaceService:
    """A UDS server answering exactly one `surface` call with a fixed response, real enough to
    exercise `push.run`'s actual socket path end to end without a real `zikaron-service`."""

    def __init__(
        self,
        sock_path: Path,
        *,
        store_db_path: Path,
        respond_with: dict[str, object],
        never_answers: str | None = None,
        health_reports: dict[str, object] | None = None,
    ) -> None:
        self._store_db_path = store_db_path
        self._respond_with = respond_with
        #: Fields `health()` answers beyond identity — none, as a service too old to report them.
        self._health_reports = health_reports or {}
        #: A method this server reads and then never answers — a live loop behind a handler that
        #: hangs, for `memory_surface`; a listener that accepts and never answers, for `health`.
        self._never_answers = never_answers
        #: Every request this server parsed, in arrival order. Retained rather than discarded so a
        #: test can assert what the *client* actually sent — the envelope in particular, which is
        #: otherwise invisible to every assertion here and so could carry the wrong session label
        #: through a whole green suite.
        self.requests: list[dict[str, object]] = []
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(sock_path))
        self._server.listen(4)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve_forever, daemon=True)
        self._thread.start()

    def _serve_forever(self) -> None:
        self._server.settimeout(0.05)
        while not self._stop.is_set():
            try:
                connection, _ = self._server.accept()
            except TimeoutError:
                continue
            with connection:
                # `connect_once` sends `health()` first and then hands the *same* socket back to
                # its caller for the real request — `push.run` sends `surface` over that identical
                # connection rather than opening a second one, so this loop must answer as many
                # requests as arrive on one accepted connection, not exactly one.
                while True:
                    request = self._read_one_request(connection)
                    if request is None:
                        break
                    self._answer(connection, request)

    def _read_one_request(self, connection: socket.socket) -> dict[str, object] | None:
        buffer = b""
        while not buffer.endswith(b"\n"):
            chunk = connection.recv(4096)
            if not chunk:
                return None
            buffer += chunk
        parsed = json.loads(buffer.decode("utf-8"))
        assert isinstance(parsed, dict)
        return parsed

    def _answer(self, connection: socket.socket, request: dict[str, object]) -> None:
        self.requests.append(request)
        method = request.get("method")
        if method == self._never_answers:
            self._stop.wait()
            return
        response: dict[str, object]
        if method == "health":
            response = {
                "jsonrpc": "2.0",
                "id": request.get("id", 1),
                "result": {
                    "ready": True,
                    "store_path": str(self._store_db_path),
                    "store_id": "test-store-id",
                    **self._health_reports,
                },
            }
        else:
            response = {"jsonrpc": "2.0", "id": request.get("id", 1), **self._respond_with}
        connection.sendall((json.dumps(response) + "\n").encode("utf-8"))

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._server.close()


@pytest.fixture
def fake_service(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., _FakeSurfaceService]:
    """A fake service bound at exactly the socket path `push.run` will itself resolve for
    `scope_dir=tmp_path`, so `push.run` connects to it as though it were the real thing — patches
    `connect.resolve_sock_path` rather than the environment, since the real derivation involves a
    sha256 hash this fixture has no reason to reimplement."""
    sock_path = socket_dir / "test.sock"
    store_dir = tmp_path / ".zikaron"
    store_dir.mkdir()
    store_db_path = store_dir / "memory.db"

    def _make(
        respond_with: dict[str, object],
        never_answers: str | None = None,
        health_reports: dict[str, object] | None = None,
    ) -> _FakeSurfaceService:
        service = _FakeSurfaceService(
            sock_path,
            store_db_path=store_db_path,
            respond_with=respond_with,
            never_answers=never_answers,
            health_reports=health_reports,
        )
        monkeypatch.setattr(connect, "resolve_sock_path", lambda _store_dir: sock_path)
        return service

    return _make


def test_a_matching_kiro_session_id_and_payload_proceeds_to_surface(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "session-1")
    service = fake_service({"result": {"text": "- a gist\n- another gist"}})
    try:
        output = push.run(
            scope_dir=tmp_path, payload_session_id="session-1", prompt="what failed", pid=1
        )
        assert output == "- a gist\n- another gist"
    finally:
        service.close()


def test_a_subagent_session_is_suppressed_with_no_rpc_at_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "top-level")
    # No fake service bound at all: if push.run tried to connect, this would raise
    # HookTransportError rather than silently succeeding, so a passing "output is None" outcome
    # here is only possible if the RPC path was never reached.
    output = push.run(scope_dir=tmp_path, payload_session_id="a-subagent", prompt="p", pid=1)
    assert output is None


def _surface_envelope(service: _FakeSurfaceService) -> dict[str, object]:
    """The `client` envelope of the one `memory_surface` request the hook actually sent."""
    surfaces = [
        request for request in service.requests if request.get("method") == "memory_surface"
    ]
    assert len(surfaces) == 1, f"expected exactly one surface request, got {len(surfaces)}"
    params = surfaces[0]["params"]
    assert isinstance(params, dict)
    client = params["client"]
    assert isinstance(client, dict)
    return client


@pytest.mark.parametrize("spec", [KIRO, CLAUDE_CODE], ids=lambda spec: spec.harness.value)
def test_the_hook_sends_the_seam_resolved_label_under_each_harnesss_own_variable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
    spec: HarnessSpec,
) -> None:
    """The other half of the cross-client property, and the half nothing pinned.

    Every other test here asserts what came *back*; none asserted what went *out*, and the fake
    service discarded the envelope unread. So passing the payload's session id — or any constant —
    into the envelope instead of the environment-resolved one would have satisfied the entire
    suite, because on every non-suppressed path the two values happen to be equal. Asserting the
    wire value under each harness's own variable is what makes "both clients resolve an identical
    label" a claim about this client rather than only about the MCP one.
    """
    if spec.marker_variable is not None:
        monkeypatch.setenv(spec.marker_variable, "1")
    monkeypatch.setenv(spec.session_variable, "shared-session-label")
    service = fake_service({"result": {"text": ""}})
    try:
        assert (
            push.run(
                scope_dir=tmp_path,
                payload_session_id="shared-session-label",
                prompt="p",
                pid=1,
            )
            == ""
        )
        assert _surface_envelope(service)["session_id"] == "shared-session-label"
    finally:
        service.close()


@pytest.mark.parametrize("spec", [KIRO, CLAUDE_CODE], ids=lambda spec: spec.harness.value)
def test_the_hook_bootstraps_when_no_session_variable_is_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
    spec: HarnessSpec,
) -> None:
    """`None` on the wire is the bootstrap form — send null, adopt what the service mints. The hook
    must reach it under either harness rather than forwarding the payload's id as a substitute.
    """
    if spec.marker_variable is not None:
        monkeypatch.setenv(spec.marker_variable, "1")
    service = fake_service({"result": {"text": ""}})
    try:
        push.run(scope_dir=tmp_path, payload_session_id="a-payload-id", prompt="p", pid=1)
        assert _surface_envelope(service)["session_id"] is None
    finally:
        service.close()


@pytest.mark.parametrize("spec", [KIRO, CLAUDE_CODE], ids=lambda spec: spec.harness.value)
def test_a_divergence_suppresses_and_logs_under_either_harness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spec: HarnessSpec
) -> None:
    """Neither harness fires this hook for a subagent session, so payload and environment carry
    one session id in every hook either fires, and a divergence means the harness was misdetected.

    No fake service is bound, so reaching the RPC path at all would raise rather than pass quietly,
    which is what makes "output is None" evidence that no call was made.
    """
    log = paths.hook_log_path(paths.store_dir(tmp_path))
    if spec.marker_variable is not None:
        monkeypatch.setenv(spec.marker_variable, "1")
    monkeypatch.setenv(spec.session_variable, "an-enclosing-session")
    assert push.run(scope_dir=tmp_path, payload_session_id="this-one", prompt="p", pid=1) is None
    assert log.read_text(encoding="utf-8").strip().endswith(tripwire.SESSION_ENV_MISMATCH)


@pytest.mark.parametrize("spec", [KIRO, CLAUDE_CODE], ids=lambda spec: spec.harness.value)
def test_a_block_over_the_budget_is_logged_and_printed_unchanged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
    spec: HarnessSpec,
) -> None:
    """The harness cuts it and marks the cut to the model alone, so the line is the one place
    anyone else can see a push was cut — and cutting it here would only move the cut."""
    if spec.marker_variable is not None:
        monkeypatch.setenv(spec.marker_variable, "1")
    oversize = "x" * (spec.injection_budget + 1)
    service = fake_service({"result": {"text": oversize}})
    try:
        printed = push.run(scope_dir=tmp_path, payload_session_id="s", prompt="p", pid=1)
    finally:
        service.close()
    assert printed == oversize
    assert _hook_log_entries(tmp_path) == [push.PUSH_OVERSIZE]


def test_a_block_within_the_budget_logs_nothing(
    tmp_path: Path,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    exactly_at = "x" * KIRO.injection_budget
    service = fake_service({"result": {"text": exactly_at}})
    try:
        assert push.run(scope_dir=tmp_path, payload_session_id="s", prompt="p", pid=1) == (
            exactly_at
        )
    finally:
        service.close()
    assert not paths.hook_log_path(paths.store_dir(tmp_path)).exists()


def test_a_missing_kiro_session_id_never_suppresses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.delenv("KIRO_SESSION_ID", raising=False)
    service = fake_service({"result": {"text": ""}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="anything", prompt="p", pid=1)
        assert output == ""
    finally:
        service.close()


def test_a_store_busy_rejection_is_logged_and_relayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service(
        {"error": {"code": -32020, "message": "the store was locked", "data": {"verb": "surface"}}}
    )
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        assert "operator" in output
        assert "hook.log" in output
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "store_busy" in hook_log
        assert "-32020" in hook_log
    finally:
        service.close()


def test_a_bad_config_rejection_is_logged_and_relayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service(
        {"error": {"code": -32023, "message": "bad config", "data": {"key": "embed_dim"}}}
    )
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "bad_config" in hook_log
    finally:
        service.close()


def test_a_reindexing_rejection_is_logged_and_relayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"error": {"code": -32022, "message": "reindexing"}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "reindexing" in hook_log
    finally:
        service.close()


def test_a_schema_incompatible_rejection_is_logged_and_relayed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"error": {"code": -32024, "message": "schema incompatible"}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "schema_incompatible" in hook_log
    finally:
        service.close()


def test_an_unrecognized_error_code_still_logs_something_identifiable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"error": {"code": -32005, "message": "bounds"}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "-32005" in hook_log
    finally:
        service.close()


def test_no_service_at_all_is_logged_and_relayed_as_transport_failure(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The service is not merely rejecting — it never even answers, and the single-attempt
    contract means `push.run` must not retry a second start-if-absent sequence: this deliberately
    points the spawn command at a script that exits at once, which ends the one poll there is —
    and a start that failed is a fault, not `starting`."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    (tmp_path / ".zikaron").mkdir()
    sock_path = socket_dir / "test.sock"
    monkeypatch.setattr(connect, "resolve_sock_path", lambda _store_dir: sock_path)
    monkeypatch.setattr(
        connect, "default_server_command", lambda _sock, _store: [sys.executable, "-c", "pass"]
    )
    output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
    assert output is not None
    assert _hook_log_entries(tmp_path) == ["transport"]


def test_a_failure_output_names_hook_log_so_the_operator_can_verify_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    """The relay instruction is deliberately not the source of truth — `hook.log` is — so the
    returned text must point at it, per `push.py`'s own module docstring: "the model's relay only
    has to be a low-friction... nudge rather than the source of truth."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"error": {"code": -32020, "message": "busy"}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        assert ".zikaron/hook.log" in output
    finally:
        service.close()


def test_a_store_identity_mismatch_is_logged_and_relayed_with_its_own_code(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`hook.log` must name a store-identity mismatch specifically as `store_identity` with the
    design's own `-32030` code, not the generic `transport` an earlier version of this module's
    classification collapsed every `HookTransportError` into.

    Forced through the **path** comparison, the one identity check this hook can make without
    reading the store file itself — `connect.py`'s own module docstring states why the hook's
    identity check stays path-only rather than reading an existing store's own `store_id`: the
    hook has no persistent connection across invocations to have learned a real `store_id` from,
    and reading it directly would violate `architecture.md`'s "never a reader of the store, under
    any failure." A fake service reporting a `store_path` different from the one `push.run`
    itself derives for `tmp_path` is exactly the shape of a stale socket left over from a
    deleted-and-recreated store, or a hash collision — the case `architecture.md` §"Store
    identity is verified, not assumed" names as needing detection at all.
    """
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    (tmp_path / ".zikaron").mkdir()

    sock_path = socket_dir / "test.sock"
    service = _FakeSurfaceService(
        sock_path,
        store_db_path=tmp_path / "a-completely-different-store" / "memory.db",
        respond_with={"result": {"text": "should not matter"}},
    )
    # `_FakeSurfaceService._answer` reports `str(self._store_db_path)` in its own `health()`
    # response — a genuinely different path from the one `push.run` itself derives for
    # `tmp_path`, which is exactly the mismatch this test wants.
    try:
        monkeypatch.setattr(connect, "resolve_sock_path", lambda _store_dir: sock_path)
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "store_identity" in hook_log
        assert "-32030" in hook_log
    finally:
        service.close()


def test_an_unexpected_exception_from_the_socket_is_treated_as_a_transport_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    """A malformed response (not `ServiceRejectionError`, not `HookTransportError`, but a bare
    `ConnectionError`/`OSError` from `rpc.surface_once` itself) must still be caught and
    reported."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"unexpected": "shape"})  # neither result nor error
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "transport" in hook_log
    finally:
        service.close()


def test_a_genuinely_unanticipated_exception_type_is_still_caught_and_relayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`run()`'s own catch-all is a genuine `except Exception`, not a finite list of anticipated
    types — proven here with `RuntimeError`, which is none of `connect.HookTransportError`,
    `rpc.ServiceRejectionError`, or `ZikaronError`, and without it would propagate straight past
    this function into `main.py`'s own outermost catch-all, which reports nothing on either
    channel. Forced by monkeypatching `connect.connect_once` itself to raise `RuntimeError`
    directly, so this test does not depend on any real code path happening to raise that type.
    """
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    (tmp_path / ".zikaron").mkdir()

    def _raise_runtime_error(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("a genuinely unanticipated failure")

    monkeypatch.setattr(connect, "connect_once", _raise_runtime_error)
    output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
    assert output is not None
    assert "operator" in output
    hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
    assert "transport" in hook_log
    assert "unanticipated" not in hook_log, "the exception's own message must never reach hook.log"


def test_a_hostile_runtime_directory_is_logged_and_relayed_rather_than_propagating(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`security.ensure_runtime_dir`'s own `ZikaronError` on a hostile runtime directory
    "propagates as itself" out of `connect.connect_once`, per that function's own docstring — but
    `push.run` must still catch it, log it, and relay it identically to every other failure kind,
    rather than letting it escape uncaught into `main.py`'s outermost catch-all, which would
    silently skip both `hook.log` and the model-facing relay for this one failure kind alone.

    Forced by making the *runtime directory itself* — not merely something under
    `XDG_RUNTIME_DIR` — a plain file rather than a directory: `resolve_sock_path` derives it as
    `XDG_RUNTIME_DIR/zikaron`, so `XDG_RUNTIME_DIR` is pointed at a real, ordinary directory that
    already contains a file named `zikaron`, which is exactly the shape
    `ensure_runtime_dir`'s own `stat.S_ISDIR` check rejects with a `ZikaronError` — confirmed
    directly, since a shorter-looking construction (`XDG_RUNTIME_DIR` itself a bogus file, with
    `/zikaron/<hash>.sock` appended beneath it) instead raises a plain `NotADirectoryError` from
    the OS at a *different* point, one component higher, which is a real but different failure
    shape this test is not the one aimed at.

    **`socket_dir` rather than `tmp_path`, and that is load bearing rather than tidiness.**
    `paths.socket_path` refuses an over-long path with a `bad_config` of its own, before
    `ensure_runtime_dir` is ever reached — and the assertions below, which read `bad_config` and
    `-32023` out of `hook.log`, cannot tell the two apart. Under a runtime directory long enough
    to cross `sun_path` this test would pass while exercising nothing it names.
    """
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    (tmp_path / ".zikaron").mkdir()
    xdg_runtime_dir = socket_dir / "runtime"
    xdg_runtime_dir.mkdir()
    (xdg_runtime_dir / "zikaron").write_text("this is a file, not a directory", encoding="utf-8")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(xdg_runtime_dir))
    output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
    assert output is not None
    assert "operator" in output
    hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
    assert "bad_config" in hook_log
    # `failure.classify` keeps a `ZikaronError`'s numeric code beside its name, per
    # `architecture.md`'s "naming the kind and, where one exists, the wire error code."
    assert "-32023" in hook_log


def test_the_internal_deadline_expiring_after_a_slow_connect_degrades_without_ever_sending(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[[dict[str, object]], _FakeSurfaceService],
) -> None:
    """The internal deadline for a running service (`architecture.md` §"Degraded modes") — forced to
    fire by monkeypatching `time.monotonic` to report elapsed time far past
    `push._DEADLINE_SECONDS` immediately after `connect.connect_once` returns, rather than
    actually sleeping in the test.
    """
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    service = fake_service({"result": {"text": "should never be requested"}})
    try:
        real_monotonic = time.monotonic
        calls = {"count": 0}

        def _fake_monotonic() -> float:
            calls["count"] += 1
            if calls["count"] == 1:
                return real_monotonic()
            return real_monotonic() + push._DEADLINE_SECONDS + 10.0

        monkeypatch.setattr(time, "monotonic", _fake_monotonic)
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "deadline_exceeded" in hook_log
    finally:
        service.close()


def _sent_deadline_at_ms(service: _FakeSurfaceService) -> object:
    (sent,) = [one for one in service.requests if one.get("method") == "memory_surface"]
    params = sent["params"]
    assert isinstance(params, dict)
    return params["deadline_at_ms"]


def _hook_log_entries(tmp_path: Path) -> list[str]:
    """Each `hook.log` line without its timestamp: the kind, its detail where it has one, and the
    code where there is one."""
    text = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
    return [line.split(" ", 1)[1] for line in text.splitlines()]


def _stop_the_hook_clocks(monkeypatch: pytest.MonkeyPatch) -> None:
    """`push`, `rpc` and `connect` read one clock, which never moves: no time passes between a
    push's start and its send, so a stall of the process cannot turn a push these tests send and
    leave unanswered into one whose deadline passed before the send. The socket's own timeout,
    which is real, is what ends the wait for the answer."""
    clock = SteppedClock()
    for module in (push, rpc, connect):
        monkeypatch.setattr(module, "time", clock)


def _connect_cold(sock_path: Path, **_arguments: object) -> connect.Connection:
    """`connect_once` as it returns once a service it found absent has answered `health()`."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(sock_path))
    health = connect.Health(store_path="unused", store_id="unused")
    return connect.Connection(sock=sock, cold_start=True, health=health)


def test_the_hook_sends_the_deadline_it_enforces_as_a_wall_clock_instant(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
) -> None:
    """Computed beside the reading the hook's own timeout comes from, so the two cannot drift:
    asserted as the value sent for a known clock, not as a claim that two readings agree. At a
    deadline below the cap on how far ahead one is sent, so it is sent as it is enforced."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(push, "_DEADLINE_SECONDS", 2.0)
    service = fake_service({"result": {"text": ""}})
    try:
        monkeypatch.setattr(time, "time", lambda: 1_800_000_000.25)
        monkeypatch.setattr(time, "monotonic", lambda: 100.0)
        push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert _sent_deadline_at_ms(service) == int(
            (1_800_000_000.25 + push._DEADLINE_SECONDS) * 1000
        )
    finally:
        service.close()


@pytest.mark.parametrize(
    ("start_took", "remaining"),
    [
        pytest.param(0.0, push._MAX_DEADLINE_AHEAD_SECONDS, id="started-at-once-capped"),
        pytest.param(4.0, push._COLD_START_DEADLINE_SECONDS - 4.0, id="slow-start"),
    ],
)
def test_a_cold_push_spends_the_cold_start_deadline_no_further_ahead_than_the_service_accepts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
    start_took: float,
    remaining: float,
) -> None:
    """The poll for the service's start runs to the cold-start deadline, and the request after it
    gets what is left of that deadline — but never a `deadline_at_ms` further ahead than the
    service accepts, which it would refuse as `bounds`. A start that took longer than the running
    service's whole deadline is still answered, which is the defect this deadline exists for."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    poll_deadlines: list[object] = []

    def _record_and_connect_cold(sock_path: Path, **arguments: object) -> connect.Connection:
        poll_deadlines.append(arguments["poll_deadline"])
        return _connect_cold(sock_path)

    monkeypatch.setattr(connect, "connect_once", _record_and_connect_cold)
    service = fake_service({"result": {"text": "- a gist"}})
    try:
        readings = iter([100.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(readings, 100.0 + start_took))
        monkeypatch.setattr(time, "time", lambda: 1_800_000_000.25)
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output == "- a gist"
        assert poll_deadlines == [100.0 + push._COLD_START_DEADLINE_SECONDS]
        assert _sent_deadline_at_ms(service) == int((1_800_000_000.25 + remaining) * 1000)
    finally:
        service.close()


@dataclass(frozen=True)
class _Late:
    """One of the three ways a push is late: the fake service and the deadline that produce it,
    and what a push to a service that was already running logs for it."""

    respond_with: dict[str, object]
    never_answers: str | None
    deadline_seconds: float
    logged: str


_LATENESS = [
    pytest.param(_Late({"result": {"text": ""}}, "memory_surface", 0.3, "unanswered"), id="sent"),
    pytest.param(
        _Late(
            {"error": {"code": -32026, "message": "late", "data": {"verb": "memory_surface"}}},
            None,
            5.0,
            "deadline_passed -32026",
        ),
        id="refused",
    ),
    pytest.param(_Late({"result": {"text": ""}}, None, 0.0, "deadline_exceeded"), id="never-sent"),
]


@pytest.mark.parametrize("late", _LATENESS)
def test_a_late_push_to_a_service_it_found_absent_is_starting_and_raises_no_alarm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
    late: _Late,
) -> None:
    """To a push that found the service absent, lateness means the start is still running, not
    that anything failed: `hook.log` says `starting`, followed by the lateness it would otherwise
    have been, and the model is told memories resume rather than asked to alarm the operator."""
    _stop_the_hook_clocks(monkeypatch)
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(push, "_COLD_START_DEADLINE_SECONDS", late.deadline_seconds)
    monkeypatch.setattr(connect, "connect_once", _connect_cold)
    service = fake_service(late.respond_with, never_answers=late.never_answers)
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output == push._STARTING_RELAY
        assert "operator" not in output
        assert _hook_log_entries(tmp_path) == [f"starting {late.logged}"]
    finally:
        service.close()


@pytest.mark.parametrize("late", _LATENESS)
def test_the_same_lateness_from_a_running_service_keeps_its_kind_and_the_alarm(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
    late: _Late,
) -> None:
    """A service that was already running, and reports no model load still under way, and still
    answers late is the wedge case, which the operator has to hear about."""
    _stop_the_hook_clocks(monkeypatch)
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(push, "_DEADLINE_SECONDS", late.deadline_seconds)
    service = fake_service(late.respond_with, never_answers=late.never_answers)
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        assert "operator" in output
        assert _hook_log_entries(tmp_path) == [late.logged]
    finally:
        service.close()


def test_a_deadline_that_passes_before_the_send_is_deadline_exceeded_not_unanswered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
) -> None:
    """`unanswered` says the service received the push; one that ran out of time between the
    hook's last check and the send never reached it."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")

    def _not_sent(*_args: object, **_kwargs: object) -> str:
        raise rpc.NotSentError("the deadline passed before the request was sent")

    monkeypatch.setattr(rpc, "surface_once", _not_sent)
    service = fake_service({"result": {"text": ""}})
    try:
        push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert _hook_log_entries(tmp_path) == ["deadline_exceeded"]
    finally:
        service.close()


def test_a_cold_start_keeps_every_failure_that_is_not_lateness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
) -> None:
    """Only lateness is the start still running. A refusal on its merits from a service that has
    just started is the same fault it would be from one that had been up for an hour."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(connect, "connect_once", _connect_cold)
    service = fake_service({"error": {"code": -32020, "message": "the store was locked"}})
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        assert "operator" in output
        assert _hook_log_entries(tmp_path) == ["store_busy -32020"]
    finally:
        service.close()


@pytest.mark.parametrize("waited_on", ["lock", "poll"])
def test_a_start_still_running_at_the_deadline_is_starting_and_says_what_it_waited_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, waited_on: Literal["lock", "poll"]
) -> None:
    """Nothing was sent: at the cold-start deadline another client still held the lock while it
    started the service, or the service this push spawned had not answered `health()` and was
    still running."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    (tmp_path / ".zikaron").mkdir()

    def _still_starting(*_args: object, **_kwargs: object) -> connect.Connection:
        raise connect.ServiceStartingError("still starting", waited_on=waited_on)

    monkeypatch.setattr(connect, "connect_once", _still_starting)
    output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
    assert output == push._STARTING_RELAY
    assert _hook_log_entries(tmp_path) == [f"starting {waited_on}"]


@pytest.mark.parametrize(
    ("uptime_seconds", "budget"),
    [
        pytest.param(0.1, 3.0, id="young-gets-the-cold-start-deadline"),
        pytest.param(30.0, 1.0, id="stalled-gets-the-running-deadline"),
    ],
)
def test_a_young_service_still_loading_gets_the_cold_start_deadline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
    uptime_seconds: float,
    budget: float,
) -> None:
    """Calling it a start is half of it; the other half is the time a start is given. Both
    deadlines are patched under the cap, so the cap cannot be what the sent deadline shows."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(push, "_DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(push, "_COLD_START_DEADLINE_SECONDS", 3.0)
    service = fake_service(
        {"result": {"text": ""}},
        health_reports={"model_loaded": False, "uptime_seconds": uptime_seconds},
    )
    try:
        monkeypatch.setattr(time, "monotonic", lambda: 100.0)
        monkeypatch.setattr(time, "time", lambda: 1_800_000_000.25)
        push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert _sent_deadline_at_ms(service) == int((1_800_000_000.25 + budget) * 1000)
    finally:
        service.close()


@pytest.mark.parametrize(
    ("uptime_seconds", "logged"),
    [
        pytest.param(0.1, "starting unanswered", id="young"),
        pytest.param(30.0, "unanswered", id="stalled"),
    ],
)
def test_a_running_service_still_loading_its_model_is_a_start_only_while_young(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
    uptime_seconds: float,
    logged: str,
) -> None:
    """The session-start warm-up leaves a service that answers `health()` while its model is still
    loading, so the first push finds it running and then waits on the load. Young, that is a start;
    still loading long after a start should have finished, it has stalled and the operator has to
    hear about it."""
    _stop_the_hook_clocks(monkeypatch)
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(push, "_DEADLINE_SECONDS", 0.2)
    monkeypatch.setattr(push, "_COLD_START_DEADLINE_SECONDS", 0.5)
    service = fake_service(
        {"result": {"text": ""}},
        never_answers="memory_surface",
        health_reports={"model_loaded": False, "uptime_seconds": uptime_seconds},
    )
    try:
        push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert _hook_log_entries(tmp_path) == [logged]
    finally:
        service.close()


def test_a_listener_that_never_answers_health_is_still_a_transport_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_service: Callable[..., _FakeSurfaceService],
) -> None:
    """A timeout inside `connect_once` to a running service is a blocked event loop's signature —
    the socket accepts and nothing answers — and the push was never sent, so it is not
    `unanswered`. That word is scoped to the `surface` call alone."""
    monkeypatch.setenv("KIRO_SESSION_ID", "s1")
    monkeypatch.setattr(connect, "_CONNECT_TIMEOUT_SECONDS", 0.3)
    service = fake_service({"result": {"text": ""}}, never_answers="health")
    try:
        output = push.run(scope_dir=tmp_path, payload_session_id="s1", prompt="p", pid=1)
        assert output is not None
        hook_log = (tmp_path / ".zikaron" / "hook.log").read_text(encoding="utf-8")
        assert "transport" in hook_log
        assert "unanswered" not in hook_log
    finally:
        service.close()


def test_every_rejection_kind_is_its_codes_own_wire_name() -> None:
    """The hook is stdlib-only and repeats the codes as literals, so a misspelled entry would log a
    kind no query matches, and an omitted one `rejected_-32026`, with every other test green.

    The codes a `memory_surface` can be answered with, other than the protocol's own: contention,
    the three store-level open failures, and lateness. An identity mismatch is caught earlier, in
    `connect_once`, and never reaches this map.
    """
    assert {code: ErrorCode(code).wire_name for code in failure.REJECTION_KINDS} == (
        failure.REJECTION_KINDS
    )
    assert set(failure.REJECTION_KINDS) == {
        ErrorCode.STORE_BUSY,
        ErrorCode.REINDEXING,
        ErrorCode.BAD_CONFIG,
        ErrorCode.SCHEMA_INCOMPATIBLE,
        ErrorCode.DEADLINE_PASSED,
    }


def test_the_hooks_own_deadline_is_always_a_valid_deadline_at_ms() -> None:
    """`deadline_at_ms` more than the budget ahead is `bounds`. Raising the hook's cap, or
    lowering the budget, would otherwise make the service refuse every push while every other test
    stayed green."""
    assert push._MAX_DEADLINE_AHEAD_SECONDS * 1000 < ddl.BUSY_TIMEOUT_MS
