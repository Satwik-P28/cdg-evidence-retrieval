# FINAL_RESEARCH_GRAPH

Mechanisms by role, with the identity of the implementation, its contract, its strongest
comparison, its measured benefit and its failure mode. Only mechanisms with code in this
repository are listed; literature-only entries are in `research/rounds/round-225/prior-art-matrix.md`.

| # | mechanism | implementation | input → output | correctness contract | storage complexity | query complexity | strongest comparison | demonstrated benefit | failure mode | compatible with |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | bounded causal source compression (R148–R151, R153) | `round-213/archive.py`, `round-151` | revision bytes → payload + base pointer | exact reconstruction, bounded dependency chain | O(delta) per revision | one chain walk | R134 Git packfile, R148 matched baseline | 25–27% complete-archive reduction; publication evidence | anchor grouping hurts decompression (R95/R98/R194) | 2,3,10,13,14 |
| 2 | temporal TF events (R218) | `round-218/temporal.py` | token stream → per-revision add/remove events | exact tf at cutoff | 405,504 B on AP | replay from first event or checkpoint | R214 tf_compact | −56.2% index vs independent postings | no positions ⇒ phrase queries need source scan (N31) | 1,6,13 |
| 3 | shared document-level positional transform (R219-E) | `round-219/shared.py`, `positions.py` | two token streams → equal blocks + per-term exceptions | exact via `verify` + oracle | 1,056,768 B AP | per (term, doc): checkpoint + (K−1) transforms + exceptions | pos_compact | −18.8% complete archive | 120–240 document decodes/query; 131 ms @4 MiB | 1,5,6,12 |
| 4 | exact-content deduplication (R219-B/C) | `positions.py` `_build_dedup` | position lists → unique lists + revision map | exact list identity | 1.9 MB (B) / 1.56 MB (C) AP | one blob per term | arm A | collapse of reversions only | does not exploit *shifted* positions; SQLite row overhead dominated a per-row layout (5.1 MB) | 2,6 |
| 5 | term-major checkpointed postings (R219-J) | `positions.py` `_build_term_chain` | per-term history → bases + signed deltas | exact | 1,773,568 B AP | 1 blob + in-memory replay | arm A | −3.6% vs A only | signed deltas store every shifted position ⇒ dominated by 3 | 1,12 |
| 6 | position-list interval runs (R219-C) | `positions.py` `enc_run_inline` | runs of equal lists | exact | 1,564,672 B AP | one blob per term | arm A | −15% vs A | no benefit on shifted lists | 4 |
| 7 | bounded checkpoints (R151 style, positional) | `positions.py` ckpt grid; `proj.py` | stride-K anchors | exact | shared with 3/8 | K−1 replay | no-checkpoint chain | bounds *depth*, not work (A5) | depth ≠ bytes | 3,8 |
| 8 | query-directed block decoding (R219-I) | `positions.py` `_build_blocked` | (doc, block of 8) revisions | exact | 1,114,112 B AP | decode block, take term | arm A | −39% vs A, 1,115 µs @4 MiB | row overhead caps the gain; term must be looked up inside a block | 1,6 |
| 9 | adjacency rejection (R179/R193) | `round-179`, `round-193` | phrase → candidate filter | must never drop a true match | — | cheap reject | no filter | works within its training phrases | does not transfer to new phrases (N33) | 10,11 |
| 10 | signed local phrase corrections (R213) | `round-213` signed n-gram windows | edits → phrase deltas | exact | too large (R213 withdrawal) | local | source scan | exact local verification | indiscriminate n-grams too big and slow | 1,9 |
| 11 | compositional tokenization (R216) | `round-216` | fragmented text → shared tokens | token equality | ~99.3% reuse | — | retokenization | reuse measured | runtime benefit never established; cohort entry-selected | 1,10 |
| 12 | cache-aware execution (R219-A) | `round-219/cache.py`, `stages.py` | decoded object → LRU with charge | charge model documented | — | — | nominal caches | reversed the R217 source-control conclusion | flat charges for whole-term blobs (A2) | all |
| 13 | physically enforced index budgets (R217/R222) | `round-219/frontier.py` | term set → admitted subset under cap | exactness on admitted terms; fallback otherwise | measured `os.stat` | — | unconstrained | cap feasibility + saturation measured | 5% cap infeasible (floor 73,728 B); coverage saturates at 0.32 | 1,2,14 |
| 14 | transactional historical evidence commitments (R144/R153) | `round-144`, `round-153` | query + snapshot → receipt | byte-exact receipt | — | — | no receipt | publication evidence | — | 1,13 |
| **15** | **stable-segment occurrence projection (R226/R227, this sprint)** | `round-224/proj.py` | anchor + monotone interval map + term-major absolute exceptions → positions | exact; 0 diffs AP/Flask/adversarial | 1,019,904 B (P) / 917,504 B (P2) AP; 274,432 / 249,856 B Flask | depth 1 (P) or K−1 (P2); activation = checkpoint + map + exceptions | pos_compact_fast, R219-E | −20.1% / −23.9% complete AP; −27.0% / −30.0% Flask; 83×/169× faster than E | 2.5× the control's P95; anchor decode dominates | 1,3,6,7,12,13 |

## Graph (edges = compatible and measured together)

```
source compression (1) ── transactional receipts (14)
        │                        │
        ├── temporal TF events (2) ── agreements: tf only, no positions (phrase gap N31)
        │
        └── positional layer
              ├── independent compact positions (control)
              ├── dedup / runs / blocks (4,6,8)   [storage-only or row-bound]
              ├── shared transform (3) ──┐
              │                          ├── projection (15) ── bounded read (7)
              │                          │        └── failure: document-wide anchor decode
              └── term chains (5) ───────┘
cache policy (12) and physical budgets (13) cut across every positional arm.
```

## Interactions that destroy the benefit

1. **Sharing × document-wide checkpoints** — the storage win and the access loss are the same
   decision. Any read path that needs the whole document state destroys the query benefit
   (measured: E8, 131 ms; P, 1.6 ms; both behind the control).
2. **Term-major exceptions × per-(term,doc) rows** — row overhead (SQLite pages) can exceed the
   payload (R219-H: 5.1 MB from a 1.5 MB mechanism).
3. **Selective coverage × phrase queries** — a partial position set cannot answer a new phrase;
   the fallback restores correctness and removes the latency gain (N33).
4. **TF headers × per-revision blobs** — a per-revision TF vector is a document-wide decode per
   revision; 18× slower than reading positions (N35).
