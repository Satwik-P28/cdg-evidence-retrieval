# Correction revision — PR #163

The independent review returned: negative-result verdict **ACCEPT WITH CORRECTIONS**,
campaign continuation decision **KILL**, arithmetic soundness **No**. It named eight blocking
corrections. This file records each one, where it is fixed, and what was deliberately not
touched.

## What this revision did and did not do

Done: corrected the derived arithmetic, repaired the size proof, disclosed the timing and
counter asymmetries, qualified originality, and rewrote the conclusions, gate statuses and
permitted wording with the corrected numbers.

Not done, by instruction: the benchmark was **not** rerun, no compiled implementation was
added, the corpus was not changed, no threshold was changed, no arm was added or removed, the
branch stays open, and nothing is merged. `measurements.csv` is byte-for-byte unchanged.

## Correction map

| # | reviewer's finding | fixed in | what the fix says |
|---|---|---|---|
| B1 | the 128-fold query-batch multiplication (`benchmark.py:274-282, 335`) | `benchmark.py:274-286` (batch is a batch, not a query), `benchmark.py:356-360` (`w128_s = alignment + build + one batch`), `benchmark.py:384-391` (`w_of`), `benchmark.py:418-421` (pooling uses `w_of`); recomputation in `corrected_analysis.py:79-95`; result in `corrected-analysis.json` key `erroneous_derived_column` | `query_median_s` is one 128-phrase batch; the frozen run multiplied it by 128 again, charging 16,384 queries to a 128-query budget. Corrected pooled speedup vs the selected control E2 is 0.511x, median 0.389x, and the selected control changes from E to E2 |
| B2 | asymmetric verification and serialization timing (`benchmark.py:298-317`; `sbc.py:278, 339-340`) | `sbc.py:278-282` (F re-verifies the alignment inside its timed build and no other arm does), `sbc.py:351-357` (F builds and serializes inside its timed constructor), `benchmark.py:298-310` (the two families are charged different alignment work); disclosure in `decision.md:121-162` | No claim of matched construction cost. Both asymmetries work against F and neither is quantified. The synthetic and committed pools are not comparable on the alignment component |
| B3 | the self-contained serialization claim (`protocol.json:133`; `baselines.py:97-105, 169-178, 220-229, 368-379, 496-510`) | `protocol.json:134` (dependencies and reload requirements classified), `sbc.py:371-382` (encode docstring), `baselines.py:24-45` (module metric conventions) | The encodings are not self-contained. No encoder stores the pair's token vocabulary, so all of them need the same vocabulary map. A needs both token sequences, B needs the reference and alignment, C needs the source sequence, and D/E/E2/F need only the vocabulary map |
| B4 | the interval-length proof (`correctness-proof.md:74-86`; `algorithm.md:102-126`) | `correctness-proof.md:74-107` (repaired Lemma 5), `algorithm.md:102-148` (separate size from time) | Interior affected intervals have length at least `L-1`, not `L`. The bound `S <= 3A + 4(L-1)` survives, with `p_mid <= A/(L-1)` and `<=` instead of `<`. It bounds representation size only; total construction is `Theta(V + sum ell_i + q log q * L + S)` |
| B5 | materialized-symbol accounting (`protocol.json:131`; `sbc.py:280-340`; `baselines.py:414-478`) | `protocol.json:132` (metric is arm-specific), `sbc.py:323-336` (what the counter excludes), `baselines.py:24-45` and `baselines.py:416-421` (E2 counts compared plus copied symbols) | 83.0% is correct for the recorded counters and is not an 83.0% reduction in all construction work. No claim about total work is made anywhere |
| B6 | exhaustive comparison total, wall-clock labelling, missing logs (`decision.md:40-52, 58-60`; `benchmark.py:498, 530`; `README.md:47-48`) | `decision.md:54-96` (1,950,750 distinct tests, 5,852,250 API calls, the difference stated), `decision.md:100-110` and `benchmark.py:567-570, 580` (wall-clock, not CPU), `protocol.json:40`, `README.md:74-78` (logs are not in the branch: `.gitignore` line 17 excludes `*.log`) | The total counts API calls over repeated inputs, not independent tests (corrected again under C1: 3 x 1,950,750 = 5,852,250). 2,004.3 s is the original author-reported execution record, and the committed `results.json` has no elapsed-time field (corrected again under C3). `exhaustive.log` and `bench.log` were never committed |
| B7 | conclusions, gate statuses, permitted wording (`decision.md:118-144, 161-179`; `claim-ledger.md:14-20, 49-58`; `README.md:24-31`) | `decision.md:1-21` (three statuses), `decision.md:121-247` (corrected tables and gate table), `decision.md:284-302` (the only permitted wording), `claim-ledger.md:12-60`, `README.md:23-48` | G1 provisional, G2 supported by proof and recorded tests, G3 repaired, G4 FAIL, G5 narrower metric, G6 FAIL, G7 supported with qualification, G8 INCOMPLETE. Arm A is disclosed as the fastest arm on both families |
| B8 | originality treated as proven (`prior-art.md`; `algorithm.md:128-142`) | `prior-art.md:116-148` (provisional verdict and its limits), `algorithm.md:149-170` (provisional originality), `decision.md:35-53` | Absence of an identical published contract is not proof of algorithmic novelty. Every component is prior art; only the combination over the restricted signed support is asserted, and provisionally |

## Corrected numbers

From `corrected-analysis.json`, reading the unchanged CSV whose SHA-256 is
`19ae74c7eb3e41e26c38beae4695a5c7064530ec996b9484a8c05d1c9022ae83`:

| quantity | frozen (wrong) | corrected |
|---|---:|---:|
| pooled `W(128)`, SBC (F) | 22.60 s | 19.48 s |
| pooled `W(128)`, radix trie (E2) | 14.90 s | 9.95 s |
| pooled `W(128)`, plain trie (E) | 14.35 s | 12.45 s |
| pooled `W(128)`, direct counting (A) | 369.18 s | 3.44 s |
| selected control under the frozen rule | E | E2 |
| F vs selected control, pooled | 0.635x | **0.511x** |
| F vs selected control, median per instance | 0.50x | **0.389x** |
| F vs E2, committed reports family | 1.196x | **1.074x** |
| F vs E2, serialized bytes, pooled | +16.8% larger | +16.8% larger (unchanged) |
| F vs E2, recorded symbol counter | -83.0% | -83.0% (unchanged, qualified) |

The byte, symbol and exactness figures do not depend on the corrected column and did not
change. Only the time-derived figures changed, and they changed against the proposed arm.
The corrected arithmetic also moves arm A, which stores nothing, to the smallest `W(128)` of
all seven arms — a fact the frozen analysis hid and this revision discloses.

## Evidence and supersession

- `measurements.csv`: unchanged. The digest is checked by `corrected_analysis.py`, which
  refuses to run on a modified file.
- `results.json`: unchanged. `corrected-analysis.json` key `supersedes` lists which of its
  derived keys are superseded and which are still valid.
- The erroneous derived column and the reason it is wrong are recorded in
  `corrected-analysis.json` under `erroneous_derived_column`, and the per-arm inflation
  factors are under `recorded_inflation_by_arm`.

## Second review: C1–C5

The re-review of head `ca60d68` accepted the negative result, kept the campaign kill, verified
the primary performance arithmetic independently from all 3,444 CSV rows, and left five
corrections. B1, B2, B3, B5 and B8 are closed; B4 and B7 are partial; B6 was still open.

| # | finding | fixed in | what the fix says |
|---|---|---|---|
| C1 | the exhaustive comparison total | `decision.md:61`, `:67-75`, `:256`, `:290-291`; `protocol.json:40`, `:170`; `README.md:85`, `:101-103`; `claim-ledger.md:16`; the B6 row above | 3 x 1,950,750 = 5,852,250, not 5,851,250. The count is arithmetic over three author-reported test assertions; the reviewer did not re-execute the tests, so it is not an independently executed count |
| C2 | the construction complexity expression | `algorithm.md:136-158` | The sort cost is `O(q log q * ell_max)`, not `O(q log q * L)`, because a surviving block can hold more than `L` tokens. Serialization inside the timed constructor, including transition sorting, is added as a component. The total is a sum of components, not one `Theta` |
| C3 | the `cpu_seconds` field | `decision.md:100-110`; `README.md:68`; `claim-ledger.md:38`; the B6 row above; `corrected_analysis.py` and `corrected-analysis.json` `supersedes` | The committed `results.json` has no elapsed-time field. 2,004.3 s is the original author-reported execution record. The only supported statement is that the reported elapsed time was below two hours; the CPU budget is not claimed as independently verified |
| C4 | "E2 is the selected control at every slice" | `decision.md:193-200` | E2 is the globally selected control, held fixed for the slice comparisons. At `L=4` arm E is faster (1.323619 s against 1.905582 s), so SBC is 0.325x against E2 and 0.226x against the fastest eligible structural control in that slice |
| C5 | the PR #163 description | PR body, not the tree | Replaced with the corrected negative-result summary, the corrected head identity and an explicit supersession notice |

Nothing else changed: no benchmark rerun, no new data, no gate change, no measurement change,
no algorithm change, and `measurements.csv` is still byte-for-byte the frozen file.
