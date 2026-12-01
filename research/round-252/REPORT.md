# R252: exact temporal coordinate transport

Parent `7a49801`. Protocol `PROTOCOL.md`. Code `experiments/round-251/transport.py`.
Raw `research/round-251/raw/phaseb-transport.json`.
Command: `.venv/bin/python experiments/round-251/run.py phaseb --per-class 16`
(70.2 s, 529 AP contents, 96 development queries).

## Object

A temporal positional archive over **every** content id reachable in the 1,000-revision
AP cohort, not the 183 active documents of a single revision. Each node stores either a
base (exact keyed postings) or a delta: the coordinate map plus residual postings for
the child positions that lie outside every matched interval.

Alignment is `rapidfuzz` opcodes over token-id sequences — the R165/R169 kernel, reused
rather than reimplemented. A parent occurrence at `x` inside interval `(a, b, len)` maps
to `b + x - a`. Residual positions are the child's positions in the *complement*, in
child coordinates.

## Correctness

All six arms report `correct=True` for all 96 queries, `verify_positions.ok=True` for
all 529 content ids and `verify_sources.ok=True` for all 529 content ids. Verification
reconstructs each node's full posting map and compares it with postings built
independently from the corpus token stream, and rebuilds each source byte string and
compares it with the stored original bytes.

| arm | complete archive B | map B | residual B | correct | pos verified | src verified |
|---|---:|---:|---:|---|---|---:|
| `windows` + codec | **1,764,121** | 25,045 | 200,589 | yes | 529/529 | 529/529 |
| `windows` raw | 1,771,027 | 31,951 | 200,589 | yes | 529/529 | 529/529 |
| `shift-rle` + codec | 1,771,227 | 32,151 | 200,589 | yes | 529/529 | 529/529 |
| `raw` + codec | 1,771,941 | 32,865 | 200,589 | yes | 529/529 | 529/529 |
| `shift-rle` raw | 1,775,547 | 36,471 | 200,589 | yes | 529/529 | 529/529 |
| `raw` raw | 1,773,436 | 34,360 | 200,589 | yes | 529/529 | 529/529 |

## Findings

1. **Every encoding decodes to the same interval list and all are correct**, so the
   comparison is purely a storage question. `windows` is the smallest at both codec
   settings: storing the *edit* windows rather than the *matched* intervals costs one
   entry per edit instead of one per match. On a 5.5-version chain with small edits
   that is the right unit.
2. **The map is small, the residual dominates.** 25,045 B of map and 200,589 B of
   residual against 309,335 B of base postings and 1,019,491 B of source. The
   coordinate map is 1.4% of the archive. Any claim that coordinate transport is
   *primarily* a metadata story is wrong: it is a residual-postings story.
3. **The codec matters more than the encoding.** The spread across encodings is
   7,820 B (0.4%); compressing the map is worth 5,000–7,000 B. Choosing between
   `raw`, `shift-rle` and `windows` is a secondary decision.
4. **The map is stored once per revision, not per term**, as required: 529 maps for
   529 revisions, 47.3 B per revision on average.

## Cost of the read path

Residual and map blobs are read only for nodes on the chain of the queried document
and only for the queried terms, because `_records` caches per node and the residual is
unpacked as a whole keyed blob. In this stage verification populated those caches
before the query plan ran, so the recorded query-path byte counters are warm-cache
zeros and must not be read as cold-read costs. The timing stage (R254) clears all
caches before every repetition, so its latency includes reconstruction from serialized
state.

## Limits

* `rapidfuzz` opcodes are an exact but not necessarily minimal edit script; a
  byte-level seed matcher might find more matching cells in code with repeated lines.
* A delta is always stored when its parent is in the archive. There is no decision to
  fall back to a base when the residual happens to be large; that decision appears only
  in the checkpoint sweep of R251 and R254.
* Cycles in the content-addressed parent chain are broken by dropping the closing edge
  and promoting that node to a base. Two such cycles exist in the AP cohort, which is
  why some chains are shorter than the article's version count.
