# Claim ledger: R212–R216

Every claim this programme makes, with the stored evidence that supports or refutes it.
"Supported" means a named measurement in a committed result file; "refuted" means the
measurement contradicts the claim; "not established" means no matched experiment exists.

| # | claim | status | evidence |
|---|---|---|---|
| C1 | Each arm is a real persisted archive whose reported size is the physical database after finalisation | supported | `os.stat` equals `page_count × page_size` for all 20 arm/corpus files; results `arms.<arm>.bytes` |
| C2 | Every arm reconstructs every revision exactly | supported | `verify()` decodes and sha256-checks 685/273 revisions per corpus; fresh-process test repeats it without the corpus |
| C3 | Every arm returns bitwise-identical rankings to an independent oracle | supported | 75 frozen instances × 10 arms × 2 corpora, `parity_all_arms = true` |
| C4 | The joint representation is smaller than the byte-optimal source archive | **refuted** | AP 1,134,592 vs 1,122,304 (+1.1%); Flask 360,448 vs 323,584 (+11.4%) |
| C5 | Eliminating the token tape is a real saving | **refuted as a saving** | the no-index source archive has no tape either; R211's comparison charged one |
| C6 | Signed 1–8-gram correction windows are a viable query index | **refuted** | AP 11.9 MB, 237.8 ms median, 1.25 s P95; activation-with-index 72× / 452× |
| C7 | A full positional archive is necessary for low P95 | **qualified/refuted** | compact positions reach 17.5 ms P95 at 2.68 MB vs 13.1 ms at 19.9 MB; `tf+pos` reaches 27.3 ms at 3.65 MB |
| C8 | Compact TF postings are at least 10% smaller than a feature-matched row-store baseline at a defensible latency | supported | AP 2.08 MB vs 4.06 MB (−48.6%) at 611 µs vs 437 µs; Flask 0.62 MB vs 1.22 MB (−49.0%) at 466 µs vs 232 µs |
| C9 | A 2× P95 improvement is available at a modest (≤50%) storage premium | **refuted** | best ≤+50% point is 1.75× (81.4 → 46.5 ms at +24.8%); 4.7× costs +139% |
| C10 | Bloom filters beat exact sparse membership for rejection | **refuted** | 622,592 B / 8,404 µs (Bloom) vs 540,672 B / 2,367 µs (anchor deltas) on AP |
| C11 | Fragment heads/tails plus interior counts suffice to verify phrases | **refuted** | decided 33.7% / 43.2% of candidate fragments; refuted 3 / 0 |
| C12 | Compositional token reuse avoids almost all retokenization at arbitrary byte fragments | supported | 99.38% / 99.33% of tokens reused; 300 random fragmentations and 200 groupings exact |
| C13 | The R151 total-activation contract holds for every arm | **refuted for F/G/I**, supported for the rest | source-total ≤ 1.5 with 0 violations; activation including index metadata reaches 72× (F) and 2.22× (G/I) |
| C14 | The FTS5 reference is token-equivalent to SQLite unicode61 | **not claimed** | FTS5 runs on normalised text; token-stream equality is verified per revision (`fts_token_mismatches = 0`); unicode61 on unnormalised text is not equivalent |
| C15 | No filter introduces a false negative | supported | `false_negatives = 0` in every mechanism run, on both corpora and on NewsEdits |
| C16 | The improvement survives outside the development corpora | supported on larger AP NewsEdits; other corpora unavailable | 1,367 revisions: same ordering, premiums +36.5% / +58.1% / +108%, parity exact |
| C17 | The result improves on R179/R193 alternatives | **not established** | different corpora, query plans and scoring; no matched re-run |
| C18 | No machine learning was needed | supported | the only selection policy is document frequency (rare-term budget), which is query-independent |

## Claims explicitly not made

* That the tokenizer is Unicode61-equivalent; it is ASCII-only and labelled.
* That latencies are physical cold I/O; the OS page cache was not dropped.
* That version cutoffs are commit timestamps; the corpora have none.
* That the joint/independent/selective representations improve search; they do not.
* That this archive is R151-compatible; only the source-total contract is enforced, and the
  index-inclusive ratio is reported separately.
