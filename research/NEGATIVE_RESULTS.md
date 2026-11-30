# Negative results

## N0. The workload-trained policy collapsed on held-out queries

This is the negative result that reorganised rounds R179–R183, so it comes first.

| split | queries | p95 µs | source reads |
|---|---:|---:|---:|
| training | 59 | 12,973 | — |
| validation | 14 | 178,982 | — |
| held-out | 7 | 1,316,938 | 36,816 |

The same policy, the same archive, two orders of magnitude between training and held-out.
Three causes: a non-discriminating workload (one corpus-statistics template), a split over
queries rather than query families, and an additive per-term objective that cannot express
"this phrase needs two of its three tokens". R180 rebuilt the workload (1,439 AP / 1,320
CLARK templates, 12 classes, family and temporal holdouts, frozen digests). R181 then measured a
positional block against a pair filter at a matched ~5% budget over the **complete** frozen
workload: 1.44× on AP and 1.05× on CLARK for the document-frequency positions, versus 3.7× and
2.3× for the pair filter. One correction to the earlier wording: R181's positions arm is selected
by document frequency and never reads a query, so its numbers are whole-workload medians of a
query-independent structure, not held-out numbers of the fitted policy (A16). The fitted-policy
collapse is the R174 row above; held-out *split* results for a fitted selection are in R183.

## N0b. 64-bit document pair fingerprints reject almost nothing

On AP they reject 611,907 of 122,876,019 candidates (0.5%) for +0.7% storage; on CLARK they
are dominated outright (more bytes, slower). With thousands of distinct adjacent pairs per
document a 64-bit mask saturates, so a clear bit almost never occurs. Fingerprints are kept
in the code and reported as a negative result; larger masks were not measured, so this says
nothing about fingerprinting in general.

## N0c. Buying pair posting lists individually is the R174 mistake again

Selecting pairs by rejection-per-byte `(1 − df/N)` or by document frequency buys lists that
queries never use: an early R181 configuration stored roughly ten thousand such pairs and
rejected 1.5% of candidates, which is indistinguishable from having no filter. Only the
vocabulary rule — buy tokens by document frequency, then store every pair whose two
endpoints are bought — produced the reported gains. The measured dead end is recorded here
rather than deleted.

## N0e. The "≥ 2 tokens" coverage premise is wrong for positional rejection

R183 was built to test the diagnosis that R174's additive objective could not express "this
phrase needs two of its three tokens". The joint-coverage objective implements exactly that,
and it loses:

| corpus | budget | joint_coverage p95 | best other selector | best p95 |
|---|---:|---:|---|---:|
| CLARK | 1% | 256,688 | `local_swap` | 126,019 |
| CLARK | 5% | 124,269 | `joint_coverage` (only win) | — |
| CLARK | 20% | 21,881 | `additive` | 11,053 |
| AP | 1% | 251,203 | `local_swap` | 250,457 |
| AP | 5% | 282,908 | `pairwise` | 250,007 |
| AP | 20% | 82,419 | `local_swap` | 57,009 |

The premise is what fails. One term's position list is sufficient to prove that a phrase
cannot occur in a document, so requiring two disclosed tokens undercounts every single
token: `joint_coverage` buys 575 terms where `additive` buys 3,753 at the same CLARK budget,
and records 9,657 position rejections against 11,923. The correction is to the *model of
rejection*, not to the optimiser.

## N0d. Greedy on a "≥2 tokens" objective does not start

With phrase coverage defined as "at least two of the phrase's tokens selected", every
first-step marginal gain is zero and a pure greedy loop returns the empty set. R183
measured this (joint coverage selected 0 terms at a 1% budget) and now seeds the first
selection by potential completions per byte. The stall is a property of the objective, so
it is reported as a design constraint, not a bug that was quietly patched.

Retained deliberately: each of these cost time and each is more useful to a reader
than another positive table. All numbers are AP 10,009 at 640 rank checks per
configuration unless stated, warm cache, same frozen query plan.

## N0f. Local search is not reliably beneficial

Starting from the same greedy set, 1-for-1 swaps within budget help at AP 20%
(82,419 → 57,009 µs) and hurt at CLARK 5% (124,269 → 165,746 µs). Nothing about the search
predicts which; it is reported as an unreliable component and is not used in the best
configurations for CLARK at all.

## N1. The R172 document-frequency selection policy is cost-ineffective

Selecting the 32 highest-document-frequency terms was the previous round's policy.
It spends 12.6% more archive bytes than frequency-only and makes p95 *worse*.

| Arm | Archive B | p95 µs |
|---|---:|---:|
| Frequency only (baseline) | 14,082,048 | 24,267 |
| R172 selective top-32 by document frequency | 15,392,768 | 25,825 |
| R174 `df_topk` k32 (fixed count) | 15,851,520 | 25,185 |
| R174 `df_topk` k128 | 16,965,632 | 21,228 |
| R174 `df_topk` k512 | 18,657,280 | 12,580 |
| R174 `df` greedy 1% budget (104 terms) | 14,266,368 | 21,621 |
| R174 `df` greedy 40% budget (12,955 terms) | 20,787,200 | 17,380 |

Cause: frequent terms are frequent in *documents*, but a phrase needs every term
present, so frequently-posted terms are rarely the ones whose positions reject
candidates. Charging cost does not fix the value model; the value model has to change.

## N2. Reduced knapsack and local search do not beat ratio-greedy

| Arm | Terms | Archive B | p95 µs |
|---|---:|---:|---:|
| `df` ratio-greedy, 5% budget | 615 | 14,970,880 | 22,527 |
| `df` reduced knapsack, 5% budget | 250 | 14,495,744 | 20,133 |
| `df` local search from the greedy start | 615 | 14,970,880 | 29,209 |
| `train_candidates` greedy, 10% (shipped) | 22 | 14,503,936 | 7,054 |
| `train_candidates` knapsack, 10% | 22 | 14,503,936 | 6,689 |
| `train_candidates` local search, 10% | 22 | 14,503,936 | 6,771 |

Knapsack finds a cheaper set than greedy for the *same bad value model* (14.50 MB vs
14.97 MB) and is still 2.9× slower than the trained policy. Local search is harmful on
the `df` model (22,527 → 29,209 µs) and neutral on the trained model (7,054 vs 6,689 /
6,771 µs, inside the 25% between-run noise). With 44,833 candidate terms and 20–30
selectable ones, the combinatorial structure is too shallow for these methods to
matter: the value model, not the optimizer, decides the outcome.

## N3. Submodularity of the selection objective is false

The rejection kernel needs `len(covered) >= 2` offsets of a phrase. One covered
offset rejects nothing, two reject everything for that phrase, three add only a
tightened intersection. Benefit is increasing but not diminishing, so ratio-greedy
has no submodular guarantee. It is used anyway, and the report says so; no
approximation ratio is claimed.

## N4. Regional (hot-set) native positional mirroring loses at every size tested

| Layout | Archive B | p95 µs |
|---|---:|---:|
| Trained selective, no hot region | 14,503,936 | 6,517 |
| + hot 256 contents | 15,650,816 | 6,000 |
| + hot 1024 contents | 17,985,536 | 5,417 |
| + hot 4096 contents | 24,363,008 | 3,626 |
| Native positional FTS5 (global, no selection) | 20,684,800 | 2,775 |

Mirroring duplicates content already present in the source frames. At 4096 contents
the layout costs 18% more than the global native index and is 31% slower. This kills
the "tier the archive by heat" idea for this corpus shape; it is not a general
refutation, and it is stated as such.

## N5. Term-level unification of selected postings is negligible at small selections

Dropping the duplicate posting row for the 22 selected terms saves 36,864 B (0.25%)
with no measurable latency change. R173 showed unification is worth 3.06 MB only when
*all* terms carry positions — and that configuration costs 21.4 MB in total and loses
on latency.

## N6. Full positional custom archives are dominated

| Arm | Archive B | p95 µs |
|---|---:|---:|
| R172 full custom positions | 23,080,960 | 39,314 |
| R173 duplex b128 (frequency + all positions) | 24,096,768 | 7,687 |
| R173 unified b512 | 20,631,552 | 7,697 |
| R173 unified b32 | 21,413,888 | 3,418 |
| Native positional FTS5 | 20,684,800 | 2,775 |

Both custom full-positional designs are worse than native FTS5 on at least one axis
and never better on both. Larger blocks help storage (b512) and hurt latency; the
crossover is real and not in our favour.

## N7. Codec choices that lost

| Codec / compression | Bytes per occurrence |
|---|---:|
| b512 `best` + Zstd (best) | 2.025 |
| b128 `best` + Zstd | 2.105 |
| b512 delta-varint, raw | 2.622 |
| b128 variable-width, raw (worst) | 3.210 |

Raw (uncompressed) blocks are 30–58% larger; per-block Zstandard is what makes the
layout competitive, at the cost of a Python-level decompression per block.

## N8. The held-out split does not discriminate policies (methodological negative)

Held-out is 12 queries × 4 cutoffs on AP. Every arm, including frequency-only,
measures p95 1.17–1.28 ms there because those queries contain 22 candidate source
reads that positions barely change. The split passes correctness but has no power to
rank configurations; only the full-plan numbers are used as evidence.

## N9. Corruption of a well-formed block is silent

`R177` found that a corrupted posting block whose bytes still parse is returned
without error: the archived format has no checksum. Two byte-pattern corruptions were
caught incidentally (`ValueError: empty block header`, `ValueError: truncated
varint`), which is luck, not a guarantee. Cost of a fix: 8 B per term = 358,664 B
(2.5% of the AP archive). Not implemented; recorded as a defect.

## N10. Non-UTF-8 input is refused, not handled

`b"alpha\xff beta"` raises `UnicodeDecodeError` at build time. Correct in the sense
that nothing is silently mangled; a limitation in the sense that a real archive with
Latin-1 legacy pages cannot be ingested at all until a policy is configured.

## N11. Between-process variance is large enough to invalidate small claims

The same frequency-only configuration measured 24,267 µs (R173/R174) and 19,353 µs
(R175) p95 on the same machine and plan — a 25% swing. Within a process, five
repetitions vary only 1.3–4.8% (R177). Any claim resting on a <25% between-run
difference is unfounded, which is why the size comparisons are described as modest
and the latency comparisons are all ≥ 2.5×.

## N12. A 2% budget is not on the frontier, and neither is anything above 10%

Across the six requested budgets the trained policy saturates: 20 and 22 terms are
selected at 5%, 10%, 20% and 40%, so those four arms are the same archive
(14,503,936 B on AP). The 1% and 2% points are distinct (20 terms) and slower
(12,650 / 11,364 µs versus 7,054–7,263 µs), and a 40% budget changes nothing. The
usable region for this selection method is therefore 1–10% of the frequency archive;
the larger budgets in the brief are dominated by the smaller ones and are reported as
such rather than as a widening frontier.

## R206 poster programme: the decoding constraint defeats storage gains, and the strongest baseline wins

Four negatives from the evidence-layout programme (R194–R196), retained because the poster reports
them rather than the reverse.

1. **Storage-optimal grouping is not evidence-optimal.** On QASPER, at 4,096 context / 8,192
   decompressed-byte caps, group-8 Zstd9 blocks are 10.80% smaller than group-1 blocks
   (8,454,144 B vs 9,478,144 B) but return **126 fewer** of the 888 gold evidence hits
   (468 vs 594). Whole-paper blocks shrink further (7,811,072 B) and collapse retrieval:
   **13/888 hits, 986 of 1,005 queries return nothing**.
2. **The partitioning gain is only against the matched schema.** DP over the codec-cost proxy with
   penalty 4 matches the matched-schema individual control's aggregate hits (594/888) at 7.56%
   fewer bytes — but decodes 47.56% more bytes per query (5,308,542 vs 3,597,544). Fixed-4 blocks
   save 10.59% and lose 54 hits. No dominance.
3. **The stronger compact baseline wins.** Against the R102 compact independent layout, every
   grouped layout loses at both 6 MiB and 8 MiB: the compact baseline reaches 514.5 and 589 mean
   hits against 495.75/565.25 (matched individual), 478.5/538 (fixed-4), 503/568 (greedy 2 KiB)
   and 512/586.5 (DP penalty 4). The best grouped layout (DP penalty 4) wins **1 of 8** paired
   seed × budget comparisons, ties 1, loses 6, and its single win is by one question (536 vs 535).
   The claim "joint storage/decode optimization beats the matched control" is true and bounded;
   the claim that it beats the strongest compact baseline is false.
4. **A learned adaptive planner did not beat the hand-built rule.** R204's boundary policy reached
   the optimum in 15/15 local trials where the adaptive planner reached 11/15 with transfer
   regret 9, and the hosted R205 adapter remains unverified. No ML-planner superiority is claimed.

## R206 (pre-publication sprint): three more negatives, on data no earlier round saw

1. **Content-quotient indexing costs complete archive bytes on documentation histories.**
   On `django/django` documentation (621 revisions) the marginal/quotient archive is 6,900,394 B
   against 6,834,858 B for marginal/revision (+0.96%); on `pallets/flask` (609 revisions) it is
   3,460,849 B against 3,383,025 B (+2.30%). This agrees with R150 (CLARK +1.51%) and R160
   (quotient increased complete size on Git, BIPs and Kubernetes docs, decreased slightly on
   CPython). The storage case for quotient indexing is highly redundant news-like revisions, not
   technical documentation, and the paper says so.
2. **A native Git packfile is smaller than the bounded archive on both new corpora.**
   Matched R132 schema, finalized read-only, entry headers charged: depth 1 is 9.80% (Django) and
   15.68% (Flask) smaller than the bounded anchor archive; depth 50 is 13.18% and 27.18% smaller.
   No storage-superiority claim survives, and none is made. The bounded policy's advantage is that
   its worst-case reconstruction stays at 2.11x/2.32x while Git reaches 2.81x/4.90x at depth 1 and
   25.54x/23.28x at depth 50.
3. **Source compression cannot halve an index-dominated archive.**
   On Django the marginal payload is 1,018,506 B while the FTS index is 5,361,664 B and metadata
   421,888 B. Halving the payload moves the complete archive by 41.98%, not 50%, and the residual
   is retrieval structure. This is the mechanism behind the R173/R174 result that the best
   complete archive saved only 0.26% against a native positional index.

Retained, not softened. A reader who wants a compression paper should read these as the answer:
the interesting object is the index, and bounding reconstruction is what the source policy buys.

## N13. Compressed source fragments are not index tokens (R208)

A plausible saving is to feed the source layer's compressed fragments to the index instead
of storing a token tape. Measured on two corpora (`experiments/round-207/boundary.py`), the
premise fails: **80.4%** (AP NewsEdits) and **72.9%** (Flask docs) of byte-copy boundaries
fall inside a token, and at least one such cut appears in every one of the 438 AP revisions
(189 of 191 Flask revisions). A fragment cut inside a token does not re-tokenize to the document's tokens. Cutting
on token boundaries instead is exact but costs **+54.4%** (AP) and **+472.8%** (Flask)
literal bytes, so the tape it eliminates is worth 574 KB on news and only 27 KB on docs.
There is no corpus-independent way to make the source representation serve the index for
free.

## N14. Sharing an anchor between the source and index layers is worth almost nothing (R207)

Source anchors (byte similarity) and index anchors (token similarity) agree on **55.1%** of
AP revisions but only **8.0%** of Flask docs revisions. Forcing one anchor for both layers
saves one 8-byte pointer and costs the disagreeing layer its better anchor: **−0.27%** on
AP, **0.00%** on Flask. An aligned identifier is not shared storage, and this is the
measurement that shows it.

## N15. Joint representation selection fails on documentation histories (R207)

A joint token-aligned record is **−18.67%** against the fixed-anchor baseline on AP and
**−3.07%** on Flask, where independent anchor selection reaches −32.94%. Against the
strongest feature-matched baseline (independent anchors) the joint mechanism gains
**−20.34%** on AP and **−2.16%** on Flask, i.e. the 5% target is met on one corpus and
missed on the other. The structural cause is the punctuation-shaped edit pattern of
documentation (4.27 demoted blocks per revision against 3.23), not a tuning failure. R210
is therefore not run; see `research/rounds/round-210/decision.md`.

## N16. An 8-byte gram digest cannot carry phrase identity (R211)

R207–R209 keyed correction-window records by `blake2b(gram, digest_size=8)` and looked
phrases up by that digest. Natural collisions are unlikely — the 1% birthday bound is
6.07 × 10⁸ phrases against 5.6 × 10⁵ in the archive — but the format cannot *detect* one, so
"historical phrase frequencies remain exact" was asserted, not verified. With the digest
pinned to a constant, `encode_windows` merged **270 distinct 2-grams into one record**
(`experiments/round-211/audit-*.json → phrases`). Exact ids from a dictionary of token tuples
cost 8.9–58.3 KB per arm, which R207 charged as zero.

## N17. The 73–80% boundary-damage figure was a definition artifact (R211)

`boundary_damage` counted every copy head that was not a token *start* and every tail that was
not a token *end*. Reclassifying all 13,084 boundaries of the two corpora: 76% are exact
token starts/ends, 12.6% fall in separators, 8.0% at document edges, and **9.7% strictly
inside a token** (10.15% AP, 8.57% Flask). Required repair bytes are **535 B** and **108 B**,
not 31,788 B and 18,015 B. The per-boundary claim is withdrawn; the per-revision version
survives in weaker form (41.8% / 58.1% of revisions contain at least one interior boundary).

## N18. Eliminating the token tape is not a saving: retokenization does it for free (R211)

An archive that stores the byte-optimal source structure and no index at all, deriving tokens
by decoding and re-tokenizing on demand, is the smallest archive measured: **1,124,411 B**
(AP) and **325,207 B** (Flask), i.e. 45.4% / 61.9% below the fixed baseline and 23.3% / 41.5%
below the best indexed arm — with no tape, no correction windows and no phrase dictionary.
R207's "tape eliminated: 696,024 B / 245,371 B" therefore describes a saving any archive gets
for nothing. Whatever a joint or boundary-state representation is worth, it is worth on query
latency, and R211 did not measure latency.

## N19. Signed 1–8-gram correction windows are not a usable query index (R213/R214)

Arm F stores a checkpoint tape plus signed correction windows for every changed 1- to
8-gram, and answers a phrase by walking the chain from the checkpoint. It is the worst
structure measured on every axis: **11,943,936 B** and **237,802 µs** median,
**1,250,585 µs** P95 on AP (Flask: 1,994,752 B, 32,016 µs, 210,708 µs) — larger than the
19.9 MB positional archive's latency by two orders of magnitude and about 10× its storage.
Its activation *including index metadata* reaches **71.99×** (AP) and **452.48×** (Flask) a
revision's own frame, so it cannot claim the R151 total-activation contract. Parsing a
window payload per revision per query costs more than decoding the source; R214 could not
rescue it with pruning.

## N20. Fragment head/tail tokens plus interior counts cannot verify a phrase (R214)

For every fragment containing all of a phrase's terms, heads/tails decided 33.7% of
candidate fragments on AP and 43.2% on Flask, and **refuted only 3 and 0**. A phrase absent
from both edges may sit in the interior, and interior counts cannot prove adjacency. The
structure is a positive shortcut, not an exact verifier; `presence_frag` is on neither
frontier (1.97 MB / 7,932 µs AP; 684 KB / 7,392 µs Flask).

## N21. A Bloom filter loses to exact sparse membership at this scale (R214)

Per-revision Bloom filters (8 bits/term) cost 622,592 B and 8,404 µs median on AP, against
540,672 B and 2,367 µs for exact anchor-relative membership. Testing a Bloom filter requires
visiting every active revision; exact postings prune directly. A false positive is
acceptable only when exact verification follows — and here the exact structure is also
smaller and faster.

## N22. No term-frequency structure fits a 5–40% storage budget (R214/R215)

The smallest hybrid TF index is +81.0% (AP) and +89.9% (Flask); the smallest exact TF index
is +85.8% / +92.4%. A 5–40% budget can hold only a rare-term presence filter, which improves
P95 (AP 81.4 ms → 46.5 ms at +5%) but leaves the median near the source scan. Reporting the
budget sweep as if TF structures occupied it would be false.

## N23. The joint record is not smaller than the byte-optimal source (R213)

With the tape removed from both sides, the joint representation stores 1,134,592 B against
1,122,304 B for the plain source archive on AP (**+1.1%**) and 360,448 B against 323,584 B
on Flask (**+11.4%**). R211's −18.9% comparison was against a tape-carrying baseline. The
joint record's value, if any, is in query latency, and R213 measures none: H is 48,527 µs
median against A's 41,828 µs.

## N24. A nominal percentage budget is not a storage budget (R217)

R215 reported a "+5%" rare-term index as 278,528 bytes, i.e. a 24.8% premium. The physical
controller in `experiments/round-217/budget.py` builds, finalizes (`VACUUM`, `journal_mode=
DELETE`) and measures the file: the largest index that actually fits 5% of the 1,122,304-byte
source archive is **53,248 bytes**, and the smallest non-empty index this schema can build is
**36,864 bytes** — by itself 3.3% of the source archive and 44.3% of its own file. Below that
floor no non-empty index exists at any budget, which is now reported as infeasible rather
than as an empty index.

## N25. A separate index database pays its page floor twice (R217)

The same index built beside the source archive costs 909,312 bytes on its own; integrated
into a copy of the source archive the complete database is 2,002,944 bytes against
2,031,616 for source + separate index — a saving of **28,672 bytes**, i.e. exactly one
database's fixed overhead. The floor is architectural, not a property of the postings.

## N26. A 5% rare-term filter barely moves the median (R217)

At the physical 5% cap the largest feasible index is 53,248 bytes and the measured median is
40,824 µs against 43,658 µs for the source scan — 6.5%, not the 81 ms → 46 ms P95 story R215
told at a 24.8% premium. Rare-term pruning helps absent and rare phrases; common unigrams
and phrase verification still scan.

## N27. Cross-query anchor caching is a much stronger control than R213 measured (R217)

An unbounded-per-query cache is not the best source-only baseline. A bounded cross-query
decoded-revision cache (4096 entries) drops the AP median from **43,658 µs to 3,274 µs** and
P95 from 72,487 µs to **5,399 µs** with no index at all. Against this control the compact
positional archive (2.19 ms median, 12.5 ms P95, 2.68 MB) is *worse on both latency axes*,
and the full positional archive is worse at the median. Any claim that a positional index
buys latency must be made against this arm, not against the uncached scan.

## N28. Per-document "adaptive" choice on payload bytes is not optimal on physical bytes (R218)

The R218 adaptive arm chooses, per document, whichever of the event log or the
checkpoint+delta encoding has the smaller **blob**, then stores only that encoding. Measured
result (AP): adaptive 425,984 bytes, which is *larger* than the global event-log arm's
405,504 and smaller than the checkpoint arm's 462,848. The difference is row overhead: one
event blob per document is one SQLite row, while the checkpoint encoding is up to one full
vector plus three delta rows per document. A choice made on payload bytes therefore
mis-predicts physical size — the same mistake R215 made at the budget level, one layer down.
The fix is to make the choice on measured physical bytes (or to store one row per document
with a mode tag); it is not implemented here, and no claim that adaptive is optimal is made.

## N29. Phrase verification is unchanged by temporal compression (R218)

Every TF-only arm has the same tail on AP: independent 40,884 µs, runs 42,383 µs, events
40,935 µs, checkpoints 40,727 µs, adaptive 39,937 µs, shared 41,205 µs — against a source
scan P95 of 5,399 µs with a warm cross-query cache. Compressing postings changes lookup, not
verification: a common phrase still resolves to many candidate revisions and each candidate
is retokenized. The tail is only reduced by positional information (11–12 ms at +139–225%).

## N30. Equal byte budgets reverse the R217 source-control advantage (R219)

With caches charged for decoded objects instead of entry counts, the AP source scan is
**worse** at a 4 MiB budget (52,780 µs median / 101,787 µs P95) than with no cache at all
(42,752 / 80,602): 200k tokens at 48 bytes of object overhead is 9.6 MB, so the cache
thrashes and pays eviction on every query. The unbounded source cache does win (3,722 /
4,351 µs at 44.1 MiB RSS), which is why N27's control stands and why every index claim must
be stated at a named budget.

## N31. The smallest complete positional archive cannot answer a query at a bounded cache (R219)

The shared-transform archive (arm E, checkpoint 8) stores the complete AP archive in
2,179,072 bytes — 18.8% below the previous best and 26.4% below arm A — and takes
217,713 µs median / 799,741 µs P95 at zero cache, 131,288 / 771,241 at 4 MiB, and 873 /
318,488 with an unlimited cache. Decompression is 120 ms of the 131 ms median. A storage
result and a latency result can point in opposite directions on the same encoding; this one
does.

## N32. R213's full positional arm is dominated at an equal budget (R219)

Arm A (1,839,104 B) is 2,013 µs median / 22,852 µs P95 at 4 MiB, against the R214 compact
positional control's 566 / 3,851 µs at 1,560,576 B. The earlier "full positional" comparison
in R213 used per-query caches on both sides and hid this.

## N33. Per-term checkpointed chains do not beat compact postings (R219)

Arm J8 (1,773,568 B) is 3,602 / 27,551 µs at 4 MiB and 692 / 4,681 with an unlimited cache,
against pos_compact's 566 / 3,851 and 484 / 3,379 at 1,560,576 B. J8 is larger and slower on
both axes. The checkpoint stride barely changes size (J2 1,835,008, J8 1,773,568) because
per-term full lists dominate the chain, not the deltas.

## N34. Choosing a representation per term on blob size repeats N28 (R219)

Arm H stores, per term, whichever of signed deltas or checkpoint+delta is smaller, and
measures 5,095,424 B — larger than either ingredient (D 1,605,632, G 1,605,632) because a
term that switches representation adds rows. This is N28's mistake (choosing on payload
bytes) at the representation level, and it is the second independent confirmation that
physical size must be the objective.

## N35. A per-revision frequency header is 18× slower and 22.7% larger than decoding positions (R220)

On 318 unigram queries, exact both ways: header 22,274 µs median / 30,980 P95 and 1,773,568
B, versus position lists 1,212 / 7,388 µs and 1,445,888 B. The header is fetched per
`(doc, seq)` — 120 point queries per phrase — while a position list is one blob per term.
TF/position co-design helps only in a term-major layout or when the revision vector is
already being decoded.

## N36. Bigram-only phrase acceleration cannot answer unigrams (R220)

The temporal bigram index is exact and 14.7% smaller than independent bigrams (3,956,736 vs
4,636,672 B), yet its P95 is 87,270 µs because every unigram phrase verifies 120 active
documents from source. A bigram arm needs a unigram path to be usable, and that path is the
cost it was meant to avoid.

## N37. Query-directed block access pays its byte saving back as tail latency (R220)

Arm I (1,114,112 B, 0.7% below source) reaches 1,115 µs median at 4 MiB but 51,627 µs P95:
each candidate block is decoded whole. Saving 0.4 MB costs 48 ms of tail.

## N38. The exact planner needs 7.5 MB for its median (R220)

Routing unigrams to a header, bigrams to bigram postings, longer phrases to positions and
the rest to source gives the best median measured here (583 µs) at 7,503,872 B —
+668.6% over source — with a 30,446 µs P95. The planner is an attribution tool, not a
deployable index.

## N39. Per-term chain replay is unbounded in history length (R222)

On a 250-revision document the J8 chain replays 191–241 checkpoint steps per query, against
3–7 for the document-checkpointed E8. The replay is cheap in this corpus (the payloads are
tens of positions, so latency stays at 47 µs median), but the bound is missing: any longer
document or denser term increases it without limit. Replay counts are not costs; only
measured latency is.

## N40. Selective positional coverage saturates at 32% on held-out queries (R221)

Six selection policies were fitted on half the frozen AP queries and evaluated on the other
half under seven physical caps from 5% to 139% of source. Greedy policies stop at 91 terms
and 172,032 B regardless of cap; coverage of held-out phrases is 32%. The best P95 anywhere
in the frontier is 43,610 µs, no better than the fallback scan. Conjunctive coverage —
every term of a phrase must be selected — is the blocker, and selection does not transfer
across query halves.

## N41. A 5% physical cap is infeasible, not tight (R219/R221)

The smallest buildable positional configuration measures 73,728 B — 6.6% of the AP source —
because a SQLite file with a dictionary floor cannot be smaller. R217 reported the same floor
for a different index family. Any 5%-cap result is a result about the floor, not about the
encoding.

## N42. FTS5 agreement on 33 instances is a rate, not parity (R219)

The native FTS5 active-snapshot control agrees with the oracle's top-10 on all 33 instances
per cutoff (agreement 1.0). FTS5 uses a different BM25, tokenizer and tie-break, so this is
an agreement rate on a small workload; ranking parity is not claimed, and FTS5 remains
outside the historical-cutoff problem entirely.

## R224–R232 (final sprint)

* **N43** Term-addressable projection of a shared alignment does not match the compact
  control's latency: 4,561 vs 1,833 us P95 on AP, 1,734 vs 797 us on Flask. Cause: anchor
  positions live in a document-level checkpoint, so a term query decodes one document state
  per active document (88% of zero-cache time; 174 KB activated per term query).
* **N44** Depth-1 projection is independent of revision depth but not of document count;
  activation is additive in active documents, not constant.
* **N45** Term-major step maps (P2) store 9% fewer bytes than a composed map (P) and cost
  2.6x the P95; replay depth multiplies blob reads.
* **N46** The compact positional control's 3,851 us P95 was not its best implementation; an
  avoidable inner `set()` rebuild made it 2.1x slower. Corrected to 1,833 us.
* **N47** Phrase-halo correction was not built: phrase intersection is ~2% of query time, so
  optimizing it targets the non-dominant term.
* **N48** Native kernels were not written: SQLite is 1.5% of the zero-cache profile and the
  dominant decode is of irrelevant positions, which a format change removes.
* **N49** Cross-corpus replication holds in direction, not magnitude: -27.0% vs -20.1%
  storage, 2.18x vs 2.49x P95.
* **N50** No external codec/index implementation was executable offline; no external number
  is reported or estimated.

## R233–R245 (advancement sprint)

Full entries with measurements: `research/advancement/NEGATIVE_RESULTS_UPDATE.md`.

* **N51** Exact-content anchor dedup does not reduce projection storage on the available
  corpora: 0 duplicate anchor contents among 120 AP and 40 Flask anchors. Inapplicability,
  not refutation.
* **N52** Per-term isolation is not free: 10,422 frames cost 370,775 B over 299,243 B of
  payload on AP, and the complete archive at k=1 is only 10.84% below the control.
* **N53** No cross-domain or prospective validation was possible (no network dataset access);
  both corpora are previously examined, tier 3 at best.
* **N54** No native/external codec or index comparison was possible offline; every byte and
  latency number is pure-Python delta-varint + zstd.
* **N55** The projection does not match the compact control's tail latency at >=20% fewer
  bytes: SL64 (-20.00%) is 2.43x the control's P95, SL16 (-19.08%) is 1.79x.
* **N56** Term slicing does not remove the projection's latency penalty: it removes most of
  the activation cost (169 kB -> 10.5 kB per term; zero-cache 124,968 -> 6,562 us) and about a
  fifth of the 4 MiB P95 penalty, leaving per-occurrence projection work concentrated in
  multi-term phrases (6.18x the control's median for long phrases vs 1.66x for unigrams).
* **P1** (positive, with a lesson) The first term-sliced reader decoded the anchor block once
  per document instead of once per term call, activating 1.17 MB per term at zero cache. A
  per-term activation contract is a property of the reader, not only of the format.
