"""Whether a change of fastembed, or of what it loads, moves the vectors Zikaron's encoder produces.

Usage, with each virtualenv in turn and then once more to compare:
    <venv>/bin/python -P experiments/embedder_version_compare.py dump OUT.json
    <venv>/bin/python -P experiments/embedder_version_compare.py compare A.json B.json

`dump` embeds a fixed set of texts through `FastEmbedEncoder` — the pinned model from the durable
cache, as the service loads it — and records the installed fastembed and onnxruntime, the token
counts and the vectors. `compare` prints, per text, the cosine between the two runs and the largest
difference in any coordinate. A store keeps the vectors it was built with, so these numbers say
whether its stored vectors still sit where a new install's queries look for them.
"""

import json
import math
import sys
from pathlib import Path

MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
TEXTS = [
    QUERY_PREFIX + "how do I rebuild the knowledge index",
    QUERY_PREFIX + "which env vars do the integration tests need",
    "The service leases one of four pool connections for each read and commits events in batches.",
    "A refresh re-indexes files as they are on disk and rewrites none of them.",
    "def divide(a: int, b: int) -> int:\n    if b == 0:\n        raise ValueError(a)\n    return a // b",
    "pkill -f 'bin/pytest' kills the shell running it unless the pattern is bracketed.",
    "Zikaron זיכרון — memory, remembrance",
    "x",
    " ".join(["token"] * 600),
]


def dump(path: Path) -> None:
    import importlib.metadata as metadata

    from zikaron.core.indexing.encoder import FastEmbedEncoder

    encoder = FastEmbedEncoder.load(MODEL)
    payload = {
        "fastembed": metadata.version("fastembed"),
        "onnxruntime": metadata.version("onnxruntime"),
        "dim": encoder.dim,
        "tokens": [encoder.count_tokens(text) for text in TEXTS],
        "vectors": [list(vector) for vector in encoder.embed(TEXTS)],
    }
    path.write_text(json.dumps(payload))
    print(payload["fastembed"], payload["onnxruntime"], payload["dim"], payload["tokens"])


def compare(first: Path, second: Path) -> None:
    a, b = json.loads(first.read_text()), json.loads(second.read_text())
    print(
        f"fastembed {a['fastembed']} vs {b['fastembed']}, "
        f"onnxruntime {a['onnxruntime']} vs {b['onnxruntime']}, dim {a['dim']} vs {b['dim']}"
    )
    print("token counts equal:", a["tokens"] == b["tokens"])
    for index, (u, v) in enumerate(zip(a["vectors"], b["vectors"], strict=True)):
        dot = sum(x * y for x, y in zip(u, v, strict=True))
        norm = math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(y * y for y in v))
        worst = max(abs(x - y) for x, y in zip(u, v, strict=True))
        print(f"  text {index}: cosine {dot / norm:.9f}  max |diff| {worst:.2e}")


def main() -> int:
    if sys.argv[1] == "dump":
        dump(Path(sys.argv[2]))
    else:
        compare(Path(sys.argv[2]), Path(sys.argv[3]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
