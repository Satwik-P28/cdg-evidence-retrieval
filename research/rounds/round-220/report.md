# R220 — exact phrase acceleration: bigrams, a frequency header, selective positions, and a planner

All numbers are AP, 696 instances, 4 MiB byte budget, one process per arm, and every arm is
checked against the frozen oracle (`parity_mismatches`, `false_negatives`).

## Bigram adjacency postings

For every adjacent token pair the per-revision count is stored, either independently or as
temporal runs. A two-token phrase is answered exactly from the bigram; a longer phrase uses
its consecutive bigrams as a *filter* and verifies the source, because present bigrams are
necessary but not sufficient.

| index | bytes | bigrams | median | P95 | parity | FN |
|---|---:|---:|---:|---:|---:|---:|
| temporal runs | 3,956,736 | 85,902 | 731 µs | 87,270 µs | 0 | 0 |
| independent | 4,636,672 | 85,902 | 732 µs | 84,676 µs | 0 | 0 |

Temporal coding is **14.7% smaller** than independent postings on identical data — a much
smaller ratio than the 20–56% the TF encodings achieved in R218, because bigram lists are
sparse and short, so there are fewer consecutive-revision runs to collapse.

The 85 µs P95 is not a bigram cost. It is the unigram path: a bigram index cannot answer a
one-token phrase, so the arm verifies all 120 active documents from source. The first
measurement of these arms had 241 parity mismatches and 291 false negatives for exactly this
reason; it is not reported as a result. After the unigram fallback was added, both arms are
exact. This is the honest cost of a bigram-only design and the reason the planner exists.

## Frequency header (`+tf`)

The `+tf` archive stores a per-revision `(term, tf)` vector so a unigram need not decode
positions. Measured on the same 318 unigram queries, both paths exact (636 checks, 0
mismatches):

| path | bytes | median | P95 |
|---|---:|---:|---:|
| header (`tf_header_map`) | 1,773,568 | 22,274 µs | 30,980 µs |
| position list (`positions`) | 1,445,888 | 1,212 µs | 7,388 µs |

**The header is 18× slower and 22.7% larger.** The reason is access shape: the header is
fetched per `(doc, seq)` — 120 point queries per phrase — while a position list is one blob
per term. Co-designing TF with positions therefore helps only if the header is stored
term-major or if the whole revision vector is already being decoded for another reason. In
the layout tested it loses on both axes, and the arm is not used in any claim.

## Query-directed access (blocked positions)

Arm I stores positions in fixed revision blocks and reads only the blocks that contain a
candidate (1,114,112 bytes, 0.7% *below* source):

| | bytes | median | P95 | blocks read |
|---|---:|---:|---:|---:|
| arm I, 4 MiB | 1,114,112 | 1,115 µs | 51,627 µs | counted in `pos-I-c4.json` |

The median is good and the tail is not: a query that must touch many blocks pays a full
block decode each time, and the P95 is 13× the compact positional control's at the same
budget. Query-directed access saves bytes it then spends on block decoding.

## Planner

The planner routes each phrase: unigram → frequency header, two tokens → bigram, longer →
positions, uncovered → source. It records the path taken per phrase.

| | index bytes | premium | median | P95 | parity | FN |
|---|---:|---:|---:|---:|---:|---:|
| planner | 7,503,872 | +668.6% | 583 µs | 30,446 µs | 0 | 0 |

The planner is the fastest exact arm in R219/R220 on the median (583 µs) but it needs 7.5 MB
— all three structures — and its P95 is still 30 ms because long phrases with no bigram
coverage fall back to source. Its value is attribution, not deployment: it shows that the
remaining tail after bigrams is phrase verification on 4–6 token phrases, which no routing
can remove without positions for those phrases' terms.

## Selective positions

Measured in R221's cap frontier, where selection is judged on measured physical bytes. The
short version: conjunctive coverage means a phrase is answered from positions only when
*every* term is selected, and selection fitted on one half of the query set covers 32% of
the other half. See `research/rounds/round-221/report.md`.

## What is promoted

* Temporal bigram coding: 14.7% below independent bigrams, exact, with the unigram
  limitation stated.
* The negative results: the `+tf` header (N35), bigram-only tails (N36), query-directed
  block decode (N37), and the planner's storage cost (N38).
