# R216 — Generalization, and the promotion decision

## Dataset availability (checked before running)

| Suggested corpus | Availability in this workspace | Decision |
|---|---|---|
| larger AP NewsEdits | `external/newsedits/ap.db` — 12,841 entries, 74,364 versions, 325 MB of sentence text | **run** |
| CPython documentation | absent | not run |
| Django documentation | absent | not run |
| Bitcoin BIPs | absent | not run |
| one unseen revision corpus | unavailable offline | not run |

The AP NewsEdits database is a genuinely larger, disjoint revision history, so it is the
generalization set. The others are recorded as not run rather than silently replaced.

## Frozen configuration

Nothing was retuned. The same tokenizer, checkpoint rule (4), history (4), BM25 constants,
query generator (seed 213), `archive.py`, `mechanisms.py` and scoring function are used.
Subset selection is deterministic and recorded in the result file: entries with 4–8
versions, sorted by `entry_id`, first 250. Result: 250 documents, 1,367 revisions, 5.04 MB
of source text, source archive 2,510,848 bytes, cutoffs 0/4/7, 16 frozen query instances.

## Results

| Configuration | complete bytes | premium | median pass 1 | median pass 2 | P95 | repeat variation | parity | false negatives |
|---|---:|---:|---:|---:|---:|---:|---|---:|
| source only | 2,510,848 | — | 66,689 µs | 65,959 µs | 82,105 µs | −1.1% | true | 0 |
| anchor-relative membership | 3,428,352 | +36.5% | 3,230 µs | 3,287 µs | 94,751 µs | +1.8% | true | 0 |
| compact TF postings | 3,969,024 | +58.1% | **98 µs** | 96 µs | 81,122 µs | −2.2% | true | 0 |
| compact positions | 5,222,400 | +108.0% | 131 µs | 155 µs | **33,789 µs** | +18.2% | true | 0 |

All four configurations reconstruct every revision and match the independent oracle on every
instance, with zero false negatives.

## What generalizes and what does not

* **Parity and conservativeness generalize trivially** — they are enforced by construction
  and by the oracle comparison, and hold on a corpus 2× larger than AP.
* **The frontier ordering generalizes.** Source scan is slowest; compact TF is fastest at the
  median; compact positions own the P95 tail. Premiums are *lower* on this corpus
  (+58.1% for compact TF vs +85.8% on AP), because the summaries amortize better over longer
  documents.
* **The P95 tail does not shrink for TF.** On NewsEdits, compact TF leaves P95 at 81 ms —
  indistinguishable from the source scan — because phrase queries still verify many
  candidates. Positions cut it to 33.8 ms. This strengthens the AP finding: compact TF is a
  median-latency index, not a tail-latency index.
* **Repeated-run variation is small except for compact positions** (+18.2% between two
  passes with only 16 instances). That is a measurement-precision limitation, not a claim of
  instability; it is reported as measured.

## Promotion decision

**Conditionally promote** (as the minimal sufficient index family for the stated query
contract, on the evidence in R213–R216):

1. compact TF postings for median latency at ~+60–90% storage;
2. compact position postings where the P95 tail matters, at ~+108–153% storage;
3. anchor-relative exact membership as the smallest useful pruning structure (~+36–51%);
4. compositional token reuse as a reconstruction technique (99.3% token reuse, tested
   associativity).

**Terminate:**

1. R211's joint, independent and selective representations as *search accelerators*. They
   are storage representations with no query advantage, and on AP the joint record is 1.1%
   *larger* than the byte-optimal source.
2. Signed 1–8-gram correction windows as a query index. Worst measured on every axis
   (11.9 MB, 237.8 ms median, 1.25 s P95, activation-with-index up to 72×).
3. Fragment head/tail tokens as an exact phrase verifier. They decided 33.7% (AP) and 43.2%
   (Flask) of candidate fragments and refuted 3 and 0.

**Do not promote:** the R211 claim that the joint representation is 18.9% smaller than the
baseline. That comparison charged a tape the baseline never needed; against the byte-optimal
source the difference is +1.1% (AP).

**Open, not claimed:** a comparison against the strongest R179/R193 alternatives under
identical corpora, query plans and scoring. No matched re-run was performed, so no claim is
made.

## Gates

| Gate | Status |
|---|---|
| 1 exact reconstruction | pass, every arm, both corpora, every revision |
| 2 ranking parity with independent oracle | pass, all arms, all frozen instances |
| 3 collision-safe phrase corrections | pass (equality-verified table; forced-collision test) |
| 4 no filter false negatives | pass (0 measured in every mechanism run) |
| 5 no target data in the reopened decoder | pass (fresh-process test) |
| 6 all physical storage and metadata charged | pass (`os.stat`, page counts, index files) |
| 7 reconstruction guarantees stated and enforced | pass (`source_total_ratio` ≤ 1.5, 0 violations) |
| 8 measured frontier improvement over strong controls | pass for compact TF/positions; fail for joint/independent/selective |
| 9 survives outside the development subset | pass on larger AP NewsEdits; other corpora not available |
| 10 prior-art contribution identified | pass, but the contribution is measurement and accounting, not a new index structure |

## Correction (R217)

The claim that the 250-entry NewsEdits subset is an "unseen" history is **withdrawn**.
R217 compared content hashes (`experiments/round-217/overlap.py`): the evaluation corpus
shares **2 documents** and **14 revision hashes** with the development corpus (document
Jaccard 0.0054). Deterministic selection by entry id does not establish disjointness, and
the 120/120 document-id coincidence is a label coincidence, not content sharing. The
ranking, parity and premium results above stand as measurements; the generalization claim
does not, until the evaluation set is re-selected by content hash.
