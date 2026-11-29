# Claim ledger: R217–R218

| # | claim | status | evidence |
|---|---|---|---|
| C1 | Every budget point is a measured finalized archive no larger than its cap | supported | `budget.py` bisection; AP admitted 53,248 / 106,496 / 217,088 / 446,464 / 667,648 / 909,312 for caps 5/10/20/40/60/100% |
| C2 | Below the minimum non-empty index size the budget is infeasible | supported | floor 36,864 B; Flask caps 5% (16,179) and 10% (32,358) reported infeasible |
| C3 | A separate index database costs exactly one extra database floor | supported | AP separate_complete 2,031,616 vs integrated 2,002,944, saving 28,672 |
| C4 | A bounded cross-query decoded-revision cache is the strongest small-scale control | supported | AP 43,658 → 3,274 µs median, 72,487 → 5,399 µs P95, zero index bytes |
| C5 | Temporal sharing reduces posting storage beyond independent posting compression | supported | AP: events −56.2%, adaptive −54.0%, checkpoints −50.0%, runs −19.5%, shared −45.1% |
| C6 | Temporal sharing improves median lookup latency | supported | adaptive 565 µs vs compact TF 996 µs (AP), at +38.0% vs +85.8% premium |
| C7 | Temporal sharing reduces the phrase-verification tail | **refuted** | all TF-only arms ≈ 40 ms P95 (AP) / 13 ms (Flask); only positions reduce it (11–12 ms at +139–225%) |
| C8 | Target A: 2× lower P95 than the optimized scan at ≤50% premium | **refuted** | optimized scan P95 5,399 µs; nothing at ≤50% premium is within 2× |
| C9 | Target B: 15% smaller than the feature-matched positional control | **not established** | temporal arms carry no positions; that is R219 |
| C10 | The R216 evaluation corpus is disjoint from development | **refuted** | 2 shared documents, 14 shared revision hashes, document Jaccard 0.0054 |
| C11 | Native FTS5 ranking is token-compatible with the contract | supported for unigrams only | top-10 agreement 1.0 on both corpora; SQLite's idf differs, so it is not a parity arm |
| C12 | The temporal encodings are causally appendable | supported | `causal_prefix_check` on all six arms: 0 differences from a 9-revision build |
| C13 | Every temporal arm preserves exact rankings | supported | 696 instances × 6 arms × 2 corpora, parity true, false negatives 0 |
| C14 | The adaptive arm is at least as small as the best single encoding | **refuted** | 425,984 B vs 405,504 B for the event log; the per-document choice used payload bytes, not physical bytes (N28) |

## Claims explicitly not made

* That any Python posting codec beats a native implementation; no native control was run.
* That any structure here beats the cached source scan on P95; none does.
* That temporal sharing helps on histories with many revisions per document; these corpora
  average 5.7 and 6.8 revisions per document, and the event arm's replay cost grows with
  history length.
* That R216's numbers generalize; the evaluation set is not disjoint.
