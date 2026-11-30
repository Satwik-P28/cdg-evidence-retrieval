# INDEPENDENT_REVIEW.md — R242

This is an **internal adversarial review**, written by the same agent that produced the
round. It is not an independent human review and must not be described as one (L18
remains PENDING). Its value is that it tries to fail the round's own claims using the
committed files.

## 1. What was attacked, and with what

| attack | instrument | outcome |
|---|---|---|
| Are the R240 defects real? | `validation/r242_audit.py` runs the production path and measures (D1–D9) | 7 confirmed, 1 resolved by specification, 1 pass |
| Do the corrected CDC arms actually reconstruct? | every revision rebuilt from the re-read image; component sum checked | 355/355, 395/395, 609/609 exact; residual 0 |
| Is the CDC decode ratio honest? | separate `logical`, `decompressor_output` and `activation` fields; whole-store control | whole-store 4,084–68,042× despite a reported ratio near 1.0 in R240 |
| Is the Git arm reading real sizes? | fixture with known depths; `cat-file` cross-check; instruction inflation | fixture passes; `verify-pack` size column shown wrong (2,065 vs 28,793 B) |
| Is the prefix claim checkable? | independent Node implementation, no production imports | 954 entries, 1,354 receipts, 2,308 prefixes, 0 failures; 200/200 corruptions rejected |
| Is the NaN defect fixed in the path that is used? | hardened `strict_verify` routed through every R242 check | NaN rejected; 133 committed files scanned, 0 non-finite |
| Does the hybrid beat both parents? | 9 cells, exact reconstruction, both budgets | no; CDG smaller in 9/9 |
| Is the Wikipedia holdout prospective? | fetcher committed before fetch; digests in manifest | yes; 3 API-withheld revisions recorded as skipped |
| Does the artifact reproduce elsewhere? | clean `git archive` extraction, fresh venv, rebuilt extensions | extensions byte-identical; reference byte-identical |
| Can a missing or altered result pass? | `validation/r242_verify.py`, fail-closed, 20 files | PASS with 0 errors; unclassified files are failures |

## 2. Findings that would survive into a review

1. **The headline representation claim is narrower than R240 implied.** CDG is smaller
   than every *individually addressable* CDC arm, but not smaller than the whole-store
   control on flaskdocs (257,584 vs 879,533 B). The whole-store arm is inadmissible on
   decode (68,042×), so the claim is defensible only with that qualifier attached.
2. **One of eight Wikipedia articles reverses the direction.** On
   *Content-addressable storage*, gear-512 is 2.4× smaller than CDG. The aggregate is
   favourable, the per-article claim is not universal.
3. **Timing evidence does not meet L10.** One run per arm, warm cache, no
   counterbalancing. Any sentence implying a speedup or a device-level result must go.
4. **Segmented Git decode on flaskdocs is unmeasured.** The field is 0.0; the report
   says so instead of treating it as free.
5. **The gate has historical holes.** D5 (no R240 factorial/pack row), D6
   (`run_record.py` rejects arguments after `--`), D8 (control suite exits 0 while
   reporting defects) are confirmed and not repaired in the frozen modules. They do not
   change a number, but they weaken "the gate would catch this".
6. **No CI conclusion exists.** The workflow is committed; it was not observed to run.
7. **Novelty is not established by a literature search.** Nearest systems are named and
   the claims are re-scoped, but R242 ran no systematic external search; L12 is partial.
8. **Human reproduction is absent.** No signature, affiliation or reviewer identity is
   invented.

## 3. What the round can defend in one sentence

"Under one byte accounting, with every revision reconstructed from disk and an
independent implementation reproducing every receipt, the bounded-anchor source policy
is smaller than every individually addressable content-defined-chunking arm on three
documentation corpora and on seven of eight new Wikipedia articles, while native Git
packs are smaller only at 10.4–23.3× worst-case decode, which the manuscript's own
budget excludes."

Anything stronger — universal superiority, a speedup, a TimIR service reproduction, a
human-independent verification — is not supported by these files.

## 4. Scorecard

| dimension | score (0–5) | reason |
|---|---:|---|
| specification fidelity | 4 | phases executed; P1/P2 items reported incomplete rather than faked |
| correctness of measurements | 5 | every arm reconstructs; defects reproduced before repair |
| reproducibility | 4 | clean extraction identical; no second OS/arch, no CI observation |
| statistical strength | 2 | single-run timings; no repetitions |
| independence | 2 | independent implementation, not independent author or reviewer |
| honesty about limits | 5 | failures, exceptions and unmeasured fields are named in place |

## 5. Required before submission

* Run L10 properly or delete every timing sentence that implies more than description.
* Obtain a real CI run conclusion for the committed workflow, or state that none exists.
* Complete the literature positioning in L12 or leave the contribution claim at
  "engineering contract, measured", with no novelty assertion.
* Keep the negative hybrid result and the WikECD mechanism in the paper; removing them
  would be selective reporting.
