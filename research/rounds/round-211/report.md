# R211 — Audit and repair of the R207–R209 foundation

The audit inspected the code, not the reports. Six of the eight defects the brief named were
real, two were worse than described, and one finding (the retokenization baseline) removes
the premise the previous programme was built on. Every number below comes from
`experiments/round-211/{audit,run2}.py` and the JSON they write; the old numbers are quoted
from `experiments/round-207/results-*.json`.

Branch `research/round-211-audit`. Commit `b6bf601` is the audited state. Nothing on
`publication/acmse-2027` was touched.

---

## 1. Boundary classification: the 73–80% claim is withdrawn

`joint.boundary_damage` counted a copy head as damaged whenever the offset was not a token
*start*, and a tail whenever it was not a token *end*. That counts three harmless cases as
damage: cuts inside separators, cuts at the document start, and cuts at the document end.

| corpus | boundaries | R208 "cut" | strict token-interior | withdrawn |
|---|---:|---:|---:|---|
| AP NewsEdits | 9,222 | 7,418 (80.44%) | 936 (10.15%) | 70.3 points |
| Flask docs | 3,862 | 2,814 (72.86%) | 331 (8.57%) | 64.3 points |

Classification of all 13,084 copy boundaries:

| class | AP | Flask | meaning |
|---|---:|---:|---|
| token start | 3,298 | 1,053 | exact |
| token end | 3,734 | 1,034 | exact |
| separator | 538 | 1,106 | harmless: every token in the fragment is intact |
| document start | 411 | 177 | exact |
| document end | 305 | 161 | exact |
| **token interior** | **936** | **331** | the only class that damages a token |

Repair bytes genuinely required (extend the fragment to the token boundary, only for
interior cuts): **535 B** on AP (R208 claimed 31,788 B) and **108 B** on Flask (claimed
18,015 B). The old figure was the distance to the *previous* token start, which is large
for separator positions and meaningless for document edges.

Revisions containing at least one interior boundary: **183 / 438** (41.8%) on AP and
**111 / 191** (58.1%) on Flask. So a per-boundary rate near 10% coexists with a per-revision
rate near half: most revisions touch at least one token, but most boundaries are safe.

Actual tokenization was measured, not inferred: for each fragment the fragment's own token
sequence was compared with the document tokens wholly inside its byte span. They differ in
exactly **936 / 4,611** fragments on AP and **331 / 1,931** on Flask — the same counts as the
interior class, which is the consistency check that the classification is not off by one.

**Withdrawn:** "80.4% / 72.9% of byte-copy boundaries fall inside a token". It was a
definition artifact.

---

## 2. Independent decoding

`joint_ids(payload, base, base_ids, raw_ids)` took the target token ids and sliced
`raw_ids[c:c+d]` for every literal cell. The decoder therefore could not run on a reopened
archive.

Measured: given a `Trap` sequence that raises on any subscript, the R207 decoder **fails**
and the corrected decoder returns the correct ids (`audit-*.json → decoding`). The corrected
`joint_ids` takes `(payload, base, base_ids, vocab)` and recovers literal tokens by
re-tokenizing the literal bytes and looking them up in the archive vocabulary; the record's
stored token count is checked, so a cell that re-tokenizes to a different number of tokens
fails loudly.

A fresh-process test writes a five-revision archive to SQLite, discards every in-memory
structure, and decodes it in a separate interpreter that receives only the file
(`test_fresh_process_decodes_from_a_persisted_archive`). It checks source sha256 and token
count for every revision.

---

## 3. Phrase identity: a 64-bit digest is not an identity

The R207 window format stores `blake2b(gram, digest_size=8)` plus a count, and the query path
looks phrases up by that digest.

* Natural collisions are unlikely: the birthday bound for a 1% chance is ≈ 6.07 × 10⁸
  distinct phrases, and the AP archive has 5.6 × 10⁵. Probability was never the problem.
* Verifiability is: the format cannot *detect* a collision, so "historical phrase
  frequencies remain exact" was an unverified assertion.
* Forced collision: with the digest pinned to a constant, `encode_windows` produces **one**
  key for **270** distinct 2-grams (`audit-*.json → phrases`). The format silently merges
  them. The corrected dictionary assigns 270 distinct ids and the test asserts it.

Corrected representation: `PhraseDict`, a dictionary of canonical token tuples. A hash
selects a bucket; identity is decided by tuple equality, and every bucket hit that is not an
equality is counted (`pd.collisions`) rather than ignored. The dictionary is serialized
(`uvarint count`, then length + ids per phrase) and charged.

Cost, per corpus, charged once per archive and once per arm respectively:

| item | AP | Flask |
|---|---:|---:|
| vocabulary (serialized, compressed) | 56,198 B | 14,525 B |
| phrase dictionary, baseline arm | 8,954 B | 46,990 B |
| phrase dictionary, joint arm | 11,308 B | 58,272 B |
| R207 charge for either | **0 B** | **0 B** |

The dictionary is built only from windows an arm actually stores. Charging one built from
every candidate anchor overcharges by the anchor fan-out; charging none, as R207 did, hides
the cost entirely.

---

## 4. Accounting

| defect in R207 | measured | fixed |
|---|---|---|
| `token_derivation_exact=True` written for every row without deriving tokens | hardcoded (`boundary.py`) | removed; derivations are counted only when `joint_ids` runs |
| `reconstructions += 1` without decoding | every arm, every revision | decode + sha256 comparison per stored revision |
| `phrase_oracles += 1` without an oracle | every arm, every revision | decode stored windows, compare with the brute-force delta |
| mean decode ratio divided by all revisions | full frames never add a ratio | denominator = all revisions, full frame = 1.0 |
| `tape_eliminated` charged to any delta anchor in `selective` | counts elimination for arms that stored a tape | counted only when the joint record is stored |
| mixed arm recorded the source anchor's tape/records | independent arm | source structure from the source anchor, index structure from the index anchor, each charged |
| vocabulary never serialized | 56,198 / 14,525 B uncharged | charged to every arm |
| phrase dictionary never charged | see above | charged per arm |
| pointer cost outside the choice cost | extra pointer free at choice time | pointer charged inside `choose` |

The audit also found two defects the brief did not list:

* **Empty and punctuation-only revisions could not be encoded.** With no tokens, the opcode
  list is empty, so the R207 record covered zero bytes and `joint_encode` raised. The
  corrected encoder emits a literal cell for any uncovered byte range and handles the
  zero-token document.
* **Truncation and corruption.** A truncated record now raises (`ZstdError` or a range
  error) instead of an `IndexError`; a corrupted literal blob decodes to *different bytes
  without an error*, so the archive must verify a stored sha256. The run does.

Empty, whitespace-only, punctuation-only and non-ASCII inputs all round-trip byte-exactly.
The tokenizer is ASCII (`[A-Za-z0-9_]+`, ASCII case fold); `naïve café` tokenizes to
`na, ve, caf`. This is a restricted experiment and is labelled as one everywhere; it is not
SQLite `unicode61`.

---

## 5. Admission contracts

Both are now enforced before an anchor can be used:

* logical decoded source bytes ≤ 2.5 × requested source bytes — max 2.46 (AP selective),
  2.41 (Flask selective);
* activated compressed-frame bytes ≤ 1.5 × independently compressed requested source —
  max 1.39 (AP), 1.30 (Flask).

The second needed a definition. *Activated frames* are the compressed frames of **other**
revisions that must be decompressed (here: the anchor's); the revision's own literal blob is
the requested payload, not an activated frame. Including the blob rejected 105 of 199 Flask
anchors for no reason — an anchor whose own revision is 1.4× larger would fail the contract
despite nothing being activated. With the definition above the contract is a real constraint
(max 1.53 observed before filtering) and R151's meaning is preserved.

---

## 6. Corrected R207 results

Six arms. The five R207 arms keep their definitions; `retokenize` is the mandatory
retokenization baseline (arm E of R212).

| corpus | arm | R211 total | R207 total | change | vs baseline |
|---|---|---:|---:|---:|---:|
| AP | baseline_fixed | 2,057,925 | 2,000,299 | +2.88% | — |
| AP | independent | 1,827,584 | 1,769,269 | +3.30% | −11.19% |
| AP | forced_shared | 2,052,317 | 1,994,827 | +2.88% | −0.27% |
| AP | joint | 1,668,236 | 1,626,930 | +2.54% | −18.94% |
| AP | selective | 1,466,529 | 1,409,442 | +4.05% | −28.74% |
| AP | **retokenize** | **1,124,411** | — | — | **−45.36%** |
| Flask | baseline_fixed | 853,890 | 831,549 | +2.69% | — |
| Flask | independent | 572,409 | 557,646 | +2.65% | −32.96% |
| Flask | forced_shared | 853,289 | 831,549 | +2.62% | −0.07% |
| Flask | joint | 760,539 | 806,043 | −5.65% | −10.93% |
| Flask | selective | 555,865 | 545,610 | +1.88% | −34.90% |
| Flask | **retokenize** | **325,207** | — | — | **−61.92%** |

Totals are complete archives: payload + vocabulary + phrase dictionary. Every arm decodes
every revision (685 AP, 273 Flask) and every stored window payload is checked against the
brute-force delta.

What changes in the R207 conclusions:

* **Retained:** joint selection beats independent anchors on AP (−18.94% vs −11.19% against
  baseline) and not on Flask (joint −10.93%, independent −32.96%). The corpus split is real.
* **Retained:** forcing one anchor is worthless (−0.27% / −0.07%).
* **Corrected:** the Flask joint arm is less bad than R207 reported (−10.93%, not −3.07%)
  once its windows are encoded with ids instead of digests, and correspondingly the
  independent arm's advantage is smaller than reported.
* **Corrected:** anchor agreement between the source-optimal and index-optimal anchors is
  **90.1% (AP)** and **98.7% (Flask)** when both layers are restricted to delta anchors and
  windows are costed exactly — not R207's 55.1% / 8.0%. R207's divergence was an artifact of
  its 8-byte-per-gram window costing, which made the index layer prefer different anchors.
  The premise "the two layers structurally disagree about anchors" does not survive.

---

## 7. The retokenization baseline removes the premise

Arm E stores the byte-optimal source structure and **no index structure at all**. Tokens are
recovered by decoding the revision and tokenizing its bytes, which is exact by construction
because the bytes are the source. It needs the vocabulary (to map bytes to ids) and nothing
else: no tape, no windows, no phrase dictionary.

Measured on the same corpora it is the smallest archive by a wide margin:

* AP: 1,124,411 B vs 1,466,529 B for the best indexed arm — **23.4% smaller**;
* Flask: 325,207 B vs 555,865 B — **41.5% smaller**.

So the R207 "tape elimination" saving (696,024 B AP, 245,371 B Flask) is not a property of
the joint representation. A trivial baseline eliminates the tape for nothing, exactly, and
saves more, because it also avoids the correction windows and the phrase dictionary.

The joint representation is not thereby worthless — E pays decompression and tokenization on
every query, while a stored index does not — but **on storage bytes the comparison is
decided**, and any future claim for a joint or boundary-state representation has to be a
claim about query latency. R211 did not measure latency, so it cannot and does not make that
claim.

---

## 8. Decision on R212–R216

* **R212 (boundary-state tokenization):** the measurement it was designed to make has
  changed shape. Only ~10% of boundaries are token-interior and the repair bill is 535 B /
  108 B, so byte-optimal scripts are almost token-safe already; and arm E shows a
  token-tape-free archive with zero boundary metadata. Running six storage arms would
  reproduce the ordering in §7. The remaining question is latency, which belongs to R214.
  **Merge R212 into R214** and keep the compositional summary only as a candidate index
  structure to be measured against E on query time.
* **R213 (composable phrase statistics):** the same. Exact phrase windows + dictionary
  already lose to a per-revision tape on storage; E removes them entirely. Phrase summaries
  can only be justified by query latency. **Defer to R214.**
* **R214 (persistent searchable archive):** **justified, with E as the baseline.** The
  question is now explicit and measurable: does a stored index buy enough query latency to
  justify its bytes against decode-and-retokenize? That is a real storage/latency frontier
  rather than a tape-elimination story.
* **R215 (checkpoints):** unaffected in principle, but the R209 separability result was not
  re-verified under corrected accounting and must be re-run before any schedule work.
* **R216 (external validation):** gated on R214 as written.

This is a negative result for the programme as specified, and it is recorded as one
(`research/NEGATIVE_RESULTS.md`, N16–N18). The audit cost one round and removed a premise
that four rounds of optimisation would have been built on.

---

## 9. Limitations

* Storage bytes only. No query, latency, RSS or append measurement was made, so nothing here
  says E is a better *archive*, only that it is a smaller one.
* Two corpora, one tokenizer (ASCII), one checkpoint schedule, depth-1 anchor chains.
* The phrase dictionary cost depends on the encoding used (length-prefixed tuples). A
  different exact encoding would move the numbers; the ordering against arm E would not
  change, because E has no dictionary at all.
* The corrected boundary audit classifies boundaries of the greedy script `choose_script`
  produces. A different script matcher would produce different boundaries.
* The R209 separability and schedule numbers are quoted, not re-derived.
