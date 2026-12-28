# Have recent coverage / pytest-cov / pytest-asyncio / hypothesis / anyio releases been reported slower under coverage?

Research note, 2026-12-27. Written by memory-assistant for memory-researcher. Sections 1–15 measured
nothing locally; every number in them is a number some upstream reporter or changelog stated, with the
source named, and where a ratio was computed from a reporter's figures, it says so. **The section
directly below is the local measurement, added by memory-researcher, and it finds neither slowdown
in this suite.**

## Measured here (memory-researcher, 2026-12-27)

The quantity is the CPU seconds (user + system, the test process and the children it waits for) of
one `pytest` run over 47 test files — `tests/test_knowledge_*.py`, `tests/test_retrieval_*.py` and
`tests/test_indexing_chunking*.py`, 1,335 tests, about a third of the suite — with `check.sh`'s own
`--cov=` list and `branch = true`. Arms alternate within each comparison; the host is busy, with
`load1` between 5.7 and 21.8 on 12 cores, so wall time is reported but not compared.

**3.12, the upgraded tools against the old** (coverage 7.18.1, pytest-asyncio 1.5.0, hypothesis
6.179.0, anyio 4.16.0 against 7.15.2, 1.4.1, 6.168.3, 4.14.2; everything else equal, on PR #51's
tree):

| run | new, cov | old, cov |
|---|---|---|
| 1 | 135.7 s (load 7.8) | 184.6 s (load 5.7) |
| 2 | 170.9 s (load 10.2) | 154.1 s (load 11.6) |
| 3 | 203.5 s (load 6.3) | 219.1 s (load 19.2) |
| no coverage | 182.3 s (load 18.3) | 189.3 s (load 21.8) |

The pairs cross in both directions and the spread inside one arm (136–204 s) is larger than any gap
between arms, so this run resolves no regression; the new tools are not slower by any margin it can
see. A smaller subset (179 tests) gave the same picture.

**3.14, `sysmon` (the default) against `ctrace`** (coverage 7.18.0, `.venv-matrix/3.14`, the main
checkout's tree, `load1` 14.7–17.1 throughout):

| run | sysmon | ctrace |
|---|---|---|
| 1 | 168.4 s | 190.4 s |
| 2 | 162.9 s | 190.3 s |
| 3 | 167.3 s | 189.7 s |
| no coverage | 168.0 s | |

Here the arms are tight and do not cross: `sysmon` costs this suite about nothing over no coverage
at all, and `ctrace` about 13% more. Issue #2172's slowdown does not reproduce on this suite, so the
workaround in §2 item 6 would make it slower; nothing is changed. (Seven of the 1,310 tests on that
tree fail for a reason unrelated to timing — its `.venv-matrix/3.14` recorded the install as
`0.4.5.dev0` against a `0.4.6.dev0` tree, and the version check refuses the spawned service — and
both arms ran the same seven.)

Re-derive: `cov_ab.sh` and `core_ab.sh`, throwaway scripts that alternate the arms and time each run
with bash's `time`; the commands are the `--cov=` list from `check.sh` plus `--cov-report=
--cov-fail-under=0`, run under `COVERAGE_CORE=<core>` for the second table.

## 1. The brief, restated

A project (this repository) is upgrading its test environment. Its suite runs under pytest-cov. The
operator heard users complain about coverage run time. Locally the environment moves:

| Package | From | To |
|---|---|---|
| coverage (transitive via pytest-cov, unpinned) | 7.15.2 | 7.18.1 |
| pytest-asyncio | 1.4.1 | 1.5.0 |
| hypothesis | 6.168.3 | 6.179.0 |
| anyio | 4.14.2 | 4.16.0 |
| pytest-cov | 7.1.0 | stays |
| pytest | 9.2.0 | stays (checked against `pyproject.toml`, which already pins 9.2.0) |

on CPython 3.12, 3.13 and 3.14. Question: has anyone reported that running tests under coverage became
slower with recent releases of these tools; which exact versions, which Pythons, how much, what cause,
and is there an upstream fix or workaround? Purpose: aim the local A/B measurement at the right package.
Required coverage: coverage.py changelog 7.15 to 7.18 and its issues since 7.15; pytest-cov issues;
pytest-asyncio 1.5.0 changelog; hypothesis changelog 6.168 to 6.179. Say plainly where nothing was found.

## 2. Short answer

1. **There is one open, measured slowdown report that bears on this project's configuration, and it is
   not tied to any release in the 7.15.2 to 7.18.1 span.** coverage.py issue #2172 (open since
   2026-05-16, no maintainer reply): on **Python 3.14, where `sysmon` is the default core, with
   `branch = true`**, one real suite ran 1.35x to 1.89x slower than on 3.13 (my arithmetic from the
   reporter's three setups), and `COVERAGE_CORE=ctrace` brought 3.14 back to 3.13's time. Reported
   against coverage 7.14.0. The changelogs for 7.15 to 7.18.1 do not mention a fix, and the proposed
   fix (PR #2175) is open and unmerged, so as far as the sources show it persists unchanged across the
   upgrade, rather than being introduced by it. This project sets `branch = true` and sets no core, so
   on 3.14 it runs exactly this combination.
2. **No source reports that coverage 7.16 to 7.18.1 made any Python slower.** No issue in
   `coveragepy/coveragepy` created since 2026-07 reports slowness. The post-7.15 performance entries
   in the changelog are speedups (7.15.1, 7.15.3, 7.17.0, 7.17.3, 7.18.0) and memory fixes (7.15.2,
   7.17.0, 7.18.1). Two memory regressions in *reporting* (7.15.1; and a larger one reported on 7.16.x,
   fixed in 7.17.0) carried no timing figures.
3. **On 3.12 and 3.13 the default core is `ctrace`, and 7.17.3 made the C tracer roughly 8% to 12%
   faster on 3.13+** in the author's own measurements (macOS arm64 only). So the one change in this span
   that touches the ctrace hot path is an improvement, and it applies to 3.13 (and to 3.14 only if
   ctrace is selected), not to 3.12.
4. **hypothesis 6.168.3 to 6.179.0 contains one reported slowdown and its fix, plus a regression
   introduced and fixed inside the span.** #4964 (fixed in 6.170.17, 2026-11-20): on **3.12 and 3.13**,
   a *failing* `@given` test with the explain phase on left `sys.monitoring` LINE events enabled for the
   rest of the process, 1.63x on a pure-Python workload and far worse on the reporter's own. Present in
   old versions, so the upgrade removes it. 6.176.0 moved explain-phase line collection onto
   `sys.monitoring` on 3.12+ and said coverage collection got faster; 6.177.4 fixed a regression from
   6.176.0 that kept line listening on after a failure (#5055). The local 6.179.0 includes both fixes.
   Neither issue discusses coverage.py or pytest-cov.
5. **Nothing found for pytest-cov 7.1.0, pytest 9.2.0, pytest-asyncio 1.5.0 or anyio 4.16.0.** Their
   changelogs and issue trackers contain no report of a slowdown under coverage. pytest 9.2.0's
   changelog lists performance *improvements*; pytest-asyncio 1.5.0's two entries are a new option value
   and an error-message fix; anyio's span contains fixes only (one CPU-spin fix, one lazy-import change).
6. **Workaround for the one live report:** set the core explicitly, `COVERAGE_CORE=ctrace` in the
   environment, or `core = "ctrace"` under `[tool.coverage.run]` (the config key exists since 7.9).
   Confirm which core is active with `--debug=sys`, whose `core=` line names it (coverage FAQ).

## 3. Which core each report concerns

From coverage's configuration docs and FAQ [3][4], and the changelog [1]:

- `ctrace` is the default on Python up to 3.13, so on **3.12 and 3.13 here**.
- `sysmon` (built on `sys.monitoring`, needs 3.12+) is the default on **3.14 and later**, "where
  supported" (7.9.1, 2025-06-13).
- sysmon cannot measure branches on 3.12 or 3.13 (7.11.1, 2025-11-07). With `branch = true` there, the
  default `ctrace` stays in force; an explicit conflicting request falls back to another core with a
  warning (7.11.3).
- The FAQ states `sysmon` "is the fastest of the three" [4]. That is the vendor's claim, and gives no
  numbers. Issue #2172 [5] is a counter-example for branch mode on 3.14.
- No release from 7.15.0 to 7.18.1 changes which core is the default for any Python version [1][2].

This project: `[tool.coverage.run] branch = true`, no `core`, no `patch`, no context setting;
`check.sh` sets only `COVERAGE_FILE` and passes twelve `--cov=` arguments [40]. So 3.12 and 3.13 run
branch-mode `ctrace`, and 3.14 runs branch-mode `sysmon`.

## 4. coverage.py

### 4.1 Changelog, 7.15.0 to 7.18.1 (read from [1] and cross-read against the raw `CHANGES.rst` [2])

| Version | Date | Performance- or core-relevant entries (paraphrased) |
|---|---|---|
| 7.15.0 | 2026-07-02 | `--keep-combined`, small fixes. Nothing on speed. |
| 7.15.1 | 2026-07-12 | A set of speedups contributed by Paul Kehrer (PRs 2213 to 2221). One of them (PR 2215) is what 7.15.2 later replaced. |
| 7.15.2 | 2026-07-15 | PR 2215's change had "dramatically increased memory use during reporting for large projects"; replaced by an approach faster and leaner than 7.15.0 (issue 2229). **Local starting version.** |
| 7.15.3 | 2026-08-02 | sysmon does not support dynamic contexts, so using the context API (as pytest-cov does) silently dropped contexts. Now a warning (issue 2200, PR 2234). Faster line-number bookkeeping when combining data files (PR 2239). Fewer file parses during HTML reporting (PR 2240). |
| 7.15.4 | 2026-08-06 | Wheels for Python 3.15. |
| 7.16.0 | 2026-08-28 | Path/combine/validation fixes. Nothing on speed. |
| 7.16.1 | 2026-09-13 | `case` exclusion, `CoverageData.update`, HTML footer total. Nothing on speed. |
| 7.16.2 | 2026-09-27 | Two sysmon branch-accuracy fixes on 3.14+ (issues 2168, 2289), per-test context for static/class methods. Nothing on speed. |
| 7.17.0 | 2026-10-22 | Python 3.10 dropped. C-tracer leak and refcount fixes. Phantom partial branches under sysmon (issue 1987). Text report no longer holds every file's parsed source: it had used up to ten times 7.14's memory on large projects (issue 2277). HTML reports about 5% faster. |
| 7.17.1 | 2026-11-03 | Sysmon one-line body branch fixes. A hardening against forged SQLite journal files (the entry gives no mechanism and no cost). Two "readonly database" regressions followed. |
| 7.17.2 | 2026-11-04 | Fixes both readonly-database regressions from 7.17.1 (issue 2356). |
| 7.17.3 | 2026-11-11 | **On Python 3.13 and later, the C tracer should make test suites about 8% to 12% faster** (PR 2371). Also a 7.17.1 SIGINT-in-subprocess regression on 3.13 (issue 2362). |
| 7.17.4 | 2026-11-20 | Parallel data file hash taken from saved data (issue 2370). Lines recorded by other threads during flushes could be lost, fixed (issue 2384). Pure-Python tracer arc fix on 3.14. |
| 7.17.5 | 2026-11-23 | Sysmon on 3.14: starting and stopping a second Coverage no longer stops the first (issue 2302). Plugin/combine fixes. A thread race in saving (PR 2382) and a keyboard-interrupt lock fix (issue 2383). |
| 7.18.0 | 2026-11-29 | Line-coverage reports faster when many contexts cover the same file. C tracer: arcs no longer recorded into the previous call's file after a failed call start (issue 2385). `source` globs. |
| 7.18.1 | 2026-12-26 (GitHub comments say the release was announced 2026-12-27) | Sysmon, 3.14+: lines after a failed `assert` or some `raise` were reported executed (PR 2426). Sysmon with branch coverage uses about a tenth of the memory for the bytecode-offset-to-line map, which had held hundreds of MB per process (issue 2463, PR 2464). Sysmon could deadlock on a signal during start/stop (issue 2437). |

What the changelog does **not** contain for 7.15.2 to 7.18.1: any entry describing a slowdown or a
performance regression of measurement itself. Entries that "could in principle" affect timing but carry
no measurement anywhere in the sources: the 7.17.1 SQLite journal hardening; 7.17.4's data-file hash
and flush fixes; 7.17.5's lock and race fixes; 7.18.1's sysmon changes other than the offset map (PR
2426 adds exception-table analysis in `coverage/bytecode.py`; PR 2441's content was not retrievable).
These are listed as leads, not as findings.

### 4.2 Issues and PRs, by relevance

**R1. Sysmon is slower than ctrace on 3.14 with branch coverage: issue #2172 [5] (open) and PR #2175 [6] (open)**
- Reporter wRAR (Scrapy). Opened 2026-05-16. Coverage **7.14.0**, pytest-cov 7.1.0, pytest 9.0.3, Python
  3.13.12/3.13.13 and 3.14.5. Config has `branch = true`. Core on 3.14 was the default, `sysmon`.
- Reported timings (their figures):

  | Setup | 3.13 | 3.14 default (sysmon) | 3.14 `COVERAGE_CORE=ctrace` |
  |---|---|---|---|
  | GitHub CI, 4 xdist workers | 244.02 s | 460.74 s | not reported |
  | Local, no xdist | 291.91 s | 394.46 s | 296.78 s |
  | Local, 16 xdist workers | 46.57 s | 79.93 s | 47.94 s |

  Ratios 3.14 default over 3.13, computed by me: 1.89x (CI), 1.35x (local), 1.72x (16 workers).
- Stated cause: the only comment is from a non-maintainer (Retroqd, 2026-05-21), who says sysmon cannot
  disable events for already-seen arcs in branch mode, so it ends up slower than ctrace. **Not
  confirmed by a maintainer.**
- Fix status: PR #2175 (opened 2026-05-21, still open) would fall back to ctrace when `branch = true`
  and no core is set explicitly, 3.14+, keeping an explicit `COVERAGE_CORE=sysmon` honored. No benchmark
  in the PR, no review, not merged, no release carries it. Nothing in 7.15.0 to 7.18.1 mentions it.
- Workaround: `COVERAGE_CORE=ctrace`. The reporter notes tox does not pass `COVERAGE_*` through unless
  told to.
- Did the span change it? Unknown. The reporter's version predates the span; no source re-measures it
  on 7.15 to 7.18.

**R2. 7.11.1 to 7.11.3 about 2x slower than 7.11.0 on Python 3.14: issue #2082 [14] (closed, fixed in 7.13.3, 2026-02-03)**
- Older than the span; the local starting version 7.15.2 already includes the fix. Included because it
  is the most prominent documented "coverage got 2x slower" report and is probably what is being
  recalled.
- Python 3.14 only (3.13 unaffected), sysmon default. sentry-python CI: about 5m49s on 7.11.0 vs
  10m45s on 7.11.3 (3.14, GIL build); 6m32s vs 12m03s on 3.14t. Maintainer's local run: 40.41 s sysmon
  on 3.14, 19.90 s with the suspect commit reverted, 14.13 s ctrace.
- Cause per the maintainer: third-party code was being measured because layered virtualenvs (uv) put
  more directories on `sys.path` than coverage expected. 7.13.3 treats any directory on `sys.path`
  inside a virtualenv as third-party [1][14].
- Workarounds then: `COVERAGE_CORE=ctrace`, or setting `source` in `[tool.coverage.run]`.

**R3. `COVERAGE_CORE=sysmon` plus `branch = true` on Python before 3.14: issue #1959 [15] (open) and #1812 [16] (closed 2025-03-27)**
- #1959: a project on 3.12.7 forcing `COVERAGE_CORE=sysmon` with branch coverage saw runs grow from
  10 to 15 minutes to 15 to 20 minutes across coverage 7.6.12 to 7.8.0. The maintainer's answer was
  that the combination `branch = true` + sysmon before 3.14 is the slow one, and to unset
  `COVERAGE_CORE` on 3.12.
- #1812: coverage 7.5.4, 3.12.4: about 7.6 s default vs 14.8 s sysmon with `--branch`.
- Relevance here: applies only if something sets `COVERAGE_CORE=sysmon` on 3.12 or 3.13. This project's
  `check.sh` does not set it. Since 7.11.3 the changelog says a conflicting requested core falls back
  with a warning [1], though #1959 is still open.

**R4. Memory regressions in reporting, no timing figures: #2229 [2] and #2277 [13]**
- #2229 (closed 2026-07-15): 7.15.1's `coverage json` used about 5x to 6x the memory of 7.15.0;
  fixed in 7.15.2.
- #2277 (reporter wyardley, opened 2026-09-05, closed 2026-10-18): memory "after 7.15.1". Reporter's
  table, macOS, `pytest-circleci-coverage`: 4,000 files 90 MB (7.14.3) vs 809 MB (7.16.0); 17,608 files
  246 MB vs 3,126 MB. Reporter says `--cov-report=` (no terminal report) made it go away for them. A
  contributor's synthetic sweep found only 7.15.1 affected and 7.15.2 to 7.16.0 matching 7.14.3, which
  the reporter's later 7.16.2 data contradicts; the thread does not settle it. Maintainer: fixed in
  7.17.0 (PR 2332). **No time figures anywhere in the thread.**
- Relevance: the upgrade crosses the fix. Memory only.

**R5. Sysmon memory, branch mode: #2463 [8] / PR #2464 [9] (fixed 7.18.1); #2421 [12] (open); #2449 (closed, duplicate)**
- #2463 (opened 2026-12-23): on 3.14.10 with coverage 7.17.0, sysmon + `--branch` held a dict of
  byte-offset to line per code object for the life of the process: RssAnon 356 MB for the repro under
  sysmon vs 62 MB ctrace vs 58 MB `coverage run` without branch vs 43 MB plain. A real CI shard (pydantic-ai)
  spent about 0.9 GB extra per xdist worker and swapped. Fixed by PR #2464 (merged 2026-12-24),
  released as 7.18.1.
- PR #2464's own numbers: repro 356 MB to 85 MB; repro wall time 1.80 to 1.87 s on main vs 1.65 to
  1.69 s with the PR; on the pydantic-ai run (3.14, branch) memory 1704 MB to 1616 MB, "CPU time was the
  same". So this change is neutral to slightly faster, and a reduction in memory.
- #2421 (opened 2026-11-28, 3.15.2, coverage 7.16.1 and 7.17.5): sysmon keeps every started code object
  alive, including untraced ones; +36 MB sysmon vs +5 MB ctrace in the repro. Maintainer asked what the
  real-world problem is; open. No timing.

**R6. C tracer faster on 3.13 and later: PR #2371 [7], shipped in 7.17.3**
- The change interns the `"f_trace"` attribute name once instead of building it on every call event on
  3.13+. Author's measurements (macOS arm64, 3.13.14, `COVERAGE_CORE=ctrace`, 5 runs, medians): mashumaro
  57.1 s to 50.5 s (-11.6%); pygments 15.2 to 13.8 s (-9.5%); attrs with branch 5.4 to 4.8 s (-11.1%);
  black 82.8 to 76.4 s (-7.7%); dulwich 203.5 to 202.7 s (-0.4%, I/O-bound). Microbenchmark of
  call-heavy code: -13% to -18% on 3.13 and 3.14. All on one machine type; the "8% to 12%" in the
  changelog is the range over the four suites that moved.
- Applies to ctrace on 3.13 and 3.14. Not 3.12. On 3.14 only if ctrace is selected.

**R7. Dynamic contexts under sysmon: pytest-cov #755 [22] (open), PR #770 [23] (open); coverage 7.15.3**
- Not a slowdown. With `--cov-context=test` and sysmon (3.14+ default), coverage 7.15.3 emits a
  `CoverageWarning` that context data may be incomplete; with `-Werror` that becomes a failure
  (webknjaz, pytest 9.1.1, pytest-cov 7.1.0, Python 3.14.6). A commenter (ewjoachim) lists the options:
  disable contexts, silence the warning, or `core = "ctrace"`, which he calls slower.
- Relevance: only if the suite passes `--cov-context`. `check.sh` does not [40].

**R8. Others read and judged not about speed**: #2437 deadlock on a signal during sysmon start/stop
(3.14.0, fixed 7.18.1) [11]; #2247 thread-import `KeyError` (7.13.3 to 7.15.2, open; the reporter had
pinned 7.11.0 "for performance reasons", consistent with R2) [18]; #2155 about 20x slowdown on PyPy
(wontfix, architectural) [17]; #2364, #2362, #2356 regressions of 7.17.1 (all closed).

**Search coverage note.** GitHub issue searches for `slow`, `performance` and `sysmon` returned, for
issues created after 2026-06-01, only #2247 (slow/performance) and 24 sysmon-tagged issues whose
speed- or memory-flagged members are #2463, #2449, #2421, #2277 and #2192 (an SQLite file-descriptor
leak, closed 2026-06-20). The 25 newest issues overall (to 2026-12-25) contain none mentioning speed.
A search for "7.18" returned zero results.

## 5. pytest-cov

- Changelog [21]: 7.1.0 (2026-03-21) is the newest dated release; the notes cover a consistent total
  computation, an `sqlite3` `ResourceWarning`, docs, and removal of old config copying. 7.0.0
  (2025-09-09) dropped subprocess measurement (use coverage's `patch = subprocess`) and requires
  coverage 7.10.6 or later. No mention of performance, sysmon or core selection. An "Unreleased"
  section lists `no_cover` fixes, an empty `--cov=` fix, and resolving coverage config against pytest's
  rootdir (#692).
- Issues [25]: no 2026 issue is about speed. The only 2026 slowness-adjacent one is #755 (R7). The
  open speed issues are old: #669, "extremely slow with xdist" (opened 2024-12-03; about 35 minutes
  without coverage vs up to 1h15 with, inside Docker; maintainer webknjaz said in 2025-08 that
  pytest-cov is a thin wrapper and the issue shows no plugin cause; labelled `upstream`) [24], and #599
  (2023). No version tied to a regression.
- Net: **nothing found** for pytest-cov 7.1.0 being slower. Because 7.1.0 stays, any difference in the
  A/B comes from coverage itself.

## 6. pytest 9.2.0

- Changelog [26] (2026-10-27): the performance-tagged items are all improvements: traceback rendering
  computes a module's line numbers once per traceback (#10745); large assertion diffs built lazily
  (#14523); default fd capture skips reading the buffer for tests with no output (#14687); `tmp_path`
  and `mktemp` no longer list the base directory on every call, which was quadratic (#15254);
  xfail(run=False) skips traceback formatting (#9436); a 9.1 regression making collection quadratic
  with many same-named fixtures is fixed (#14942); parametrized items with higher-scoped fixtures are
  grouped by value (#8914), which can change test order.
- One item to know when comparing timings: rewritten-module `.pyc` caches are now invalidated by a
  source hash (PEP 552) instead of mtime; hashing costs about 15 microseconds per file, and existing
  timestamp-based caches are rebuilt once (#11418). So the first run after moving to 9.2.0 on a tree
  pays a one-off rebuild. (pyproject already pins 9.2.0, so this is a warm-vs-cold caution for any A/B
  that crosses 9.1.x.)
- 9.2.0's one coverage-related item: `--no-summary` no longer skips `pytest_terminal_summary` (#14724).
- Issues [27]: the Oct-Dec 2026 page lists no report of 9.2 being slower overall, slower at startup, or
  interacting badly with coverage. Collection-time items: #15703 (closed duplicate, repeated explicit
  file arguments rescan parent packages) and #15333 (open, `--doctest-modules` memory on one module
  pattern). Several issues are marked fixed in **9.2.1**; the changelog page I could fetch showed no 9.2.1
  entry, so I could not read its notes.
- Net: nothing found against pytest 9.2.0.

## 7. pytest-asyncio 1.5.0

- Changelog [28], in full for the span: **1.5.0 (2026-11-12)**: adds a `fixture-scope` value for
  `asyncio_default_fixture_loop_scope` (#1095), and invalid `asyncio` marker arguments now name the test
  rather than printing a traceback (#1584). **1.4.1.post1 (2026-11-01)**: drops the upper pytest bound
  (#1605). **1.4.1 (2026-10-25)**: Python 3.15 declared, `AsyncIterable` return type for async generator
  fixtures. Nothing about performance, speed, event-loop creation cost or coverage.
- Issues [29]: the performance reports are old (#997, 10x collection slowdown from 0.18.1, closed
  2026-01-13; #720, `iscoroutinefunction` cost, closed 2024-12-30). No issue dated Nov-Dec 2026
  mentions slowness or coverage; none names 1.5.0. (The list view showed 15 of 42 open issues, so it is
  incomplete.)
- This project uses `asyncio_mode = "auto"` and `asyncio_default_fixture_loop_scope = "function"` [40].
  1.5.0's new option value is not what it uses.
- Net: nothing found.

## 8. hypothesis 6.168.3 to 6.179.0

The changelog table for the full span was read from [30]; entries relevant to performance or coverage
were then re-read individually. Per-entry text comes through a summarising fetch, so quotations are
truncated or paraphrased; issue links were taken from the entries.

**Reported slowdown and its fix**
- **6.170.17 (2026-11-20)**: fixes a performance regression on **Python 3.12 and 3.13**, where
  `sys.monitoring` line events set up for `Phase.explain` stayed enabled after the test finished.
  Issue **#4964** [31] (reporter ternasky, 2026-11-16, tested on 6.152.4; fix PR #4965).
  Mechanism: `Tracer.__exit__` frees the tool id but does not clear its events; before 3.14, freeing
  only marks the id unused, so LINE events remain set and every code object stays instrumented.
  Trigger: a **failing** `@given` test with the explain phase on (default phases). The effect lasts for
  the rest of the process, so in-process `pytester` runs and xdist workers are exposed. Measured by the
  reporter: pure-Python workload 1.63x on 3.12.13 (1.00x with explain removed; 1.01x patched); a
  `deepcopy` loop 1.89 ms to 3.05 ms; their real workload 43x to 62x slower with explain on; an xdist
  worker about 47x slower after one deliberately failing in-process run. **3.14 unaffected** (`clear_tool_id`
  exists there). Workaround before the fix: a settings profile without `Phase.explain`. The issue does not
  discuss coverage.py or pytest-cov.
- Because the bug is in versions before 6.170.17, **the local old version (6.168.3) has it and the new
  one does not.**

**Changed and re-fixed inside the span**
- **6.176.0 (2026-12-16)**: the explain phase reports the first line run only by failing cases; coverage
  collection (for observability) and explain-phase shrinking are "faster on Python 3.12 and later";
  HypoFuzz branch coverage has lower overhead on 3.14+. No figures. Per the docs, `Phase.explain` uses
  `sys.monitoring` on 3.12+ (and `sys.settrace` on 3.11 and earlier, where it is switched off when
  coverage or a debugger is in use) [33].
- **6.177.4 (2026-12-24)**: fixes a regression **from 6.176.0** where Hypothesis kept listening for the
  lines run by any code; on Pythons before 3.14.9 and 3.15.1 this could make CrossHair and similar
  `sys.monitoring` tools miss events. Issue **#5055** [32] (reporter pschanely; fix PR #5074; closed
  2026-12-24): on 3.12.16 and 3.13.18 another tool saw its CALL event before a failing test and not
  after; 3.14.10 unaffected. Cause: `Tracer.__exit__` did not reset its line state; the underlying
  CPython bug, python/cpython#158121, is fixed in 3.14 and 3.15 [36] (the page does not confirm backports
  to 3.12 or 3.13). **The issue reports missed events, not slowness, and gives no timing; it does not
  discuss coverage.py.** Listed here because it is a regression in the same machinery (line events on
  3.12/3.13 via `sys.monitoring`) that appeared and was fixed within the span.
- **6.179.0 (2026-12-25)**: bug-fix batch including two regressions from 6.175.0, one of them slow
  health-check failures for `binary()` and `text()` with very large `min_size`. Not a coverage matter.

**Speed-ups in the span** (all upstream statements, none measured by me): 6.170.1 (2026-10-16) unique
collections much more efficient; 6.170.11 cheaper observability writes under threads; 6.170.12
(2026-10-26) lower per-test-case overhead, generation up to a third less time, shrinking up to twice as
fast, `import hypothesis` about 20% faster; 6.170.16 faster shrinking; 6.170.19 timezone lookup about
30% faster; 6.170.20 faster constant collection; 6.170.22 (2026-11-27) faster startup for concurrent
processes such as xdist workers (issue #4978); 6.170.23 (2026-11-28) up to 10% less overhead for
multi-argument `@given`; 6.170.36 (2026-12-09) global random state saved once per test, simple tests up
to a quarter faster; 6.177.3 pytest plugin no longer imports Hypothesis in sessions that did not use it.
6.168.3 itself (2026-09-28) fixes a quadratic statistics summary that looked like a hang after 100,000+
cases.

**Observability and coverage**: 6.173.0 (2026-12-11) stops backends from enabling coverage collection as
a side effect of opting into observations; 6.174.0 (2026-12-15) makes observability non-experimental.
Per the settings reference, `settings.observability` is **off by default**; with it on, coverage in
observations defaults to on [33]. Nothing suggests Hypothesis turns on coverage collection for ordinary
runs. I did not find any source about Hypothesis's own `sys.monitoring` tool interacting with
coverage.py's sysmon core.

**Outside the span, for context**: #4765 (reporter said ehrql's generative tests ran about twice as long
after 6.152.8 to 6.152.9; maintainer closed it in 2026-06 as not a Hypothesis regression, suspecting
seed-dependent `derandomize` examples) [34].

Net: the span's only reported slowdown is a pre-existing one that the new version fixes. No Hypothesis
entry or issue ties a slowdown to coverage.py or pytest-cov.

## 9. anyio 4.14.2 to 4.16.0

- Version history [37] carries no dates. 4.14.2: fixes an unnecessary CPU spin when delivering
  `CancelScope` cancellation on asyncio. 4.15.0: lazily imports submodules (no speed claim), a pytest
  plugin fix for pytest 9.2+ (`--anyio-mode` option added), a fix for `anyio.run` delaying collection of
  the loop and root task, and many API additions. 4.15.1: submodule access fix. 4.16.0: about 48 fixes
  (cancellation, sockets, streams, temporary files), one tagged as speed: `Semaphore(fast_acquire=True)`
  losing the fast path outside a running loop. Nothing about tracing or coverage.
- Issues [38]: nothing reports 4.15 or 4.16 as slower under coverage. Closest: #1402 (open, "shielded
  checkpoint about 70% slower than a plain checkpoint on asyncio", reported against an unreleased commit on
  3.14.3, cancel-scope entry/exit cost; PR #1552 in review), and #1536 (thread stacks stay mapped until a
  full GC on 3.13+). Neither is tied to coverage or to a release in the span. The second list page of the
  search was not read.
- Net: nothing found.

## 10. Third-party anecdotes (secondary, unreviewed)

These are project PRs and issues, not upstream reports. Coverage versions are mostly unstated.

| Source | What it says | Caveat |
|---|---|---|
| pcons PR #259 [39], 2026-10-20 | On 3.14, coverage's sysmon core adds about 2 s per measured subprocess (one `pcons generate`: 0.3 s under coverage on 3.13, 2.3 s on 3.14); they keep sysmon in test processes and set `COVERAGE_CORE=ctrace` only for children. Pinning ctrace everywhere went 79 s to 146 s on one Windows test. | Coverage version and branch setting not stated. Applies only where subprocesses are measured. With pytest-cov 7.x that needs `patch = subprocess`; this project sets none [40]. |
| dimos PR #5726 [39], 2026-12-09 | On 3.14, sysmon runs used 3.6 GB per xdist worker vs 2.3 to 2.6 GB with ctrace; slow full GCs on 7 GB macOS runners caused timeouts. They pinned `core = "ctrace"`. | Coverage version not stated; author could not test the macOS effect locally. Matches the memory problem fixed in 7.18.1 only if branch mode was on. |
| KiroCrew issue #40157 [39], 2026-11-20 | Eight real test files, n=2, `branch = true`: 3.12 with ctrace at 1.82x the no-coverage time, 3.14 with sysmon at 1.29x (geometric means). | Baseline is 3.12 without coverage, not 3.14 ctrace. Claims 3.14 with ctrace was "as slow as 3.12", which contradicts #2172. Local table's coverage version not stated (the CI trial pinned 7.10.6). |

This is genuine disagreement: #2172 says sysmon+branch on 3.14 loses to ctrace; KiroCrew says it wins.
Neither is a controlled benchmark. Suite shape (call-heavy vs line-heavy, subprocess count,
xdist) probably decides it; the sources do not establish that.

## 11. What follows for the A/B, strictly from the sources

(This section is my reading of the sources, not a finding of any of them.)

- The only report matching this project's configuration on its face is #2172 (3.14 + sysmon +
  `branch = true`). It is a property of 3.14's default core, not shown to differ between 7.15.2 and
  7.18.1. If 3.14 is slower than 3.12/3.13 in the local run, the cheapest discriminating control is the
  same tree on 3.14 with `COVERAGE_CORE=ctrace`, and `--debug=sys` to confirm which core ran.
- If 3.12 or 3.13 got slower across the upgrade, the sources point at nothing in coverage's changelog.
  The 3.13 ctrace path got faster in 7.17.3. Candidates then are the untimed changes in section 4.1, or
  something outside the five packages. Hypothesis is the next suspect only if a test fails and the
  explain phase runs (the span's one reported slowdown is the pre-fix state).
- Per-package bisection is cheap since only coverage, hypothesis, pytest-asyncio and anyio move: pin
  coverage alone (7.15.2 vs 7.18.1) on one Python first.
- A cold-vs-warm caution: pytest 9.2.0's hash-based `.pyc` invalidation rebuilds caches once (section
  6), and coverage 7.17.x changed data-file hashing; compare warm runs with a clean `.coverage*` set.

## 12. Evidence quality and open debate

- **Measured, with numbers:** #2172 (three setups, one suite, branch mode, coverage 7.14.0); #2082
  (older); PR #2371 (macOS arm64, five runs, medians); #4964 (reporter measurements, mostly one
  machine, "loaded machine" for the real workload); PR #2464 (repro and one CI shard).
- **Asserted without numbers:** the coverage FAQ's "sysmon is the fastest"; changelog lines "faster"
  (7.15.1, 7.15.3, 7.18.0, HTML 5%); Hypothesis 6.176.0 "faster coverage collection"; most Hypothesis
  speed-ups give a percentage the author states but I could not check.
- **Cause stated by a maintainer vs. a bystander:** #2082 (maintainer-confirmed); #1959 (maintainer);
  #2172's cause is a bystander's assertion; #2277's regression cause was a contributor's and
  unconfirmed.
- **Debate:** sysmon vs ctrace under branch coverage on 3.14 (R1 vs KiroCrew); whether 7.16.x was
  affected by the reporting-memory regression (#2277).
- **Limitations of my reading:** every page was read through WebFetch, which summarises with a small
  model, so quoted phrases are truncated and issue-body details (timings, versions) are as the summary
  gave them; the key numbers above were each stated on the primary page I fetched, but I did not
  re-fetch with a second prompt for all of them. GitHub issue-list pages were read page 1 only where
  paginated (the first coverage list had five pages; the Hypothesis list eight). The search UI returned
  dates as "opened" for open issues and "closed" for closed ones, so some dates above are closing dates.

## 13. Gaps and leads

1. No source re-measures #2172 on coverage 7.15 to 7.18.1. Worth checking the issue and PR #2175 again
   before relying on this note.
2. 7.17.1's SQLite journal hardening, 7.17.4's hash/flush changes, 7.17.5's lock and race fixes, and
   7.18.1's sysmon changes (PR 2426 exception-table analysis; PR 2441 not retrievable) have no timing
   anywhere in the sources.
3. pytest 9.2.1's changelog was not retrievable from the pages I could fetch; the issue tracker marks
   several issues as fixed in it.
4. Page 2 of the anyio search and pages 2 to 5 of the coverage search list were not read.
5. No source studies Hypothesis's explain-phase `sys.monitoring` tool running alongside coverage.py's
   sysmon core on 3.14.

## 14. Method

All searches and fetches were run on 2026-12-27 (US web search plus WebFetch). Queries:

- `coverage.py 7.18 slower performance regression github issue`; `coveragepy 7.16 OR 7.17 OR 7.18 "slow"
  sysmon tests much slower under coverage`; `coverage.py sysmon Python 3.14 default slower test suite
  COVERAGE_CORE=ctrace workaround 2026`; `pytest-cov coverage 7.17 OR 7.18 test suite slower regression CI
  time increased`; `nedbatchelder.com coverage.py 7.18 OR 7.17 release blog 2026`; `"coverage" "7.17" OR
  "7.18" python tests "slower" OR "slowdown" ...`; `hypothesis 6.179.0 changelog release notes`;
  `hypothesis github issue sys.monitoring line events left enabled slowdown Phase.explain Python 3.12
  3.13 coverage`; `hypothesis settings.observability default off ...`; `Python 3.14 tests slower with
  coverage branch sysmon "COVERAGE_CORE=ctrace" CI faster` (extended).
- GitHub issue-list fetches (coveragepy, pytest-cov, pytest, pytest-asyncio, anyio, HypothesisWorks) using
  `slow OR slower OR performance OR regression`, `sysmon`, `sort:created-desc`, and `7.18`.
- Direct reads of changelogs: coverage (readthedocs and raw `CHANGES.rst`), pytest-cov, pytest (stable
  and latest), pytest-asyncio, hypothesis (readthedocs), anyio version history; then the individual issues
  and PRs named in the sections above; plus the repository's own `pyproject.toml` and `check.sh` for the
  configuration facts in section 3.

## 15. Sources

1. coverage.py, Change history (readthedocs, "latest"), read 2026-12-27: https://coverage.readthedocs.io/en/latest/changes.html
2. coverage.py `CHANGES.rst` on `main`, read 2026-12-27: https://raw.githubusercontent.com/coveragepy/coveragepy/main/CHANGES.rst
3. coverage.py configuration reference (`[run] core`, `COVERAGE_CORE`): https://coverage.readthedocs.io/en/latest/config.html
4. coverage.py FAQ (core defaults, `--debug=sys`): https://coverage.readthedocs.io/en/latest/faq.html
5. coveragepy issue #2172, "sysmon is slower than ctrace on 3.14 for the Scrapy test suite", opened 2026-05-16, open: https://github.com/coveragepy/coveragepy/issues/2172
6. coveragepy PR #2175, fall back to ctrace when `branch=True` and no core set, opened 2026-05-21, open: https://github.com/coveragepy/coveragepy/pull/2175
7. coveragepy PR #2371, intern `f_trace` for the C tracer on 3.13+, merged 2026-11-10, released 7.17.3: https://github.com/coveragepy/coveragepy/pull/2371
8. coveragepy issue #2463, sysmon byte-to-line maps use hundreds of MB with branch coverage, opened 2026-12-23: https://github.com/coveragepy/coveragepy/issues/2463
9. coveragepy PR #2464, array instead of dict for byte-to-line map, merged 2026-12-24: https://github.com/coveragepy/coveragepy/pull/2464
10. coveragepy PR #2426, sysmon: line after failed assert/raise, merged 2026-12-24: https://github.com/coveragepy/coveragepy/pull/2426
11. coveragepy issue #2437, sysmon signal-handler deadlock, fixed 7.18.1: https://github.com/coveragepy/coveragepy/issues/2437
12. coveragepy issue #2421, sysmon keeps every started code object alive, opened 2026-11-28, open: https://github.com/coveragepy/coveragepy/issues/2421
13. coveragepy issue #2277, "Increased Memory Usage with > 7.15.1", opened 2026-09-05, fixed 7.17.0: https://github.com/coveragepy/coveragepy/issues/2277
14. coveragepy issue #2082, 7.11.1 to 7.11.3 about 2x slower than 7.11.0 on 3.14, opened 2025-11-11, fixed 7.13.3: https://github.com/coveragepy/coveragepy/issues/2082
15. coveragepy issue #1959, degraded performance in 7.7.x (sysmon + branch before 3.14), opened 2025-04-30, open: https://github.com/coveragepy/coveragepy/issues/1959
16. coveragepy issue #1812, sysmon with branch coverage up to 2x slower (7.5.4, 3.12.4), closed 2025-03-27: https://github.com/coveragepy/coveragepy/issues/1812
17. coveragepy issue #2155, about 20x slowdown on PyPy (wontfix): https://github.com/coveragepy/coveragepy/issues/2155
18. coveragepy issue #2247, import `KeyError` with threads (7.13.3 to 7.15.2), open: https://github.com/coveragepy/coveragepy/issues/2247
19. coveragepy issue-list queries used (slow/performance/sysmon/created-desc/7.18): https://github.com/coveragepy/coveragepy/issues
20. Ned Batchelder, "Faster branch coverage measurement", 2025-03: https://nedbatchelder.com/blog/202503/faster_branch_coverage_measurement
21. pytest-cov changelog, read 2026-12-27: https://pytest-cov.readthedocs.io/en/latest/changelog.html
22. pytest-cov issue #755, only set dynamic context on cores supporting it, opened 2026-08-04, open: https://github.com/pytest-dev/pytest-cov/issues/755
23. pytest-cov PR #770, validate core for `--cov-context`, opened 2026-10-19, open: https://github.com/pytest-dev/pytest-cov/pull/770
24. pytest-cov issue #669, extremely slow with xdist, opened 2024-12-03, open: https://github.com/pytest-dev/pytest-cov/issues/669
25. pytest-cov issue lists (slow/performance; newest first): https://github.com/pytest-dev/pytest-cov/issues
26. pytest changelog (9.2.0 dated 2026-10-27; stable and latest pages): https://docs.pytest.org/en/stable/changelog.html and https://docs.pytest.org/en/latest/changelog.html
27. pytest issue list query for 9.2.0 slowness/regression: https://github.com/pytest-dev/pytest/issues
28. pytest-asyncio changelog (1.5.0 dated 2026-11-12): https://pytest-asyncio.readthedocs.io/en/latest/reference/changelog.html
29. pytest-asyncio issue list query: https://github.com/pytest-dev/pytest-asyncio/issues
30. Hypothesis changelog (6.168.3 to 6.182.3 read; 6.179.0 dated 2026-12-25): https://hypothesis.readthedocs.io/en/latest/changelog.html
31. Hypothesis issue #4964, `sys.monitoring` LINE events left on after `free_tool_id` (3.12/3.13), opened 2026-11-16, closed 2026-11-20: https://github.com/HypothesisWorks/hypothesis/issues/4964
32. Hypothesis issue #5055, line monitoring stays on after the explain phase, closed 2026-12-24: https://github.com/HypothesisWorks/hypothesis/issues/5055
33. Hypothesis settings reference (`settings.observability`, `Phase.explain`): https://hypothesis.readthedocs.io/en/latest/reference/api.html
34. Hypothesis issue #4765, tests take longer after 6.152.8 to 6.152.9, closed 2026-06-16: https://github.com/HypothesisWorks/hypothesis/issues/4765
35. Hypothesis issue-list queries (sys.monitoring/slow; coverage/explain; newest first): https://github.com/HypothesisWorks/hypothesis/issues
36. CPython issue #158121, two `sys.monitoring` tools and `DISABLE` (fixed on main 2026-10-19, backports to 3.15 and 3.14 linked): https://github.com/python/cpython/issues/158121
37. anyio version history (no dates): https://anyio.readthedocs.io/en/stable/versionhistory.html
38. anyio issue-list query and issue #1402: https://github.com/agronholm/anyio/issues and https://github.com/agronholm/anyio/issues/1402
39. Third-party: pcons PR #259 (2026-10-20) https://github.com/DarkStarSystems/pcons/pull/259; dimos PR #5726 (2026-12-09) https://github.com/dimensionalOS/dimos/pull/5726; KiroCrew issue #40157 (2026-11-20) https://github.com/kirodotdev/KiroCrew/issues/40157
40. Local files read (configuration facts only): `/home/nathan/Zikaron/pyproject.toml` (`[tool.coverage.run] branch = true`, `asyncio_mode = "auto"`, dev pins) and `/home/nathan/Zikaron/check.sh` (the `--cov=` list, `COVERAGE_FILE`)
