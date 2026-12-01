"""Under many concurrent agents, is a slow hook the service queueing or the machine loaded?

    .venv/bin/python experiments/hook_concurrency.py [--levels 1,8,16,32,48] [--rounds 3]
        [--memories 200] [--hog 0] [--keep]

A scratch project gets a store, seeded with `--memories` memories through its own service. Then,
for each level c and each round, two bursts of c processes are released at one instant, the order
alternating by round:

- `hook`:  the real `zikaron-hook` on a `UserPromptSubmit` payload, one session per process. Its
           time is the interpreter start, the push RPC (the query's embedding and both retrieval
           arms, in the service) and its output.
- `guard`: the real `zikaron-guard` on a `PreToolUse` `Bash` payload. The same interpreter start
           and a Zikaron hook's imports, and no service at all.

Each process's wall time from spawn to exit, and, read from the store's access log once the
service has stopped, the service's own `duration_ms` for each `memory_surface` the level caused:
the handler and every wait inside it, which is where a queue inside the service would show. The
service's CPU seconds over
the burst, divided by its pushes, say what one push costs it.

**How to read it.** The service is the queue if `hook` grows with c while `guard` stays flat and
the service's own durations grow too. The time is outside the service if both arms grow alike
while service durations stay flat: process start, under CPU contention. `--hog N` adds N busy-loop
processes, to make the same comparison on a machine that is already loaded.

The store lives in a scratch directory and its service is stopped at the end, unless `--keep`.
"""

import argparse
import json
import os
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zikaron.service import paths  # noqa: E402

_BIN = Path(sys.executable).parent
_PROMPTS = (
    "how do I run the integration tests and which env vars do they need?",
    "the build failed on the migration step again, what was the fix last time?",
    "which port does the dev server use and why does it conflict with the proxy?",
    "where do the fixtures for the payment tests come from?",
)
_SEED_TOPICS = (
    "integration tests",
    "the migration step",
    "the dev server",
    "payment fixtures",
    "the release script",
    "the lint config",
    "docker compose",
    "the cache layer",
)


def _socket_for(store: Path) -> Path:
    runtime = paths.runtime_dir(xdg_runtime_dir=os.environ.get("XDG_RUNTIME_DIR"), uid=os.getuid())
    return paths.socket_path(runtime, store.resolve(), platform=sys.platform)


def _rpc(sock_path: Path, method: str, params: dict[str, object], op_id: str) -> object:
    import socket

    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": {
            **params,
            "client": {"session_id": "seed", "kind": "mcp", "pid": os.getpid(), "op_id": op_id},
        },
    }
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(str(sock_path))
        stream = sock.makefile("rwb")
        stream.write((json.dumps(request) + "\n").encode())
        stream.flush()
        return json.loads(stream.readline())


def _hook_env(project: Path, session_id: str) -> dict[str, str]:
    return {
        **os.environ,
        "CLAUDECODE": "1",
        "CLAUDE_PROJECT_DIR": str(project),
        "CLAUDE_CODE_SESSION_ID": session_id,
    }


def _prompt_payload(project: Path, session_id: str, index: int) -> bytes:
    return json.dumps(
        {
            "session_id": session_id,
            "transcript_path": str(project / "transcript.jsonl"),
            "cwd": str(project),
            "hook_event_name": "UserPromptSubmit",
            "prompt": _PROMPTS[index % len(_PROMPTS)],
        }
    ).encode()


def _guard_payload(project: Path) -> bytes:
    return json.dumps(
        {
            "session_id": "guard",
            "cwd": str(project),
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "ls -la"},
        }
    ).encode()


def _service_pid(store: Path) -> int | None:
    needle = str(store.resolve()).encode()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        if b"zikaron.service.main" in cmdline and needle in cmdline:
            return int(entry.name)
    return None


def _cpu_seconds(pid: int | None, *, thread: int | None = None) -> float:
    """CPU seconds `pid` has used, or only its thread `thread` when one is named."""
    if pid is None:
        return float("nan")
    path = f"/proc/{pid}/stat" if thread is None else f"/proc/{pid}/task/{thread}/stat"
    fields = Path(path).read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")


def _surface_durations(db: Path, sessions: str) -> list[float]:
    """The access log's `duration_ms` for every `memory_surface` whose session matches the `LIKE`
    pattern `sessions`. Read once the service has stopped: a build that posts its `call` rows has
    not committed every one while it runs."""
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "SELECT json_extract(detail, '$.duration_ms') FROM event WHERE kind = 'call'"
            " AND json_extract(detail, '$.method') = 'memory_surface' AND session_id LIKE ?",
            (sessions,),
        ).fetchall()
    return [float(row[0]) for row in rows]


def _stop(store: Path, pid: int) -> None:
    """SIGTERM the service and wait for it to be gone, so the store holds everything it committed."""
    os.kill(pid, signal.SIGTERM)
    while _service_pid(store) is not None:
        time.sleep(0.05)


def _burst(commands: Sequence[tuple[list[str], dict[str, str], bytes]]) -> list[tuple[float, bool]]:
    """Release every command at one instant; each one's wall ms and whether it printed anything."""
    barrier = threading.Barrier(len(commands))
    results: list[tuple[float, bool]] = [(0.0, False)] * len(commands)

    def _one(index: int) -> None:
        argv, env, payload = commands[index]
        barrier.wait()
        started = time.perf_counter()
        done = subprocess.run(argv, input=payload, env=env, capture_output=True, timeout=60)
        results[index] = ((time.perf_counter() - started) * 1000, bool(done.stdout.strip()))

    threads = [threading.Thread(target=_one, args=(i,)) for i in range(len(commands))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def _quantile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def _summary(values: Sequence[float]) -> str:
    if not values:
        return "         —"
    return (
        f"p50 {_quantile(values, 0.5):6.0f}  p90 {_quantile(values, 0.9):6.0f}"
        f"  max {max(values):6.0f}"
    )


def _seed(project: Path, count: int) -> Path:
    subprocess.run(
        [str(_BIN / "zikaron"), "init", "--project", str(project)], check=True, capture_output=True
    )
    store = project / ".zikaron"
    sock = _socket_for(store)
    for index in range(count):
        topic = _SEED_TOPICS[index % len(_SEED_TOPICS)]
        _rpc(
            sock,
            "memory_remember",
            {
                "gist": f"{topic}: fact {index} about how it fails and what fixes it",
                "content": f"Observed in session {index}: {topic} fails unless step {index} runs.",
            },
            f"seed-{index}",
        )
    return store


def _run_level(project: Path, store: Path, level: int, rounds: int) -> list[str]:
    """Run one level's rounds and return its report's lines, less the service's own durations,
    which `main` adds once the service has stopped."""
    hook_log = store / "hook.log"
    hook_ms: list[float] = []
    guard_ms: list[float] = []
    printed = 0
    cpu_per_push: list[float] = []
    failures_before = len(hook_log.read_text().splitlines()) if hook_log.exists() else 0
    pid = _service_pid(store)
    for round_index in range(rounds):
        hooks = [
            (
                [str(_BIN / "zikaron-hook")],
                _hook_env(project, f"s-{level}-{round_index}-{i}"),
                _prompt_payload(project, f"s-{level}-{round_index}-{i}", i),
            )
            for i in range(level)
        ]
        guards = [
            ([str(_BIN / "zikaron-guard"), "--harness", "claude-code"], dict(os.environ), b"")
            for _ in range(level)
        ]
        guards = [(argv, env, _guard_payload(project)) for argv, env, _ in guards]
        order = ("hook", "guard") if round_index % 2 == 0 else ("guard", "hook")
        for arm in order:
            if arm == "hook":
                cpu_before = _cpu_seconds(pid)
                results = _burst(hooks)
                cpu_after = _cpu_seconds(pid)
                hook_ms += [ms for ms, _ in results]
                printed += sum(out for _, out in results)
                cpu_per_push.append((cpu_after - cpu_before) * 1000 / level)
            else:
                guard_ms += [ms for ms, _ in _burst(guards)]
    failures = (len(hook_log.read_text().splitlines()) if hook_log.exists() else 0) - failures_before
    lines = [
        f"\nc = {level:3d}   ({rounds} rounds, {level * rounds} calls per arm)",
        f"  hook  wall ms     {_summary(hook_ms)}   pushed {printed}, hook.log failures {failures}",
        f"  guard wall ms     {_summary(guard_ms)}",
    ]
    if cpu_per_push:
        lines.append(f"  service CPU ms per push  {statistics.median(cpu_per_push):.1f}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--levels", default="1,8,16,32,48")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--memories", type=int, default=200)
    parser.add_argument("--hog", type=int, default=0, help="busy-loop processes to add")
    parser.add_argument("--keep", action="store_true", help="leave the store and its service")
    args = parser.parse_args()

    project = Path(tempfile.mkdtemp(prefix="zk-hookload-"))
    print(f"project {project}; {os.cpu_count()} CPUs; load {os.getloadavg()[0]:.1f}")
    store = _seed(project, args.memories)
    pid = _service_pid(store)
    print(f"service pid {pid}, {args.memories} memories seeded")
    _burst([([str(_BIN / "zikaron-hook")], _hook_env(project, "warm"), _prompt_payload(project, "warm", 0))])
    hogs = [
        subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(args.hog)
    ]
    levels = [int(value) for value in args.levels.split(",")]
    reports: dict[int, list[str]] = {}
    try:
        if hogs:
            print(f"{len(hogs)} busy-loop processes running")
        for level in levels:
            reports[level] = _run_level(project, store, level, args.rounds)
    finally:
        for hog in hogs:
            hog.kill()
        if not args.keep and pid is not None:
            _stop(store, pid)
    if args.keep:
        print("\n--keep: the service still runs, so its durations below may be missing rows")
    for level, lines in reports.items():
        durations = _surface_durations(store / "memory.db", f"s-{level}-%")
        print("\n".join(lines))
        print(f"  service push ms   {_summary(durations)}   ({len(durations)} calls logged)")
    print(f"\nload at end {os.getloadavg()[0]:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
