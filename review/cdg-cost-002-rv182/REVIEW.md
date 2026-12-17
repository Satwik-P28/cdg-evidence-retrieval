# CDG-COST-002 — independent reproduction review (rv182)

Reviewed head: `6dc8125acbb89b3b5728a0b9542f4a6c18c36e81`
("Correct the CDG-COST-002 record and model against review rv181").
Branch `freebuff/aa61864f43990c0c8cbeb7e6`, files under `research/cdg-cost-002/`,
draft PR #181.

Review PR: #184, draft, against `main`. This review grants no merge clearance.

I did not run this experiment and I did not trust its report. Every number
below comes from the six committed result files, `setup.json`,
`controls*.json`, `public-equivalence.json` and `build-facts.json`, read by
`review/cdg-cost-002-rv182/recompute.py`, which imports nothing from the
author's code and implements its own ordinary least squares. The only author
program I executed is `cost_model.py`, and only to test the byte-identity
claim in item 7. Zero spend, no paid API, no new measurement, no external
data. I edited no author file, merged nothing and force-pushed nothing.

## Verdict for this head

**ACCEPT WITH CHANGES.** The three rv181 blockers are genuinely fixed, and
every required statistic reproduces from the committed files. Ten changes
remain; R-1 to R-10 below are all required before the record can be called
accepted. This is not merge clearance.

---

## 1. Cell counts — reproduce

| file | cells | equivalent | per class per file | pairs per cell |
|---|---:|---:|---:|---:|
| `cost-r1-dropped.json` | 90 | 90 | 18 | 8 |
| `cost-r1-warm.json` | 90 | 90 | 18 | 8 |
| `cost-r2-dropped.json` | 90 | 90 | 18 | 8 |
| `cost-r2-warm.json` | 90 | 90 | 18 | 8 |
| `cost-r3-dropped.json` | 90 | 90 | 18 | 8 |
| `cost-r3-warm.json` | 90 | 90 | 18 | 8 |

540 cells in total. Each of the ten class-and-profile aggregates holds 54
cells, all 54 equivalent (18 cells × 3 rounds). Every cell reports 8 pairs and
0 mismatched pairs. No malformed cell. The committed figure of 540 and the
per-class figure of 54 reproduce, and the earlier 324 does not.

## 2. The corrected equation — consistent with the code, with one definition
   error

* **`C_full = o_f`.** `measure.py` writes `t_full_us_median` for the full arm
  of a cell; `cost_model.py` sets `o_f` to the median of those 54 values for a
  class and profile. `o_f` therefore is the measured median of the full arm and
  already contains the frame read and the full decode. Writing
  `C_full = o_f` is consistent with what `o_f` is measured to be. Reproduced:
  S1 575.4, S2 2,048.3, S3 7,500.1, S4 27,787.9, S5 105,126.2 µs (warm).
* **Units of equation (2).** `o_p` µs; `κ·k` = µs/token × token = µs;
  `v_S` µs; `q` µs; `χ·D` = µs/B × B = µs; `A/ρ` = (µs per frame) / (queries
  per frame) = µs per query. Every term is microseconds. Consistent.
* **The per-block term.** `β_meas = R̄·(c_r + d_R) + v_R` µs per block and
  `χ̂ = c_r + d_R + v_R/R̄ = β/R̄` µs per byte. The `d_R` × region-size product
  is applied, in the record and in the code
  (`beta_measured_composition_us_per_block`, `chi_predicted_us_per_byte`).
  Reproduced for the warm profile: β_meas 52.4 / 82.7 / 111.7 / 211.1 / 638.8
  µs per block and χ̂ 0.4797 / 0.4516 / 0.4228 / 0.4101 / 0.3910 µs/B.
* **Fit target.** The code fits `t_partial_us_median − v_S − q` on regressors
  `k` and `b_frame_ranges`. `v_S` and `q` are therefore stated once and
  subtracted once. Reproduced.
* **Defect.** Equation (2)'s `D` is described in §3 as
  "counted read ranges, `e·R̄` + header + **entries**". The fitted regressor is
  `decomposition.b_frame_ranges`, i.e. header + region bytes **only**; the
  side-car entry bytes (`b_entries`, 244–2,884 B) are not in it. The ranges the
  report prints (79–671, 135–2,293, 150–7,939, 188–27,813, 530–102,941) are
  exactly the `b_frame_ranges` ranges; adding the entries gives 323–1,047,
  396–2,977, 482–9,371, 564–30,301 and 906–105,825. Counting the entries in
  `D` would also double-count them, because they are read inside the index call
  `v_S`, which the fit target subtracts. The text and the code disagree in
  exactly the way R-B2 did. See R-3.
* **Defect.** Amendment 2 §2 defines `β = R̄·(c_r + d_R) + v_R` (measured), and
  in the same section defines the fitted `β = χ·R̄`. Equation (5) then uses
  `β` without saying which. The report and the code use the fitted `χ·R̄`
  (49.0 / 88.4 / 117.2 / 240.9 / 792.5), and report the measured composition
  separately. One definition is needed. See R-7.

## 3. Every reported statistic — reproduces, with four exceptions

Warm `o_p`, `κ`, `χ`, `β`, `o_f` (§3 table), each recomputed independently:

| class | `o_p` | `κ` | `χ` | `β` (fit) | `β_meas` | `o_f` |
|---|---:|---:|---:|---:|---:|---:|
| S1 | 68.0 | 1.99 | 0.4484 | 49.0 | 52.4 | 575.4 |
| S2 | 45.9 | 2.57 | 0.4828 | 88.4 | 82.7 | 2,048.3 |
| S3 | 79.0 | 4.10 | 0.4438 | 117.2 | 111.7 | 7,500.1 |
| S4 | 15.4 | 5.50 | 0.4679 | 240.9 | 211.1 | 27,787.9 |
| S5 | −390.1 | 3.02 | 0.4851 | 792.5 | 638.8 | 105,126.2 |

θ\* at `k = 1`, dropped profile, and the frame-size floor (§7.3), each
recomputed independently (θ\* = (o_f − o_p − κ·k − v_S − q − A/ρ)/χ / F, and
`F_min` = (o_p + κ·k + v_S + q + A/ρ + β)/(c_r + c_df)):

| class | θ\* ρ=1 | ρ=10 | ρ=100 | F_min ρ=1 | ρ=10 | ρ=100 |
|---|---:|---:|---:|---:|---:|---:|
| S1 | no win | no win | 0.182 | 70.8 KB | 7.4 KB | 1.0 KB |
| S2 | no win | no win | 0.870 | 52.5 KB | 5.7 KB | 1.0 KB |
| S3 | no win | 0.565 | 0.982 | 68.2 KB | 7.4 KB | 1.3 KB |
| S4 | no win | 0.721 | 0.971 | 162.7 KB | 17.1 KB | 2.5 KB |
| S5 | no win | 0.780 | 0.912 | 359.6 KB | 37.2 KB | 5.0 KB |

"no win" is correct where the implied byte budget is negative (S1 at ρ=1 and
ρ=10, S2 at ρ=1 and ρ=10, S3–S5 at ρ=1); the remaining values match §7.3 to
three decimals. Also reproduced: the §6.2 warm and dropped ratio tables (all 60
cells), `θ` for every level, the §6.4 resident table, the §7.2 reuse
break-evens (85/14/4.5/2.8/1.6, 92/15/5.1/3.1/1.8, 231/19/5.5/3.0/1.7,
never/never/133/13.2/3.3), the §7.1 measured crossings (0.536 / 0.536 and
0.511 / 0.505, none at S3–S5), the fit quality (R² 0.836/0.995/0.9996/0.9996/
0.9989 warm; residual SD 78.8/50.4/49.4/145.5/635.9 µs; largest residual 439/
331/114/357/1,510 µs), the side-car shares, the `A` table and ranges, and the
resources (259.8 s wall, 235.3 s CPU, 501.0 MB read, 58.8 MB peak — the six
files hold cumulative counters, so the totals are the last file's values, not
their sum).

Four reported values do not reproduce:

* **R-1.** §3: "the full decode costs **22× (S1, dropped) to 4,001× (S5,
  warm)** the read of the same byte". S1 dropped reproduces (21.9×), S5 warm
  does not: `c_df/c_r` = **4,008.0** (0.48049 / 0.00011988). The pre-review head
  said 4,008 and was right; this correction changed a correct value to a wrong
  one.
* **R-2.** §1: "Paired ratios run from **0.0034 to 1.222** — a **292×** win to
  an **18%** loss". The minimum cell ratio is 0.003412469 (293.0× win) and the
  maximum is 1.222285867 (22.2% loss). Neither 292× nor 18% reproduces; the
  range endpoints themselves are right.
* **R-4.** §7.2: "At S1 a single-use frame is 36.8 ms of publication against a
  **415 µs** per-query saving: **91 uses**." The measured S1/rand1 warm median
  saving is **433.6 µs**, and 36,771.468/433.6 = **84.8**, i.e. 85, which is
  what §7.2's own table prints. 415 µs and 91 uses do not reproduce.
* **R-6.** §3: `e` blocks fetched "≤ **12**" at S2. One committed cell fetched
  **13** blocks (`n_blocks` is 12 for two S2 frames and 13 for the third).

## 4. The distinctions the record must keep

* Measured (timed call or counted byte), interpolated (the §7.1 crossing,
  explicitly interpolated between levels), fitted (`o_p`, `κ`, `χ`, `β`) and
  predicted (`F_min`) are separated in §3 and §8.1, and the labels match the
  code. That part is correct.
* The frame-size floor is correctly described in §3 and §8.1.2 as "a
  **prediction of the fitted model** at this representation's measured
  coefficients, not a lower bound for another layout", with the explicit reason
  ("another layout has another `o_p`, `κ` and `β`"). That is the required
  representation-specific form.
* The distinction is not held everywhere. §8 is titled "Stage G — the bound
  this record defends"; §8.4 is titled "The bound, in one sentence" and opens
  with a universal claim: "**Any partial-read mechanism must pay a per-query
  fixed cost and a per-frame preprocessing cost; the crossover therefore exists
  in a region set by …**". A universal statement about any mechanism is not a
  measurement of this representation. §8.4 also calls its region "**The
  measured region**" while that region's "reuse rate above about 5" and the
  16 KB boundary are model-derived, not measured. See R-10.
* No novelty is claimed. §4 says the screen's negative result "is not a novelty
  certificate", that the record "makes no claim that such a statement is absent
  from the literature", that "the equation's shape is borrowed, not claimed",
  and that "the record does not claim that either term is new"; §9.7 repeats
  "No claim of novelty for the model shape." Correct.

## 5. The three passages that over-claimed novelty

The earlier head said the crossover "is not already characterised in the
literature", that "no partial method of this class can win, whatever its index
layout, because the floor is a lower bound", and that "the block and per-token
terms are the contribution". The replacements:

1. §4, first paragraph: "The screen found no work that states this crossover
   for this representation. … No screened work states a per-query
   partial-versus-whole rule with a measured cold state and a measured warm
   state for a local content-addressed store with this positional side-car. A
   screen that finds nothing is not a novelty certificate … and this record
   makes no claim that such a statement is absent from the literature."
2. §4, second paragraph: "The claim therefore narrows to what this record
   measures … The prior art's cheapest unit is the block; this side-car also
   pays per token id. The record does not claim that either term is new."
3. §8.1: "the fitted model puts a crossover at every frame size where … this is
   the model's extrapolation in `F`, not a measurement at that size"; "the
   fitted model, at this class's own measured coefficients, predicts no win for
   this mechanism on this machine and profile. That is an empirical prediction
   about this representation and these fitted costs, not a lower bound on any
   index layout".

All three now state what was screened or measured, limit the claim to this
representation, and disclaim novelty. They match the authorised
representation-specific empirical form. The remaining §8.4 wording (R-10) is a
fourth passage of the same family that was not replaced.

## 6. Statistics that cannot be reconstructed at all

The six measurement files store per-cell summaries only:
`t_full_us_median`, `t_partial_us_median`, `ratio_median`, `ratio_ci`,
`partial_faster_pairs`, `warm_*_us_median`, `warm_ratio`, and counts. The eight
pair latencies per cell and the two resident repeats were **not committed**,
and neither were the controls' 40 pairs nor the 15 `setup.json` samples.

Not reconstructable, therefore not accepted on the record's word:

* the median paired ratio of any cell — only the author's stored value;
* every 95% bootstrap interval (`ratio_ci`) in the six files; the brackets
  §6.3 prints are per-level min/max of stored cell medians, so those do
  reproduce;
* `partial_faster_pairs` (of 8) for every cell;
* per-pair equivalence — only the boolean and the mismatch count are stored;
* the four control arms' 95% intervals, and therefore the **0.0032 resolution
  floor** derived from the null arm's half-width; the floor is checkable only
  against a stored interval, not recomputable;
* the resident ratios, which are computed from stored medians and cannot be
  checked against a sample.

Reconstructable from the stored summaries (and reconstructed in §3 above):
`o_p`, `κ`, `χ`, `β`, `o_f`, `c_r`, `c_df`, `d_R`, `v_S`, `q`, `v_R`, `R̄`,
`θ` per cell, the per-level medians of §6.2, the §7.1 measured crossing, the
§7.2 break-evens, θ\* and `F_min`. The record does not say that the intervals
and pair counts rest on uncommitted samples. See R-9.

## 7. Protocol integrity and the second analysis run — reproduce

* `PROTOCOL.md` sha256 = `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a`,
  identical to the hash recorded in §10 and amendment 2. The blob is identical
  from its freeze commit `a596b8d` to the reviewed head (`git diff` empty), and
  all six measurement files plus `setup.json` carry that hash.
* `PROTOCOL-AMENDMENT-1.md` sha256 =
  `f15ca35da02644afe7b876a5cdca1b65cfb13e722e685eb058ea4686c497db5b`, identical
  to the recorded hash, both at its commit `85136c5` and at the head. It was
  added at `85136c5`; the measured files were added at `ff61116`, which comes
  after it. The "before any measured run" claim holds for the commit order.
* `PROTOCOL-AMENDMENT-2.md` sha256 =
  `03238ce348217ada9f904fc3802f58b99ffff54f6f1ad870dbd960976cadeb64`, identical
  to §10. It states in its header, in plain words, that it "was written after
  the measured run, so unlike amendment 1 it is **not pre-registration**: it is
  a correction to a rule that the evidence showed to be wrong, and it is
  disclosed as such." Correct.
* A second run of the analysis is byte-identical. `cost_model.py` run twice in
  a clean extraction produced sha256
  `e34a2582740cbfe947448a9baa6e14f6e3eb48054c69f9e6f8ac6304c2077d44` both times,
  equal to the committed `results/cost-model.json` and to §10, with identical
  stdout.
* All fifteen `results/*.json` hashes in §10 match the committed files.

---

## 8. Remaining blockers

**R-1.** §3: replace "4,001× (S5, warm)" with **4,008×**. The corrected text
must not introduce a value that fails to reproduce.

**R-2.** §1: replace "292× win to an 18% loss" with **293× win to a 22% loss**
(or state the two endpoints only).

**R-3.** §3, the `D` row: `D` is the frame bytes fetched, `e·R̄` block regions
plus the frame header, as counted in `decomposition.b_frame_ranges`; the
side-car entry bytes (`b_entries`) are read inside `v_S` and are not in `D`.
Remove "+ entries" and say so. Otherwise equation (2) and the code disagree
about the regressor, which is the R-B2 defect in a new place.

**R-4.** §7.2: replace "415 µs" and "91 uses" with the measured **433.6 µs**
and **85 uses** (36,771.468 / 433.6 = 84.8), consistent with the table.

**R-5.** §5.2 says "the resident-cache case in §6.4 is stated only where the
compared medians are above about 10 µs". §6.4 states ratios at medians of
3.57–4.99 µs (S1) and 4.31–6.94 µs (S2, S3). Either raise the threshold and
drop those rows, or delete the sentence and keep §6.4's own caveat. As written,
the record claims a guard it does not apply.

**R-6.** §3: S2 `e` cap is **13**, not 12. More generally, `S1` has 5- and
6-block frames and `S5` has 62- and 63-block frames; the §6.1 "blocks" column
is the first frame's value, not a class constant, and should say so.

**R-7.** Define `β` once. The report's headline per-block term is the fitted
`β = χ·R̄` (49.0–792.5 µs/block); the measured composition
`R̄·(c_r + d_R) + v_R` (52.4–638.8) is a check on it, not the same quantity.
Amendment 2 §2 currently uses the same symbol for both, and equation (5) is
ambiguous. State which `β` equation (5) uses (the fitted one, as the code
applies), and say that `F_min` therefore mixes a fitted block term with the
measured `c_r + c_df`. That mixing is disclosed but not named.

**R-8.** §3 must say where the "measured" coefficients come from. `c_r`, `c_df`,
`d_R`, `v_S`, `q` and `v_R` are taken from the **first cell of round 1**
(rand1, document 1) of each class and profile (`reference`), and then applied to
the 54 cells pooled over three rounds; the code takes the first file in sorted
order. This is not stated. The `t_full_read_us` of that reference differs by up
to 2× between rounds (S1 dropped: 26.4 / 26.1 / 53.2 µs), so `F_min` moves at
its third significant figure with the choice: S1 70.8 / 70.3 / 67.7 KB,
S4 162.7 / 155.1 / 161.6 KB, S5 359.6 / 363.0 / 363.1 KB. θ\* is stable to
three decimals. Either use a stated pooled reference (mean or median of the
three rounds) or report `F_min` to two significant figures with the range.

**R-9.** Disclose that pair-level samples are not committed, and mark as
author-reported (not independently checkable) the bootstrap intervals, the
`partial_faster_pairs` counts, per-pair equivalence, the control intervals and
the 0.0032 resolution floor (§6, above). Without this, an "ACCEPT AS BOUNDED
EMPIRICAL RECORD" verdict would accept numbers the record itself cannot support
by re-analysis.

**R-10.** §8 heading and §8.4 still present the result as "the bound this
record defends", open with a universal claim about "any partial-read
mechanism", and call a partly modelled region "the measured region". Replace
the heading with the prediction language used in §3/§8.1, scope the universal
sentence to this mechanism, and split §8.4's region into measured (16 KB and
above, at the measured reuse) and modelled (the reuse threshold and `F_min`).

## 9. What I could not check

The per-pair timings, and therefore every interval and the resolution floor
(item 6). The control and setup runs themselves — only their summaries are
committed — and the harness/timing instrument, which I did not execute (zero
spend, no new measurement). The public-API check: its file records 45/45 equal
(6 of 9 S1 totals non-zero, 9 of 9 elsewhere, as §6.5 says), but I did not
re-run the two engines. Whether the machine slowed as §6.6 describes; the
committed counters are consistent with that description but do not prove it.

## Reproduction

```bash
python3 review/cdg-cost-002-rv182/recompute.py --data research/cdg-cost-002
```

Python 3.12, standard library only. The script prints sections 1–7 of this
review. It does not write to the author's files.
