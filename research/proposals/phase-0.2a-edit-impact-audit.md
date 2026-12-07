# Phase 0.2A: exact edit-impact analysis — opportunity and prior-art audit

**Status: REJECT.** No defensible differentiated mechanism emerges from the audit.
The candidate construction is an elementary multiset identity plus exact n-gram
maintenance under an edit log — established in the literature — applied to data
whose affected-domain structure the repository's own shared-reference index
already computes. Measured on 240 synthetic revision transitions, the measured
arms reach **5.00–8.72%** synthetic diagnostic headroom against the strongest
executable incumbent on the three families with real revision structure, below the
fixed 15% threshold.
The only family above threshold is the wholesale-rewrite control (66.58%), whose
gain is a batching effect and not edit-impact cancellation.

Phase 0.2 stays at **AUDIT FURTHER** as a *programme*; this specific hypothesis is
**REJECT**ed. No candidate implementation is proposed, and none was written.

| Gate | Result | One-line evidence |
| --- | --- | --- |
| **G1 Differentiation** | **FAIL** | No mechanism distinct from established multiset update algebra, exact local-pattern maintenance, or the shipped affected-domain construction has been identified; §3, §2 | 
| **G2 Opportunity (≥15%, two families)** | **BLOCKED** | 5.00–8.72% on S1–S3 and 66.58% on the N1 rewrite control are synthetic diagnostics; no authentic family exists here, so the gate is not satisfied and not passed; §8.2 |
| **G3 Mechanism attribution** | **FAIL to establish an advantage beyond F** | No differentiated mechanism remains once control F — straightforward batched frequency-table maintenance — is taken seriously; §8.3 |
| **G4 Correctness** | **PASS** (E/F counts only) | Identity exact on 30,720 phrase-transitions, 0 mismatches; other contracts explicitly not preserved; §5.4 |
| **G5 Practical feasibility** | **NOT DEMONSTRATED** under the measured accounting | Build cost is 30.27–94.32% of per-revision cost; break-even extrapolates to 1,335–2,234 cached queries per revision; §8.4 |

**Required next action: stop this line.** The negative result is the deliverable.
§11 says what evidence would reopen it, and none of it is another measurement of
this mechanism.

> **Corrections applied after independent review of head `ad7f219`.** The first
> version of this report computed the signed multiset difference with
> `Counter.__sub__`, which discards zero and negative multiplicities. Residual
> multiplicities and the gold ceiling were wrong for 180 of 240 rows, one
> attribution argument rested on those figures, the primary timed arm was
> described as the strongest shipped incumbent when it is a narrower diagnostic,
> and one citation named the wrong third author. Those are corrected here; §13
> records exactly which columns were regenerated and which timings were left
> untouched. **The disposition is unchanged**, and G1 does not depend on the
> corrected numbers.
>
> **Second review (head `b9c2384`)** accepted that repair and found one remaining
> interpretation problem: `F − H` mixes a factor-of-two difference between the two
> work models with cancellation itself, so it cannot be read as the value of
> perfect cancellation. §8.3 now separates the two using a matched hypothetical
> no-cancellation reference `H0`, and the old `F − H` figures are retained only as
> a *composite modelled difference*. The separation makes the hypothesis look
> worse, not better.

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

### 2.1 The shared-reference index and edit-impact analysis

`cdg/temporal.py` already implements most of what this hypothesis proposes, under
different names. The mapping is direct:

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

Two consequences matter, and the first version of this report overstated the
second.

**The cancellation arithmetic is already available in a cheaper form.** A signed
window multiset must enumerate the affected windows of both revisions and hash
them. `count_anchor` never enumerates the *unaffected* windows at all: it sums
reference occurrences inside each region's valid interval with two bisections per
region.

**But this is arithmetic equivalence, not an implementation of the hypothesis.**
What the engine does *not* do is construct one signed change representation and
apply it across every registered query; its reference and endpoint caches are
related to that operation but not the same operation. The defensible statement is
that the affected-domain construction is the same object and the cancellation is
already exact and cheap — not that the complete candidate algorithm is already
shipped. Withdrawing the stronger claim does not rescue the hypothesis: it removes
one argument for novelty without supplying any argument for it.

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

The audit measured one, and it is not the one the hypothesis targets: **shared-index
build dominates**. `SharedIndex.build` costs 24.3–35.1 ms per 2,000-token revision,
while the entire query stage costs 0.095–2.5 ms for 128 phrases. That is
**30.27–94.32%** of per-revision cost at the declared query volume (the four
family figures are in §8.4). Anything that reduces counting cost by 20× buys at
most 6–9% of the total on the structured families.

This is a *build* cost, not an isolated alignment cost. `SharedIndex.build` calls
`Alignment.from_tokens`, materialises the covered bitmap, extracts local positions
and runs the token-identity assertion loop, so the share above attributes nothing
precisely to difflib. Conversely, arm A in this audit is charged the same build
time even though brute-force recomputation needs no alignment at all — an
asymmetry that *understates* A and therefore understates the candidate's failure.
A mechanism that made alignment itself cheaper, or reused it across a chain of
revisions rather than against a single stored reference, would attack the real
bottleneck — but that is a different hypothesis and it is not this one.

---

## 3. Literature overlap matrix (Phase B)

Primary sources only; where a paper does not establish a claim, that is said.

| Prior art | What it actually establishes | Same information? | Stronger/weaker input model | Multi-pattern? | Reuses across revisions? | Compressed? | Exact counts? | Could the candidate be composed from it? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Augsten, Böhlen, Gamper**, *An Incrementally Maintainable Index for Approximate Lookups in Hierarchical Data*, VLDB 2006 ([PDF](https://www.vldb.org/conf/2006/p247-augsten.pdf)) | Index is an explicit **bag (multiset) of label tuples** maintained under a log of tree edit operations. **Lemma 2**: the updated index is obtained from the old one by removing the obsolete pattern tuples and inserting the new ones, `I_n = I_0 ⊎ λ(Δ⁺_n) ∖ λ(Δ⁻_n)`. **Theorem 1**: the new affected pq-grams can be computed on the resulting tree `T_n` together with the log of *inverse* edits, `Δ⁺_n = ⋃_{k≤n} δ(T_n, ē_k)`, without reconstructing every intermediate tree | **the multiset update algebra, with a correctness proof** | edit log over versions (same shape) | n/a: all pq-grams, i.e. all windows | **yes**, explicitly over a version history | no | **yes**, exact bag counts per version | The count-update algebra transfers directly; the pq-gram pattern family and the approximate-lookup objective do not |
| **Gupta, Mumick, Subrahmanian**, *Maintaining views incrementally*, SIGMOD 1993 ([DOI](https://doi.org/10.1145/170035.170066)) | counting algorithm tracking derivation counts; "optimal … computes exactly those view tuples that are inserted or deleted"; stores counts, not derivations; handles duplicates | same *algebra* (signed multiplicity with zero-deletion) | relational tuples | yes (query set) | yes | no | yes (COUNT) | yes — signed multiplicity is standard |
| **DBSP** (Budiu et al., PVLDB 2023, [DOI](https://doi.org/10.14778/3587136.3587137)) / differential dataflow (CIDR 2013) | **Z-sets**: finite functions `A → Z`; COUNT = sum of weights; a group structure makes any query incrementally computable | same algebra, with axioms | abstract collections | yes | yes, over a partial order of versions | no | yes | yes — the representation is textbook |
| **Amir, Landau, Lewenstein, Sokol**, *Dynamic Text and Static Pattern Matching*, TALG 2007 ([DOI](https://doi.org/10.1145/1240233.1240242)) | after a **substitution**, "deletes all prior occurrences of the pattern that no longer match, and reports all new occurrences … in O(log log m)"; explicitly not proportional to the number of occurrences | the *delta of the occurrence set* | single text, **single** pattern, substitutions only | **no** | yes, per edit | no | **reports a set, never a count** | partially |
| **Aho & Corasick** 1975 ([DOI](https://doi.org/10.1145/360825.360855)) | one pass over the text, all keywords, by a pattern-matching **automaton** | batch matching of many patterns | static | **yes** | no | no | occurrence set | shares only the *objective* of batch matching with arm F; F builds no automaton |
| Dynamic **dictionary** matching (Amir et al., JCSS 1994; I&C 1995; Hendrian et al., TCS 2019) | maintains the **automaton** under pattern insert/delete; failure and output functions repaired in `O(u_f + u_o)` | **no** — the *dictionary* is dynamic, the text is rescanned | pattern set dynamic | yes | no | no | reports `occ` | no |
| **Pissis**, *Text Indexing and Pattern Matching with Ephemeral Edits*, [arXiv:2508.05124](https://arxiv.org/abs/2508.05124) | edits are immediately **reverted**; reports all `Occ` in `O(log log n + Occ)`; replaces the `km` term by `k` | reuses work between an edit and its undo, not across distinct revisions | single text, single pattern | no | **no** persistent history | no | reporting only | no |
| **Navarro & Pacheco**, *Counting on General Run-Length Grammars*, CPM 2025 ([DOI](https://doi.org/10.4230/LIPIcs.CPM.2025.3)), **Theorem 12** | index of size `O(g_rl)` counting occurrences of `P` in `O(m log n + m log^{2+ε} g_rl)` | exact counts over compressed text | **static** text | one query at a time | no | **yes** | **yes, exact** | no (edits absent) |
| **Blanco et al.**, *Caching Search Engine Results over Incremental Indices*, SIGIR 2010 ([DOI](https://doi.org/10.1145/1835449.1835466)) | synopsis-based **invalidation predictors**; "can lower the number of query re-evaluations by as much as 30% vs a TTL baseline" | no — predictive invalidation of cached answers | incremental index | yes | yes | no | **no**, explicitly approximate | no |
| **Build Systems à la Carte**, ICFP 2018 ([DOI](https://doi.org/10.1145/3236774)) §4.2.3–4.2.4 | constructive/deep constructive traces; **early cutoff** = do not propagate a recomputed value equal to the stored one | general framework for reuse + cutoff | abstract key/value | n/a | yes | no | n/a | only as vocabulary |
| **He & Suel**, SIGIR 2012 ([DOI](https://doi.org/10.1145/2348283.2348319)) | versioned **positional index layout**; optimal substring partitioning for positional index size (follow-on to CIKM'09 compact versioned indexing) | no: storage-level **fragment reuse**, not a computational delta | all versions indexed together | yes (query terms) | yes, at storage level | yes | **not claimed** — top-k/layout paper | yes for storage, no for counting |
| q-gram differential maintenance | Augsten (above) is the strongest **exact** source; string-domain maintenance is **approximate/bounded-error** (Hadjieleftheriou et al., SIGMOD 2009, [DOI](https://doi.org/10.1145/1559845.1559891)) | yes for trees; not exactly for strings | — | — | yes | no | trees yes, strings no | yes |
| rsync (TR-CS-96-05) / LBFS (SOSP 2001) | rolling weak+strong checksums; content-defined boundaries so an insertion "only affects surrounding chunk(s)" | reuse of **bytes/values**, never counts | file sync | n/a | yes | no | n/a | no — different object |

### 3.1 Verdict of the literature pass

Four distinct layers must be kept apart, because the first two are established and
the last is not:

1. **Established multiset update algebra.** Signed multiplicities, zero-deletion,
   additive deltas over a log: DRed (1993), DBSP Z-sets, and Augsten's Lemma 2, which
   states exactly the remove-and-insert maintenance with a proof. This layer is not
   a contribution claim in any form.
2. **Exact local-pattern maintenance.** Augsten's Theorem 1 shows the new affected
   pq-grams can be computed from the resulting tree plus the inverse edit log rather
   than by rebuilding; R126 does the string analogue for phrase counting across a
   boundary. This is also established, in the local-pattern setting.
3. **CDG's existing affected-domain construction.** `Alignment` + `candidate_starts`
   + `count_anchor`'s copied-interval sum. Already shipped, and its cancellation is
   cheaper than window enumeration (§2.1).
4. **The unestablished layer.** A compressed-domain batch evaluation of the signed
   change that is cheaper than straightforward batched frequency maintenance over the
   same affected windows (control F). **No such mechanism has been identified.**

The conclusion that follows is precise and limited: a routine composition of layers
1–3 is what this hypothesis specifies, and no differentiated mechanism at layer 4
was found. It is **not** a claim that every conceivable compressed edit-impact
algorithm is already published, and it is **not** a proof that no future variant
could be novel.

**Early termination gate: no differentiated mechanism identified above the
existing composition. REJECT**, independently of any estimated saving.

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
incumbent. §8 answers with a number, and §8.3 explains why that number cannot
carry the attribution.

### 5.3 Counterexamples the audit checks

The audit's fixtures (`test_opportunity_audit.py`) include each required shape:
no-op revision, insertion, deletion, equal- and different-length replacement,
repeated tokens with overlaps, multiple disjoint edits, adjacent edits with
overlapping domains, a phrase crossing several boundaries, a phrase that
disappears and reappears elsewhere with an unchanged count, whole-document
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
| **C** CDG shared-reference count | incumbent candidate | **executed**, but the timed arm is `SharedIndex.count` — the *measured in-memory shared-count diagnostic*, not the complete `Engine._count_revision` / `count_anchor` path (§8.2) |
| **D** prepared-reference and endpoint reuse | incumbent, inseparable | **not separately timeable**: `_prepared_endpoints` is internal to `strategy="shared"` and its product is unused by the copied-interval loop in `count_anchor`. Charged inside C. No engine modification was made to expose it — that would be a production change, out of scope |
| **E** ordinary edit-local exact incremental counting | comparator | **executed**; verify the affected old and new windows per phrase, add the signed difference to a retained count |
| **F** batch exact counting over affected windows | comparator | **executed**; one exact window-multiplicity table per phrase length, then lookups by subtraction |
| **G** existing fragment multiplicities / boundary context (R154/R155) | comparator | **not executable here**: needs the external SQLite FTS5 extension from `scripts/build_fts_extension.sh` and the AP/Clark verse corpora, neither of which is present. Its smallest faithful implementation is a `cdg`-native fragment multiplicity table with owned/boundary-crossing counts — a real engine change, so it is *proposed for later approval*, not improvised. Its published measurements (§2.2) already show it losing |
| **H** gold-informed opportunity oracle | **ceiling only** | **computed**, labelled hypothetical; never a denominator and never called a speedup |

Arm A is never the denominator: C is cheaper than A on all four families
(35.1 vs 113.7 ms, 37.6 vs 109.4, 37.5 vs 113.6, 80.4 vs 94.0).

---

## 7. Cost-accounting contract

Declared in `protocol.json`.

**Primary unit:** measured microseconds for one revision transition in one process
on one machine, `REPEATS = 3`, median of per-arm totals.

**Charged, disjointly:**

| Arm | What is charged |
| --- | --- |
| A | the full brute-force scan of the new revision for all 128 phrases |
| C | reference occurrence-list construction *plus* `SharedIndex.count` for all 128 phrases (C recomputes `candidate_starts` per phrase, as that call does) |
| E | affected-domain construction once per phrase length, plus per-phrase verification of both revisions' affected windows |
| F | affected-domain construction **plus** window-table construction **plus** lookups |
| all | the same `Alignment`, and the same measured build time |

**Not charged to any arm, and why that is stated as a limitation:** compression
and decompression of the source, storage of the alignment, query dispatch, and the
retention of the previous generation's 128 counts (which E and F consume for free
and which materially favours them). Full recomputation does not inherently need an
alignment at all, yet arm A is charged one. `SharedIndex.build` is charged to every
arm as though it were isolated alignment cost, which it is not. The incumbent's
`_query_cache` is cleared by `commit_generation`, so cross-generation answer reuse
is *not* credited to C; that asymmetry also favours the candidate.

**Secondary unit:** modelled work units (`protocol.json` defines token
comparison = 1, window hash of length m = m, bisection = ⌈log₂(O+1)⌉, dictionary
lookup = 1). **No exchange rate between units and microseconds is declared**, no
scalar combines them, and the comparison is reported as a Pareto pair.

**Hypothetical work:** arm H is rescaled onto microseconds by
`F_query_us × (H_units / F_units)`, where H charges only the residual
(uncancelled) signed multiplicity, window by window, at length `m`. It is an
extrapolation from the measured batch arm, it omits the cost of *finding* which
windows cancel — the very work F pays — and it is labelled an estimate everywhere
it appears. It is a hypothetical work bound, never a latency measurement, and
`F − H` is **not** a causal decomposition of cancellation.

---

## 8. Measurements

240 transitions (60 per family), 30,720 phrase-transitions, 768 engine checks,
**0 mismatches** between every arm and the independent oracle. Raw rows:
`measurements.csv` (240 rows, 40 columns). Full aggregates: `results.json`.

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

### 8.2 Headroom against the measured incumbent (full per-revision cost)

The denominator is the measured in-memory shared-count diagnostic (`SharedIndex.count`
plus occurrence-list construction), charged the same build time as every other arm.

| Family | Build | Incumbent (C) | Arm E | Arm F | **H_E** | **H_F** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| S1 append-only | 33,146 µs | 35,140 µs | 33,384 | 33,241 | **5.00%** | **5.40%** |
| S2 localised | 34,183 | 37,603 | 34,612 | 34,326 | **7.96%** | **8.72%** |
| S3 shift | 35,105 | 37,461 | 35,341 | 35,229 | **5.66%** | **5.96%** |
| S4 rewrite (N1) | 24,325 | 80,351 | 48,058 | 26,852 | **40.19%** | **66.58%** |

Threshold is 15% on **at least two** families. Only the rewrite control clears it.
These are synthetic diagnostics against one timed diagnostic arm; they are not a
production-engine speedup and they cannot satisfy G2 without authentic families.

### 8.3 The attribution test: no differentiated mechanism beyond F

The full-cost ratio is dominated by build cost, so the informative comparison
strips it (the same build time is charged to every arm and cancels).

| Family | Incumbent query | E query | F query | H estimate | **F / incumbent** | H / incumbent | Residual multiplicity (mean) | Cancelled pairs (mean) | Cancelled share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S1 append-only | 1,994 µs | 238 | 95 | 60 | **4.78%** | 3.01% | 49.93 | 0.00 | 0.00% |
| S2 localised | 3,420 | 429 | 142 | 80 | **4.16%** | 2.34% | 103.10 | 0.40 | 0.57% |
| S3 shift | 2,355 | 235 | 123 | 75 | **5.23%** | 3.18% | 45.90 | 0.05 | 0.22% |
| S4 rewrite (N1) | 56,026 | 23,733 | 2,527 | 1,174 | **4.51%** | 2.10% | 7,208.00 | 1,139.23 | 24.02% |

*Residual multiplicity* is `Σ_w |new_w − old_w|`, the uncancelled absolute signed
mass; *cancelled pairs* is `Σ_w min(new_w, old_w)`; the two are related exactly by
`residual = affected_new + affected_old − 2 · cancelled`, which every row satisfies
and the audit enforces. These are two different quantities and the first version of
this report used residual mass while calling it cancellation volume.

The observation is descriptive only: **`F / incumbent` sits in a 4.16–5.23% band
across four workloads whose cancellation behaviour differs sharply**, from zero
paired windows in the append-only family to 1,139 pairs per transition — about
24% of combined affected multiplicity — in the rewrite control. Similar ratios do
not establish causation: numerator and denominator can both scale with workload
size, and no statistical test of indistinguishability was performed or is claimed.

**The reason to reject the mechanism is stronger than the flat ratio.** Look at
what F actually does: it enumerates the affected windows, aggregates exact
multiplicities per length, shares that aggregation across all 128 registered
queries, and subtracts old from new. That is the proposed signed-window
computation in its straightforward executable form — ordinary batched n-gram
frequency-table maintenance shared across a query set. F constructs no automaton
and is not an Aho–Corasick implementation; it shares only the objective of batch
matching. Nothing differentiated remains above it, and the hypothesis does not
specify what the additional differentiated treatment would be.

**F beats E on all four families**, so the marginal gain over *ordinary edit-local
incremental counting* is itself the batching effect.

#### 8.3.1 Cancellation is not `F − H`

The two work models are not on the same scale:

```
W_F  = 2 · Σ_m m·A_m + Q          (each affected window paid once per side)
W_H  =     Σ_m m·(A_m − 2·K_m) + Q
W_H0 =     Σ_m m·A_m + Q          (matched reference, computed as (W_F + Q)/2)

W_F − W_H  = Σ_m m·A_m   +  2·Σ_m m·K_m
             ^^^^^^^^^     ^^^^^^^^^^^
             accounting    cancellation
             difference
```

So `F − H` conflates a factor-of-two accounting difference with the cancellation
term, and on the append-only family — where **no** window cancels — it is
entirely accounting. The cancellation-specific quantity is `W_H0 − W_H`:

| Family | H0 units | H units | Cancellation-specific units | Cancellation-specific, % of incumbent query cost |
| --- | ---: | ---: | ---: | ---: |
| S1 append-only | 315.25 | 315.25 | 0.00 | 0.000000% |
| S2 localised | 631.55 | 630.62 | 0.93 | 0.002995% |
| S3 shift | 358.00 | 357.53 | 0.47 | 0.004020% |
| S4 rewrite (N1) | 36,107.57 | 33,478.13 | 2,629.43 | 0.163713% |

Both columns are **modelled work units under the declared hypothetical
conversion**, not measured latency and not a proven upper bound; the percentage
column applies the same conversion as H and divides by the measured query-stage
incumbent. Perfect cancellation, evaluated that way, is worth **at most 0.164%**
of query cost, and on the two families with real revision structure **0.003–0.004%**.

For continuity, the composite `F − H` figures remain **1.77%, 1.82%, 2.05%,
2.41%** of query cost. They are reported as a *composite modelled difference* and
must not be read as the mechanism-specific value of cancellation.

The rewrite control is **not** a zero-cancellation workload: 24% of its affected
multiplicity cancels, and it carries the largest modelled cancellation term
(2,629 of 36,108 units). Its E/F headroom is also by far the largest. These
measurements do not identify which of those facts drives which, and no causal
attribution between them is made here.

### 8.4 Why the full cost stays low: build cost is the bottleneck

Shared-index build is 30.27–94.32% of per-revision cost at 128 cached queries:

```
S1: 33,146 / 35,140 = 94.32%     S2: 34,183 / 37,603 = 90.91%
S3: 35,105 / 37,461 = 93.71%     S4: 24,325 / 80,351 = 30.27%
```

As §2.3 states, that build includes alignment, the covered bitmap, local-position
extraction and the token-identity assertion, so it is not an isolated alignment
measurement.

Break-even — the query volume at which the query-stage saving repays the build
cost — extrapolates linearly to **2,234** cached queries per revision (S1),
**1,335** (S2), **2,013** (S3), and **58** (S4, where the incumbent is expensive
because its occurrence lists are long). This is a **conditional linear
extrapolation from the recorded numbers under the measured accounting**, not an
observed deployment threshold. If alignment were already maintained at ingestion,
the treatment would not have to repay it at all, and the break-even figure would
not apply.

For comparison, the Phase 0.1 pilots served 191 queries over 60 QASPER articles
(~3.2 per article).

---

## 9. Negative findings

1. **No differentiated mechanism was identified.** The hypothesis as specified is a
   routine composition of established multiset update algebra (Augsten Lemma 2,
   DRed, DBSP), exact local-pattern maintenance (Augsten Theorem 1, R126), and the
   shipped affected-domain construction — not a new algorithm.
2. **The repository already supplies the hard parts.** `Alignment` +
   `candidate_starts` + `count_anchor`'s copied-interval sum compute the affected
   domain and cancel the unaffected contribution exactly, without enumerating
   windows. The engine does not build one signed change and apply it across every
   query, so this is not the whole candidate — but the remaining piece is the batch
   evaluation that control F already performs.
3. **The synthetic diagnostic headroom is 5.00–8.72%**, below the fixed 15%
   threshold, on the three families that have revision structure. It is a property
   of these synthetic families against one timed diagnostic arm, not a deployable
   opportunity.
4. **The one family above threshold is the negative control**, and it is not a
   zero-cancellation workload: 24% of its affected multiplicity cancels. Which
   property of that family drives its larger headroom is not identified by these
   measurements.
5. **Attribution cannot be established.** F is the straightforward executable
   form of the proposed computation and dominates E on every family. Separated
   from the accounting difference, perfect cancellation is worth **0.000–0.004%**
   of query cost on S1–S3 and **0.164%** on S4 *in modelled units under the
   declared conversion* — not a measured saving. The flat ratio is consistent with
   this and is not offered as proof.
6. **Build cost dominates**, so even a perfect counting improvement is capped at
   roughly 6–9% of per-revision cost on the structured families at 128 queries.
7. **R126 already ran the same idea and lost**: 8.4× faster than the positional
   baseline, still 1.75× slower than native history, with phrases limited to three
   tokens.
8. **R155 already paid for the affected windows**: −4.89% storage for 2.20× median
   latency on the full AP cohort.
9. **Counts are not evidence**: 4,860 of 30,720 phrase-transitions kept their count
   while moving their occurrence positions. Any reuse rule keyed on count equality
   would have returned stale spans at scale.
10. **Authentic workloads are unavailable**, so no realistic-workload criterion can
    be evaluated here at all. Reported as BLOCKED, not as a fail and not as a pass.

---

## 10. Gate disposition

**G1 — Differentiation: FAIL.** The multiset algebra and its correctness proof are
Augsten, Böhlen and Gamper (VLDB 2006), Lemma 2 and Theorem 1; the signed-delta
representation is DRed and DBSP; exact boundary-local counting is R126; the
affected-domain construction is `candidate_starts`. What is missing is a mechanism
at the compressed-domain batch-evaluation layer that beats straightforward batched
frequency maintenance over the same windows, and the hypothesis does not specify
one. This is a rejection of *this specification*, not a claim that every conceivable
variant is already published.

**G2 — Quantitative opportunity: BLOCKED.** No authentic chronological family is
present, so the gate's realistic-workload requirement cannot be evaluated. The
synthetic diagnostics — 5.00–8.72% on S1–S3 and 40.19%/66.58% on the rewrite
control — are insufficient to satisfy it and are not reported as a pass or as a
decisive fail. Two authentic families would be required, and this environment
contains no corpus that could supply them.

**G3 — Mechanism attribution: FAIL to establish an advantage beyond F.** Control F
is the proposed computation executed directly: enumerate affected windows,
aggregate exact multiplicities, share across queries, subtract. Once F is taken
seriously, no residual differentiated advantage remains to attribute, and the
timing pattern is not offered as causal evidence. The rejection therefore rests on
**the absence of a differentiated mechanism beyond F**, not on a causal
decomposition of the timings — and the decomposed modelled figures in §8.3.1 make
the cancellation-specific component smaller than the composite difference made it
look.

**G4 — Correctness: PASS for the E/F count contract only.** The identity is exact
under the stated bijection condition (proposition in §5.1; exhaustive small
comparisons, seeded random ones, 30,720 transition-level comparisons, 0 mismatches,
768 shipped-engine checks, 0 mismatches). Zero observed mismatches is evidence of
consistency, not proof of universal correctness. The contracts that are *not*
preserved are named in §5.4 and measured: occurrence locations move for 4,860
phrase-transitions whose counts did not change.

**G5 — Practical feasibility: NOT DEMONSTRATED under the measured accounting.**
Build cost is 30.27–94.32% of per-revision cost; the break-even figure is a
conditional linear extrapolation to 1,335–2,234 cached queries per revision, and it
disappears if alignment is maintained at ingestion. Every comparable structure in
this repository (R125, R126, R152, R154, R155) measured *slower* than native
despite smaller indexes, which is the strongest available indication — but this
audit did not establish a general infeasibility result, only that feasibility is
not demonstrated here.

**Disposition: REJECT.** No request for implementation approval is made.

---

## 11. What would change this verdict

Not another measurement of this mechanism. The three things that could reopen the
line are different hypotheses, and none is authorized here:

1. **Attack the build cost, not counting.** Build is 30–94% of per-revision cost. A
   mechanism that reuses alignment across a *chain* of revisions instead of
   re-aligning each against one stored reference would attack the measured
   bottleneck. This is a different claim and would need its own protocol; the
   audit's numbers are the motivation, not evidence for it.
2. **A comparison at realistic query volume.** If a deployment genuinely issues
   thousands of cached queries per revision, the query-stage figures become the
   relevant ones. The attribution problem survives that change: F is batched
   frequency maintenance, and E already captures most of the gain at low volume.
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
- **The denominator is a diagnostic, not the full shipped path.** The timed incumbent
  is `SharedIndex.count` with occurrence-list construction. The complete
  `Engine._count_revision` / `count_anchor` path — reference caching, anchor
  selection, local postings — is not the primary denominator; the shipped engine was
  cross-checked for correctness separately (192 checks per family, 0 mismatches),
  and those checks are not a latency comparison.
- **The build charge is not isolated alignment.** `SharedIndex.build` includes more
  than `Alignment.from_tokens`, and full recomputation does not inherently require
  alignment at all, yet every arm is charged the same build time.
- **Asymmetries favour the treatment.** E and F retain the previous generation's
  counts without paying to acquire them; the incumbent's query cache is cleared per
  generation, so its cross-generation reuse is not represented.
- **Compression and decompression are not included** in any arm.
- **The cancellation-specific figures are modelled, not measured.** `H0`, `H` and
  `H0 − H` are work-unit counts under the declared hypothetical conversion; they
  are not latencies and not proven bounds, and the conversion itself assumes the
  batch arm's microsecond scale carries over to the residual work.
- **Fixed execution order.** Each repetition runs the arms in the same order, so
  measurement-order effects are possible and were not controlled.
- **Query volume is a declared assumption.** 128 cached phrases per revision is far
  below the break-even point; the audit reports that dependence explicitly rather
  than choosing a volume that flatters either arm.
- **Arm D was not separable** without modifying the engine, and arm G was not
  executable without the external FTS5 extension and corpora. Both are named
  missing controls, not silently excluded baselines.
- **Python microbenchmarks.** All arms run in CPython in one process, with in-memory
  structures. No claim is made about native or device-level cost.
- **Protocol chronology is not established.** The protocol and the results were
  submitted in one commit. That shows they are consistent; it does not by itself
  show the protocol was frozen before the measurements, and no timestamp evidence is
  manufactured here to suggest otherwise. The protocol's own `status` field is a
  declaration, not proof.
- **Zero mismatches is not proof.** It is a consistency result on the tested
  distributions.

---

## 13. Provenance, commands and resource use

| Item | Value |
| --- | --- |
| Base commit | `001a7cc577141f4548b269cb29bc110dcf5e7398` |
| Base tree | `c3f16190519a0f031ee42e2261f0ba52d3db4a0c` |
| Protocol | `protocol.json`, SHA-256 `fc17014a600c39987bdcf6bea78a8ba17ea2a7bca36d51979e5e2c98d2484c93` (unchanged by the correction) |
| Reviewed artifacts | `reviewed-heads/ad7f219/{protocol,measurements,results}.json*`, preserved byte-for-byte — measurements SHA-256 `efa24ff2ddd0506969313a65e97d373f25b87b0a3aac6c75bbff22a7e69bb126` |
| Corrected measurements | `measurements.csv`, SHA-256 `0c8d2c3d49e14f533aa1e25d5695193a9676015a5c9a69180eaf8ba09bebe83a` (240 rows, 40 columns) |
| Corrected summary | `results.json`, SHA-256 `7f86ca976d11591e4d263c332e1717868b37f6f163623e81e43b7523da194acf` |
| Correction re-run | `reruns/2026-12-07-corrected-accounting/`, measurements SHA-256 `9a39fa6717d1e44f13127c16295205bf866e23a53008fdc3b6965ac7af38802f` |
| Full commands | `experiments/edit-impact-audit/reproduction.md` |

**What the corrections changed, precisely.** All ten measured timing columns are
carried through unchanged from the reviewed rows. Three deterministic columns were
regenerated from the corrected generator: `cancelled_window_pairs`,
`residual_window_multiplicity` and `oracle_h_units`. The gold ceiling
`oracle_h_us_est` was recomputed on the reviewed clock as
`candidate_f_query_us × oracle_h_units / candidate_f_units`. Before transplanting
anything, `apply_correction.py` verified that 25 deterministic columns agree
bit-for-bit between the reviewed run and the corrected re-run on all 240 rows, and
it aborts otherwise. The re-run's own timings are **not** used; they are retained
only as evidence that the histories reproduce.

The second correction added two more columns, **derived from the committed rows
with no measurement at all**: `no_cancellation_units = (candidate_f_units +
query_count)/2` and `cancellation_specific_units = no_cancellation_units −
oracle_h_units`. No benchmark was executed for it, and no reviewed timing value was
touched. `audit_results.py` now enforces both identities per row, requires that
zero cancelled windows imply zero cancellation-specific modelled work, and rejects
missing or non-finite claimed summary metrics before comparing them.

| Command | Result |
| --- | --- |
| `python -m unittest discover -s . -p 'test_*.py'` (audit dir) | **68 tests OK** (41 fixture/correctness incl. 8 signed-multiplicity regressions, 5 modelled-decomposition regressions, 1 coercer regression; 27 audit-corruption) |
| `opportunity_audit.py --families S1_append_only,S2_localised` | exit 0, 60 transitions each, 192 engine checks each, 94 s |
| `opportunity_audit.py --families S3_shift,S4_rewrite` | exit 0, 60 transitions each, 192 engine checks each, 106 s |
| `apply_correction.py --reviewed reviewed-heads/ad7f219 --rerun reruns/…` | exit 0, 240 rows, 25 deterministic columns verified, 2 derived columns written |
| `audit_results.py .` | exit 0, **0 violations**, 38 required columns (40 in the file), residual identity and modelled decomposition enforced |

Resource use: one CPU, single process, ~6 minutes of compute, no network, no paid
service, no dataset download, no new dependency, no new storage beyond the 240-row
CSV and its preserved copies. Phase 0.1 artifacts and the archive branch were not
touched; no `cdg/` file was modified; no production semantics changed.
