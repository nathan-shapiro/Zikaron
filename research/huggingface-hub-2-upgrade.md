# huggingface_hub 1.33.0 → 2.8.0: the model acquisition path under it (2026-12-27)

PR #51, dependabot's, opened once PR #50 lifted the ignore on hub majors (fastembed 0.10.0 accepts
`huggingface-hub<3.0`). The hub matters to Zikaron for one thing: `core/indexing/acquisition.py`
calls `snapshot_download` itself, so the model's revision and digests are Zikaron's. **CI does not
download through the new hub**: it restores the model from a cache whose key names fastembed, the
model and the revision, and a cache a 1.x job saved still hits. These checks were run by hand on
this machine (Linux, Python 3.12), with fastembed 0.10.0, `hf-xet` 1.8.2 and `httpx2` 2.18.2
installed beside the hub, by a throwaway script that loads `FastEmbedEncoder` as the service does,
embeds two texts and writes the vectors out, the cache directory set with `FASTEMBED_CACHE_PATH`.

## What was checked

1. **A warm start offline, from a cache an older hub filled** (`HF_HUB_OFFLINE=1`, the durable
   per-user cache, filled 2026-09-23): loads in 1.0 s with no network. 2.x reads the layout every
   existing install has, so an upgrade needs no fetch.
2. **A cold fetch into an empty cache**: the five pinned files fetched at revision `52398278…`,
   verified against the digest set, loaded in 3.4 s.
3. **The same vectors**: the warm and the cold loads embed both texts identically, and so does
   fastembed 0.10.0 over hub 1.33.0 (PR #50's environment), bit for bit — the hub fetches the
   bytes and has no part in the arithmetic.
4. **The repair path**: with 7 bytes of the stored model overwritten (sha256 `51f1bd0a…` →
   `5d3e3e22…`) and one snapshot pointer removed, the next load filled the pointer, found the
   digest wrong, discarded the snapshot and forced the re-fetch. The model hashed `51f1bd0a…` again
   and the vectors matched the clean run's, in 7.1 s.
5. **The gate**: `./check.sh` on the PR's tree, 6,148 passed at 99.06% coverage, no warning naming
   the hub.

## What the cold fetch wrote

For a file served through xet — here `model_optimized.onnx`, 66,465,124 bytes — the bytes sit in a
content store at the cache's root, `<cache>/blobs/<xx>/<hash>`, beside a `.lock` and a `.refs`, and
`models--…/blobs/<etag>` is a symlink to them; the snapshot's pointer still links to
`blobs/<etag>`. The four small files are plain blobs. **This is not 2.x's doing**: a cold fetch
through hub 1.33.0, fastembed 0.8.1 and `hf-xet` 1.6.0 writes the same layout, while the cache
filled on 2026-09-23 holds the model as a plain blob, so it arrived with a hub or `hf-xet` release
in between. `design/distribution.md` §"Model acquisition" and `acquisition.py`'s docstring said
the bytes sit at `blobs/<etag>`, and now say they are reached *through* it; the argument they make
— deleting a pointer re-links the same bytes, so only `force_download` replaces them — is
unchanged, and check 4 is it holding. Everything stays under the cache directory, which CI caches
whole, so a cache a 2.x job saves is complete.

The cold fetch printed `Warning: You are sending unauthenticated requests to the HF Hub`. The Hub
sends it as an `X-HF-Warning` header, and 1.33.0's client prints those headers too, so it is not
new.

## Not checked

macOS: no cold fetch through 2.x has run there, and CI will not run one while its cache key hits.
