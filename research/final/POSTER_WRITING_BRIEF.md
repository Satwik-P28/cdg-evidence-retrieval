# POSTER_WRITING_BRIEF — storage vs decompression under retrieval constraints

The poster's question is not "how small can the archive get" but "what does a retrieval
system lose when the archive gets smaller". This sprint supplies the cleanest version of that
story the programme has.

## Core message

Compression that shares an edit description across terms wins the storage axis and pays on
the access axis, and the payment can be located to one mechanism: a term query for a
document-shared positional representation must decode a document-level anchor, so its cost
scales with the number of active documents rather than with the answer size.

## Numbers (AP unless stated, 696 instances, equal 4 MiB byte budget)

| configuration | complete archive | P95 | note |
|---|---:|---:|---|
| compact positional control (best implementation) | 2,682,880 B | **1,833 µs** | the bar |
| projection, depth 1 | 2,142,208 B (−20.1%) | 4,561 µs | 83× faster than R219-E |
| projection, depth 8 | 2,039,808 B (−23.9%) | 12,064 µs | best storage |
| R219 shared transform | 2,179,072 B | 771,241 µs | dominated |

Tail: projection P99 5,816 µs < control P99 6,127 µs — the one axis where sharing wins.

## Figures to draw (generate from FINAL_RESULTS.json, not by hand)

1. Bytes vs P95 scatter with the Pareto line {control, projection depth 1} and the dominated
   arms labelled.
2. Activation profile: compressed bytes activated per term query, zero cache vs 4 MiB
   (median/P95/max), for P and P2.
3. Stage split: lookup vs decompress for control and projection at 0 and 4 MiB.
4. Cross-corpus bars: storage gain and P95 ratio on AP and Flask.

Axis units: bytes (decimal, labelled B), microseconds, budget in MiB. Every label must name
the budget; the R219 "1.13×" error came from a mixed-budget sentence.

## Honest caption for the headline

"Sharing pays 20–24% of the archive and costs 2.2–2.5× tail latency; the residual cost is the
document-level anchor, not replay."
