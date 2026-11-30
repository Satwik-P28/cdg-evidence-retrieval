# Manuscript improvement brief

The ACMSE submission (`publication/acmse-2027`, `54e9ac1`) is **not to be changed** by this
sprint, and nothing here was derived from it or re-derived for it. This brief lists only
items that a future revision could add **with the evidence that now exists**, ranked by how
much they strengthen the paper relative to what they cost.

## Would strengthen the paper — evidence exists

1. **An equal-budget caveat sentence in the evaluation section.** The R224 audit showed the
   programme's own R219 "1.13×" claim mixed a 4 MiB arm with an unlimited-memory arm; at
   equal memory the shared-transform arm is 26.4× slower than the compact control. If the
   paper reports any timing, it should state the budget and the charge model it used.
   Evidence: `research/rounds/round-224/report.md` §2, `RAW/bench-slices-ap-parts`.
2. **A physical-accounting note.** Reporting complete finalized file sizes (rather than payload
   sums) changes conclusions: SQLite page overhead is ~38% of the `PB` archive, and the
   component ledger is in `slices-ap.json`. One sentence in the storage section, plus the
   pointer to the ledger, makes the numbers reproducible.
3. **A negative-results paragraph** with the corpus-independent ones: exact-content dedup
   (0 duplicates), persisted phrase corrections (R213's volume blow-up), and the projection's
   latency penalty (1.79× P95). This costs three sentences and pre-empts the reviewer's
   "did you try X" list.

## Worth adding only if figures are redrawn

4. **A storage/latency frontier figure** with the four `SL` points plus the control. Data:
   `FINAL_PARETO_FRONTIERS/frontier.json`, columns `complete_bytes`, `p95_us`. It must be
   drawn as a frontier (log-years of bytes vs µs), not as a bar chart, or it will imply a
   single winner where there is none. Not generated in this sprint; nothing was visually
   inspected.
5. **A per-family latency table** (unigram / rare / common / long phrase) — it is the most
   informative single diagnostic in the sprint and it is already tabular.

## Would *weaken* the paper — do not add

6. **Any projection result as a headline.** The projection is 19% smaller and 1.79× slower at
   the tail. Presenting it as a contribution invites the "slower than the control" objection
   (reviewer objection 1) for a benefit the ACMSE contribution does not need.
7. **The resource-contract formulation as a new capability.** Not demonstrated.
8. **Any external comparison language** (PISA, Lucene, EF) — nothing external was executed.
9. **The length-independence result as a theorem.** It is a conditional counting argument with
   one synthetic validation.
10. **Any number from this sprint in the ACMSE tables.** The two evidence sets are independent,
    and mixing them would mean the frozen `FINAL_RESULTS.json` pin no longer describes the
    paper.

## Poster

Nothing new is recommended for the poster. If a "future work" line is wanted, the honest
one-sentence version is: *"A projected positional archive reaches 19% smaller complete
archives at 1.79× the P95 of compact positions; a term-addressable anchor layout was required
to get there."* It is accurate, it is unexciting, and it does not overclaim.
