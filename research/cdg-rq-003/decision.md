# Decision — CDG-RQ-003

**Decision: KILL.** CDG-RQ-003 is closed as a negative result on the amortized-cost
question, while keeping the positive construction, representation and exactness results.

The decision follows the pre-registered rule in `protocol.json`: PASS requires G1 through
G8. G6 fails with a large margin, G8 cannot be met, and the proposed arm never reaches the
pre-registered 1.25x amortized speedup at any phrase-length or edit-density slice.

## Pinned base

| item | value |
|---|---|
| commit | `1e2f829ebe1905972258d2da5fcac18565fe992c` |
| tree | `aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094` |
| date | 2026-12-07T23:18:16-05:00 |
| branch of record | `research/cdg-rq-003-signed-boundary-cancellation` |

This checkout's HEAD is the merge of PR #159 into main. The local `refs/remotes/origin/main`
(`09a41f5`) is stale and is an ancestor of HEAD.

## Stage 0 verdict: passed

Novelty statement, in one sentence: *SBC answers the difference contract by consolidating
the affected starts of a verified alignment into maximal intervals, storing each interval as
one token slice plus a signed tail pair so that offset validity is a subtraction, cancelling
equal blocks before any query, and exposing all phrase lengths 1..L through one weighted
suffix automaton over the correction text, so that construction touches Θ(A + pL) rather than
Θ(A·L) symbols and no per-context entry, length marker or q-gram is stored.*

The operation it avoids relative to a conventional signed trie or signed n-gram dictionary
is per-start context materialization, insertion and validity bookkeeping. No published work
found in Stage 0 provides a signed discrepancy-region structure for exact phrase *counts*
(`prior-art.md`). The residual risks recorded in Stage 0 were both realised: the radix-trie
control is smaller in bytes at small `L`, and a prefix structure does not pay for itself at
128 queries at these document sizes.

## Stage 1: exhaustive correctness — passed

| sweep | configuration | comparisons | mismatches |
|---|---|---:|---:|
| mandatory | sequences length 0..7 (255) x ordered pairs (65,025) x binary phrases length 1..4 (30), `L=4`, `difflib` alignment verified per region | 1,950,750 | 0 |
| supplementary | same pairs and phrases, **empty alignment** (cancellation from the alignment disabled) | 1,950,750 | 0 |
| supplementary | same pairs and phrases, `L=8` (maximum length above every query length) | 1,950,750 | 0 |
| **total** | | **5,851,250** | **0** |

Targeted tests (all passing): empty revisions both ways, identical revisions, repeated
tokens, adjacent edits, overlapping edit neighbourhoods, full replacement, moved content,
overlapping occurrences, zero-count phrases, phrases longer than either revision, edits at
position 0 and at the last token, truncated contexts, serialisation round trip, non-maximal
alignment, composition identity, size bound, and agreement of all seven arms with the
oracle. `exhaustive.log` holds the full run: **20 tests, OK, 22.6 s**.

No mismatch was ever unexplained; none was observed.

## Stage 2: the frozen falsifying experiment

480 synthetic instances and 12 committed-report runs, 3,444 arm-instance rows,
440,832 phrase answers, **0 mismatches**, 2,004 CPU-seconds (33.4 min, inside the 2-hour
budget). No parameter, threshold or instance was changed after the run.

### Synthetic family, pooled over 480 instances (128 queries per instance)

| arm | correction bytes | materialized tokens | construction s | amortized `W(128)` s | speed vs best |
|---|---:|---:|---:|---:|---:|
| A independent exact counting | 0 | 0 | 0.56 | 369.18 | 0.039x |
| B existing CDG temporal counting | 1,293,300 | 0 | 1.66 | 16,582.12 | 0.001x |
| C direct affected-window correction | 2,878,040 | 0 | 1.04 | 5,128.28 | 0.003x |
| D materialized signed n-gram dictionary | 41,138,632 | 30,995,992 | 4.82 | 7,508.81 | 0.002x |
| E conventional signed prefix trie | 136,510,448 | 30,995,992 | 12.43 | **14.35** | **1.00x (control)** |
| E2 path-compressed radix signed trie | 53,001,253 | 30,995,992 | 9.91 | 14.90 | 0.96x |
| **F SBC (proposed)** | **61,927,505** | **5,283,578** | 19.45 | **22.60** | **0.635x** |

`W(128) = construction + 128 x per-query median`, summed over instances. Construction includes
the shared alignment cost. All 480 instances recorded 0 mismatches for every arm.

### Where the proposed arm wins and where it loses (synthetic, pooled)

| slice | strongest control | bytes vs control | tokens vs control | `W(128)` speedup | bytes vs E2 | `W` vs E2 |
|---|---|---|---:|---:|---:|---:|
| `L=4` | E | **+123.6%** (larger) | -47.8% | 0.266x | +151% (larger) | 0.483x |
| `L=8` | E | -30.9% | -76.0% | 0.514x | +42.8% (larger) | 0.659x |
| `L=16` | E2 | -22.6% | -89.5% | **0.796x** | -22.6% | 0.796x |
| density 0.1% | E | -39.3% | -77.6% | 0.512x | +41.7% (larger) | 0.907x |
| density 1% | E | -39.0% | -77.2% | 0.524x | +50.9% (larger) | 0.673x |
| density 5% | E | -44.7% | -79.9% | 0.535x | +42.8% (larger) | 0.555x |
| density 20% | E2 | -0.2% | -85.4% | 0.712x | -0.2% | 0.712x |

The proposed arm never beats the strongest control on amortized cost. Its closest approach is
`L=16` (0.796x, i.e. 1.26x *slower*) and the dense regime (0.712x).

### Committed-text family `round42-reports` (4 revision pairs x 3 values of L = 12 runs)

| arm | correction bytes | materialized tokens | construction s | `W(128)` s |
|---|---:|---:|---:|---:|
| E conventional signed prefix trie | 2,403,032 | 428,768 | 0.46 | 0.595 |
| E2 radix signed trie (strongest here) | 1,024,742 | 428,768 | 0.36 | 0.540 |
| D materialized dictionary | 799,741 | 428,768 | 0.26 | 138.59 |
| C direct affected-window | 46,096 | 0 | 0.18 | 98.22 |
| B existing CDG temporal | 62,910 | 0 | 0.18 | 249.15 |
| A independent counting | 0 | 0 | 0.17 | 0.767 |
| **F SBC** | **502,333** | **46,496** | 0.33 | **0.451** |

On real committed prose SBC is 1.196x faster than the strongest control (E2) and 51.0%
smaller in bytes and 89.2% smaller in tokens. That is the campaign's best result and it is
still below the pre-registered 1.25x.

### Committed-text family `git-source`: not collectable

The frozen revision rule asks for the three most recent commits at or before the pinned base
that touch each of `cdg/temporal.py`, `cdg/model.py`, `cdg/oracle.py`, and consecutive pairs
among them. In this checkout every one of those paths has **exactly one commit**
(`e420d476`, the consolidation commit), so the rule yields zero consecutive pairs and zero
instances. The paths were **not** changed after the fact to manufacture a family: enlarging
the corpus after seeing results is out of bounds for this campaign. The family is recorded as
unavailable in `input-manifest.json` and `results.json`.

## Gate table

| gate | criterion | result | evidence |
|---|---|---|---|
| G1 | explicit defensible algorithmic distinction, not a signed trie and not an existing differential substring index | **PASS** | `algorithm.md`, `prior-art.md`; the avoided operation is per-start context materialization and insertion |
| G2 | zero unresolved correctness mismatches | **PASS** | 5,851,250 exhaustive comparisons and 440,832 Stage 2 answers, all 0 mismatches |
| G3 | proven construction or representation property | **PASS** | Lemma 5, `S <= 3A + 4(L-1)`; measured 1.84 symbols per affected start versus 10.82 |
| G4 | >= 20% pooled reduction in serialized correction size vs the strongest comparable control | **PASS vs E (-54.6%), NOT MET vs E2 (+16.8% larger)** | `results.json` `f_vs_control`, `breakdown_by_L` |
| G5 | >= 25% fewer materialized context tokens | **PASS** (-83.0% vs E and E2) | `results.json` |
| G6 | >= 1.25x median amortized speedup at Q=128 | **FAIL** (0.635x pooled, 0.50x median, no slice reaches 1.25x) | `results.json` `gates_measured_here.G6_speed` |
| G7 | exact fallback or documented complexity bound under adversarial input | **PASS** | no approximation path exists; no-region input gives one interval per side, `S = O(n + n')`, queries stay `O(m)` |
| G8 | advantage shown on both committed-text families | **NOT MET** (reports 1.196x and -51.0% bytes; git family uncollectable) | `results.json` `families` |

Interpretation, stated plainly because it matters:

- G4 is a *PASS* under the frozen control rule (control = smallest pooled `W(128)` among
  C, D, E, E2, which is E). It is **not** a pass against E2, which is smaller than SBC at
  `L=4` and `L=8`. Reporting only the frozen-control number would overstate the result, so
  both appear above.
- G6 is the decisive failure. It is not a noise artefact: it fails on the pooled total, on
  the median instance, at every `L`, and at every density. Even the favourable
  committed-prose family reaches only 1.196x.
- Part of the construction gap is a harness constant: the radix-trie control copies edge
  labels with C-level tuple slices, while the suffix automaton advances one symbol per
  Python loop iteration (median construction 21.1 ms vs 6.5 ms for E and 7.0 ms for E2).
  A compiled implementation could invert the construction term, but this campaign does not
  speculate about that and does not change the verdict on speculation.

## Why this is a real negative result and not a weak experiment

- The strongest controls were built to be strong, and the proposed arm loses to them. C was
  implemented as the literal per-window recomputation it denotes; D and E materialize
  contexts as specified; E2 was added specifically because a path-compressed trie is the
  fair strong control and could undercut the byte claim. E2 is smaller than SBC for
  `L=4` and `L=8`, and E has the smallest pooled amortized cost.
- Beating full recomputation proves little, and it is not the basis of the verdict: SBC does
  beat A (0.039x) and B (0.001x) easily. The verdict rests on the structural controls.
- The failure is monotone and explainable. SBC's advantage grows with `L` (fewer symbols
  per affected start, larger relative saving) and with edit density (interval merging), and
  the measurement follows exactly that ordering: 0.266x at `L=4`, 0.514x at `L=8`, 0.796x at
  `L=16`; 0.512x at 0.1% density versus 0.712x at 20%. There is no unexplained regime.
- No threshold, no instance, no metric definition and no arm was changed after the run.

## What survives

1. An exact, proved mechanism with a linear-size representation bound (`algorithm.md`,
   `correctness-proof.md`), zero mismatches over 5,851,250 exhaustive comparisons and
   440,832 Stage 2 answers.
2. A measured accounting result: the signed discrepancy support can be represented with
   1.84 symbols per affected start instead of 10.82, and 54.6% fewer serialized bytes than a
   conventional signed prefix trie, at the cost of a heavier per-symbol representation.
3. A measured boundary of usefulness: the compact representation beats the strongest
   structural control on amortized cost only on committed prose with `L=16`-sized phrases
   (1.196x), which is below the required 1.25x, and never on the synthetic matrix.

## What is needed from the owner

1. **A decision on the research line, not on this branch.** The mechanism is exact and
   compact but does not pay for itself at 128 queries on documents of at most 16,384
   tokens. The honest options are: close the line; or fund a compiled implementation
   (C/Rust) where the per-symbol constant that decides G6 disappears; or reset the query
   budget. None of those may be done inside this campaign.
2. **A commit identity for a second committed-text family.** The preregistered Git paths are
   too young in this checkout. If a second family is wanted, the owner must name files that
   actually have multiple revisions at the pinned commit, or authorise a shallow-free clone
   of the same repository. Changing the paths here would have been a post-hoc corpus change.
3. **An independent reviewer for the diff.** The pull request stays open and unmerged, per
   governance. Review should focus on `sbc.py` (interval consolidation, tail-pair identity,
   weight propagation), `baselines.py` (arm fairness, especially E2 and B), and the metric
   definitions, because the serialized-byte comparison depends on per-arm encoders.
4. **A note on the historical-evidence boundary.** Nothing under `cdg/`, `tests/`,
   `experiments/` or any other `research/` directory was modified. `cdg.temporal` is imported
   read-only by arm B. The co-access layout line, CDG-RQ-002 stage 0, learned selectors,
   deduplication, extra codecs and repetitions of historical experiments were not reopened.
