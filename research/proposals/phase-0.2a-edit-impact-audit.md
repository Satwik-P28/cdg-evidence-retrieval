# Phase 0.2A: exact edit-impact analysis — opportunity and prior-art audit

**Status: REJECT.** No defensible differentiated mechanism survives the audit.
The candidate construction is an elementary multiset identity plus exact n-gram
maintenance under an edit log, which the literature already establishes, applied
to data whose affected-domain structure the repository's own shared-reference
index already computes. Measured on 240 synthetic revision transitions, the
deployable arms reach **5.00–8.72%** headroom against the strongest executable
incumbent on the three families with real revision structure — below the fixed
15% threshold — and on the wholesale-rewrite control, where **66.58%** appears,
the gain is a batch-matching effect that is statistically indistinguishable from
the append-only family, where almost nothing cancels.

Phase 0.2 stays at **AUDIT FURTHER** as a *programme*; this specific hypothesis
is **REJECT**ed. No candidate implementation is proposed, and none was written.

| Gate | Result | One-line evidence |
| --- | --- | --- |
| **G1 Differentiation** | **FAIL** | Every sub-mechanism is published prior art or already in `cdg/temporal.py`; §5 and §3 |
| **G2 Opportunity (≥15%, two families)** | **FAIL** on deployable arms; **BLOCKED** on authentic workloads | 5.00–8.72% on S1–S3; 66.58% only on the N1 rewrite control; §8.2 |
| **G3 Mechanism attribution** | **FAIL** | The query-stage ratio is 4.2–5.2% on *every* family while cancellation volume ranges 0 → 3,604; §8.3 |
| **G4 Correctness** | **PASS** (counts only) | Identity exact on 30,720 phrase-transitions and 0 mismatches; other contracts explicitly not preserved; §5.4 |
| **G5 Practical feasibility** | **FAIL** | Alignment is 92–94% of per-revision cost; break-even needs 1,335–2,234 cached queries per revision; §8.4 |

**Required next action: stop this line.** The negative result is the deliverable.
§11 says what evidence would reopen it, and none of it is another measurement of
this mechanism.

---

## 1. Scope: what this document is, and what was not built

The directive authorized repository inspection, literature investigation,
mathematical analysis, existing-code execution and offline diagnostic scripts. It
forbade implementing a candidate retrieval algorithm, production integration or
certificate infrastructure before external review of the gate.

This audit did exactly that and no more:

- it read the actual implementations named in the directive, not their reports;
- it executed the shipped counting paths (arms A, B, C) as controls;
- it ran a bounded diagnostic screen (240 transitions, 30,720 phrase-transitions)
  in `experiments/edit-impact-audit/`, which enumerates windows and quantifies
  cancellation using brute force and existing exact primitives;
- it did **not** write an edit-impact evaluator, a cache, a certificate, a format,
  a `cdg/` change, or any production path.

Because G1 terminated the audit, the full Phase D campaign the directive describes
— two authentic corpus families, 200 transitions each, all eight arms, the
50-column table — was **not** run. Submitting that infrastructure after a failed
differentiation gate is exactly what §11 of the directive forbids, so the
instrument that exists is the smallest one that can test the identity, test the
equivalence claim, and put a number on the opportunity.

---

## 2. Existing mechanism inventory (Phase A)

### 2.1 The shared-reference index: the incumbent *is* edit-impact analysis

`cdg/temporal.py` already implements the construction this hypothesis proposes,
under a different name. The mapping is direct:

| Proposed element | Existing implementation | What it already does |
| --- | --- | --- |
| one-to-one mapping of equal token regions | `Alignment.from_tokens` → `EqualRegion(ref_start, ref_end, rev_start)` | maximal token-identical runs, asserted token-identical at build time |
| bijection on window starts | `Alignment.rev_to_ref`, `ref_to_rev` | O(log R) region lookup, strictly ordered disjoint regions |
| affected new start domain `A_new(m)` | `SharedIndex.candidate_starts(m)` | *documented as* "starts whose window is not fully inside one equal run" |
| containment test | `SharedIndex.fully_copied` | exact boundary arithmetic, no token reads |
| cancellation of unaffected windows | `count_anchor`'s `copied` loop: `Σ_regions |occ_ref(q) ∩ [a, b−m]|` by bisection | counts the whole unaffected contribution in O(R log O) **without enumerating a single window** |
| exact verification of what is left | `count_anchor` local-postings + copied-boundary anchors, then token-by-token compare | exact; anchor-postings bound the candidate set |
| sharing across queries | `Engine._prepared_endpoints` (per `(shared_digest, m)`, 512-entry cache), `Engine._reference_occurrences` (byte- and entry-bounded LRU with eviction counters) | real, measured amortisation |
| sharing across revisions | `SharedIndex` per revision against a stored reference; `Engine._shared` cache | alignment is computed once at ingest, not per query |
| absolute occurrence sets | `SharedIndex.match_starts` | full start set, not just counts |

Two consequences follow immediately, and they decide the audit.

**The cancellation is already the cheaper form.** A signed window multiset must
enumerate the affected windows of both revisions and hash them. `count_anchor`
never enumerates the *unaffected* windows at all: it sums reference occurrences
inside each region's valid interval with two bisections per region. For a
document of 2,000 tokens with one equal region and a 1-token phrase, the
unaffected contribution is obtained in a handful of operations, whereas the
signed formulation materialises every window of the affected domain. The
measured cost of the two is in §8.

**The affected-domain construction is the same object.** `candidate_starts` and
`audit.affected_old` in the audit instrument are complementary views of the same
interval arithmetic. There is no second structure to invent.

### 2.2 Capability matrix

Measured results are quoted from the committed result files; the numbers are the
ones those files contain, not re-derived.

| # | Mechanism | File · function | Correctness guarantee | Measured result | Limitation | Duplicates the proposal? |
| --- | --- | --- | --- | --- | --- | --- |
| R121 | Exact temporal posting coalescing | `round-121/temporal_postings.py` · `postings()` | full expansion equals native TF maps (`expanded != freqs` raises); persisted postings re-read and compared | 754,641 → **316,448** postings (**−58.07%**); warm median 27.44 µs coalesced vs 29.07 µs per-version, 40.70 µs native history (cutoff 626) | term-only, no positions, no phrases; whole term list decoded | **Yes** — "one record per unchanged run" is the same idea at window granularity |
| R125 | Fragment-relative positional indexing | `round-125/fragment_index.py` · `partitions`, `fragmentize`, `term_positions` | re-tokenisation and coverage audited at build; phrase counts compared with native FTS5 | 2,504 revisions; fragment arms **440–543 µs** vs native history **55.5 µs** (7.9–9.8× slower) | normalized-token fragments, not source bytes; source payload excluded | **Partly** — fragment identification is the affected-domain idea at fragment granularity |
| R126 | Exact internal and boundary-crossing phrase counting | `round-126/boundary_counts.py` · `boundary_data`, `sparse_install`, `window_install`, `counts` | independent crossing decomposition checked against whole-document n-grams; per-phrase crossing attribution asserted | positions **458.7 µs** → sparse join **54.8 µs** (8.4× faster), window CTE 67.8 µs; still 1.75× slower than native **31.3 µs** | phrases of 1–3 tokens only | **Yes** — "count the untouched interior, correct the crossing boundary" *is* signed edit-impact accounting |
| R151 | Integrated source and index quotient | `round-151/joint_archive.py` · `insert_index`, `quotient_rank`, `audit_frames` | full frame catalog audit, ledger prefix chain, receipts replayed | archive bytes and decode ratios per policy; exact counts preserved | cooperating writers only | No |
| R152 | Exact normalized-token sequence equivalence | `round-152/token_equivalence.py` | token-stream equality asserted at build | revision arm **144.4 MB / 947 µs** vs raw **79.3 MB / 558 µs** — worse on both axes | index-only | No |
| R154 | Context-qualified fragment multiplicity | `round-154/fragment_index.py` · `build` (`uses(fid,cid,m)`), `rank` (`SUM(q.tf*u.m)`) | ordered core spans checked at ingestion; exact counts vs native | cdc64 **96.4 MB / 773 µs** vs raw **79.3 MB / 537 µs**; fixed32 187.7 MB / 1,050 µs | phrase length ≤ 8; index-only | **Yes** — a multiplicity table over substrings *is* the signed multiset, minus the sign |
| R155 | Compact fragment mappings + split boundary bridges | `round-155/compact_fragments.py` · `compact`, `pack`/`unpack`, `bridge_build` | every packed list unpacked and compared; crossing counts owned by one fragment | halo64 **73.67 MB / 831.6 µs** vs raw **77.46 MB / 378.4 µs** = **−4.89% bytes, 2.20× latency**; bridge128 76.77 MB / 801.5 µs | finalized index only; not transactional | **Yes** — boundary bridges are the "affected windows" enumerated and priced, and they lost |

**The decisive row is R126.** The repository has already built the exact
decomposition the candidate proposes — count the interior, correct the boundary —
and it made queries 8.4× faster than the positional baseline while still losing
to native history by 1.75×. R155 then charged the boundary bridges properly and
found a 4.89% storage saving for a 2.20× latency cost on the full AP cohort.
Those are the two measurements that most directly bear on this hypothesis, and
both are negative.

### 2.3 Material unresolved bottleneck

The audit measured one, and it is not the one the hypothesis targets: **alignment
construction dominates**. `Alignment.from_tokens` (difflib) costs 24.3–35.1 ms per
2,000-token revision, while the entire query stage costs 0.095–2.5 ms for 128
phrases. That is 92–94% of per-revision cost at the declared query volume.
Anything that reduces counting cost by 20× buys at most 6–9% of the total. A
mechanism that instead made *alignment* cheaper, or reused it across a chain of
revisions rather than against a single stored reference, would attack the real
bottleneck — but that is a different hypothesis and it is not this one.

---

## 3. Literature overlap matrix (Phase B)

Primary sources only; where a paper does not establish a claim, that is said.

| Prior art | What it actually establishes | Same information? | Stronger/weaker input model | Multi-pattern? | Reuses across revisions? | Compressed? | Exact counts? | Could the candidate be composed from it? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Augsten, Böhlen, Dyreson**, *An Incrementally Maintainable Index for Approximate Lookups in Hierarchical Data*, VLDB 2006 ([PDF](https://www.vldb.org/conf/2006/p247-augsten.pdf)) | Index is an explicit **bag (multiset) of label tuples**. Eq. 11–12 define invariant and new/old pq-grams; **Lemma 2** states `I_n = I_0 ⊎ λ(Δ⁺_n) ∖ λ(Δ⁻_n)`; **Theorem 1** makes detlas additive over an edit log; abstract: "we prove the correctness of the incremental maintenance for sequences of edit operations" | **Yes — this is the identity, with a proof** | edit log over versions (same shape) | n/a: all pq-grams, i.e. all windows | **yes**, explicitly over a version history | no | **yes**, exact bag counts per version | **The candidate is this, specialised from trees to a token string** |
| **Gupta, Mumick, Subrahmanian**, *Maintaining views incrementally*, SIGMOD 1993 ([DOI](https://doi.org/10.1145/170035.170066)) | counting algorithm tracking derivation counts; "optimal … computes exactly those view tuples that are inserted or deleted"; stores counts, not derivations; handles duplicates | same *algebra* (signed multiplicity with zero-deletion) | relational tuples | yes (query set) | yes | no | yes (COUNT) | yes — signed multiplicity is standard |
| **DBSP** (Budiu et al., PVLDB 2023, [DOI](https://doi.org/10.14778/3587136.3587137)) / differential dataflow (CIDR 2013) | **Z-sets**: finite functions `A → Z`; COUNT = sum of weights; a group structure makes any query incrementally computable | same algebra, with axioms | abstract collections | yes | yes, over a partial order of versions | no | yes | yes — the representation is textbook |
| **Amir, Landau, Lewenstein, Sokol**, *Dynamic Text and Static Pattern Matching*, TALG 2007 ([DOI](https://doi.org/10.1145/1240233.1240242)) | after a **substitution**, "deletes all prior occurrences of the pattern that no longer match, and reports all new occurrences … in O(log log m)"; explicitly not proportional to the number of occurrences | the *delta of the occurrence set* | single text, **single** pattern, substitutions only | **no** | yes, per edit | no | **reports a set, never a count** | partially |
| **Aho & Corasick** 1975 ([DOI](https://doi.org/10.1145/360825.360855)) | single pass over text, all keywords, time proportional to total keyword length | batch matching of many patterns | static | **yes** | no | no | occurrence set | yes — this is exactly control F |
| Dynamic **dictionary** matching (Amir et al., JCSS 1994; I&C 1995; Hendrian et al., TCS 2019) | maintains the **automaton** under pattern insert/delete; failure and output functions repaired in `O(u_f + u_o)` | **no** — the *dictionary* is dynamic, the text is rescanned | pattern set dynamic | yes | no | no | reports `occ` | no |
| **Pissis**, *Text Indexing and Pattern Matching with Ephemeral Edits*, [arXiv:2508.05124](https://arxiv.org/abs/2508.05124) | edits are immediately **reverted**; reports all `Occ` in `O(log log n + Occ)`; replaces the `km` term by `k` | reuses work between an edit and its undo, not across distinct revisions | single text, single pattern | no | **no** persistent history | no | reporting only | no |
| **Navarro & Pacheco**, *Counting on General Run-Length Grammars*, CPM 2025 ([DOI](https://doi.org/10.4230/LIPIcs.CPM.2025.3)), **Theorem 12** | index of size `O(g_rl)` counting occurrences of `P` in `O(m log n + m log^{2+ε} g_rl)` | exact counts over compressed text | **static** text | one query at a time | no | **yes** | **yes, exact** | no (edits absent) |
| **Blanco et al.**, *Caching Search Engine Results over Incremental Indices*, SIGIR 2010 ([DOI](https://doi.org/10.1145/1835449.1835466)) | synopsis-based **invalidation predictors**; "can lower the number of query re-evaluations by as much as 30% vs a TTL baseline" | no — predictive invalidation of cached answers | incremental index | yes | yes | no | **no**, explicitly approximate | no |
| **Build Systems à la Carte**, ICFP 2018 ([DOI](https://doi.org/10.1145/3236774)) §4.2.3–4.2.4 | constructive/deep constructive traces; **early cutoff** = do not propagate a recomputed value equal to the stored one | general framework for reuse + cutoff | abstract key/value | n/a | yes | no | n/a | only as vocabulary |
| **He & Suel**, SIGIR 2012 ([DOI](https://doi.org/10.1145/2348283.2348319)) | versioned **positional index layout**; optimal substring partitioning for positional index size (follow-on to CIKM'09 compact versioned indexing) | no: storage-level **fragment reuse**, not a computational delta | all versions indexed together | yes (query terms) | yes, at storage level | yes | **not claimed** — top-k/layout paper | yes for storage, no for counting |
| q-gram differential maintenance | Augsten (above) is the strongest **exact** source; string-domain maintenance is **approximate/bounded-error** (Hadjieleftheriou et al., SIGMOD 2009, [DOI](https://doi.org/10.1145/1559845.1559891)) | yes for trees; not exactly for strings | — | — | yes | no | trees yes, strings no | yes |
| rsync (TR-CS-96-05) / LBFS (SOSP 2001) | rolling weak+strong checksums; content-defined boundaries so an insertion "only affects surrounding chunk(s)" | reuse of **bytes/values**, never counts | file sync | n/a | yes | no | n/a | no — different object |

### 3.1 Verdict of the literature pass

Every constituent of "signed edit-window equivalence" is published:

1. **generate the ±(m−1) affected windows from an edit** — rsync/LBFS rolling
   signatures; textually the same ±(m−1) argument used by R126;
2. **aggregate them as a signed multiset and cancel** — Augsten Lemma 2 (with
   proof), DRed's counting algorithm, DBSP Z-sets;
3. **maintain exact per-version multiplicity vectors over an edit log** —
   Augsten Theorem 1, in the exact form the hypothesis needs (differences
   additive over the log);
4. **reuse cached answers with cutoff** — Build Systems à la Carte;
5. **batch the surviving patterns** — Aho–Corasick.

The only cell the literature does not fill is *exact string-domain window-count
maintenance across a persistent revision history with shared work across many
cached pattern queries*, and the two nearest neighbours bracket it: He & Suel do
the storage-level version reuse, Hadjieleftheriou et al. do the update
propagation for n-gram lists (approximately). A conjunction is not a new
algorithm, and the directive is explicit: a straightforward composition may be
useful engineering, but must not be presented as novel.

**Early termination gate: the candidate reduces to established exact incremental
matching plus existing CDG fragment-multiplicity maintenance. REJECT.**

---

## 4. The candidate hypothesis, stated precisely

For the record, and to make the rejection falsifiable rather than rhetorical.

Let `T_old`, `T_new` be normalized token sequences, `q` a phrase of length `m`, and
`C(T, q) = |{ s : T[s..s+m) = q }|` the count of all overlapping occurrences.

A **valid alignment** is a set of disjoint, strictly increasing pairs of
token-identical intervals mapping reference `[a, b)` to revision `[a+d, b+d)`.

`A_x(m)` is the set of starts in `T_x` whose length-`m` window is **not**
contained in one aligned interval.

The claim under test is the identity
`C(T_new, q) − C(T_old, q) = matches(q, A_new(m)) − matches(q, A_old(m))`,
plus the hypothesis that the right-hand side, represented as a signed multiset
`D_m(w) = mult_new(w) − mult_old(w)`, can be built and shared across queries more
cheaply than the strongest exact incumbent computes `C(T_new, q)` directly.

---

## 5. Mathematical derivation (Phase C)

### 5.1 The identity, and exactly what it requires

Write `U_x(m)` for the complementary *unaffected* starts. Then
`C(T_x, q) = matches(q, A_x(m)) + matches(q, U_x(m))`, so the identity holds iff

```
matches(q, U_new(m)) = matches(q, U_old(m))   for every phrase q of length m.
```

**Proposition.** If the alignment consists of disjoint token-identical intervals,
then for every `m` the map `σ_m` sending a reference start `p` with
`a ≤ p ≤ b − m` to the revision start `a + d + (p − a)` is a bijection between
`U_old(m)` and `U_new(m)` that preserves the complete length-`m` window.

*Proof.* Each unaffected start belongs to at least one interval with
`b − a ≥ m`; assign the containing interval (unique, because intervals are
disjoint). Within a pair, the translation is injective and its image is exactly
the set of revision starts in `[a+d, b+d−m]`, all of which are unaffected.
Token-identity of the interval gives `T_new[σ_m(p) + j] = T_old[p + j]` for
`0 ≤ j < m`. Disjointness makes the union of these images a bijection. ∎

Two facts matter for implementation, and both are already encoded in
`cdg/temporal.py`:

- intervals shorter than `m` contribute **no** unaffected start (they can hold no
  complete window), so they must not be used to cancel anything;
- equality of *windows* is what cancels, not equality of positions: after an
  earlier insertion the same phrase sits at a different index but cancels
  correctly, because both sides are unaffected *with respect to their own
  alignment*.

### 5.2 The multiset form, and why it is not the contribution

`D_m(w) = mult_new(w) − mult_old(w)` over affected windows, and
`delta_count(q) = D_m(q)` is immediate from the proposition. It is also immediate
from Augsten's Lemma 2 in its tree form. As the directive states, this elementary
identity is not itself novel; the audit's question is whether *constructing,
representing or evaluating* the signed change is substantially cheaper than the
incumbent. §8 answers with a number.

### 5.3 Counterexamples the audit checks

The audit's fixtures (`test_opportunity_audit.py`, 27 tests) include each required
shape: no-op revision, insertion, deletion, equal- and different-length
replacement, repeated tokens with overlaps, multiple disjoint edits, adjacent
edits with overlapping domains, a phrase crossing several boundaries, a phrase
that disappears and reappears elsewhere with an unchanged count, whole-document
replacement, empty documents, missing vocabulary terms, document deletion and
recreation via generations, and deliberately corrupted metadata.

Two of them are *negative* controls for the identity itself:

- **dropping unaffected windows without the bijection.** For
  `T_old = 1 2 3 4 5 6`, `T_new = 1 2 3 4 5 6 9`, `q = (1,2,3)`, subtracting every
  reference occurrence instead of only the affected ones reports `−1`, while the
  true delta is `0`. The bijection condition is not decoration; without it the
  identity is false.
- **short intervals.** For `T_old = 1 2 3`, `T_new = 1 9 2 3`, the 1-token aligned
  interval must not cancel a 2-token window; the fixture asserts that start 0 is
  affected and start 1 is not.

### 5.4 The correctness limitation, measured

Equal counts do **not** establish equal occurrence locations, spans, revision
identities or receipts. The audit measures how often this matters rather than
asserting it: across 30,720 phrase-transitions, **4,860 phrases had an unchanged
count but different occurrence start lists** (0 in append-only, 18 in localised,
4,654 in shift, 188 in rewrite). In the shift family, 62% of unchanged-count
phrases moved. On that family, a "counts are unchanged, so the cached evidence is
still valid" rule would have returned stale byte spans for four and a half
thousand phrase occurrences.

Consequently this audit claims **nothing** about `find_matches` outputs, absolute
token positions, byte coordinates, source spans, revision-bound receipts, or BM25
scores. `EvidenceContracts` in the test suite demonstrates the failure directly:
two revisions where `alpha beta alpha` occurs once each at different byte offsets,
equal counts, unequal spans.

---

## 6. Baseline eligibility (Phase D, controls A–H)

| Arm | Eligible? | Status in this audit |
| --- | --- | --- |
| **A** independent full recomputation | incumbent | **executed**; brute-force scan, never the cheapest arm |
| **B** CDG positional count execution | incumbent | **executed** through `Engine.count_phrase(strategy="positional")`; 192 checks per family, 0 mismatches |
| **C** CDG shared-reference count with normal caches | incumbent | **executed** through `Engine.count_phrase(strategy="shared")` and `SharedIndex.count`; this is the denominator |
| **D** prepared-reference and endpoint reuse | incumbent, inseparable | **not separately timeable**: `_prepared_endpoints` is internal to `strategy="shared"` and its product is unused by the copied-interval loop in `count_anchor`. Charged inside C. No engine modification was made to expose it — that would be a production change, which is out of scope. |
| **E** ordinary edit-local exact incremental counting | comparator | **executed**; verify the affected old and new windows per phrase, add the signed difference to a retained count |
| **F** batch exact matching over affected windows | comparator | **executed**; one exact window-multiplicity table per phrase length, then lookups |
| **G** existing fragment multiplicities / boundary context (R154/R155) | comparator | **not executable here**: needs the external SQLite FTS5 extension from `scripts/build_fts_extension.sh` and the AP/Clark verse corpora, neither of which is present. Its smallest faithful implementation is a `cdg`-native fragment multiplicity table with owned/boundary-crossing counts — a real change to the engine, so it is *proposed for later approval*, not improvised. Its published measurements (§2.2) already show it losing. |
| **H** gold-informed opportunity oracle | **ceiling only** | **computed**, labelled hypothetical; never a denominator and never called a speedup |

Arm A is never the denominator: C is cheaper than A on all four families
(35.1 vs 113.7 ms, 37.6 vs 109.4, 37.5 vs 113.6, 80.4 vs 94.0).

---

## 7. Cost-accounting contract

Declared before the run in `protocol.json`.

**Primary unit:** measured microseconds for one revision transition in one process
on one machine, `REPEATS = 3`, median of per-arm totals.

**Charged, disjointly:**

| Arm | What is charged |
| --- | --- |
| A | the full brute-force scan of the new revision for all 128 phrases |
| C | reference occurrence-list construction *plus* `SharedIndex.count` for all 128 phrases (C recomputes `candidate_starts` per phrase, as the shipped code does) |
| E | affected-domain construction once per phrase length, plus per-phrase verification of both revisions' affected windows |
| F | affected-domain construction **plus** window-table construction **plus** lookups |
| all | the same `Alignment`, and the same measured alignment time |

**Not charged to any arm, and why that is stated as a limitation:** compression
and decompression of the source, storage of the alignment, query dispatch, and the
retention of the previous generation's 128 counts (which E and F consume for free
and which materially favours them). The incumbent's `_query_cache` is cleared by
`commit_generation`, so cross-generation answer reuse is *not* credited to C; that
asymmetry also favours the candidate.

**Secondary unit:** modelled work units (`protocol.json` defines token
comparison = 1, window hash of length m = m, bisection = ⌈log₂(O+1)⌉, dictionary
lookup = 1). **No exchange rate between units and microseconds is declared**, no
scalar combines them, and the comparison is reported as a Pareto pair.

**Hypothetical work:** arm H is rescaled onto microseconds by
`F_us × (H_units / F_units)`. That is an extrapolation from the measured batch
arm, it omits the cost of *finding* which windows cancel (the very work F pays),
and it is labelled an estimate everywhere it appears.

---

## 8. Measurements

240 transitions (60 per family), 30,720 phrase-transitions, 768 engine checks,
**0 mismatches** between every arm and the independent oracle. Raw rows:
`measurements.csv` (240 rows, 36 columns). Full aggregates: `results.json`.

### 8.1 Workload

Synthetic only, seeded (`--seed 2026`), 2,000-token documents over an 80-token
Zipf vocabulary, 128 phrases fixed before any edit was observed (common unigrams,
sampled windows, and deliberately absent tuples), lengths 1/2/4/8, the same
128-query collection re-issued at every generation.

| Family | Edit process | Mean changed tokens | Mean equal regions | Role |
| --- | --- | ---: | ---: | --- |
| S1 append-only | append 8–16 tokens | 12.5 | 1.0 | favourable |
| S2 localised | replace 1–3 spans of 2–6 tokens | 7.8 | 3.2 | realistic |
| S3 shift | insert 6 tokens near position 40 | 6.0 | 2.0 | position-shifting |
| S4 rewrite | replace middle 60% | 2,232.7 | 46.0 | **negative control N1** |

### 8.2 Headroom against the strongest incumbent (full per-revision cost)

| Family | Alignment | Incumbent (C) | Arm E | Arm F | H (ceiling, est.) | **H_E** | **H_F** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S1 append-only | 33,146 µs | 35,140 µs | 33,384 | 33,241 | — | **5.00%** | **5.40%** |
| S2 localised | 34,183 | 37,603 | 34,612 | 34,326 | — | **7.96%** | **8.72%** |
| S3 shift | 35,105 | 37,461 | 35,341 | 35,229 | — | **5.66%** | **5.96%** |
| S4 rewrite (N1) | 24,325 | 80,351 | 48,058 | 26,852 | — | **40.19%** | **66.58%** |

Threshold is 15% on **at least two** families. Only the negative control clears it,
and it clears it precisely where nothing cancels.

### 8.3 The attribution test: the query stage is flat across edit shapes

The full-cost ratio is dominated by alignment, so the informative comparison strips
it (alignment is charged identically to all arms and cancels).

| Family | Incumbent query | E query | F query | H estimate | **F / incumbent** | H / incumbent | Cancellation volume (uncancelled windows, mean) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S1 append-only | 1,994 µs | 238 | 95 | 60 | **4.8%** | 3.0% | 49.9 |
| S2 localised | 3,420 | 429 | 142 | 49 | **4.2%** | 1.4% | 51.7 |
| S3 shift | 2,355 | 235 | 123 | 60 | **5.2%** | 2.6% | 35.0 |
| S4 rewrite (N1) | 56,026 | 23,733 | 2,527 | 589 | **4.5%** | 1.1% | 3,604.0 |

This is the audit's central negative result.

**If signed edit-impact cancellation produced the gain, the ratio would move with
cancellation. It does not.** Cancellation volume varies by **72×** (50 → 3,604
uncancelled window-multiplicities) and equal-region count varies 46× (1 → 46),
while `F / incumbent` stays inside a 4.2–5.2% band. What produces the ratio is that
**one window enumeration serves 128 queries** — i.e. control F, ordinary batch
matching over the affected domain, which G1 names as a disqualifier.

The same conclusion follows from the ordering inside each row: **F beats E on all
four families.** F differs from E only by replacing per-phrase verification with a
shared window table, so the marginal gain over *ordinary edit-local incremental
counting* is itself a batching effect. And the marginal gain attributable to
cancellation specifically — `(F − H) / incumbent`, the most generous possible
credit for perfect cancellation — is **1.8%, 2.7%, 2.7%, 3.5%** of query cost.

### 8.4 Why the full cost stays low: alignment is the bottleneck

Alignment is 92–94% of per-revision cost at 128 cached queries:

```
S1: 33,146 / 35,140 = 94.3%     S2: 34,183 / 37,603 = 90.9%
S3: 35,105 / 37,461 = 93.7%     S4: 24,325 / 80,351 = 30.3%
```

Break-even — the query volume at which the query-stage saving repays alignment —
is **2,234** cached queries per revision (S1), **1,335** (S2), **2,013** (S3), and
**58** (S4, where the incumbent is expensive because almost nothing cancels). For
comparison, the Phase 0.1 pilots served 191 queries over 60 QASPER articles
(~3.2 per article). A mechanism that needs four figures of cached queries per
revision before it repays its own alignment is not a plausible path to
end-to-end improvement on the workloads this repository actually has.

---

## 9. Negative findings

1. **The mechanism is not differentiated.** It is the elementary multiset
   identity (conceded by the directive) composed with exact n-gram count-vector
   maintenance under an edit log (Augsten Lemma 2, Theorem 1), signed delta
   representation (DRed 1993; DBSP Z-sets), and batch matching (Aho–Corasick).
2. **The repository already implements it.** `Alignment` + `candidate_starts` +
   `count_anchor`'s copied-interval sum + `_prepared_endpoints` +
   `_reference_occurrences` are the same four sub-mechanisms, and the copied
   term is computed *without enumerating windows*, which is strictly stronger
   than the signed-window form.
3. **The deployable opportunity is 5.00–8.72%**, below the fixed 15% threshold, on
   the three families that have revision structure.
4. **The one family above threshold is the negative control.** S4 (66.58%) is
   where nothing cancels; the gain there cannot come from edit-impact analysis by
   construction.
5. **Attribution fails quantitatively.** The query-stage ratio is flat at 4.2–5.2%
   while cancellation varies 72×; F dominates E on every family; perfect
   cancellation is worth 1.8–3.5% of query cost on top of batch matching.
6. **Alignment dominates**, so even a perfect counting improvement is capped at
   6–9% of per-revision cost at 128 queries.
7. **R126 already ran the same idea and lost**: 8.4× faster than the positional
   baseline, still 1.75× slower than native history, with phrases limited to three
   tokens.
8. **R155 already paid for the affected windows**: −4.89% storage for 2.20× median
   latency on the full AP cohort.
9. **Counts are not evidence**: 4,860 of 30,720 phrase-transitions kept their count
   while moving their occurrence positions. Any reuse rule keyed on count equality
   would have returned stale spans at scale.
10. **Authentic workloads are unavailable**, so even a favourable synthetic number
    could not have satisfied the realistic-workload criterion. Reported as
    BLOCKED, not as a pass.

---

## 10. Gate disposition

**G1 — Differentiation: FAIL.** The closest external prior art is Augsten,
Böhlen and Dyreson (VLDB 2006), whose Lemma 2 is this identity with a correctness
proof and whose Theorem 1 is the additivity over an edit log the hypothesis needs;
the closest CDG mechanism is the shared-reference index, whose `candidate_starts`
is the affected domain and whose `count_anchor` copied-interval sum is the
cancellation. Every element is either published or already shipped. Per the
directive's early-termination gate, this is REJECT regardless of estimated savings.

**G2 — Quantitative opportunity: FAIL on deployable arms; BLOCKED on authentic
data.** 5.00–8.72% against the strongest correctness-equivalent incumbent on
three families; 40.19%/66.58% on the N1 rewrite control only. Even the optimistic
oracle does not rescue it as a *deployable* claim: H's 99%+ figure rests on
knowing which windows cancel without paying to find out, which is the work F
performs. Two authentic families were required and none is present; that half of G2
is BLOCKED, and it cannot be repaired without a corpus that this environment does
not contain.

**G3 — Mechanism attribution: FAIL.** §8.3. The measured gain survives the removal
of cancellation entirely (S4) and is flat while cancellation varies 72×; it is
batch matching, which G1 excludes.

**G4 — Correctness: PASS for the count contract only.** The identity is exact under
the stated bijection condition (proposition in §5.1; 40,000+ exhaustive small
comparisons, 1,200 seeded random ones, 30,720 transition-level comparisons, 0
mismatches, 768 shipped-engine checks, 0 mismatches). Zero observed mismatches is
evidence of consistency, not proof of universal correctness. The contracts that are
*not* preserved are named in §5.4 and measured: occurrence locations move for
4,860 phrase-transitions whose counts did not change.

**G5 — Practical feasibility: FAIL.** Alignment dominates (92–94%); break-even is
1,335–2,234 cached queries per revision; the arms that would deploy are pure-Python
prototypes and every comparable structure in this repository (R125, R126, R152,
R154, R155) measured *slower* than native despite smaller indexes.

**Disposition: REJECT.** No request for implementation approval is made.

---

## 11. What would change this verdict

Not another measurement of this mechanism. The three things that could reopen the
line are different hypotheses, and none is authorized here:

1. **Attack alignment, not counting.** Alignment is 92–94% of per-revision cost.
   A mechanism that reuses alignment across a *chain* of revisions instead of
   re-aligning each against one stored reference would attack the measured
   bottleneck. This is a different claim and would need its own protocol; the
   audit's numbers are the motivation, not evidence for it.
2. **A comparison at realistic query volume.** If a deployment genuinely issues
   thousands of cached queries per revision, the query-stage ratio (4.2–5.2% of
   incumbent, for F) becomes the relevant one. Even then the attribution problem
   stands: F is batch matching, and E — ordinary edit-local incremental counting —
   already captures most of it.
3. **A genuinely new contract.** The one place CDG has no answer is reusing
   *evidence* (spans, positions, receipts) across revisions after a count-preserving
   move. 4,860 measured phrase-transitions show that gap is real. It is a
   different research question, it is not a counting mechanism, and the Phase 0.2A
   output contract explicitly excludes it.

Recommendation to the programme: keep Phase 0.2 at **AUDIT FURTHER**, record this
hypothesis as **REJECT**ed with its evidence, and do not build Phase 0.2B for it.

---

## 12. Limitations

- **Synthetic only.** No authentic chronological corpus is present. Every number is
  a property of these four synthetic families and cannot be read as a corpus claim.
- **Query volume is a declared assumption.** 128 cached phrases per revision is far
  below the break-even point; the audit reports that dependence explicitly rather
  than choosing a volume that flatters either arm.
- **The incumbent is charged alignment; the candidate retains counts for free.**
  Both asymmetries favour the candidate and are declared.
- **Arm D was not separable** without modifying the engine, and arm G was not
  executable without the external FTS5 extension and corpora. Both are named
  missing controls, not silently excluded baselines.
- **Python microbenchmarks.** All arms run in CPython in one process. The engine
  arms include SQLite-free in-memory structures for C; the shipped engine's own
  query times are 42–51 µs per phrase per revision at the same sizes, consistent
  with the audit's C figures once occurrence retrieval is included. No claim is
  made about native or device-level cost.
- **Zero mismatches is not proof.** It is a consistency result on the tested
  distributions.

---

## 13. Provenance, commands and resource use

| Item | Value |
| --- | --- |
| Base commit | `001a7cc577141f4548b269cb29bc110dcf5e7398` |
| Base tree | `c3f16190519a0f031ee42e2261f0ba52d3db4a0c` |
| Protocol | `experiments/edit-impact-audit/protocol.json`, SHA-256 `fc17014a600c39987bdcf6bea78a8ba17ea2a7bca36d51979e5e2c98d2484c93` |
| Measurements | `measurements.csv`, SHA-256 `efa24ff2ddd0506969313a65e97d373f25b87b0a3aac6c75bbff22a7e69bb126` (240 rows) |
| Full commands | `experiments/edit-impact-audit/reproduction.md` |

| Command | Result |
| --- | --- |
| `python -m unittest discover -s . -p 'test_*.py'` (audit dir) | **38 tests OK** (27 fixture/correctness, 11 audit-corruption) |
| `opportunity_audit.py --families S1_append_only,S2_localised` | exit 0, 60 transitions each, 192 engine checks each, 104 s |
| `opportunity_audit.py --families S3_shift,S4_rewrite` | exit 0, 60 transitions each, 192 engine checks each, 107 s |
| `opportunity_audit.py --merge …` | exit 0, 240 rows, deterministic columns reproduced |
| `audit_results.py .` | exit 0, **0 violations** |

Resource use: one CPU, single process, ~4 minutes of compute, no network, no paid
service, no dataset download, no new dependency, no new storage beyond the 240-row
CSV. Phase 0.1 artifacts and the archive branch were not touched; no `cdg/` file
was modified; no production semantics changed.
