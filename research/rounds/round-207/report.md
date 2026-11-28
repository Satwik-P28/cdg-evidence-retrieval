# R207 — Joint source/index anchor selection

## The question

The source layer chooses an anchor by **byte** similarity and stores a copy/literal script.
The index layer stores corrections against an anchor chosen by **token** similarity. If
those are the same revision, an implementation could store one structure instead of two.

Three sub-questions, in the order they have to be answered:

1. Do the two layers actually choose different anchors? (If they agree, the problem does
   not exist.)
2. If they agree, is there anything physically duplicated to eliminate? (Aligned
   identifiers are not shared storage.)
3. If there is, does joint selection move the **Pareto frontier**, or only a weighted
   proxy?

## Method

Prototype: `experiments/round-207/joint.py`, driver `run.py`, tests
`tests/test_joint.py` (10 passed). Cost model: `research/JOINT_COST_MODEL.md`.
Correctness: `research/JOINT_CORRECTNESS.md`.

**Corpora.** Two histories with different redundancy structure, both selected by a salted
SHA-256 rule fixed before any measurement:

| corpus | source | documents | revisions | source bytes | manifest SHA-256 |
|---|---|---:|---:|---:|---|
| AP NewsEdits | `split_sentences` in the released `ap.db` | 120 | 685 | 3,263,876 | `e8c8cda5…feb7` |
| Flask docs | `pallets/flask` at `49943b5a9441`, `docs/**` | 40 | 273 | 1,471,972 | `5f04b1b3…d93e` |

**Checkpoints.** Every fourth revision and the first are stored outright; anchors come only
from the last four checkpoints, so every chain has depth one. The schedule is fixed before
any arm runs and is shared by all five, which is what makes them paired. This simplifies
R151's online checkpoint choice and the price is that these totals are not R151's.

**Arms.** `baseline_fixed` (most recent checkpoint — the strongest existing architecture),
`independent` (separate anchors, two pointers), `forced_shared` (one anchor, tape still
stored), `joint` (one token-aligned record, tape derived), `selective` (per-revision
minimum). Every arm is charged the same metadata, pointer, source, window and tape bytes;
none of them may pick an anchor larger than 1.5× the revision, so the 2.5× decode contract
holds by construction.

## Results

| corpus | arm | total bytes | vs fixed | incremental bytes | full / delta | max decode |
|---|---|---:|---:|---:|---:|---:|
| AP | baseline_fixed | 2,000,299 | — | 1,269,189 | 464 / 221 | 2.00× |
| AP | independent | 1,769,269 | −11.55% | 1,038,159 | 257 / 428 | 2.46× |
| AP | forced_shared | 1,994,827 | −0.27% | 1,263,717 | 461 / 224 | 2.00× |
| AP | joint | 1,626,930 | −18.67% | 895,820 | 458 / 227 | 2.00× |
| AP | **selective** | **1,409,442** | **−29.54%** | 678,332 | 261 / 424 | 2.46× |
| Flask | baseline_fixed | 831,549 | — | 582,963 | 199 / 74 | 2.03× |
| Flask | independent | 557,646 | −32.94% | 309,060 | 84 / 189 | 2.41× |
| Flask | forced_shared | 831,549 | 0.00% | 582,963 | 199 / 74 | 2.03× |
| Flask | joint | 806,043 | −3.07% | 557,457 | 207 / 66 | 2.03× |
| Flask | **selective** | **545,610** | −34.39% | 297,024 | 86 / 187 | 2.41× |

Exactness is exhaustive, not sampled: every revision in every arm is reconstructed from its
record (685/685 and 273/273), and every $m$-gram delta for $m=1\ldots8$ is compared with a
brute-force oracle (5,480 and 2,184 comparisons). No mismatch.

### 1. The anchors disagree, and on documentation they almost never agree

| corpus | comparisons | source anchor = index anchor |
|---|---:|---:|
| AP NewsEdits | 483 | 266 (**55.1%**) |
| Flask docs | 199 | 16 (**8.0%**) |

This is the answer to the first question, and it is corpus-dependent in an informative way.
On news revisions the two layers mostly pick the same predecessor; on documentation
histories they pick the same one in 8% of cases. The premise of the research question holds
strongly exactly where the joint mechanism then fails to pay (§3).

### 2. Sharing an anchor identifier alone is worth nothing

`forced_shared` chooses one anchor for both layers and pays one pointer instead of two:
−0.27% on AP, 0.00% on Flask. Forcing agreement costs the layer that disagrees its better
anchor, and the pointer saving does not cover it. This is the empirical form of the rule
that an aligned identifier is not shared storage.

### 3. The joint record wins on news and loses on docs

`joint` eliminates the token tape and pays literal inflation for cutting on token
boundaries. Measured net:

| corpus | tape eliminated | literal inflation | net | joint vs fixed |
|---|---:|---:|---:|---:|
| AP | 696,024 B | 130,501 B | **+565,523 B** | −18.67% |
| Flask | 245,371 B | 221,699 B | **+23,672 B** | −3.07% |

On news the tape is about five times the inflation. On docs it is barely larger, and the
joint record ends up **worse than independent anchor selection** (806,043 vs 557,646 B).
R208 explains why: documentation edits change punctuation and whitespace at token
boundaries, so a token-aligned segmentation demotes far more blocks (4.27 per revision
against 3.23) and the literal stream grows by 473% instead of 54%.

### 4. Adaptive selection dominates every fixed choice

`selective` picks per revision and is never worse than any arm: −29.54% (AP) and −34.39%
(Flask) against the fixed baseline. It chooses `independent` for 264 AP revisions,
`joint` for 215 and `forced_shared` for 4; on Flask it chooses `independent` for 181,
`joint` for 16 and `forced_shared` for 2. Against the strongest feature-matched existing
architecture (`independent`), the gain is:

* **AP: −20.34%** (1,769,269 → 1,409,442 B)
* **Flask: −2.16%** (557,646 → 545,610 B)

### 5. Pareto, not a weighted proxy

The frontier moves rather than shifting along a fixed trade-off. On (total bytes, max
decode) the non-dominated set is **{joint, selective}** on both corpora: `baseline_fixed`,
`forced_shared` and `independent` are each dominated by one of them. `joint` is the
low-amplification point (2.00×) and `selective` the low-byte point (2.46× on AP, 2.41× on
Flask), and `selective` is the smaller arm at every decode ratio the archive contract
admits. Query bytes are identical across arms (median 9, p95 18) because the correction
windows are the same structure in every arm, so they cannot separate the arms and are not
used to.

## Promotion gate

The brief's target is ≥5% **additional** complete-archive saving against the strongest
feature-matched existing architecture, without substantial retrieval regression.

| corpus | vs `independent` | vs `baseline_fixed` | gate |
|---|---:|---:|---|
| AP NewsEdits | −20.34% | −29.54% | **met** |
| Flask docs | −2.16% | −34.39% | **not met against the stronger baseline** |

The mechanism is therefore **partially successful and not promoted**. It passes on one
corpus and fails on the other, and the failure is structural rather than a tuning miss
(R208). Retrieval was not measured, so "no retrieval regression" is unevaluated, not passed.

## What must not be claimed

* That joint selection gives a ≥5% saving generally. It gives 20.3% on AP and 2.2% on
  Flask against independent anchors.
* That sharing anchors is valuable on its own. It is worth −0.27% and 0.00%.
* That these totals are comparable with the paper's complete-archive figures. They are
  payload-level component costs on a fixed checkpoint schedule; `PAPER_FINAL_EVIDENCE.md`
  §2 measures something else.
* That the decode cost is unchanged. The tape is moved from storage to per-revision
  re-tokenization: 651 KB (AP) and 614 KB (Flask) of literals must be tokenized when a long
  phrase or a position is needed.

## Limitations

1. **Two corpora, one size each**, 685 and 273 revisions from 120 and 40 documents. The
   Flask slice uses fewer revisions than R206's 609, so it is not the same measurement.
2. **Fixed checkpoint schedule.** Absolute totals are not R151's, and the schedule is
   itself a lever (R209 measures 26.1% / 11.5% headroom on short documents).
3. **No retrieval measurement.** Query cost is modelled from stored bytes (§5 of the cost
   model); no latency, no ranking, no recall was measured.
4. **The token tape is a stand-in.** A production positional index stores per-term postings
   with positions; this prototype stores a token tape plus phrase-count windows. The
   conclusion about derivation should transfer, the exact byte totals will not.
5. **Two tokenizers, one process.** All copy verification is byte-exact, but the harness
   never crosses file boundaries, so nothing here tests multi-file atomicity.

## Next

R208 answers why the docs case fails and what the boundary condition actually is. R209 asks
whether adaptive selection needs learning, and where the remaining headroom is.
