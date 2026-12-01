# Zikaron on CPython 3.15: what fails, and what a fix can steer

Measured 2026-11-30 on Linux x86_64, uv 0.13.10 (run through `uvx --from uv`; this machine's own
uv 0.12.17 offers only `cpython-3.15.0rc2`, where 0.13.10 offers `cpython-3.15.2`). Every probe ran
with `UV_PYTHON_INSTALL_DIR`, `UV_TOOL_DIR`, `UV_TOOL_BIN_DIR` and `UV_PYTHON_BIN_DIR` pointed at a
scratch directory, against PyPI's `zikaron` 0.4.4 or a detached worktree at `ec8c844`. The upstream
status and uv's documented behavior are in `research/python-315-onnxruntime.md`.

## 1. The failure

`uv tool install --managed-python zikaron` picks CPython 3.15.2 and fails to resolve:

> Because onnxruntime>=1.24.2 has no wheels with a matching Python ABI tag (e.g., `cp315`) and
> fastembed==0.8.1 depends on onnxruntime>=1.24.2 … your requirements are unsatisfiable.
> hint: … we only found wheels for `onnxruntime` (v1.32.0) with the following Python ABI tags:
> `cp311`, `cp312`, `cp313`, `cp313t`, `cp314`, `cp314t`

onnxruntime publishes no sdist, so nothing can build it. Its nightly feed
(`https://aiinfra.pkgs.visualstudio.com/PublicPackages/_packaging/ORT-Nightly/pypi/simple/`, queried
alone) has no `cp315` either: newest `1.33.0.dev20261117024`, the same six tags.

## 2. The rest of the dependency tree

Re-derive, per platform:

```bash
uv pip compile pyproject.toml --python-version 3.15 --python-platform x86_64-manylinux_2_28 \
  --only-binary :all: --override <file dropping each package found>
```

Binary-only, on `x86_64-manylinux_2_28` and `aarch64-apple-darwin` alike, exactly two packages have
no `cp315` wheel: `onnxruntime` and `py-rust-stemmers` (0.1.8: `cp310`–`cp314`, `pp311`). With both
dropped, everything else resolves, `[dev]` included.

**`py-rust-stemmers` is not a blocker.** Its sdist built on 3.15 in 31 s with no `cargo` on `PATH`:
maturin fetched a Rust toolchain itself, into `~/.cache/puccinialin`. A first install on 3.15 would
pay that once. onnxruntime is the only package that stops an install.

## 3. Zikaron's own code on 3.15

A 3.15.2 virtualenv with everything except `onnxruntime` (and a stub `py_rust_stemmers`, a package
Zikaron never imports — fastembed imports it for sparse models only), run as `check-matrix.sh`
runs a version (`-W error::DeprecationWarning -W error::PendingDeprecationWarning`, and the same in
`PYTHONWARNINGS`):

- `ruff format --check`, `ruff check` and `mypy --strict zikaron tests`: pass.
- pytest, `--no-cov --continue-on-collection-errors`: **5,983 passed, 1 skipped, 25 failed, 36
  errors**. Every one of the 61 is onnxruntime. 45 tracebacks name it. 13 are a spawned service
  that exited before answering or never answered `health()`, and 3 are a spawned service or
  indexer that never came up or made progress (`warm_failed`, "no build progress within 30.0s"). A
  service started by hand dies on `import onnxruntime` in `fastembed/common/onnx_model.py`, and the
  indexer builds through `FastEmbedEncoder`, which imports fastembed.
- `zikaron/service/asyncio_compat.py`: 3.15 resolves to the 3.13 row. On a real 3.15 Unix server,
  `server._clients` exists and counts the attached connection, and `cleanup_socket=False` leaves the
  socket in place, as on 3.13.
- One warning: `BeartypeClawDecorWarning` from fastmcp's `key_value` dependency, which 3.15's new
  deprecation of `isinstance()` on a Protocol not marked `@runtime_checkable` set off. It is not a
  `DeprecationWarning`, so the matrix's filters do not escalate it.

**What this does not cover**: everything that needs a real embedder — the integration tier, the
service and the encoder. Those wait on an onnxruntime `cp315` wheel.

## 4. What steers the interpreter

| probe | interpreter chosen | result |
|---|---|---|
| `uv tool install --managed-python zikaron` | 3.15.2 | resolution fails (§1) |
| the same, wheel built with `requires-python = ">=3.12,<3.15"`, served from a local simple index with `data-requires-python` | 3.15.2 | **the same failure; the cap is not mentioned** |
| `uv pip install --no-deps` of that capped wheel onto 3.15.2 | — | **installs, no warning** |
| `pip install --no-deps` (pip 26.3) of that capped wheel onto 3.15.2 | — | refused: `requires a different Python: 3.15.2 not in '<3.15,>=3.12'` |
| `pip install zikaron` on 3.15.2 from PyPI | — | `No matching distribution found for onnxruntime>=1.24.2` |
| `uv tool install --managed-python --python '>=3.12,<3.15' zikaron` | 3.14.10 | installs 0.4.4 |
| `uv tool install --managed-python --python 3.14 zikaron`, all uv directories empty | 3.14.10, downloaded | installs 0.4.4; `sqlite_vec` loads; onnxruntime 1.32.0 imports |

So **uv ignores a `requires-python` upper bound**, on `uv tool install` and `uv pip install` alike,
which matches its documentation (cited in `research/python-315-onnxruntime.md` §9). A cap reaches
only pip. On pip it would cost something too: once onnxruntime ships `cp315`, pip on 3.15 would
skip every capped release and settle on the last uncapped one, 0.4.4. The package cannot choose an
interpreter for a uv user. The documented command can, with `--python`.
