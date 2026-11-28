# Poster: final evidence package

**Status: manuscript-ready.** The poster is an **empirical systems study of four resource
trade-offs**, not a claim that CDG universally improves retrieval-augmented generation. Two
corpora support the positive result, one experiment shows a collapse, one shows a bounded gain, and
one shows the optimised architecture losing to a stronger baseline. All five are on the poster.

Figures: `POSTER_FIGURES/poster-fig{1,2,3}-*.{svg,pdf,png}`. Tables:
`TABLES/poster-tables.tex`. Ledger: `POSTER_METRICS.json`, produced by
`experiments/round-206/poster_metrics.py` (**60 assertions, 0 failures**, each comparing a
recomputed value with the number printed in the round report).

---

## 1. The four panels, in one sentence each

1. **R95 / R98 — capacity.** Under an equal, physically measured persistent-storage budget, a compact
   verified source representation retains more documents and therefore more annotated evidence than a
   complete-source-readable one, on two independent corpora.
2. **R194 — accessibility.** Under a strict decompression budget, aggressive compression grouping
   can make evidence unreachable even while it reduces bytes; whole-paper blocks return nothing for
   986 of 1,005 questions.
3. **R195 — joint optimisation.** Partitioning with an explicit decode penalty recovers the
   matched-schema hit count at 7.56% fewer bytes, at the cost of 47.56% more decoded bytes.
4. **R196 — the stronger baseline.** A compact independent layout beats every grouped layout at both
   6 MiB and 8 MiB. The grouped architecture does not win.

---

## 2. R95: SciFact, storage-bound evidence availability

5,183 sources, 300 dev claims of which **188** have expert-annotated evidence. Full source+index
footprint 14,544,896 B conventional vs 9,224,192 B compact (**36.58% smaller**); both exceed both
budgets, so neither architecture gets a full-corpus exception. Means over fixed seeds 11/37/71; each
policy is selected on internal validation claims (142 with evidence), dev is reported only after
selection.

| budget | retained docs (conv / comp) | R@1 conv | R@1 comp | R@10 conv | R@10 comp | gain |
|---|---:|---:|---:|---:|---:|---:|
| 6 MiB | 2,220 / 3,436 | 110/188 (58.51%) | 123.67/188 (65.78%) | 136/188 (72.34%) | 155/188 (82.45%) | **+10.11 pp** |
| 8 MiB | 2,946.33 / 4,651 | 115/188 (61.17%) | 134/188 (71.28%) | 144.67/188 (76.95%) | 170/188 (90.43%) | **+13.48 pp** |

The mechanism is capacity, not scoring: with an identical 400-document source set, full and compact
indexes produced **300/300 identical top-10 ranked lists** and every retrieved byte was SHA-verified.
Compression does not make BM25 better; it lets more documents stay in the index.

## 3. R98: QASPER, the same direction on long paragraphs

281 development papers, 13,266 paragraphs, 1,005 questions, **888** with exact text evidence. Full
footprint 12,099,584 B conventional vs 9,822,208 B compact (**18.82% smaller**), both above budget.
Means over seeds 11/37/71; two pre-declared source-only policies.

| budget | policy | retained (conv / comp) | conv R@10 | comp R@10 | gain |
|---|---|---:|---:|---:|---:|
| 6 MiB | global hash | 6,809.67 / 8,434.67 | 460.67/888 (51.88%) | 525.33/888 (59.16%) | +7.28 pp |
| 6 MiB | paper-balanced | 6,483.67 / 8,125.67 | 514.67/888 (57.96%) | 576.00/888 (64.87%) | +6.91 pp |
| 8 MiB | global hash | 9,167.33 / 11,337.00 | 554.00/888 (62.39%) | 612.67/888 (68.99%) | +6.61 pp |
| 8 MiB | paper-balanced | 8,798.33 / 11,134.00 | 598.33/888 (67.38%) | 643.67/888 (72.49%) | +5.11 pp |

Paper-balanced admission retrieves more evidence while admitting **fewer** paragraphs. **Negative to
keep on the poster:** at 8 MiB the compact paper-balanced arm is *worse* at Recall@1 than global hash
(220.33 vs 224.33 of 888), so the policy is not uniformly superior.

## 4. R194: the decompression budget can destroy accessibility

QASPER, 13,266 paragraphs, fixed native paper-scoped top-ten candidates, label-free selection.
Context cost = original source bytes; decode cost = raw decompressed block bytes, charged once per
activated block (shared decode). Contract shown: **4,096 context / 8,192 decompressed bytes**;
rank-order selection.

| layout | complete archive | retrieved in top-10 (of 888) | materialized evidence hits (of 888) | empty queries |
|---|---:|---:|---:|---:|
| group 1, Brotli | 10,268,672 | 664 | 594 | 15/1005 |
| group 1, Zstd9 dictionary | 9,478,144 | 664 | **594** | 15/1005 |
| group 4, Zstd9 | 8,474,624 | 664 | 540 | 15/1005 |
| group 8, Zstd9 | 8,454,144 | 664 | **468** | 15/1005 |
| whole paper, Zstd9 | 7,811,072 | 664 | **13** | **986/1005** |

**Two different numbers, never interchangeable.** The top-ten candidate list is fixed and identical
under every layout, so *retrieval* is a constant: 664 of 888 gold paragraphs are in the top ten
(74.77%) for all five layouts. The column that moves is **materialized** evidence: at 4,096/8,192
bytes even the best layout returns 594 of the 664 it retrieved, i.e. 70 questions had the gold
paragraph in reach but no admissible byte plan to return it. The earlier table printed 594/540/468/13
under the single heading "gold hits", which conflated the two; they are separated here.

Grouping to 8 passages buys 10.80% of archive bytes and loses **126 of the 594 materialized** hits
(and 126 of the 664 retrievable ones); 70 hits are lost to the budget before grouping is considered.
Whole-paper blocks buy a further 7.61% and make the corpus effectively unqueryable. At the looser 4,096/32,768
contract group 4 and group 8 recover 594 hits and whole-paper recovers 534 — so the collapse is a
property of the *decode budget*, not of the grouping alone. That is the poster's sharpest point.

## 5. R195: partitioning helps against the matched schema only

Same source, same index metadata schema, same top-10 and caps; eight matched physical arms.
Partitioning: contiguous blocks of ≤16 passages, cap 2,048 or 4,096 raw bytes, oversized singletons
indivisible; DP over 64 × (compressed block bytes + 64) + penalty × (passages − 1) × raw block bytes,
penalty 0 or 4. At 4,096/8,192:

| arm | archive | materialized hits (of 664 retrieved) | decoded bytes | vs matched individual |
|---|---:|---:|---:|---|
| individual (matched schema) | 9,478,144 | 594 | 3,597,544 | — |
| fixed 4 | 8,474,624 | 540 | 6,900,254 | −10.59% bytes, −54 hits |
| greedy 2048 | 8,482,816 | 572 | 6,607,298 | −10.50% bytes, −22 hits |
| DP 2048 | 8,474,624 | 564 | 6,555,487 | −10.59% bytes, −30 hits |
| DP 2048, penalty 4 | 8,769,536 | 594 | 5,308,666 | −7.48% bytes, ±0 hits, +47.56% decode |
| greedy 4096 | 8,331,264 | 499 | 7,162,304 | −12.10% bytes, −95 hits |
| DP 4096 | 8,314,880 | 502 | 7,042,078 | −12.27% bytes, −92 hits |
| DP 4096, penalty 4 | 8,761,344 | 594 | 5,308,542 | **−7.56% bytes, ±0 hits, +47.56% decode** |

All eight arms share the same fixed top-ten list, so every arm here starts from the same 664/888
retrieval ceiling and the column counts only gold evidence actually materialized inside the caps.

This is a *trade*, not a dominance: equal aggregate hits at fewer bytes, paid for in decoded bytes.
Equal aggregate hits also do not mean per-question identity. The stronger compact independent
baseline (R102 schema) was 8,687,616 B on the same dev set and is **not** beaten here — the poster
must not claim a win over it.

## 6. R196: the stronger baseline wins

Six layouts, 6 MiB and 8 MiB physical archive budgets, three context/decode contracts, two seed and
two admission orders (four runs), 888 eligible questions per run. At 4,096/8,192, mean over runs:

| layout | 6 MiB hits | 6 MiB retained | 8 MiB hits | 8 MiB retained |
|---|---:|---:|---:|---:|
| **compact independent** | **514.5** | 9,387.75 | **589.0** | 12,755.25 |
| matched individual | 495.75 | 8,575.5 | 565.25 | 11,629.5 |
| fixed 4 | 478.5 | 9,611.25 | 538.0 | 13,093.75 |
| greedy 2048 | 503.0 | 9,578.5 | 568.0 | 13,080.5 |
| DP 4096 penalty 4 | 512.0 | 9,279.75 | 586.5 | 12,620.0 |
| DP 4096 | 458.0 | 9,777.0 | 502.0 | 13,266.0 |

Paired against the compact baseline over the four runs and two caps (8 comparisons): matched
individual 0 wins / 8 losses; fixed 4 0/8; greedy 2048 0/8; DP 4096 penalty 4 **1 win, 1 tie, 6
losses**, the single win by one question (536 vs 535); DP 4096 0/8.

**Conclusion to print:** joint storage/decode optimisation improves the trade-off against the
matched block schema (panel 3) and still loses to a stronger compact independent baseline (panel 4).
The poster's contribution is the *measurement* of where the decoding constraint binds, not a claim
that the grouped architecture is the best design.

## 7. Metric definitions (use these exact words)

* **Retrieval hit** — a question counts once if at least one human-annotated gold evidence document
  (SciFact) or exact-text gold evidence paragraph within the known paper (QASPER) appears in the fixed
  top-ten candidate list. Denominator: 188 SciFact dev claims with evidence; 888 QASPER dev questions
  with exact text evidence (117 without exact-match evidence are excluded, not treated as negatives).
  This is a property of the retriever and the candidate list, not of the storage layout: on QASPER it
  is 664/888 for every layout in R194, R195 and R196.
* **Materialized evidence hit** — a retrieval hit for which the budget-constrained selector actually
  admitted the gold item, so its bytes are returned to the reader. This is the number that falls to
  594/540/468/13 as blocks get larger, and it is always ≤ the retrieval hit count. Never report one
  under the other's name.
* **Recall@10 / @1** — hits divided by that denominator. Not answer accuracy, not EM/F1, not
  hallucination.
* **Retained documents** — number of source documents (SciFact) or paragraphs (QASPER) that fit the
  physically measured SQLite file budget after `VACUUM`.
* **Context bytes** — original source bytes of the selected passages (section title + newline +
  paragraph).
* **Decoded bytes** — raw bytes inflated, each activated block charged once per query; this is the
  shared-activation cost that grouping trades against storage.
* **Complete archive bytes** — the whole SQLite file plus source sidecar, after `VACUUM` and WAL
  checkpoint; never a payload-only or proxy figure.

## 8. Provenance

| round | branch (commit) | hosted run | committed artefact | status |
|---|---|---|---|---|
| R95 | `research/round-95-dual-binding-byte-budget` (ef5556d) | 44457395997 | `research/rounds/round-95/report.md` | aggregates **transcribed** |
| R98 | `research/round-98-qasper-dual-binding` (8396de8) | 44458788401 | `research/rounds/round-98/report.md` | aggregates **transcribed** |
| R194 | `research/round-194-shared-evidence-budgets` (7e1f022) | 46183348983 | `hosted-qasper.json` | **recomputed** |
| R195 | `research/round-195-bounded-evidence-layout` (ef209a4) | 46183598115 | `hosted-qasper.json` | **recomputed** |
| R196 | `research/round-196-triple-budget` (dd40c3b) | 46183860963 | four `hosted-*.json` | **recomputed** |
| R205 | `research/round-205-human-adaptive` (9b18c8b) | 46192170521 | `research/rounds/round-204/report.md` | transcribed; hosted unverified |

"Transcribed" means no per-query machine-readable file was committed for that round and the Actions
log endpoint returns HTTP 403 without repository admin rights, so the values come from the committed
report that printed them. They are **verified hosted aggregates, not raw per-query results**, and the
poster should not describe them as re-analysable. "Recomputed" means the script re-derives each
number from committed JSON and fails on disagreement.

## 9. What the poster must not say

* That CDG improves RAG across the board. It improves evidence *availability* under a storage budget
  on two corpora, and loses to a stronger layout baseline in the fourth panel.
* That joint optimisation beats the strongest baseline — it does not (1 win, 1 tie, 6 losses).
* That any of this is answer quality: no model is run, no answer is generated or scored.
* That the four R196 runs are independent datasets: they reuse the same 1,005 dev questions.
* That the poster's rounds are part of the paper's contribution: the paper and the poster share the
  archive, not the results. The signed correction-window research must not appear in either.
