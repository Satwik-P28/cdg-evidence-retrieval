# Final reviewer report (R245)

Role: skeptical reviewer in IR / compression / database systems. Each candidate contribution is
evaluated separately, then the top remaining objections are listed with severity and whether
the collected evidence resolves them.

## Contribution 1 — term-sliced anchor storage for a document-shared projection

**Originality: low-medium.** The space is He–Suel's (versioned positional indexes with
fragment deltas), the blocking is Lucene's/PISA's, the map composition is the programme's
own R219. What is not in the literature as read here is the specific combination (term-major
anchor slices + one composed monotone map per revision + term-major absolute exceptions,
directory-free arithmetic blocks) and the equal-budget measurement. **Verdict: an
engineering variant with a real measurement, not a new primitive.**

**Rigor: adequate, with named gaps.** Strengths: feature-matched control with the best
implementation; identical workload/oracle/stage boundaries; equal byte-bounded cache with
explicit charges; complete finalized file sizes (not payload sums); zero parity and
false-negative discrepancies in every cell; independent oracle at 9,028,300 + 930,657 cells;
20 adversarial tests including corruption and no-future-information. Gaps: one pass per arm;
no confidence intervals; the state-of-the-art codec is absent; the two "holdout" corpora are
previously examined. **Verdict: internally sound, externally unbenchmarked.**

**Significance: medium.** It converts an unusable representation (2.5× the control's P95,
169 kB activated per term) into a usable trade-off (1.79× P95, 10.5 kB per term, −19% bytes).
For a paper whose claim is "19% smaller archive, 1.8× slower tail", that is a defensible
systems result; for a claim of "competitive latency", it is not.

## Contribution 2 — output-sensitive projection bound

**Originality: medium.** `O(a log I + a + e + o)` is close to what anyone would expect from
the construction; the value is that it is *stated*, *conditional on named assumptions*, and
*demonstrated against the obvious confound* (1000× document length → 1.06× time). Related
bounds for rank/select exist; this audit did not find this statement for occurrence
projection. **Verdict: a small, honest theoretical statement — do not inflate it into a
theorem about retrieval.**

**Rigor.** One synthetic construction with four documents, plus real-corpus evidence that
cannot separate `L` from `a`. The proof of the bound is a one-paragraph counting argument.
That is proportionate to the claim, and the report says the length-controlled test is not
dataset evidence. **Verdict: acceptable if presented as a conditional statement.**

## Contribution 3 — per-term resource contract with a measured storage price

**Originality: medium-low.** Per-query decode budgeting exists; per-*term* activation with an
additive term and a measured frontier is a formulation, not a capability. The measured curve
(169 kB → 10.5 kB for 2.8% more bytes, → 0.9 kB for 24.5%) is the useful part.
**Verdict: a measurement, not a mechanism.** The claim that jointly certifying source and
index access buys something new is **not supported** and must not be made.

## Top remaining objections

| # | objection | severity | resolved? |
|---|---|---|---|
| 1 | The projection is slower than the control at equal memory; the "win" is storage-only. | **high** | **No, and it is reported as such.** 1.79× P95 at −19.1% bytes; `SL64` at −20.00% is 2.43×. |
| 2 | No external compressed-index baseline (PISA/Lucene/EF). Byte numbers are a lower bound; latency includes Python varint decoding. | **high** | **No.** Not executable offline. Stated in every results file. |
| 3 | Only two corpora, both previously examined; no prospective corpus; ~1 anchor per document, so multi-anchor projection is barely exercised. | **high** | **No.** Tier 3 only; generalization report forbids the claim. |
| 4 | Single pass per arm; P95 varies 12% between runs; no CIs; 696 instances over 120 documents are not independent observations. | medium | **Partly.** Variation measured and every headline exceeds 20%. No CI computed — that is a gap. |
| 5 | The residual latency gap is dominated by multi-term phrases (6.18×), i.e. the mechanism is weakest exactly where positional indexes are most useful. | medium | **Identified, not fixed.** R236 §4 names the fix (shared geometry per phrase) and does not claim it. |
| 6 | Storage saving depends on how `k` and `K` are chosen; both were swept/fixed on the evaluation corpus. | medium | **Partly.** `k` is swept and reported in full; `K = 8` is inherited, not tuned here. But the sweep is on the evaluation workload, so "configuration freezing" is not fully satisfied. |
| 7 | Exception volume (144,108 positions) is 61% of the anchor set and is not bounded by any theory; a corpus with poorer alignment could lose the storage advantage. | medium | **No.** Unbounded and unmodelled; would need a cross-domain run. |
| 8 | `SC` (true random access without per-frame cost) was built and verified but not benchmarked, so the "framing is the price of isolation" claim rests on storage, not latency. | low | **Acknowledged.** Its storage result is reported; the latency claim is not made. |
| 9 | Dedup, native decoding and joint admission are all untested, so the negative results are inapplicability results, not refutations. | low | **Yes** — labelled N51/N54/N55-N56 accordingly. |
| 10 | The claim "the profile's dominant cost disappears" is inferred from the removal of `decode_vector` calls, not from a re-profile. | low-medium | **Partly.** The zero-cache 124,968 → 6,562 µs fall is the direct evidence; no fresh profile was taken. |

## Publication recommendation

* As a **systems/measurement contribution** (equal-budget frontier for a projected positional
  archive): publishable at a venue that values careful negative and trade-off results, with
  objections 1–3 stated in the abstract's scope sentence.
* As a **new algorithm**: not publishable. The originality audit says so explicitly.
* As an **addition to the ACMSE submission**: no. The ACMSE paper's claims are unchanged and
  independent; adding a 1.8×-slower tail would weaken it. The manuscript brief lists only
  optional, evidence-backed refinements.
* **Do not** present the resource-contract formulation as a new capability, and **do not**
  present the length-independence result as a retrieval theorem.
