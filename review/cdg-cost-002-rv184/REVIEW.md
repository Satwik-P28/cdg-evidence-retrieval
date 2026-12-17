# CDG-COST-002 — targeted re-check of the four rv183 blockers (rv184)

Reviewed head: `cb65f7e7a8a370b5443f42e62c44ed8609873a1d`
("Merge main (f3c89b89) into CDG-COST-002 branch").
Branch `freebuff/aa61864f43990c0c8cbeb7e6`, files under `research/cdg-cost-002/`,
draft PR #181 against `main` (`f3c89b8942f1388f56de2e194100db8167218462`).

Review branch `freebuff/2a32640a4b638ce795681b45`, draft PR #186 against `main`.
This review grants no merge clearance; that is the owner's decision with the
consultant.

I checked the committed files at this exact head, not the author's claim. I
did not run the experiment, did not trust the report, and made no new
measurement. Zero spend, no paid API, no edit to any author file, no merge, no
force-push.

Commit structure checked:

* `d2dfbee7719956ee9b32fd2f6888df991296c014` has parent
  `e67c07b79cf48dbe5982964aa709a3c61eba2929` (the head rv183 reviewed) and
  changes only `REPORT.md`, `cost_model.py` and adds `results/run.log`.
* `cb65f7e7a8a370b5443f42e62c44ed8609873a1d` is a normal two-parent merge of
  `d2dfbee` and `f3c89b89`. Its diff against `d2dfbee` adds only the four
  `research/cdg-prune-001/` files from `main`; no other path changes.
* No amend, rebase or force-push.

## Verdict for this exact head

**ACCEPT AS BOUNDED EMPIRICAL RECORD.** All four rv183 blockers are fixed at
`cb65f7e`. No remaining blocker. This is not merge clearance.

The record stays bounded as before: the per-pair samples, control pair samples
and setup samples were never committed, and the numbers come from one machine,
one filesystem and one synthetic corpus. That boundary is unchanged by this
re-check.

---

## 1. The four rv183 blockers

| id | blocker at `e67c07b` | status at `cb65f7e` | independent check |
|---|---|---|---|
| C-1 | §10 listed `results/run.log` with a sha256, but the file was not committed (`.gitignore` has `*.log`) | **fixed** | `results/run.log` is in the tree at `cb65f7e` (blob `423a826b1a9fe1bcf6b041118854fa0b65354451`, 36 lines) and absent at `e67c07b`. Its sha256 is `5fe0a33bf60f369c2ac5b253bb33bc4f62858a8f414ce9b2668a68ad922dea75`, equal to the §10 row. The row now states it was committed with `git add -f` because `.gitignore` holds `*.log`. The log has 30 "18 cells" lines (3 rounds × 2 profiles × 5 classes) and 6 "wrote …" lines, matching the 540 cells in six result files. |
| C-2 | §7.3 said `θ*` moves 0.173–0.195 at S1 (only from a mixed calculation holding the round-1 fit fixed) | **fixed** | §7.3 now states that under the pooled refit `θ*` does not move. Independent pooled refit over the 54 cells per class and profile, with each round's reference cell used for all measured terms, gives max `θ*` spread `1.7e-13` across all 5 classes × 2 profiles × 3 reuse rates (identical to six decimals everywhere). S1 dropped at ρ = 100 = `0.181966` in all three rounds; S1 warm at ρ = 100 = `0.178203` in all three. The mechanism the report gives reproduces: `o_p` absorbs the `v_S` + `q` shift (S1 warm `o_p` 67.973 / 67.672 / 69.411 against `v_S`+`q` 45.008 / 45.309 / 43.570; sum invariant), `κ`, `χ`, `β` and the gain are unchanged. The only remaining appearance of `0.173–0.195` is in the rv183 corrections paragraph, which explicitly describes the removed claim. |
| C-3 | §7.3 attributed the warm S1 `F_min` range 60.0–73.7 KB to a doubled reference read time | **fixed** | §7.3 now attributes it to the reference full-decode time: `t_full_decode_us` = 706.730 / 584.207 / 574.596 µs (r1/r3 ratio 1.22995, a 23% move in `c_df`), read time flat at 7.661 / 7.628 / 7.305 µs. The dropped profile's S1 read time is the one that roughly doubles (26.414 / 26.135 / 53.158 µs) against decode 579.291 / 583.961 / 580.337 µs, and its `F_min` moves 4.59% (report: 4.6%). All measured values are unchanged from `e67c07b`: dropped ρ = 1 ranges S1 67.7–70.8, S2 52.5–54.5, S3 68.2–68.8, S4 155.1–162.7, S5 359.6–363.1 KB; warm S1 60.0–73.7 KB. Max `F_min` move is 4.91% dropped (≤ 5%) and 22.77% warm (≤ 23%). Under the pooled refit the numerator of equation (5) is invariant (ratio r1/r3 = 1.00000) and the `F_min` ratio equals the inverse denominator ratio (warm denominator 1.22768, dropped 0.95613), so the attribution is exact. |
| C-4 | `cost_model.py` module docstring still defined `β = R̄·(c_r + d_R) + v_R` and `χ̂ = β / R̄` | **fixed** | The docstring now states the same single split as §3 and amendment 2: `β = χ·R̄` (fitted, used by equation 5), `β̂ = R̄·(c_r + d_R) + v_R` (measured composition, a check on the fit), `χ̂ = β̂ / R̄ = c_r + d_R + v_R/R̄`. The old `β = R̄·(c_r + d_R) + v_R` string no longer occurs in `cost_model.py`. Run in a clean copy, `cost_model.py` exits 0 and reproduces `results/cost-model.json` byte for byte (`cmp` identical), sha256 `e34a2582740cbfe947448a9baa6e14f6e3eb48054c69f9e6f8ac6304c2077d44`, equal to the committed file and to §10. |

## 2. Merge and unchanged-content checks

* **Every file under `research/cdg-cost-002/` other than the fixes is identical
  to `e67c07b`.** Byte-by-byte comparison of all archived files shows only
  `REPORT.md` and `cost_model.py` differ, plus the new `results/run.log`. All 14
  result JSON files are unchanged. The six `cost-r*-*.json`, `setup.json`,
  `controls*.json`, `pilot.json`, `public-equivalence.json`, `build-facts.json`
  and `cost-model.json` have the same bytes and sha256 as at `e67c07b`.
* **No measured number moved.** The `REPORT.md` diff adds the rv183 corrections
  paragraph, replaces the `F_min`/`θ*` precision paragraph of §7.3, extends the
  §10 `run.log` role text and adds one receipt bullet. No table cell, measured
  ratio, timing or statistics changed.
* **The PR no longer deletes `research/cdg-prune-001/`.** `git diff --diff-filter=D
  --name-only f3c89b8 cb65f7e` is empty. Diff `f3c89b8..cb65f7e` adds only the 29
  `research/cdg-cost-002/` files and changes no other path. The four
  `research/cdg-prune-001/` files in `cb65f7e` are identical to `main`
  (empty diff), and the merge diff `d2dfbee..cb65f7e` contains only those four
  additions.
* **The record's sha table matches the committed bytes.** All 14 committed
  `results/*.json` files, `PROTOCOL.md`, `PROTOCOL-AMENDMENT-1.md`,
  `PROTOCOL-AMENDMENT-2.md` and `results/run.log` match §10. The instrument row
  carries no hash (—). The receipt hashes match: protocol
  `34c2a60f…`, amendment 2 `69a0a423…`, cost model `e34a2582…`. Every 64-hex
  token in `REPORT.md` is a recorded artifact or protocol/cost-model hash; none
  points at a missing file.

## 3. Optional clause offered by the author

The author offers an optional clause saying the "because" in §7.3 (the warm S1
`F_min` range comes from the reference full-decode time) rests on the model's
own structure.

**The clause is not needed.** The paragraph is already framed under "The
precision `F_min` supports" and explicitly describes what happens when another
reference cell is used in equation (5). The numbers already show the basis: the
numerator of `F_min` is invariant under the pooled refit (ratio 1.00000), and
the 60.0→73.7 KB move is exactly the inverse of the `c_r + c_df` denominator
move (1/0.81454 = 1.22769); in the warm profile `c_r` is 7.3–7.7 µs against
574.6–706.7 µs of decode, and in the dropped profile decode is ~22× read. So
the "because" is true and structural, and no reader is asked to take it on
trust. Adding the clause would be harmless and change no number, but it is not
required for acceptance.

## 4. Non-blocking notes

These do not block acceptance and were not part of C-1 to C-4:

* Historical text only: §0's "Corrections after review rv181" item 3 still
  describes the rv181-time definition "The per-block term is now
  `β = R̄·(c_r + d_R) + v_R`". The later rv182 and rv183 correction blocks,
  §3, amendment 2 and the `cost_model.py` docstring all state the single
  `β` / `β̂` definition. The rv181 sentence is a changelog entry, superseded by
  the next block.
* `cost-model.json` keeps the generated note
  `"chi_predicted_note": "beta/Rbar = c_r + d_R + v_R/Rbar, measured calls"` on
  the `chi_predicted_us_per_byte` field, while §3 names that measured
  composition `χ̂ = β̂/R̄`. The key and value are correct; the ASCII label is
  old shorthand. Changing it would change the regenerated JSON and its §10
  hash, so it is left as is.
* The two minor notes from rv183 remain as before: §4 cites §3 for the
  49–806 µs block-cost range though §3's table is warm-only (49.0–792.5; 806.5
  is S5 dropped); §9.9's list of reproducible quantities is accurate but not
  exhaustive.

## 5. What I could not check

Same boundary as rv183. The per-pair timings, the two resident repeats, the
controls' 40 pairs per arm and the 15 `setup.json` samples were never
committed, so every 95% interval, every `partial_faster_pairs` count, the
per-pair equivalence gate and the 0.0032 resolution floor remain
author-reported. I did not execute `harness.py`, `measure.py`, `controls.py`,
`setup_measure.py` or `public_equiv.py` (zero spend, no new measurement). For
`run.log`, I verified that it is committed and that its sha256 equals the
recorded value; I did not re-run the measurement that produced it.

## Reproduction

```bash
# extract the reviewed tree
git archive cb65f7e | tar -x -C /tmp/rv184head
python3 review/cdg-cost-002-rv184/recompute.py \
    --data /tmp/rv184head/research/cdg-cost-002
# byte-identity of the analysis output, in a clean copy
cp -r /tmp/rv184head/research/cdg-cost-002 /tmp/rv184model
(cd /tmp/rv184model && python3 cost_model.py)
cmp /tmp/rv184model/results/cost-model.json \
    /tmp/rv184head/research/cdg-cost-002/results/cost-model.json
```

Python 3, standard library only. The script writes nothing to the author's
files; it uses the ordinary-least-squares fit from
`review/cdg-cost-002-rv183/recompute.py`.
