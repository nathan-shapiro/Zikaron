"""Many pushes at once against one service: what the wire and the store say, and where the time went.

    .venv/bin/python -P experiments/hook_concurrency_phases.py [concurrency] [rounds]

Seeds a scratch store as `hook_concurrency.py` does, replaces its service with
`hook_concurrency_timed_service.py` (the real service, with a push's phases timed at whichever seams
the tree has), and per round releases `concurrency` pushes at once: real `zikaron-hook` processes,
or, with `ZK_DIRECT=1`, requests this process sends over the socket, each with the hook's 2 s
`deadline_at_ms`. In a direct round of 100 or more, one `memory_remember` is sent 100 ms in. The
interpreter running this decides which tree is measured, since each tree's `.venv` runs its own code.

**What decides a comparison is counted from the wire and from the store after the service has
stopped**, never from the service's internals, so either tree reads alike: pushes answered an error,
pushes answered after their deadline, pushes per second per round, the latency distribution, the
`memory_remember`'s answer and latency, and the `surface_call` rows and the `memory_surface` `call`
rows against the pushes sent. The load average is printed at the start and the end. The phases —
the lease wait and hold, the embed, each transaction — follow, from the timed service.
`ZK_POOL_SIZE`, `ZK_ORT_THREADS`, `ZK_SWITCH_INTERVAL`, `ZK_PROFILE` and, on a tree whose reads
retry, `ZK_PUSH_IMMEDIATE` change the service under test.
"""

import asyncio
import json
import os
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hook_concurrency as hc  # noqa: E402

LEVEL = int(sys.argv[1]) if len(sys.argv) > 1 else 100
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 3
DIRECT = bool(os.environ.get("ZK_DIRECT"))
DEADLINE_MS = 2000
REMEMBER_AFTER_SECONDS = 0.1
REMEMBER_FROM_LEVEL = 100


def q(values, f):
    values = sorted(values)
    return values[min(len(values) - 1, int(f * len(values)))] if values else float("nan")


def _envelope(session: str, kind: str) -> dict[str, object]:
    return {"session_id": session, "kind": kind, "pid": os.getpid(), "op_id": session}


async def _rpc(sock: Path, method: str, params: dict[str, object]) -> tuple[float, dict, float]:
    """One request on a connection of its own: its latency in ms, the parsed answer, and the wall
    clock in ms when the answer was read."""
    reader, writer = await asyncio.open_unix_connection(str(sock))
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    started = time.perf_counter()
    writer.write((json.dumps(request) + "\n").encode())
    await writer.drain()
    answer = json.loads(await reader.readline())
    answered_at_ms = time.time() * 1000
    elapsed = (time.perf_counter() - started) * 1000
    writer.close()
    return elapsed, answer, answered_at_ms


async def _direct_round(sock: Path, round_index: int) -> dict[str, object]:
    async def push(index: int) -> dict[str, object]:
        session = f"d-{round_index}-{index}"
        deadline_ms = int(time.time() * 1000) + DEADLINE_MS
        params = {
            "prompt": hc._PROMPTS[index % len(hc._PROMPTS)],
            "limit": 5,
            "deadline_at_ms": deadline_ms,
            "client": _envelope(session, "hook"),
        }
        elapsed, answer, answered_at_ms = await _rpc(sock, "memory_surface", params)
        error = answer.get("error")
        return {
            "ms": elapsed,
            "error": None if error is None else error.get("message", "?"),
            "late": answered_at_ms > deadline_ms,
        }

    async def remember() -> dict[str, object]:
        await asyncio.sleep(REMEMBER_AFTER_SECONDS)
        session = f"r-{round_index}"
        params = {
            "gist": f"remembered mid-burst in round {round_index}",
            "content": f"A write sent {REMEMBER_AFTER_SECONDS * 1000:.0f} ms into a burst.",
            "client": _envelope(session, "mcp"),
        }
        elapsed, answer, _ = await _rpc(sock, "memory_remember", params)
        error = answer.get("error")
        return {"ms": elapsed, "error": None if error is None else error.get("message", "?")}

    writes = [remember()] if LEVEL >= REMEMBER_FROM_LEVEL else []
    started = time.perf_counter()
    answered = list(await asyncio.gather(*(push(i) for i in range(LEVEL)), *writes))
    seconds = time.perf_counter() - started
    written = answered[LEVEL:]
    return {"pushes": answered[:LEVEL], "seconds": seconds, "remember": written[0] if written else None}


def _hook_round(project: Path, round_index: int) -> dict[str, object]:
    hooks = [
        (
            [str(hc._BIN / "zikaron-hook")],
            hc._hook_env(project, f"p-{round_index}-{i}"),
            hc._prompt_payload(project, f"p-{round_index}-{i}", i),
        )
        for i in range(LEVEL)
    ]
    started = time.perf_counter()
    results = hc._burst(hooks)
    seconds = time.perf_counter() - started
    pushes = [{"ms": ms, "error": None if printed else "printed nothing", "late": None}
              for ms, printed in results]
    return {"pushes": pushes, "seconds": seconds, "remember": None}


def _store_counts(db: Path, sessions: str) -> dict[str, int]:
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        surface_calls = conn.execute(
            "SELECT count(*) FROM event WHERE kind = 'surface_call' AND session_id LIKE ?",
            (sessions,),
        ).fetchone()[0]
        call_rows = conn.execute(
            "SELECT count(*) FROM event WHERE kind = 'call' AND session_id LIKE ?"
            " AND json_extract(detail, '$.method') = 'memory_surface'",
            (sessions,),
        ).fetchone()[0]
        remembers = conn.execute(
            "SELECT json_extract(detail, '$.ok'), json_extract(detail, '$.error_code')"
            " FROM event WHERE kind = 'call' AND session_id LIKE 'r-%'"
            " AND json_extract(detail, '$.method') = 'memory_remember'"
        ).fetchall()
    return {"surface_call": surface_calls, "call": call_rows, "remember_call_rows": len(remembers)}


project = Path(tempfile.mkdtemp(prefix="zk-phases-"))
print(f"interpreter {sys.executable}; {os.cpu_count()} CPUs; load {os.getloadavg()}")
store = hc._seed(project, 200)
hc._stop(store, hc._service_pid(store))
sock = hc._socket_for(store)
out = project / "phases.json"
timed = subprocess.Popen(
    [sys.executable, "-P", str(HERE / "hook_concurrency_timed_service.py"), str(out), str(sock),
     str(store.resolve())],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
for _ in range(200):
    if sock.exists():
        break
    time.sleep(0.05)
hc._burst([([str(hc._BIN / "zikaron-hook")], hc._hook_env(project, "warm"),
             hc._prompt_payload(project, "warm", 0))])

rounds = []
cpu_before = hc._cpu_seconds(timed.pid)
loop_before = hc._cpu_seconds(timed.pid, thread=timed.pid)
for r in range(ROUNDS):
    rounds.append(asyncio.run(_direct_round(sock, r)) if DIRECT else _hook_round(project, r))
busy_seconds = sum(float(one["seconds"]) for one in rounds)
cpu_used = hc._cpu_seconds(timed.pid) - cpu_before
loop_used = hc._cpu_seconds(timed.pid, thread=timed.pid) - loop_before
timed.send_signal(signal.SIGTERM)
timed.wait(timeout=60)
print(f"load at end {os.getloadavg()}")

pushes = [push for one in rounds for push in one["pushes"]]
walls = [float(push["ms"]) for push in pushes]
errors = [push["error"] for push in pushes if push["error"] is not None]
late = sum(1 for push in pushes if push["late"])
per_second = [LEVEL / float(one["seconds"]) for one in rounds]
counts = _store_counts(store / "memory.db", "d-%" if DIRECT else "p-%")
print(
    f"c={LEVEL} rounds={ROUNDS} {'direct' if DIRECT else 'hook'}: {len(pushes)} pushes sent,"
    f" {len(errors)} answered an error, {late} answered after their deadline"
)
if errors:
    print(f"  e.g. {errors[0]}")
print(
    f"  latency p50 {q(walls, 0.5):.1f}  p90 {q(walls, 0.9):.1f}  max {max(walls):.1f} ms;"
    f" pushes per second per round {', '.join(f'{v:.0f}' for v in per_second)}"
    f" (overall {len(pushes) / busy_seconds:.0f})"
)
print(
    f"  store after stop: surface_call {counts['surface_call']}, memory_surface call rows"
    f" {counts['call']}, against {len(pushes)} sent"
)
for index, one in enumerate(rounds):
    if one["remember"] is not None:
        print(
            f"  round {index} memory_remember: {one['remember']['error'] or 'ok'}"
            f" in {one['remember']['ms']:.0f} ms"
        )
if any(one["remember"] is not None for one in rounds):
    print(f"  memory_remember call rows in the store: {counts['remember_call_rows']}")
print(
    f"  service CPU {cpu_used * 1000 / len(pushes):.1f} ms per push;"
    f" {cpu_used / busy_seconds:.1f} cores busy; event-loop thread {loop_used / busy_seconds:.0%}"
    f" of a core"
)

records = json.loads(out.read_text())
txns = [r for r in records if r["phase"] == "txn"]
push_txns = [r for r in txns if "surface" in r["work"] or "_read" in r["work"]]
event_txns = [r for r in txns if "EventWriter" in r["work"] or "AccessLog" in r["work"]]
for name, vals in (
    ("lease wait", [r["wait_ms"] for r in records if r["phase"] == "lease"]),
    ("lease held", [r["held_ms"] for r in records if r["phase"] == "lease"]),
    ("embed (prepare)", [r["ms"] for r in records if r["phase"] == "prepare"]),
    ("read txn, deferred", [r["ms"] for r in push_txns if not r["immediate"]]),
    ("read txn, IMMEDIATE", [r["ms"] for r in push_txns if r["immediate"]]),
    ("event txn", [r["ms"] for r in event_txns]),
):
    worst = max(vals) if vals else float("nan")
    print(
        f"  {name:22s} n={len(vals):5d}  p50 {q(vals, 0.5):7.1f}  p90 {q(vals, 0.9):7.1f}"
        f"  max {worst:7.1f} ms"
    )
refused = sum(1 for r in push_txns if not r["immediate"] and r["outcome"] != "ok")
failed = sum(1 for r in event_txns if r["outcome"] != "ok")
print(f"  deferred read transactions refused: {refused}; event transactions failed: {failed}")
