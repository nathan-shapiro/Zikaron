# fastembed 0.8.1 → 0.10.0: the vectors and the load time (2026-12-27)

Measured on this machine before raising the pin, since fastembed loads the model every store's
vectors came from. `huggingface_hub` stays at 1.33.0; `acquisition.py` fetches the pinned revision
and checks its digests itself, and 0.10.0 loaded the model from the existing durable cache unchanged.

## The vectors

`experiments/embedder_version_compare.py`, nine texts — two queries with the BGE prefix, prose,
code, a shell command, a Hebrew-and-English line, a one-character text and a 600-token one —
embedded through `FastEmbedEncoder` in two virtualenvs on Python 3.12:

| | fastembed | onnxruntime | tokenizers | numpy |
|---|---|---|---|---|
| the main checkout's `.venv`, installed earlier | 0.8.1 | 1.28.0 | 0.23.1 | 2.5.1 |
| a fresh install with the new pin | 0.10.0 | 1.32.0 | 0.23.3 | 2.5.5 |

onnxruntime is not pinned, so a fresh install today takes 1.32.0 under either fastembed; the pair
compares what existing stores were built with against what a new install embeds with, which is the
comparison stored vectors depend on.

- **Dimension 384 both; token counts identical for all nine texts.**
- **Cosine between the two runs: 0.999999253 at worst** (the one-character text), 0.99999972–0.99999988
  for the rest; **the largest difference in any coordinate: 4.12e-4.**

So a store's existing vectors stay where a new install's queries look for them; at most a ranking
between two results whose scores already differ by less than about 1e-6 could swap.

## The load time

`FastEmbedEncoder.load` — what the service runs once at start, behind its socket — three runs each,
alternating, on this busy host (load average 8.8):

| | load | embed 32 queries |
|---|---|---|
| 0.8.1 | 1.25, 1.36, 1.27 s | 0.130, 0.207, 0.174 s |
| 0.10.0 | 1.33, 1.10, 1.12 s | 0.277, 0.152, 0.253 s |

No regression in the load; the batch figures are within this host's noise.
