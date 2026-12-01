# Pushes under many concurrent agents: the service queues, and the queue is SQLite's write lock

Measured 2026-11-30 on this machine: 12 CPUs, a busy host (load 10–30 during the runs), Zikaron at
`90d12ab`, Python 3.12, a scratch store seeded with 200 memories. The report being explained comes
from another machine: a 128-core, 256 GB cloud VM running 30–100 Claude Code agents on one
repository, whose `hook.log` often says `unanswered`, while the agents say the push "missed the
turn". `unanswered` is the hook's own outcome. It sent `memory_surface` and had no answer by its
deadline, 2 s for a warm push and for a subagent's instruction push (`zikaron/hook/push.py`,
`instruction_push.py`). It is not the harness's 10 s kill. One repository is one store, so every
agent's push goes to one service process.

Harnesses, re-runnable here or there from a checkout:

- `experiments/hook_concurrency.py`: c real `zikaron-hook` `UserPromptSubmit` processes released
  at once, against c real `zikaron-guard` processes (same interpreter start, no service), with the
  service's own `duration_ms` from the access log.
- `experiments/hook_concurrency_phases.py` with `hook_concurrency_timed_service.py`: the same bursts
  against the real service with a push's phases timed.

## 1. Latency against concurrency

`hook_concurrency.py --levels 1,8,16,32,64,100 --rounds 3`, in ms:

| c | hook p50 / p90 / max | guard p50 / max | service push p50 / p90 / max |
|---|---|---|---|
| 1 | 82 / 87 / 87 | 65 / 66 | 15 / 24 / 24 |
| 8 | 157 / 187 / 196 | 105 / 117 | 52 / 93 / 96 |
| 16 | 278 / 355 / 383 | 149 / 194 | 124 / 223 / 254 |
| 32 | 503 / 665 / 703 | 311 / 369 | 217 / 306 / 564 |
| 64 | 1046 / 1395 / 1598 | 589 / 810 | 516 / 765 / 915 |
| 100 | 1635 / 2156 / 2425 | 978 / 1261 | 780 / 1135 / 1284 |

The service's own time grows in proportion to c, about 8 ms per concurrent push. The guard arm
grows too, but that is 100 interpreters starting on 12 cores, which a 128-core machine does not
share. The service's queue does not depend on core count. It would hold there as well.

## 2. Where a push waits

`hook_concurrency_phases.py 100 2`, in ms:

| phase | p50 | p90 | max |
|---|---|---|---|
| wait for a read-pool connection | 606 | 926 | 1023 |
| connection held | 34 | 234 | 474 |
| query embed, inside that hold | 8.5 | 53 | 435 |
| push transaction, deferred | 7.7 | 32 | 136 |
| push transaction, `IMMEDIATE` retry | 17 | 119 | 348 |

198 of 201 deferred push transactions were refused on contention and retried `IMMEDIATE`. 62 of 201
access-log `call` rows were dropped, since that write does not wait. Stack samples taken during the
burst (`SIGUSR1`, 40 samples) found the event loop waiting in `select` in about 25 of 40. In 424
thread samples the worker threads were mostly idle: 16 in an ONNX run and 19 in a SQLite query. The
wait is a lock, not computation.

The mechanism, from `design/architecture.md` §"The service's connections". A push is a read, so it
leases one of `POOL_SIZE = 4` pool connections for its handler's whole span, embedding included.
It also writes its own `surface_call` and `surface` rows, so it needs SQLite's single write lock. A
deferred transaction that has read is refused once another connection commits, and every push's
access-log row is a second writer on a second connection. So each push takes the write lock twice,
the two collide, and nearly every push reads twice. Four connections at about 34 ms a hold give
about 115 pushes a second. The pool's size was "chosen to cover one session's concurrent clients",
and 30–100 agents in one repository are 30–100 sessions.

## 3. The cheap levers do not help

The same burst at c = 100, 3 rounds, with the service changed at run time:

| arm | hook p50 / p90 | lease wait p50 / p90 | `IMMEDIATE` p90 |
|---|---|---|---|
| as shipped | 1593 / 2090 | 737 / 988 | 96 |
| pool of 16 | 1672 / 2192 | 642 / 881 | 715 |
| push opens `IMMEDIATE` | 1581 / 2048 | 682 / 961 | 153 |
| both | 1640 / 2178 | 491 / 812 | 655 |

A larger pool moves the queue from the lease onto the write lock. Opening `IMMEDIATE` saves the
wasted read but still serializes. The constraint is the write lock that every push takes.

## 4. The embedding is not the limit here

One short query through the deployed `bge-small` (`TextEmbedding`, as Zikaron builds it), 256
calls from a thread pool:

| intra-op threads | concurrent | wall per call | CPU per call | throughput |
|---|---|---|---|---|
| default | 1 | 6.7 ms | 40 ms | 148/s |
| default | 32 | 3.6 ms | 39 ms | 282/s |
| 1 | 1 | 14.6 ms | 15 ms | 69/s |
| 1 | 32 | 3.5 ms | 39 ms | 283/s |

On 12 cores, onnxruntime's default pool spends about 40 ms of CPU per query and either setting
reaches about 280 queries a second, above the write lock's 115. **Not measured: the default pool
on 128 cores**, where onnxruntime sizes it to the physical cores. That may make each embed, which
runs inside the lease, slower there.

## 5. A prototype of the fix

In worktree `~/Zikaron-m44` (branch `m44-batched-events`, a spike, not the build):

- `memory_surface` and `memory_search` read in a transaction that writes nothing.
- Their event rows, and every RPC's `call` row, go to one task. It commits everything queued in one
  `IMMEDIATE` transaction on the writer, and a push answers after its batch commits.
- The query is embedded before the pool lease.

Each arm sends 100 `memory_surface` requests at once over the socket from one process (`ZK_DIRECT=1
hook_concurrency_phases.py 100 3`), so no interpreter starts compete with the service. Arms ran
back to back, at load 4–5. Throughput is 300 pushes over the burst's wall time; latencies in ms:

| arm | pushes/s | p50 | p90 | max | service CPU per push |
|---|---|---|---|---|---|
| shipped | 79 | 666 | 1135 | 1272 | 88 ms |
| shipped, onnxruntime 1 thread | 84 | 614 | 1069 | 1176 | 32 ms |
| prototype, pool 4 | 140 | 537 | 676 | 709 | 50 ms |
| prototype, pool 4, onnxruntime 1 thread | 144 | 516 | 652 | 704 | 45 ms |
| prototype, pool 8, onnxruntime 1 thread | 110 | 618 | 853 | 935 | 52 ms |
| prototype, pool 16, onnxruntime 1 thread | 101 | 705 | 954 | 1035 | 56 ms |

- **The batches remove the contention.** No transaction was refused and no `call` row was dropped.
  About 150 batches carried the 600 rows, and the batch commit took 10–16 ms p50.
- **The shipped service is capped by the lock, not by CPU.** Single-threaded onnxruntime cut its
  CPU per push by 64% and left its throughput where it was.
- **A larger pool is worse.** A read's transaction takes 10.5 ms p50 with 4 running at once, 38 ms
  with 8 and 84 ms with 16, so more readers add only contention. Neither the event loop nor the GIL
  switch interval is the shared resource. The loop thread stays at 28–38% of a core, and a 0.5 ms
  switch interval against 5 ms changed nothing. The shared resource is unidentified.
- **Once reads stop queueing on the pool, embedding is the queue**: 186 ms p50 for 100 concurrent
  queries on 12 cores. Batching queries into one onnxruntime call does not shrink that much. On one
  thread a query costs 12.8 ms alone and 10.5 ms in a batch of 8, since the model's compute
  dominates. With more cores the embeds run in parallel, up to the default executor's
  `min(32, cpu + 4)` threads.

## 6. What would confirm it on the 128-core VM

From a checkout with its `.venv`, the two harnesses as above, `ZK_DIRECT=1` and `ZK_ORT_THREADS=1`
included. That machine's core count is where onnxruntime's default pool, sized to the physical
cores, may cost more than it does here. And from the store itself, read-only,
the busiest minutes of pushes and what the service recorded for them:

```sql
SELECT substr(at, 1, 16) AS minute, count(*) AS pushes,
       round(avg(json_extract(detail, '$.duration_ms'))) AS mean_ms,
       round(max(json_extract(detail, '$.duration_ms'))) AS worst_ms
FROM event WHERE kind = 'call' AND json_extract(detail, '$.method') = 'memory_surface'
GROUP BY minute ORDER BY pushes DESC LIMIT 20;
```

If the minutes with the most pushes have `worst_ms` near or past 2,000, and `hook.log`'s
`unanswered` lines fall in those minutes, this note's mechanism is the work machine's.
`duration_ms` undercounts under load, because the slowest calls are the ones whose access-log row
is dropped (§2).

## 7. The build against the shipped service (M44's done-when 2)

M44's build runs in worktree `~/Zikaron-m44-build` on branch `m44-event-writer`. The shipped tree is
`90d12ab`, run from this repository's `.venv`. Each arm ran back to back on this machine (12 cores,
busy), with `ZK_DIRECT=1 hook_concurrency_phases.py`. Every count below comes from the wire, or
from the store after the service had stopped. Each 100-wide round also sent one `memory_remember`
100 ms in. Load is the 1-minute figure at each arm's start.

| arm | load | pushes/s per round | p50 | p90 | max | `surface_call` | `call` rows | errors, late |
|---|---|---|---|---|---|---|---|---|
| shipped, c = 100 × 3 | 3.8 | 78, 78, 78 | 653 | 1142 | 1280 | 300 | 173 | 0, 0 |
| build, c = 100 × 3 | 4.5 | 134, 136, 139 | 550 | 699 | 738 | 300 | 300 | 0, 0 |
| build at the 300 ms margin | 1.1 | 131, 139, 139 | 567 | 700 | 755 | 300 | 300 | 0, 0 |
| shipped, c = 1 × 300 | 4.8 | — | 15.1 | 17.2 | 22.3 | 300 | 300 | 0, 0 |
| build, c = 1 × 300 | 4.4 | — | 14.4 | 16.3 | 28.5 | 300 | 300 | 0, 0 |

Latencies are in milliseconds. The `call` rows are those whose method is `memory_surface`, counted
against the 300 pushes sent. Against the brief's bar:

- **At c = 100 every push answered, none late, and every row is in the store**: `surface_call` and
  `memory_surface` `call` rows each equal the 300 sent. The shipped service's store lost 127 of its
  300 `call` rows. In the shipped service, 295 of 301 first read attempts were refused and retried
  `IMMEDIATE`, and 128 access-log transactions failed. In the build, no read was refused and no event
  transaction failed.
- **Throughput is 1.74× the shipped service's**, 136 pushes a second against 78, where the bar was
  1.5×.
- **At c = 1, p50 is 14.4 ms against 15.1**, where the bar was no more than 5 ms above.
- **The `memory_remember` sent into each burst answered `ok` on both**: in 307–326 ms on the build
  and 25–54 ms on the shipped service, whose store lost one of the three `call` rows. The harness
  times the write whole, so two causes are not told apart: its embed queueing behind the burst's —
  in the build a hundred embeds reach the executor at once, where in the shipped service four
  leases admitted four, and the build's embed takes 186 ms p50 — and its wait for the write lock
  between the event writer's batches. They scale differently with cores, so the VM's run would
  separate them only with the write's phases timed.

In the build the time moved from the pool to the model. Its lease wait is 322 ms p50
against 587, and its lease is held 15 ms p50 against 33. Its embed takes 186 ms p50 against 8,
because the embeds now run together. The burst's other figures match §5's prototype: 7.2 cores busy,
53 ms of CPU per push against the shipped 88.

`hook_concurrency.py --levels 1,8,16,32,64,100 --rounds 3`, without a bar, shows where real hook
processes add their own cost:

| c | shipped hook p50 | build hook p50 | shipped service push p50 | build service push p50 | `call` rows, shipped / build |
|---|---|---|---|---|---|
| 1 | 81 | 72 | 15 | 12 | 3 / 3 |
| 8 | 157 | 135 | 59 | 41 | 20 / 24 |
| 16 | 283 | 273 | 124 | 96 | 31 / 48 |
| 32 | 552 | 530 | 258 | 176 | 72 / 96 |
| 64 | 1130 | 1027 | 499 | 290 | 128 / 192 |
| 100 | 1758 | 2185 | 783 | 893 | 206 / 300 |

The c = 100 row does not compare. The build's arm started at load 28.8, which the shipped arm's own
1,326 hook and guard processes had left behind, and ended at 41, and its `guard` arm, which never
touches the service, slowed with it: 1222 ms p50 against 1012. Below that, the service's own push
time is 20–42% lower on the build, and the store keeps every row.

The margin was re-measured against the build too, in `research/m35-implementation-evidence.md` §"M44:
from the event writer's claim, and the margin at 300 ms".
