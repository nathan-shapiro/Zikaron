"""How long the path takes from the event writer's claiming check to the hook's `recv`.

`architecture.md` §"A push the agent never saw is never recorded as shown": a `surface` answers
`deadline_passed` past its caller's deadline less `dispatch.DEADLINE_MARGIN_MS`, and the last check
is the event writer's claim, once its batch holds the write lock. The margin has to cover the path
from that claim to the hook's `recv` returning — the batch's inserts, its `COMMIT` with any
checkpoint inside it, waking every requester the batch committed, encoding, the socket, the hook's
wake — because a claim whose answer lands after the hook gave up is a push recorded as shown that
nobody saw.

**Measured, not assumed, and under the host's real load.** A real spawned service on a copy of a
real store; the hook's own client code (`connect_once`, `surface_once`) sending pushes, one at a
time and then in rounds of `--burst` at once from as many threads; the service stamping `time.time()`
at each batch's claim with the `op_id` of every push it claimed (`m35_margin_site/sitecustomize.py`),
and each client stamping `time.time()` as `recv` returns, with its own `op_id`. Both ends share the
machine's realtime clock, so the difference is the path. A batch is marked as checkpointing when the
WAL restarted before the batch after next, which only a completed checkpoint allows; each run says
how many of its batches did.

    .venv/bin/python experiments/m35_commit_path_margin.py <scratch-dir> <source-store-dir>
        [--pushes 300] [--burst 100] [--rounds 12]

`<source-store-dir>` holds a `memory.db` to copy: a `VACUUM INTO` snapshot of a real store, never a
live one. Prints each run's distribution in milliseconds, the largest path, whether its batch
checkpointed, and the largest as a share of the hook's 2 s and of `knowledge_remind`'s 1 s.
"""

import argparse
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = REPO / "experiments" / "m35_margin_site"
PROMPTS = (
    "the tick timestamps collide",
    "why did the consolidation run stall",
    "how do I run the integration tests",
    "what broke the proto codegen",
    "the lease expired mid run",
)
#: The first pushes warm the model and the pool; they are not the steady state.
_WARMUP = 3

_CLIENT = """
import sys, threading, time
from pathlib import Path
from zikaron.hook import connect, envelope, rpc
from zikaron.service import paths
project, pushes, burst, rounds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
store_dir = paths.store_dir(Path(project))
sock_path = connect.resolve_sock_path(store_dir)
command = connect.default_server_command(sock_path, store_dir)
prompts = {prompts!r}

def push(op_id, index):
    try:
        attempt(op_id, index)
    except Exception as error:
        print(f"error {{op_id}} {{type(error).__name__}}: {{error}}", flush=True)

def attempt(op_id, index):
    sock = connect.connect_once(
        sock_path, store_db_path=paths.store_db_path(store_dir), store_id=None,
        server_command=command, poll_deadline=time.monotonic() + 30,
    ).sock
    try:
        sock.settimeout(30)
        rpc.surface_once(
            sock, prompt=prompts[index % len(prompts)], limit=5,
            envelope=envelope.build_envelope(session_id="margin-probe", pid=1)._replace(
                op_id=op_id
            ),
            deadline=rpc.HookDeadline(at_ms=int((time.time() + 4.0) * 1000), by=time.monotonic() + 30),
        )
        print(f"{{time.time():.6f}} {{op_id}}", flush=True)
    finally:
        sock.close()

for index in range(pushes + {warmup}):
    push(f"seq-{{index}}", index)
for round_index in range(rounds):
    barrier = threading.Barrier(burst)
    def one(index, round_index=round_index):
        barrier.wait()
        push(f"burst-{{round_index}}-{{index}}", index)
    threads = [threading.Thread(target=one, args=(i,)) for i in range(burst)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
"""


def _copy_store(source: Path, project: Path) -> Path:
    (project / ".zikaron").mkdir(parents=True, exist_ok=True)
    target = project / ".zikaron" / "memory.db"
    with (
        closing(sqlite3.connect(f"file:{source / 'memory.db'}?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst)
    return target


def _service_running(project: Path) -> bool:
    needle = f"{project}/.zikaron".encode()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        if b"zikaron.service.main" in cmdline and needle in cmdline:
            return True
    return False


def _stop_service(project: Path) -> None:
    """SIGTERM the service and wait for it to exit, which is when its stamps are written."""
    subprocess.run(  # noqa: S603, S607 — a fixed argv this harness builds.
        ["pkill", "-TERM", "-f", f"[s]ervice.main .* {project}/.zikaron"], check=False
    )
    while _service_running(project):
        time.sleep(0.05)


def _measure(project: Path, db: Path, args: argparse.Namespace, stamps: Path) -> list[str]:
    """Run the clients in a child interpreter, so the service it spawns inherits the stamps."""
    environment = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(SITE), os.environ.get("PYTHONPATH", "")]),
        "ZIKARON_MARGIN_STAMPS": str(stamps),
        "ZIKARON_MARGIN_DB": str(db),
    }
    script = _CLIENT.format(prompts=PROMPTS, warmup=_WARMUP)
    argv = [str(project), str(args.pushes), str(args.burst), str(args.rounds)]
    done = subprocess.run(  # noqa: S603 — a fixed argv this harness builds.
        [sys.executable, "-c", script, *argv],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        raise SystemExit(f"the clients failed with {done.returncode}:\n{done.stderr}")
    return done.stdout.splitlines()


def _distribution(values: list[float]) -> str:
    ordered = sorted(values)

    def percentile(fraction: float) -> float:
        return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]

    return (
        f"median {statistics.median(ordered):.2f}  p90 {percentile(0.9):.2f}"
        f"  p99 {percentile(0.99):.2f}  p99.9 {percentile(0.999):.2f}  max {ordered[-1]:.2f} ms"
    )


#: One push's path in ms — whole, the inserts, the `COMMIT`, and from there to `recv` — and the
#: index of the batch that claimed it.
type Path_ = tuple[float, float, float, float, int]


def _report(name: str, paths: list[Path_], checkpointing: set[int], failed: int) -> float:
    """Print one run's whole path and its three parts, and return the largest whole path."""
    largest, *_, largest_batch = max(paths)
    batches = {path[4] for path in paths}
    print(
        f"\n{name}: {len(paths)} pushes answered, {failed} failed in the client, in"
        f" {len(batches)} batches, {len(batches & checkpointing)} of them checkpointing"
    )
    for label, part in (("claim to recv", 0), ("the inserts", 1), ("the COMMIT", 2),
                        ("commit to recv", 3)):
        print(f"  {label:22s} {_distribution([path[part] for path in paths])}")
    print(f"  the largest path's batch checkpointed: {largest_batch in checkpointing}")
    return largest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scratch", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--pushes", type=int, default=300)
    parser.add_argument("--burst", type=int, default=100)
    parser.add_argument("--rounds", type=int, default=12)
    args = parser.parse_args()
    project = args.scratch.resolve()
    db = _copy_store(args.source, project)
    stamps = project / "stamps.jsonl"
    stamps.unlink(missing_ok=True)
    print(f"load average at start {os.getloadavg()}")
    started = time.monotonic()
    try:
        answers = _measure(project, db, args, stamps)
    finally:
        _stop_service(project)
    print(f"ran {time.monotonic() - started:.1f} s; load average at end {os.getloadavg()}")

    batches = [json.loads(line) for line in stamps.read_text(encoding="utf-8").splitlines()]
    salts = [batch["salt_before"] for batch in batches]
    checkpointing = {
        index for index in range(len(batches) - 2) if salts[index + 2] != salts[index + 1]
    }
    claimed: dict[str, tuple[float, float, float, int]] = {}
    for index, batch in enumerate(batches):
        for op_id in batch["op_ids"]:
            claimed[op_id] = (
                float(batch["claimed_at"]),
                float(batch["inserted_at"]),
                float(batch["returned_at"]),
                index,
            )
    runs: dict[str, list[Path_]] = {"sequential": [], "burst": []}
    failures: dict[str, list[str]] = {"sequential": [], "burst": []}
    for line in answers:
        first, op_id, *rest = line.split(maxsplit=2)
        run = "sequential" if op_id.startswith("seq-") else "burst"
        if first == "error":
            failures[run].append(rest[0] if rest else "")
            continue
        if op_id.startswith("seq-") and int(op_id.removeprefix("seq-")) < _WARMUP:
            continue
        claim, inserted, returned, batch = claimed[op_id]
        received = float(first)
        runs[run].append(
            (
                (received - claim) * 1000,
                (inserted - claim) * 1000,
                (returned - inserted) * 1000,
                (received - returned) * 1000,
                batch,
            )
        )
    largest = max(
        _report(name, paths, checkpointing, len(failures[name]))
        for name, paths in runs.items()
        if paths
    )
    for name, failed in failures.items():
        if failed:
            print(f"\n{name} failures, e.g. {failed[0]}")
    print(
        f"\nlargest path {largest:.2f} ms: {largest / 2000:.2%} of the hook's 2 s,"
        f" {largest / 1000:.2%} of knowledge_remind's 1 s"
    )


if __name__ == "__main__":
    main()
