# onnxruntime and CPython 3.15 (cp315 wheels): status and expected wait

Researched 2026-11-30. Every claim below was read from the source named, except where marked
**(search-snippet only)** or **(second-hand)**. Where I found nothing, it says so.

## 1. The brief

Zikaron depends on `fastembed==0.8.1`, which requires `onnxruntime>=1.24.2` on Python >= 3.14.
`uv tool install --managed-python zikaron` now picks the newest uv-managed CPython (3.15.2) and
fails: onnxruntime 1.32.0, the newest release, has no cp315 wheel and no sdist. The decision is
between capping `requires-python` below 3.15 now (lifting it when wheels exist) and only
documenting `--python 3.14`; the expected wait decides it. The brief asked for:

1. the upstream issue(s)/PR(s) for Python 3.15, their state, and any maintainer timing statement;
2. whether the ORT nightly feed carries cp315 wheels, with the exact index URL;
3. precedent: first ORT release with cp314 / cp313 wheels vs the CPython final date (the lag);
4. whether fastembed has an issue about 3.15 or onnxruntime wheel availability;
5. any other dependency in fastembed 0.8.1's tree known to lack cp315 wheels (specific sources only);
6. (added mid-task by the coordinator) does uv document that it ignores the *upper* bound of a
   package's `Requires-Python`, and can `uv tool install` choose an interpreter from the tool's
   requires-python.

## 2. Bottom line

- **No onnxruntime release has cp315 wheels.** 1.32.0 (PyPI upload 2026-11-13) has cp311, cp312,
  cp313, cp313t, cp314, cp314t only, requires-python `>=3.11`, no sdist [1]. No newer release was on
  the PyPI feed on 2026-11-30 [2].
- **A tracking issue and a packaging PR exist, but I could not read either.** microsoft/onnxruntime
  issue #33271 ("[Feature Request] Python 3.15 wheels (cp315)"), discussion #33109, and PR #33359
  ("Add Python 3.15 to Python packaging") are known from search-index titles and downstream quotes
  [16][17]. **The whole `microsoft/onnxruntime` GitHub repository has returned 404 since about
  2026-11-17 22:20 UTC** [19][20][21][22], so the pages, their comments and any maintainer statement
  are unreachable to me. **I found no maintainer statement of timing anywhere, and no mention of a
  target release such as 1.33.**
- **Nightlies: no evidence of cp315.** The feed is
  `https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/ORT-Nightly/pypi/simple/`
  (package name `onnxruntime`) [10]. The newest nightly is `1.33.0.dev20261117024`, published
  2026-11-17, whose metadata lists Python 3.11 to 3.14 only [11][13]. **Nothing newer was published
  after the repo went offline.** I could not read the CPU `onnxruntime` file list (index over the
  10 MB fetch cap); the `onnxruntime-gpu` nightly file list, newest first, shows cp311 to cp314
  tags only [12].
- **Precedent lag: 25 days for 3.13, 121 days for 3.14.** On 3.15 we are already 52 days past
  3.15.0 final (2026-10-09) with no cp315 in 1.32.0 (35 days after final). The 3.14-style lag would
  land about 2027-02-07; the 3.13-style lag has already been missed. The repo outage adds an
  unquantified risk on top.
- **fastembed: no issue about Python 3.15 or about cp315 onnxruntime wheels** (search found none).
  fastembed has newer 0.9.1 (2026-10-24) with the same `onnxruntime>=1.24.2` marker for >= 3.14 [20].
- **Rest of the tree: nothing else blocks on a cp315 wheel**, except `py-rust-stemmers`, which has no
  cp315 wheel (only an sdist, a Rust build) [23]. numpy, pillow, mmh3 have cp315 wheels; tokenizers
  has an abi3 wheel [23].
- **uv ignores the upper bound of `Requires-Python` by documented design**, and `uv tool install` has
  no released way to pick an interpreter from a PyPI package's requires-python (open issue #14110;
  draft PR #19583) [24]. So a `<3.15` cap would not, by itself, steer `uv tool install` to 3.14.

## 3. Item 1 — upstream tracking

### 3.1 What exists

| Item | What it is | State known to me | How I know |
|---|---|---|---|
| microsoft/onnxruntime issue #33271, "[Feature Request] Python 3.15 wheels (cp315)" | Asks for 3.15 in the CI matrix and cp315 wheels "as for 3.14 in #27401", plus nightly cp315 builds for early testing | Open as of 2026-10-29, per a downstream review comment [17a]; later pages repeat it | Search-index title and summary [16]; **the page itself is unreachable** (404, repo offline) |
| microsoft/onnxruntime PR #33359, "Add Python 3.15 to Python packaging" (author `dannyota`, per search-index title) | Packaging change adding 3.15 | Open as of 2026-10-29. A downstream review comment says its description reads that it is waiting for CPython 3.15 in the manylinux build images (second-hand) [17a] | Downstream quote; the markdown-vault-mcp issue author "could not read" it [17c] |
| microsoft/onnxruntime discussion #33109, "Timeline for Python 3.15 support and prebuilt wheels?" | A user asking for a timeline | Unknown. A search summary says it notes 1.30.0 ships cp311 to cp314 only and no abi3 (search-snippet only) | Search-index title [16] |
| onnx/onnx discussion #8546 and PR #8548 | The *onnx* package (a different project), not onnxruntime | PR #8548 merged 2026-10-07: adds 3.15 and 3.15t to CI and builds cp315t wheels. A maintainer says regular 3.15 already works from onnx's existing `cp312-abi3` wheels [18] | Read in full |

Maintainer timing statement: **none found.** The onnx discussion's timing (cp315t in onnx 1.24.0,
"around December 2026", a target not a commitment) concerns onnx, not onnxruntime [18].
Two downstream pages that quote #33271 and #33359 give no onnxruntime-side timing [17a][17b].

### 3.2 Why this is likely not a code-compatibility problem

- Fedora rebuilt `python3-onnxruntime` 1.26.0 against Python 3.15.0b4 (changelog entry 2026-07-22,
  release 1.26.0-9) [25]. That is a distro source rebuild, so ORT's Python binding at least built
  on a 3.15 beta; it says nothing about PyPI wheels.
- `pypa/manylinux` images already ship CPython 3.15 and 3.15t [26]. So if PR #33359 really waits on
  "manylinux build images", the wait is on ORT's own image/pipeline rebuild, not on pypa (inference;
  the PR text is second-hand).

### 3.3 What ORT did for 3.14 (the closest analogue to the missing PR)

- A packaging PR (#26397) "add python 3.14 wheels to both CUDA 12 and CUDA 13 nightly packaging
  pipelines" merged 2025-11-04 (28 days after 3.14.0 final); it noted `onnx` had no 3.14 wheels and
  skipped the onnx-dependent Python tests **(search-snippet only; the PR page is unreachable)** [15].
- The 1.24.1 release notes list "Python 3.14 support added", plus free-threaded 3.13t/3.14t on
  Linux, via a release-notes mirror [14]. Official wheels came 2026-02-05 [3].
- ORT's 3.14 work therefore started after 3.14.0 final, not during the rc phase, and shipped in the
  first release after a 106-day release gap (section 6).

## 4. The repository outage (affects every upstream-status question)

- `github.com/microsoft/onnxruntime`, its API endpoint and its release assets returned 404 from
  about 2026-11-17 22:20 UTC (byteiota, 2026-11-18; TechMeasured, 2026-11-19) [19][21]. I confirmed the
  same today from this tool: the GitHub API for the repo and issue/PR pages returned 404 and the
  search endpoint 422, while the same calls worked for `qdrant/fastembed` and `astral-sh/uv`.
- A Microsoft spokesperson told The Register: "We have made some repositories private while we
  investigate malicious content" [20]. That statement was given about the `agent-framework` PyPI
  hijack of 2026-11-17; The Register says neither Microsoft nor researchers have linked it to the
  ONNX Runtime removal [20]. No Microsoft statement specific to ONNX Runtime was found [19][21][22].
- As of 2026-11-24 the repo was still 404; three sibling repos and `microsoft/agent-framework` also
  404; no new home or mirror identified; conda-forge archived its onnxruntime feedstock on
  2026-11-18 "out of an abundance of caution" (openspace.so's reading); no evidence of a tampered
  release [22]. I found no report that it has been restored since.
- PyPI 1.32.0, NuGet and onnxruntime.ai are up [21][22]. PyPI's `downloadUrl` still points to the
  dead repo's tags [22].
- Release-pipeline impact: **unknown.** The last ORT-Nightly publication I could find for `onnxruntime`,
  `onnxruntime-gpu`, `onnxruntime-ep-webgpu` is 2026-11-16/17 (section 5), consistent with (not proof of)
  the pipelines pausing when the repo went private. The openspace.so piece mentions a 1.33.0 dev
  build on npm dated 2026-11-12 and advises waiting for Microsoft to explain [22].

Consequence for the question: the "upstream status" is unreadable at the source, and the
reasonable-release cadence below (monthly) cannot be assumed to still hold.

## 5. Item 2 — nightly feed

- Where nightlies live now: the ORT install docs give, for CPU, `pip install --pre --index-url
  https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/ORT-Nightly/pypi/simple/ onnxruntime`
  [10]. The CUDA 13 nightly is a separate feed,
  `https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/ort-cuda-13-nightly/pypi/simple/`
  (`onnxruntime-gpu`) [10]. The old `ort-nightly` package name on the same feed is stale (its newest
  file is `1.20.0.dev20241015001`; that build already had cp313 wheels, 8 days after 3.13.0 final) [12].
- cp315 in the nightlies: **no evidence found; I could not prove absence for the CPU package.**
  *(Measured afterwards: the CPU feed has none — `research/python-315-install-probe.md` §1.)*
  - The Azure Artifacts feed REST API (`feeds.dev.azure.com/aiinfra/PublicPackages/_apis/packaging/Feeds/ORT-Nightly/packages?packageNameQuery=onnxruntime&protocolType=PyPI&api-version=7.1-preview.1`)
    lists `onnxruntime` latest `1.33.0.dev20261117024`, published 2026-11-17T12:53Z, and
    `onnxruntime-gpu` `1.33.0.dev20261117001`, 2026-11-17T14:57Z [11].
  - That newest `onnxruntime` nightly's metadata: `requires-python >=3.11`, classifiers 3.11 to 3.14
    only [13].
  - The `onnxruntime-gpu` simple index (newest first) lists, for dev builds 20261111 to 20261117,
    only wheels tagged cp311.cp312.cp313.cp314 (ABIs up to cp314t); no cp315 in the first 20 files [12].
  - The `onnxruntime-qnn` index's first files (1.25.0.dev20260330004) show cp311 to cp314 [12].
  - The CPU `onnxruntime` simple index exceeds the 10 MB fetch cap, so its file list is unread.
- A nightly with cp315 would be expected only after PR #33359 merges; its last known state is open
  (section 3.1).

## 6. Item 3 — precedent and the lag estimate

CPython final dates are from python.org release pages [8]; ORT dates from PyPI [2][3][4][5][6].

| CPython | Final | Last ORT release without the tag | First ORT release with the tag | Lag from final | Note |
|---|---|---|---|---|---|
| 3.13 | 2024-10-07 | 1.19.2, 2024-09-04 (cp38 to cp312) | **1.20.0, 2024-11-01** (cp313 and cp313t; first with cp313) | **25 days** | ort-nightly had cp313 by 2024-10-15 [12] |
| 3.14 | 2025-10-07 | 1.23.2, 2025-10-22 (cp310 to cp313t) | **1.24.1, 2026-02-05** (cp314 and cp314t) | **121 days** | 1.24.0 is not on PyPI (404) [7]; no ORT release at all between 2025-10-22 and 2026-02-05 (106 days) |
| 3.15 | 2026-10-09 | 1.32.0, 2026-11-13 (cp311 to cp314t) | none yet | >= 52 days at 2026-11-30 | 1.29.0 (rc phase) to 1.32.0 all lack cp315 |

Reading the table:

- ORT has added a new interpreter's wheels only after the CPython final, in both precedents; release
  candidates (3.15 rc1 was 2026-08-04 [9]) did not trigger it. 1.29.0 (2026-08-17), 1.30.0
  (2026-09-10), 1.31.0 (2026-10-09), 1.31.1 and 1.32.0 all lacked cp315.
- The 3.14 lag was dominated by ORT's release gap rather than by effort: the nightly pipeline got
  3.14 four weeks after final, then no release shipped for 106 days.
- 2026 cadence is much faster than 2025. Release dates (PyPI) [2]: 1.25.0 04-22, 1.26.0 05-08,
  1.27.0 06-15, 1.28.0 07-25, 1.29.0 08-17, 1.30.0 09-10, 1.31.0 10-09, 1.31.1 10-26, 1.32.0 11-13.
  Mean gap between minor releases since 1.25.0 is about 29 days (my arithmetic: 205 days over 7
  gaps). The roadmap page says "ONNX Runtime is released on a monthly basis" [27] (the page is stale:
  it lists 1.25.0 as the previous release), whereas the releases-servicing page says "approximately
  every quarter" [28]; the PyPI dates support monthly in 2026.
- If cadence holds, 1.33.0 would be due around mid-December 2026. Whether it carries cp315 depends on
  PR #33359 or an equivalent merging first; I could not see that PR.

Scenarios (estimates, not sourced predictions):

| If ORT behaves like | cp315 on PyPI at about |
|---|---|
| 3.13 (25-day lag) | already missed (would have been ~2026-11-03) |
| next monthly release (1.33) | mid-December 2026, only if #33359 or equivalent merges before it |
| 3.14 (121-day lag) | about 2027-02-07 |
| repo outage extends or halts the release pipeline | unbounded; no data |

## 7. Item 4 — fastembed

- Search of `qdrant/fastembed` through the GitHub search API: query "3.15" restricted to issues
  returned `total_count: 0`; the unrestricted "3.15" and "python 3.15 is:pr" queries return 8 items,
  of which the four I could read are dependabot bumps whose bundled changelogs mention Python 3.15
  (#833, #836, #715) — none is about fastembed or onnxruntime support [20a].
- Onnxruntime-related fastembed items: #608 (open, 2026-02-25, GPU users: CPU `onnxruntime` overwrites
  `onnxruntime-gpu`), #535, PR #611 "fix onnxruntime 1.24, uncap pillow" (closed 2026-03-10), PR #580
  "fix onnx version for python3.13" (closed 2025-11-25), PR #883 "release onnxruntime arena memory
  after each run" (closed 2026-11-17) [20a]. **None concerns 3.15 or cp315 wheels.** Nothing found.
- Package metadata [20b]:
  - fastembed 0.8.1 (PyPI, 2026-09-22): `requires-python >=3.10`, `onnxruntime>=1.24.2; python_version
    >= "3.14"`, classifiers list 3.10 to 3.15 (checked twice; odd, since onnxruntime has no cp315).
  - fastembed 0.9.1 (2026-10-24): same marker (`onnxruntime>=1.24.2` for >= 3.14), classifiers 3.10 to
    3.14, `pillow<14.0`. **Moving to 0.9.1 does not change the onnxruntime situation.**
  - Both exclude onnxruntime 1.24.0 and 1.24.1 on some branches; irrelevant here.
- fastembed's classifier claim for 3.15 in 0.8.1 is not evidence of working support.

## 8. Item 5 — other dependencies in fastembed 0.8.1's tree

fastembed 0.8.1 requires: huggingface-hub, loguru, mmh3, py-rust-stemmers, requests, tokenizers,
tqdm, numpy (>=2.3.0 for >= 3.14), pillow (<13.0, >=12.0.0 for >= 3.14), onnxruntime [20b].
Checked against PyPI file lists:

| Package | cp315 status | Source / caveat |
|---|---|---|
| **py-rust-stemmers 0.1.8** (2026-05-22) | **No cp315 wheel**; 55 files: cp310 to cp314 plus PyPy 3.11, no abi3, plus an sdist. It is a Rust extension, so the sdist needs a toolchain | [23a]. Not verified that 0.1.8 is still the newest (the PyPI page reported it as current) |
| mmh3 5.3.1 | cp315 and cp315t wheels present (e.g. win_amd64, manylinux aarch64) and an sdist | [23b] |
| numpy 2.5.5 (2026-11-15) | cp315 and cp315t wheels | [23c]. fastembed needs `numpy>=2.3.0` on >= 3.14, so a cp315 numpy is selectable |
| pillow 12.3.0 (2026-07-01) | cp315 and cp315t wheels present (the version fastembed 0.8.1's `<13.0` cap selects); 13.0.0 also | [23d] |
| tokenizers 0.23.3 (2026-10-09) | no cp315-tagged wheel but `cp310-abi3` wheels exist, which by tag install on 3.15 (inference; classifiers stop at 3.14); sdist present | [23e] |
| huggingface-hub, loguru, requests, tqdm | not checked; pure-Python as far as I know (not verified here) | none |

So the only other package I found without a cp315 wheel is py-rust-stemmers, and unlike onnxruntime it
has an sdist, so it would not fail resolution; it would build from source (needs Rust) or fail at
build time on a machine without it. **Not measured here.** The coordinator saw uv name only onnxruntime.
*(Measured afterwards: it builds with no Rust on `PATH`, since maturin fetches a toolchain —
`research/python-315-install-probe.md` §2.)*

## 9. Item 6 — uv and `Requires-Python` upper bounds

**Does uv document that it ignores the upper bound? Yes.**

- uv docs, "Resolution" page, section "Universal resolution": "uv only considers lower bounds and
  ignores upper bounds entirely" (full sentence: when evaluating `requires-python` ranges for
  dependencies); `>=3.8, <4` is treated as `>=3.8`; "Respecting upper bounds on `requires-python`
  often leads to formally correct but practically incorrect resolutions" [24a]. URL:
  https://docs.astral.sh/uv/concepts/resolution/
- uv docs, "Resolver internals", section "Requires-python": "uv ignores upper-bounds on
  `requires-python`, with special handling for packages with only ABI-specific wheels." Reasons given:
  compatibility with a new Python cannot be known before it is released, so blocking in advance would
  stop users testing or upgrading; the stated exception is packages using unstable C ABI/CPython
  internals (the numpy fork example) [24b]. URL: https://docs.astral.sh/uv/reference/internals/resolver/
  (added by PR #15927, merged 2025-10-09 [24g]).
- uv docs, "Compatibility with pip": "When evaluating `requires-python` ranges for dependencies, uv
  only considers lower bounds and ignores upper bounds entirely"; and for `pip check`: "Upper bounds
  are ignored, as they are during resolution" [24c]. URL: https://docs.astral.sh/uv/pip/compatibility/
- **Scope caveat:** the Resolution page ties the sentence to *universal* resolution and does not say
  that it applies to `uv pip install` or `uv tool install`; the Compatibility page and the maintainer
  comments below extend it to those. The coordinator's measurement (uv 0.13.10, the current release
  per PyPI RSS [24j]: a `<3.15,>=3.12` wheel installs on 3.15.2 with no warning) is what pins the
  behaviour for the tool path; the docs alone do not.

Maintainer statements, issues:

- astral-sh/uv #14711, "uv seems to ignore python-requires upper-binding" (closed 2025-08-24, no code
  change): konstin says it is intentional (cites #4022); charliermarsh says there is no portable way
  to block future Pythons at resolve time; zanieb says that for tool installs uv "might" respect a
  first-party upper bound when choosing an interpreter, but not during resolution. Docs clarified in
  PR #14752 [24d].
- astral-sh/uv #14110, "uv tool install does not respect python-requires" (**open**, opened 2025-06-17,
  reporter's package had `>=3.9,<3.13` and uv picked 3.13; uv 0.7.13): zanieb: "We ignore upper bounds
  on `requires-python` during resolution", and that a way to do this does not exist "right now" and
  "it'll be hard". Workarounds named in the thread: `--python` on every install, or `UV_PYTHON`
  (applies to all tools) [24e].
- astral-sh/uv #4022, "Discarding upper-bounds on `Requires-Python`" (closed): charliermarsh
  calls treating `>=3.7` as `>=3.7,<4` "awkward but perhaps a pragmatic decision" [24f].
- The 2026-11-21 wheelgap issue #605 independently notes uv (0.13.9) still counts a file whose
  metadata says `<3.15` on Python 3.15, while pip refuses it [24i].

**Can `uv tool install` choose an interpreter from the tool's requires-python?**

- Documented behaviour: the tool environment uses "the same Python version discovery logic as other
  virtual environments", ignores `.python-version` and a project's `requires-python`; `--python` picks a
  version [24h]. URL: https://docs.astral.sh/uv/concepts/tools/#python-versions. The page says nothing
  about a package's own requires-python.
- Shipped fallback, PR #10401 (merged 2025-01-08, uv 0.5.17): if tool resolution fails and the chosen
  interpreter does not satisfy the tool's required Python, uv finds a matching interpreter and
  re-resolves. Per the source of uv 0.11.7 (`commands/tool/common.rs`, `refine_interpreter`) it runs
  only on a resolver `NoSolution` error, and builds the request from a single lower bound as
  `>=X.Y,<X.(Y+1)`; an upper bound like `<3.15` is not an input [24k]. So it is a lower-bound repair,
  not an upper-bound steer. (Read from docs.rs, uv 0.11.7; the current tree may differ.)
- Source-tree inference, PR #19577 (merged 2026-05-28, uv 0.11.17): `uv tool` run on a *source tree*
  infers the Python request from its `requires-python` range [24l]. Not applicable to
  `uv tool install zikaron` from PyPI.
- Draft PR #19583 (zanieb, opened 2026-05-27, **draft, not merged** when fetched), "Infer `uv tool`
  Python requests from remote distributions with static metadata": extends that to wheel metadata on
  an index and "closes #14110" [24m]. Its handling of upper bounds is not stated on the page. This is
  the only change in flight that would let a published package steer the tool interpreter.
- No documented setting does this today. I found none.

## 10. What this implies for the decision (my inference, not a source's claim)

1. **The expected wait is at least weeks and plausibly months.** The only dated, measured lags are 25
   and 121 days; the first is already exceeded and the second points at about 2027-02-07. No
   maintainer has stated a date, and the upstream repo has been dark since 2026-11-17, so even the
   monthly cadence is unreliable. A decision that assumes cp315 wheels by Christmas is not supported
   by anything I found.
2. **A `requires-python` cap will not make `uv tool install --managed-python` choose 3.14 by itself**,
   given uv's documented upper-bound handling, the open #14110 and the unmerged #19583. It will stop
   pip (which enforces upper bounds [24d]) and any future uv that gains tool inference, and it is the
   right metadata to publish, but the `--python 3.14` instruction (or `UV_PYTHON`) is still needed for
   the uv path in the meantime. Whether a cap changes uv's error message on 3.15 was not measured here.
3. When lifting the cap, the trigger is observable without GitHub: the PyPI JSON for the newest
   onnxruntime release listing a `cp315-cp315` wheel for Linux x86_64 and macOS arm64 (the two platforms
   in D35), and `py-rust-stemmers` building (or gaining a cp315 wheel).

## 11. Method

Searches (WebSearch): "onnxruntime Python 3.15 support cp315 wheels github issue"; "onnxruntime Python
3.14 support wheels github issue microsoft/onnxruntime"; "microsoft onnxruntime issue "Python 3.15"
support request wheel" (extended; this one surfaced #33271, #33109, #33359 and the downstream issues);
"[Feature Request] Python 3.15 wheels (cp315)" and "Timeline for Python 3.15 support and prebuilt
wheels" (extended); "onnxruntime GitHub repository moved renamed ..." and "microsoft onnxruntime GitHub
repository private restored back November 2026 ..." (extended); "ORT-Nightly onnxruntime cp315 nightly
wheel"; "qdrant fastembed github issue Python 3.15 onnxruntime"; "pypa/manylinux CPython 3.15 images";
"uv resolution ignores upper bound Requires-Python docs.astral.sh"; "astral-sh/uv issue uv tool install
select Python version from tool's requires-python ..."; "uv pip install ignores Requires-Python upper
bound ...". Fetches (WebFetch): PyPI JSON and RSS for onnxruntime (1.19.2, 1.20.0, 1.23.2, 1.24.0,
1.24.1, 1.32.0), fastembed (0.8.1, 0.9.1), py-rust-stemmers, tokenizers, mmh3, numpy, pillow, uv; the
python.org release pages for 3.13.0, 3.14.0, 3.15.0; PEP 790; the Azure Artifacts feed REST API and
simple indexes; the GitHub API for `qdrant/fastembed` search; the docs and issues named in section 9.
GitHub pages under `microsoft/onnxruntime` and `api.github.com/repos/microsoft/onnxruntime/...` all
returned 404/422; `web.archive.org` is blocked in this tool, so no cached copy was read.

## 12. Evidence quality and caveats

- Strong (read at the primary source): ORT PyPI release dates and wheel tags; CPython final dates;
  fastembed requires-dist; the uv docs passages; the Azure feed's latest nightly versions and dates.
- Medium: uv `refine_interpreter` behaviour (read from docs.rs for uv 0.11.7, not the current
  0.13.10); numpy/mmh3/pillow/tokenizers/py-rust-stemmers wheel lists (read from PyPI JSON through the
  fetch tool's summariser, one level removed from the raw JSON; mmh3's list needed the second chunk of
  the JSON).
- Weak / second-hand: the existence, state and contents of ORT #33271, #33109, #33359 and #27401; the
  "waiting for manylinux build images" line; PR #26397's details. All from search-index titles or
  downstream quotes. The repo is offline, so they cannot be checked today.
- Interpretation: the 3.13 and 3.14 lags are two data points; the 3.14 lag is dominated by a release
  gap that may not recur (2026 cadence is monthly), and the outage is a regime change with no
  precedent in these data.
- Conflict noted: the roadmap page says monthly [27]; the servicing page says quarterly [28]. PyPI
  dates side with monthly for 2026.
- The fastembed 0.8.1 vs 0.9.1 classifier difference (3.15 listed vs not) is as returned by the fetch
  tool and re-checked once each; I did not look for the cause.

## 13. Gaps and leads

- Re-check `https://github.com/microsoft/onnxruntime/pull/33359` and `.../issues/33271` if the repo
  returns; the single best source for timing would be a maintainer comment on either.
- Cheap trigger to watch without GitHub: `https://pypi.org/pypi/onnxruntime/json` (or its RSS,
  `https://pypi.org/rss/project/onnxruntime/releases.xml`) for a release newer than 1.32.0, and the
  Azure feed API in section 5 for a nightly newer than 2026-11-17.
- The CPU nightly file list was unreadable (10 MB cap); `pip download --pre --python-version 3.15
  --only-binary=:all: onnxruntime --index-url <nightly feed>` would settle it in one command.
- Watch uv #14110 and PR #19583; if #19583 lands, test whether its inference honours an upper bound.
- Not checked: huggingface-hub, loguru, requests, tqdm wheels (pure Python by reputation); musllinux and
  Intel macOS (out of scope per D35).
- A downstream report mentions an unofficial Windows-only cp315 build of onnxruntime-gpu 1.32.0
  (search-snippet only, not traced); irrelevant to Linux/macOS arm64 but shows 3.15 builds are
  possible by third parties.

## 14. Sources

1. onnxruntime 1.32.0, PyPI JSON (wheel tags, upload times 2026-11-13, `requires_python >=3.11`): https://pypi.org/pypi/onnxruntime/1.32.0/json
2. onnxruntime release feed (dates for 1.12.1 to 1.32.0): https://pypi.org/rss/project/onnxruntime/releases.xml
3. onnxruntime 1.24.1, PyPI JSON (first cp314/cp314t wheels, 2026-02-05): https://pypi.org/pypi/onnxruntime/1.24.1/json
4. onnxruntime 1.23.2, PyPI JSON (cp310 to cp313t, no cp314): https://pypi.org/pypi/onnxruntime/1.23.2/json
5. onnxruntime 1.20.0, PyPI JSON (first cp313/cp313t, 2024-11-01): https://pypi.org/pypi/onnxruntime/1.20.0/json
6. onnxruntime 1.19.2, PyPI JSON (cp38 to cp312, 2024-09-04): https://pypi.org/pypi/onnxruntime/1.19.2/json
7. onnxruntime 1.24.0 (HTTP 404, not published to PyPI): https://pypi.org/pypi/onnxruntime/1.24.0/json
8. python.org release pages: 3.13.0 (2024-10-07) https://www.python.org/downloads/release/python-3130/ ; 3.14.0 (2025-10-07) https://www.python.org/downloads/release/python-3140/ ; 3.15.0 (2026-10-09) https://www.python.org/downloads/release/python-3150/
9. PEP 790, Python 3.15 release schedule (rc1 2026-08-04; 3.15.2 2026-10-26): https://peps.python.org/pep-0790/
10. ONNX Runtime install docs, "Install nightly" (feed URLs): https://onnxruntime.ai/docs/install/
11. ORT-Nightly feed, REST API package list (latest nightly versions and publish dates): https://feeds.dev.azure.com/aiinfra/PublicPackages/_apis/packaging/Feeds/ORT-Nightly/packages?packageNameQuery=onnxruntime&protocolType=PyPI&api-version=7.1-preview.1
12. ORT-Nightly simple indexes: https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/ORT-Nightly/pypi/simple/ort-nightly/ ; .../simple/onnxruntime-gpu/ ; .../simple/onnxruntime-qnn/
13. ORT-Nightly version detail for `onnxruntime` 1.33.0.dev20261117024 (classifiers 3.11 to 3.14): https://feeds.dev.azure.com/aiinfra/PublicPackages/_apis/packaging/Feeds/ORT-Nightly/Packages/29abc3e0-9b8b-477f-88bb-30714c40f646/Versions/2954eca2-add8-4a2f-9904-d0d81481e509?api-version=7.1-preview.1
14. onnxruntime 1.24.1 release notes mirror ("Python 3.14 support added"): https://newreleases.io/project/pypi/onnxruntime/release/1.24.1 ; 1.32.0 mirror (no Python 3.15 mention): https://newreleases.io/project/pypi/onnxruntime/release/1.32.0
15. PR #26397 (nightly 3.14 wheels, merged 2025-11-04; search-snippet only, page unreachable): https://github.com/microsoft/onnxruntime/pull/26397
16. Upstream tracker titles (search-index only; pages 404): https://github.com/microsoft/onnxruntime/issues/33271 ; https://github.com/microsoft/onnxruntime/discussions/33109 ; https://github.com/microsoft/onnxruntime/pull/33359
17. Downstream pages quoting the tracker: (a) https://github.com/those-who-run/radio/pull/13 (2026-10-29: #33271 and #33359 open, 1.31.1); (b) https://github.com/soulwhisper/mcp-guardrails/pull/131 (2026-10-16); (c) https://github.com/pvliesdonk/markdown-vault-mcp/issues/2235 (2026-11-18; cp314 first in 1.24.1, "about four months" after 3.14.0; reaches the project only through fastembed); (d) https://github.com/OpenSTEF/openstef/issues/1212 (2026-11-27); (e) https://github.com/LennardZuendorf/indexed/issues/336 (2026-11-20, closed 2026-11-30 by capping requires-python); (f) https://github.com/martinfrancois/guideprint/issues/124 (2026-11-08); (g) https://github.com/alfonsodg/naf/issues/57 ; (h) https://github.com/ai-pipestream/gRParse/issues/369
18. onnx discussion #8546 (2026-10-06) https://github.com/onnx/onnx/discussions/8546 ; onnx PR #8548 (merged 2026-10-07) https://github.com/onnx/onnx/pull/8548
19. byteiota, "Microsoft's ONNX Runtime Is Gone from GitHub", 2026-11-18: https://byteiota.com/microsoft-onnx-runtime-gone-from-github/
20. The Register, 2026-11-18, agent-framework hijack (Microsoft spokesperson quote): https://www.theregister.com/security/2026/11/18/microsofts-official-python-agent-framework-hijacked-to-distribute-malware/5310858 ; (a) fastembed GitHub API searches: https://api.github.com/search/issues?q=repo:qdrant/fastembed+3.15+is:issue and https://api.github.com/search/issues?q=repo:qdrant/fastembed+onnxruntime+wheel ; fastembed #608 https://github.com/qdrant/fastembed/issues/608 ; (b) fastembed PyPI JSON: https://pypi.org/pypi/fastembed/0.8.1/json and https://pypi.org/pypi/fastembed/0.9.1/json
21. TechMeasured, 2026-11-19: https://techmeasured.com/repos/microsoft-onnx-runtime-github-repo-404-ci-builds-break-nuget-pypi-still-work-what-to-do
22. openspace.so, 2026-11-24: https://openspace.so/news/2026-11-24/onnx-runtime-s-github-repo-has-been-a-404-for-a-week-its-packages-are ; Hacker News thread (429 on fetch; read via the zeli.app summary, 2026-11-17): https://zeli.app/es/story/50539610
23. Dependency wheel lists (PyPI JSON): (a) https://pypi.org/pypi/py-rust-stemmers/0.1.8/json ; (b) https://pypi.org/pypi/mmh3/5.3.1/json ; (c) https://pypi.org/pypi/numpy/2.5.5/json ; (d) https://pypi.org/pypi/pillow/12.3.0/json and https://pypi.org/pypi/pillow/13.0.0/json (release dates https://pypi.org/rss/project/pillow/releases.xml) ; (e) https://pypi.org/pypi/tokenizers/0.23.3/json
24. uv: (a) https://docs.astral.sh/uv/concepts/resolution/ ; (b) https://docs.astral.sh/uv/reference/internals/resolver/ ; (c) https://docs.astral.sh/uv/pip/compatibility/ ; (d) https://github.com/astral-sh/uv/issues/14711 ; (e) https://github.com/astral-sh/uv/issues/14110 ; (f) https://github.com/astral-sh/uv/issues/4022 ; (g) https://github.com/astral-sh/uv/pull/15927 ; (h) https://docs.astral.sh/uv/concepts/tools/ ; (i) https://github.com/wheelgap/wheelgap/issues/605 ; (j) https://pypi.org/rss/project/uv/releases.xml (0.13.10 on 2026-11-24) ; (k) PR #10401 https://github.com/astral-sh/uv/pull/10401 and issue #6381 https://github.com/astral-sh/uv/issues/6381, source https://docs.rs/crate/uv/0.11.7/source/src/commands/tool/common.rs ; (l) https://github.com/astral-sh/uv/pull/19577 ; (m) https://github.com/astral-sh/uv/pull/19583
25. Fedora python3-onnxruntime 1.26.0-9, "Rebuilt for Python 3.15.0b4 ABI change", 2026-07-22: https://packages.fedoraproject.org/pkgs/onnxruntime/python3-onnxruntime/fedora-45-updates.html
26. pypa/manylinux README (images list CPython 3.15 and 3.15t): https://github.com/pypa/manylinux
27. ONNX Runtime roadmap ("released on a monthly basis"; stale, lists 1.25.0 as previous): https://onnxruntime.ai/roadmap
28. ONNX Runtime releases and servicing ("approximately every quarter"): https://onnxruntime.ai/docs/reference/releases-servicing.html
