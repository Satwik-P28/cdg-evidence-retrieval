# R226 — stable-segment occurrence projection

Code: `experiments/round-224/proj.py` (arms `P`, `P2`), tests
`experiments/round-224/tests/test_r224.py` (19 pass), harness
`experiments/round-224/bench_proj.py`.

## Mechanism

Anchor `A` (the checkpoint revision of a document), child `B` (the requested revision).
The alignment of consecutive token streams is monotone equal blocks (difflib opcodes), as
in R219. For term `t` at revision `s`:

```
positions(t, s) = image(map(anchor(s), s), positions(t, anchor(s))) ∪ exceptions(t, s)
```

* `map` is one monotone interval map `(anchor_lo, len, child_lo)` per (doc, revision),
  **shared by every term** and stored once.
* `image` bisects each anchor occurrence into its interval and shifts it; anchor positions
  in no interval are deleted tokens and vanish.
* `exceptions` are child positions that no anchor token projects onto, stored **term-major**
  (one blob per term) and absolute.
* P computes `map` by composing the step maps from the anchor (depth 1 per query).
  P2 stores the step maps themselves and replays them (depth ≤ K−1), with the same
  term-major exceptions. P2 is therefore *exactly* R219-E's stored objects with the
  exceptions re-partitioned; it exists as the depth-bounded control for P.

Composition is exact because each step map is order preserving; the composition is
verified against sequential replay on 200+ adversarial pairs, including a reordering case
where the same fragment appears twice in the child (the second copy is not representable by
a monotone map and is stored as an exception, which is why the contract is exact).

## Results (AP, 696 instances, 1 pass, isolated processes)

| arm | index B | complete B | vs pos_compact complete | 0 cache med / P95 µs | 4 MiB med / P95 / P99 µs |
|---|---:|---:|---:|---:|---:|
| pos_compact_fast (control, fixed loop) | 1,560,576 | 2,682,880 | — | 2,766 / 12,993 | **440 / 1,833 / 6,127** |
| proj-P (k=8) | 1,019,904 | 2,142,208 | **−20.1%** | 121,735 / 401,182 | 1,582 / 4,561 / **5,816** |
| proj-P2 (k=8) | 917,504 | 2,039,808 | **−23.9%** | 136,657 / 463,889 | 3,038 / 12,064 / 17,657 |
| pos-E8 (R219) | 1,056,768 | 2,179,072 | −18.8% | 217,713 / 799,741 | 131,288 / 771,241 |

Parity mismatches 0 and false negatives 0 on every cell. Every arm also passes the
source-truth check and the split-scorer equality check inside the harness.

Cross-corpus (Flask docs, 696 instances, 4 MiB):

| arm | index B | complete B | vs control | med / P95 µs |
|---|---:|---:|---:|---:|
| pos_compact_fast | 495,616 | 819,200 | — | 222.9 / 796.7 |
| proj-P | 274,432 | 598,016 | **−27.0%** | 555.7 / 1,734.1 |

Storage transfer: 27.0% on Flask against 20.1% on AP. Latency ratio: 2.18× on Flask
against 2.49× on AP.

## The three target questions

**Can projection retain most of R219's storage saving?** Yes, and more: P2's complete
archive is 23.9% below the compact control (the 15% target), 41.2% below it in index bytes,
and it is smaller than E8 even though E8 carries a 280,160 B TF header. P (depth 1) gives
up 9 KB of the saving to make the read one-shot.

**Does it reach a 10× reduction in shared-transform decompression time?** Yes, by a wide
margin. E8 at 4 MiB: 131,288 / 771,241 µs. P: 1,582 / 4,561 µs (**83× / 169×**). At zero
cache: 217,713 / 799,741 → 121,735 / 401,182 (1.8× / 2.0×), because with no cache the
projection still decodes one document checkpoint per (term, document).

**Does it beat the compact positional control?** No. At an equal 4 MiB budget the best
compact control is 2.49× faster at the median and 2.49× faster at P95. The frontier crosses
only in the tail: proj-P's P99 (5,816) is *below* the control's P99 (6,127), because the
control's rare expensive phrase queries decode whole term lists while the projection's cost
is flat. That is a real but narrow advantage and it is not dominance.

## Why it still loses

Profiling (`cProfile`, 153 term queries, zero cache):

```
24.10 s total
21.85 s  shared.decode_vector        (18,360 calls = 120 documents x 153 term queries)
 0.36 s  sqlite3 execute             (36,873 calls)
 0.86 s  proj.dec_map
```

The cost is not SQLite and not varint decoding per se: it is that a term's anchor positions
live inside a *document-level* checkpoint vector, so every term query decodes 120 document
states to find the occurrences of one term. The projection removed the replay; it did not
remove the document-wide anchor. The fix is a term-sliced checkpoint directory (a decoded
offset per term inside the checkpoint), which is a storage/format change with its own row
overhead and was not built in this round. Until then the honest statement is:

> sharing the alignment buys 20–24% of the archive and costs 2.2–2.5× P95 against the
> compact control; the remaining cost is document-wide anchor decoding, not replay.
