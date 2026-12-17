# CDG-COST-002 — exact-head reproduction review (rv183)

Reviewed head: `e67c07b79cf48dbe5982964aa709a3c61eba2929`
("Correct the CDG-COST-002 record against review rv182").
Branch `freebuff/aa61864f43990c0c8cbeb7e6`, files under `research/cdg-cost-002/`,
draft PR #181.

Review branch `freebuff/2a32640a4b638ce795681b45`, draft PR against `main`.
This review grants no merge clearance; that is the owner's decision with the
consultant.

I did not run the experiment and I did not trust its report. Every number below
comes from the six committed measurement files, `setup.json`,
`controls*.json`, `public-equivalence.json`, `build-facts.json` and
`results/cost-model.json`, read by `review/cdg-cost-002-rv183/recompute.py`,
which imports nothing from the author's code and implements its own ordinary
least squares. The only author program I executed is `cost_model.py`, in a
clean copy, only to test byte-identity. Zero spend, no paid API, no new
measurement. I edited no author file, merged nothing and force-pushed nothing.

## Verdict for this exact head

**ACCEPT WITH CHANGES.** The four corrected values reproduce, the ten rv182
items are mostly fixed, and no measured number moved. Four changes remain
(C-1 to C-4 below). C-2 and C-3 are defects in the new `F_min` precision
paragraph added at this head; C-1 is an unbacked row in the sha table; C-4 is
the stale `β` definition in the analysis-code docstring. This is not merge
clearance.

---

## 1. The ten rv182 items

| # | rv182 item | status | check on this head |
|---:|---|---|---|
| 1 | §3 ratio value | **fixed** | `c_df/c_r` at S5 warm = `110848.585 / 27.657 = 4,007.9757`, so **4,008×**. §3 reads 4,008×. |
| 2 | §1 win-to-loss sentence | **fixed** | Min stored cell ratio `0.0034124686806529703` → **293.04×** win; max `1.2222858670529302` → **22.23%** loss. §1 says 0.0034 to 1.222, a 293× win to a 22% loss. |
| 3 | §3 `D` definition | **fixed** | `D` is now "counted read ranges, `e·R̄` + frame header; the entries are in `v_S`". The fitted regressor is `decomposition.b_frame_ranges` (ranges 79–671, 135–2,293, 150–7,939, 188–27,813, 530–102,941). Fitting on `b_frame_ranges` reproduces the committed coefficients (S1/warm `o_p` 67.973, `κ` 1.9871, `χ` 0.44839); adding `b_entries` (244–376, 244–684, 332–1,432, 376–2,488, 376–2,884 B) changes `χ` to 0.35144, so entries are not in `D`. Amendment 2 now says the same. |
| 4 | §7.2 saving and uses | **fixed** | S1 `rand1` warm median saving over the 9 cells = **433.645 µs**; `A = 36,771.468 µs`; `36,771.468 / 433.645 = 84.796` → **85 uses**. §7.2 now says 433.6 µs and 85 uses, consistent with its table. |
| 5 | §5.2 resident-case guard | **fixed** | §5.2 no longer claims a 10 µs threshold. It calls §6.4 the exception, states compared medians **3.6–10.5 µs** (stored medians: full 3.57–10.53, partial 4.83–10.35 µs), says §6.4 is read as a direction with a band, and points to §9.9 for the uncommitted intervals. §6.4 carries the same caveat. |
| 6 | S2 `e` cap | **fixed** | Max `blocks_fetched` over the 540 cells = S1 6, **S2 13**, S3 30, S4 54, S5 63. §3 now says ≤ 13. §6.1 correctly notes the `blocks` column is the reference frame's count: per-document block counts are S1 6/5/5, S2 12/13/13, S5 63/62/63; the table's 6/12/30/54/63 values are the reference frames. |
| 7 | one `β` definition, measured composition named `β̂` | **fixed in the record and amendment 2; residual in code docstring** | §3 and amendment 2 define `β = χ·R̄` (FITTED, used by equation 5) and `β̂ = R̄·(c_r + d_R) + v_R` (measured composition). Warm fitted `β` 49.0 / 88.4 / 117.2 / 240.9 / 792.5 µs per block matches `cost-model.json`; `β̂` 52.4 / 82.7 / 111.7 / 211.1 / 638.8 matches. §3 now says `F_min` mixes a fitted `β` with measured `c_r + c_df`. See C-4: `cost_model.py`'s module docstring still uses the old symbol. |
| 8 | round-1 reference cell, `F_min` precision and range | **partly open** | The reference source is stated correctly: `measure.py` writes `reference = cell["decomposition"]` for the first cell, which is `rand1`, `s1doc01` … `s5doc01` (round 1, first document); checked equal to the first cell's decomposition in the files. The `F_min` table is now two significant figures and rounds correctly (71 / 7.4 / 1.0 KB etc.). The dropped ρ = 1 ranges reproduce: S1 67.7–70.8, S2 52.5–54.5, S3 68.2–68.8, S4 155.1–162.7, S5 359.6–363.1 KB. The warm S1 range 60.0–73.7 KB reproduces. Maximum movement is 4.91% dropped and 22.77% warm, matching "at most 5%" and "23%". **But two claims in the new paragraph do not reproduce; see C-2 and C-3.** |
| 9 | §9.9 uncommitted pair-level samples | **disclosed / fixed** | §9.9 states the missing raw data correctly: each cell stores `pairs=8`, medians, `ratio_median`, `ratio_ci`, `partial_faster_pairs`, `equivalent`, `mismatched_pairs` and resident medians, but no pair list; controls store four arms with `pairs=40` and summaries only; `setup.json` has `sample=15` and aggregate keys only. The excluded statistics are named correctly: every `ratio_ci`, every `partial_faster_pairs` count, per-pair equivalence behind 540/540, the four control intervals, and the 0.0032 floor (null `ci_half_width` = 0.00324249517). **The list of what does reproduce is accurate** for every item named: cell counts/totals, `o_f`, `o_p`, `κ`, `χ`, `β`, per-level ratios and `θ`, measured crossing, reuse break-evens, `θ*`, `F_min`, and fit statistics (e.g. S5/warm `R²` 0.9989, residual SD 635.9 µs, max 1509.5 µs, matching the committed model). The list is not exhaustive (see minor note below). |
| 10 | §8 and §8.4 prediction wording, measured/modelled split | **fixed** | §8 heading is now "the region this record predicts, and what it verifies"; §8.4 is "The prediction, in one sentence" and the universal sentence is scoped to "This mechanism". Measured bullet matches the data: S1/S2 lose at `all` (θ 0.537/0.527; warm ratios 1.126/1.047; dropped 1.158/1.066), crossings 0.536/0.511 warm and 0.536/0.505 dropped, S3–S5 win at every measured level (worst warm 0.970), resident median ratios 1.13–1.52 all above 1. Modelled bullet matches §7.3: model win first appears at ρ = 10 for S3–S5 and ρ = 100 for S1–S2, and `F_min` at ρ = 100 is 1.0–5.0 KB. |

---

## 2. Remaining changes (blockers for this head)

**C-1. §10 sha table lists an uncommitted file.** The table has 14 committed
result JSON files and 3 protocol documents that all match their recorded
sha256. Its last result row, `results/run.log`
(`5fe0a33bf60f369c2ac5b253bb33bc4f62858a8f414ce9b2668a68ad922dea75`), has no
committed file at `e67c07b` or anywhere in the history; `.gitignore` contains
`*.log`. The row cannot be verified and the table is therefore not correct as
written. Remove the row, or commit the log and keep the recorded hash.

**C-2. The `θ*` sensitivity sentence does not reproduce from the stated
method.** §7.3 says: "`θ*` moves by at most 0.004, except S1 at ρ = 100, where
it moves 0.173–0.195." Under the method §3 defines — fit
`t_partial − v_S − q` over the 54 pooled cells, with all measured terms from
the stated reference cell — replacing the reference changes `v_S` and `q`;
the fit target shifts by a constant, so `o_p` shifts by the same amount while
`κ` and `χ` are unchanged, and the gain
`o_f − o_p − κ·k − v_S − q − A/ρ` is unchanged. `θ*` is therefore **invariant**
to the reference choice: S1 dropped at ρ = 100 gives 0.181966 in all three
rounds (spread 0.000000), and warm S1 gives 0.178203 in all three rounds.
The quoted 0.173–0.195 appears only if the round-1 fitted `o_p`, `κ`, `χ` are
held fixed while the round-2/3 `v_S` and `q` are swapped into equation (4)
without refitting: `[0.182, 0.173, 0.1954]`. That mixed calculation is not the
"first cell of round 2 or round 3 instead" analysis, and it also contradicts
"at most 0.004" elsewhere (e.g. S2 dropped ρ = 100 gives 0.8687–0.8743, and
S1 dropped ρ = 1/10 has a 0.0224 spread on negative values). Delete the `θ*`
sensitivity sentence, or state the invariance under the pooled refit; if a
different calculation is intended, define it and report numbers that
reproduce.

**C-3. The stated cause of the warm S1 `F_min` range is wrong.** The paragraph
says: "The warm profile moves further — 60.0–73.7 KB at S1 — because that
class's reference read time doubled between rounds." In the warm profile the
S1 reference `t_full_read_us` is 7.661 / 7.628 / 7.305 µs across rounds — not
doubled. The range comes from the reference full-decode time, 706.730 /
584.207 / 574.596 µs (`c_df` moves by ~23%). The doubling of reference read
time is in the **dropped** profile (26.414 / 26.135 / 53.158 µs), where `F_min`
moves only 4.6%, because decode dominates the denominator. Correct the
explanation.

**C-4. `cost_model.py` still uses the old `β` definition in its module
docstring.** The code's output and behavior are consistent with the corrected
record (`beta_us_per_block` is the fitted `χ·R̄`;
`beta_measured_composition_us_per_block` is the measured `β̂`), and it
reproduces `cost-model.json` byte for byte (see §3). But the top docstring
still says "β = R̄·(c_r + d_R) + v_R µs per block" and "χ̂ = β / R̄". That
contradicts the single definition in `REPORT.md` §3 and amendment 2. Update the
docstring so the analysis code states the same `β` / `β̂` split as the record.

Minor, non-blocking: §4 cites §3 for "fitted marginal block costs 49–806 µs",
but §3's table prints only the warm profile (49.0–792.5); 806.5 is S5 dropped.
Also §9.9's list of what reproduces omits some quantities that do reproduce
from the committed summaries (`β̂`, `χ̂`, side-car shares, resident medians and
ratios, setup medians, control ratio medians); its named list is accurate as
far as it goes.

---

## 3. Other required checks

### No measured number moved

`git diff 6dc8125 e67c07b` touches only `REPORT.md` and
`PROTOCOL-AMENDMENT-2.md`. No measurement or analysis result file changes at
this head. Across the whole experiment, `ff61116..e67c07b` changes only
`results/cost-model.json` (the regenerated analysis output at `6dc8125`); the
six `cost-r*-*.json` files, `setup.json`, `pilot.json`, the three `controls*.json`
files, `public-equivalence.json` and `build-facts.json` are unchanged. The
REPORT diff changes the four corrected derived values (4,008×, 293×/22%,
433.6 µs/85 uses, S2 13), the `F_min` table rounding, the `β`/`β̂` notation and
wording; no measured table changed. The statement "no measured number moves"
holds.

### `cost_model.py` reproduces `results/cost-model.json` byte for byte

Run in a clean copy of the author tree at `e67c07b`:

```
e34a2582740cbfe947448a9baa6e14f6e3eb48054c69f9e6f8ac6304c2077d44  results/cost-model.json
```

Both the fresh output and the committed file have that sha256 (`cmp` returns
identical), equal to §10.

### Protocol hashes and commit order

* `PROTOCOL.md` sha256 =
  `34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a` at its
  freeze commit `a596b8d`, at every later commit, and at `e67c07b`; `git diff`
  on the file across that range is empty. All six `cost-r*-*.json` files carry
  that `protocol_sha256`.
* `PROTOCOL-AMENDMENT-1.md` sha256 =
  `f15ca35da02644afe7b876a5cdca1b65cfb13e722e685eb058ea4686c497db5b` at its commit
  `85136c5` and at `e67c07b`, identical to the recorded hash.
* Commit order is `a596b8d` (protocol freeze) → `85136c5` (amendment 1) →
  `ff61116` (measured files), so both documents predate the measurement.
* `PROTOCOL-AMENDMENT-2.md` sha256 at `e67c07b` =
  `69a0a4231e575a65a87768bb852d874b88522195a033b7a8059a7d587bcef7a9`, identical
  to the hash quoted in §10 and in the receipt. The old hash `03238ce…` no
  longer appears in the record. The amendment remains disclosed as written
  after the measured run and not pre-registration.

### Report sha table

All 14 committed `results/*.json` files, and `PROTOCOL.md`,
`PROTOCOL-AMENDMENT-1.md` and `PROTOCOL-AMENDMENT-2.md`, match §10. Only the
uncommitted `results/run.log` row fails; see C-1.

### The four corrected values from the six result files plus `setup.json`

* **4,008×**: S5 warm reference `t_full_decode_us / t_full_read_us` =
  `110848.585 / 27.657 = 4,007.9757` (the frame-size factor cancels between
  `c_df` and `c_r`).
* **293× and 22%**: over all 540 cells, min `ratio_median` =
  `0.0034124686806529703` (`1/x = 293.04`), max = `1.2222858670529302`
  (`+22.23%`).
* **433.6 µs and 85 uses**: S1 `rand1` warm cells (9 across 3 rounds) have
  median `t_full_us_median − t_partial_us_median` = 433.645 µs; S1 `total_us`
  median in `setup.json` = 36,771.468 µs; `36,771.468 / 433.645 = 84.796`.
* **S2 cap 13**: max `blocks_fetched` in S2 cells = 13 (documents s2doc02 and
  s2doc03 hold 13 blocks; s2doc01 holds 12).

### Controls and public check

`controls.json` has four arms (null, unit2, unit8, blocks_half), all
`accept_band_met: true`, each `pairs: 40`, with stored intervals and a
resolution floor `0.003242495170106219` (0.0032). `public-equivalence.json`
records 45/45 equal. Neither file contains pair-level samples; that limitation
is correctly disclosed in §9.9.

---

## 4. What I could not check

The per-pair timings, the two resident repeats, the controls' 40 pairs per arm
and the 15 `setup.json` samples were never committed, so every 95% interval,
every `partial_faster_pairs` count, the per-pair equivalence gate and the
0.0032 resolution floor remain author-reported. I did not execute `harness.py`,
`measure.py`, `controls.py`, `setup_measure.py` or `public_equiv.py` (zero
spend, no new measurement), and I did not re-verify the machine's claimed
slowdown beyond the committed counters. The missing `run.log` cannot be
checked.

## Reproduction

```bash
python3 review/cdg-cost-002-rv183/recompute.py --data research/cdg-cost-002
```

Python 3, standard library only. The script prints sections 1–10 of this
review and writes nothing to the author's files.
