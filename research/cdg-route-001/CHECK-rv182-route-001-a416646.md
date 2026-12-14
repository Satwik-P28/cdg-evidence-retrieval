# CDG-ROUTE-001 — exact-head check at `a416646`

Head checked: `a416646527d1c3a108f11bb8e4658b25f367a1c2`.
Branch `research/cdg-route-001`. Draft PR #182, base `main`.
Prior review by this reviewer: `REVIEW-rv182-route-001-state-charge.md`, at head
`1739e9a`. That review's verdict was ACCEPT WITH CHANGES, one blocker B1: the
route did not pay for the cache-state read it uses to pick its model.

Verdict for this head: **ACCEPT AS BOUNDED NEGATIVE RECORD.**

Blocker B1 is closed. Three non-blocking items are listed in §5. No merge
clearance is granted; the owner decides with the consultant.

Two commits sit on top of `1739e9a`, with no rebase and no force-push:

| commit | time | content |
|---|---|---|
| `8212a76` | 2026-12-14 21:52:27 | adds `PROTOCOL-AMENDMENT-4.md` and nothing else |
| `a416646` | 2026-12-14 21:56:52 | the correction: `router.py`, `results/routing.json`, `REPORT.md`, `HASHES.txt` |

Parent chain `a416646 → 8212a76 → 1739e9a`, checked with `git rev-list --parents`.

What I did: read the files at the head in a detached worktree, recomputed the
charges from `results/routing.json` and from `router.py`'s own loaders, ran
`router.py` **once** to a temporary file, and ran `sha256sum -c HASHES.txt`.
What I did not do: no timing, no pilot, no new measurement, no paid API, no
edit to the author's files, no merge, no force-push.

---

## 1. The corrected charges

### 1.1 The model count and the slopes are as stated

`results/routing.json` holds exactly **20** fold entries: 5 folds × 2 profiles ×
2 cache states. The full-arm `log F` slope of each entry:

| state | range of the 10 slopes | mean |
|---|---|---:|
| cold | 0.9729 to 0.9888 | 0.9778 |
| resident | 0.2956 to 0.3673 | 0.3299 |

Amendment 4 §1 says "about 0.98 cold and 0.33 resident". `REPORT.md` §1c says
"0.973–0.989 cold and 0.296–0.367 resident". Both match the committed table.
The two states are two different models, so the route needs the state read to
choose between them. B1's premise is correct and the author accepts it.

### 1.2 The charge is the state read, and it is in every number it feeds

I summed the per-unit measured cache-state cost over the 540 units of each
profile, with `router.py`'s own `load_published`, `load_decisions` and
`build_units`:

| group | units | sum of the state read | mean per unit |
|---|---:|---:|---:|
| warm | 540 | **170.52 µs** | 0.3158 |
| dropped | 540 | **172.74 µs** | 0.3199 |
| cold | 540 | 165.75 µs | 0.3069 |
| resident | 540 | 177.51 µs | 0.3287 |

The warm and dropped sums are the record's `cache_membership_charge_us`. The
charge is inside the primary cost, and it is charged once per decision unit:

| step | warm | dropped |
|---|---:|---:|
| minimal charge (Amendment 3), `decision_cost_minimal_us` | 2,922.075 | 3,038.028 |
| + state read | +170.52 | +172.74 |
| **primary decision cost, `cheap_route_decision_cost_us`** | **3,092.595** | **3,210.768** |
| gross regret (`gross_regret_us`) | 982.670 | 791.411 |
| **route regret, `cheap_route_regret_us`** | **4,075.265** | **4,002.180** |
| best simple baseline (`always_partial`) | 6,952.771 | 7,575.615 |
| **advantage, `cheap_route_advantage_over_baseline_us`** | **2,877.506** | **3,573.435** |

Every row recomputes exactly from the committed file. The two charged costs are
the numbers Amendment 4 §3 predicted before the run, in its own table.

### 1.3 The route still does not pay, and the record says where

| stop condition | clause | warm | dropped |
|---|---|---|---|
| E2 relative | baseline ≤ 1.10 × route regret | not fired: 6,952.771 vs 4,482.79 | not fired: 7,575.615 vs 4,402.40 |
| E2 absolute | advantage > decision cost | **FIRED**: 2,877.506 < 3,092.595 | not fired: 3,573.435 > 3,210.768 |
| E2 overall at the charged accounting | either clause | fires | does not fire |
| E2 overall at the minimal charge (counterfactual) | either clause | not fired: 3,048.026 > 2,922.075 | not fired: 3,746.176 > 3,038.028 |

So in the warm profile the route gains 2,877.5 µs and spends 3,092.6 µs: it does
not pay. In the dropped profile it gains 3,573.4 µs and spends 3,210.8 µs: it
does pay. The frozen rule needs one profile, and one profile fires.

`REPORT.md` states this in the same words: §1 "a warm-profile negative, not a
negative in both profiles", §7 "**It is a warm-profile negative.**", and §11.
The claim in the request is therefore exact: the state read is charged, and the
route still does not pay, **in the warm profile**. The record does not hide that
the dropped profile pays.

### 1.4 The committed result is the committed code's own output

I ran `python3 router.py` once in the worktree. Exit 0. The file it wrote
hashes to `ee41233f794fdcc7aa8223394e1538e3a122236a4673b9601ebc0f0d402bb11d`,
which is the digest `HASHES.txt` records for `results/routing.json` and is the
blob at the head. `git status` was clean after the run, so the committed result
is not a hand edit. `router.py` also verifies both frozen digests on start-up
and exits non-zero if either differs; it exited 0.

The equal-state-pricing counterfactuals also recompute:

* route minus two-line rule, both paying the same state read:
  4,075.265 − 1,909.263 = **2,166.002** warm; 4,002.180 − 2,448.060 =
  **1,554.119** dropped.
* per state: route 4,168.016 + 165.75 = **4,333.766** cold against
  `always_partial` 3,557.905, gap **610.111**; route 3,566.167 + 177.51 =
  **3,743.677** resident against `always_full` 456.159, gap **3,110.008**.
* the state price above which E2 fires: (3,048.026 − 2,922.075) / 1,080 =
  **0.1166** warm; (3,746.176 − 3,038.028) / 1,080 = **0.6557** dropped.

These are the review's own numbers from the previous head, reproduced in the
record under `state_read_sensitivity`.

**Result of check 1: passed.** One arithmetic defect in the prose is named in
§5, item N2. It does not touch any number above.

---

## 2. The restored primary label

`NEGATIVE-BASELINE` is the primary label, and the rule that produces it is the
frozen one, applied to the charged accounting:

| place | text |
|---|---|
| `results/routing.json` → `stop_conditions.label` | `NEGATIVE-BASELINE` |
| `results/routing.json` → `stop_conditions.label_at_minimal_charge_counterfactual` | `CANDIDATE_FOR_INDEPENDENT_REVIEW` |
| `REPORT.md` status line | "bounded negative, closed; primary label `NEGATIVE-BASELINE`" |
| §1 | "**Label: `NEGATIVE-BASELINE`.**" |
| §6.1 | the charged row is marked "Amendment 4, primary"; the minimal row is marked "counterfactual only" |
| §7 | "**Label: `NEGATIVE-BASELINE`.**" |
| §11 | "The primary label is `NEGATIVE-BASELINE`" |

`CANDIDATE_FOR_INDEPENDENT_REVIEW` appears in six places, and each is marked as
something other than the verdict:

1. `results/routing.json`, under a key that says `counterfactual`.
2. The status line: "retained as a counterfactual ... it is not the primary verdict".
3. §1: "that accounting is kept as a counterfactual and is not the verdict".
4. §1b: the revision-3 record, which carries the sentence "**Amendment 4 (§1c)
   later reversed the primary label**" and "The figures in this section describe
   revision 3 and are kept as the record of it."
5. §7: "That accounting is wrong for this route ... It is reported because the
   ruling asks for it, not as the verdict."
6. §7a and §9.2, as a conditional: "a decision cost 3.5% lower would give the
   label `CANDIDATE_FOR_INDEPENDENT_REVIEW` instead of `NEGATIVE-BASELINE`".

Item 6 is a conditional statement about a hypothetical factor, not a claim about
this run, and it is true: the warm break-even factor is 0.9652 (committed value),
3.48% below 1.00.

There is no place where the two labels compete as primary. The revision history
in §1b is kept, is dated by commit, and says it was reversed. That is the right
way to keep it.

The E3 condition still fires (mechanism is prior art), so the label cannot be
read as a novelty claim. The record says this in §7 and §9.7.

**Result of check 2: passed.**

---

## 3. The assumption disclosures

The three kinds of input are separated, in the amendment's own words, and the
separation is repeated where the inputs are used.

| place | regression inputs | model-selection inputs | unmeasured costs |
|---|---|---|---|
| `PROTOCOL-AMENDMENT-4.md` §2.2 | `F`, `k`, `mean_id`; `S` not used | cache state (in-process membership test) and page-cache profile (harness-supplied assumption) | production acquisition of the page-cache profile |
| `REPORT.md` §3.3 | item 1 | item 2, including "harness-supplied experimental assumption" | item 3 |
| `REPORT.md` §1 | "the regression inputs `F`, `k` and `mean_id`" | "the cache state and the harness-supplied page-cache profile" | "the production acquisition of that profile" |
| `REPORT.md` §4 table | "regression on `F`, `k`, mean id" | "model selection on the cache state and the profile" | — |
| `REPORT.md` §9.9 | — | "supplied by the harness; the pilot ran each on purpose" | "no cost for that is measured here" |
| `results/routing.json` → `fitted_features` | `regression_inputs_full_arm`, `regression_inputs_partial_arm` | `model_selection_inputs` | `unmeasured_costs` |

The machine-readable block now carries `models_fitted: 20` and the three lists,
so the claim is in the artifact and not only in the prose.

**The superseded frozen text.** Amendment 4 §2.3 names both places the consultant
ordered:

* `PROTOCOL.md` §3.3 item 8, which says a router cannot see OS page-cache
  residency. The amendment keeps that sentence for production and states that in
  this experiment the profile is **supplied**, not seen.
* `PROTOCOL.md` §4.4, which says the models are fitted per profile and per cache
  state. The amendment makes the consequence explicit: a per-state model needs a
  state read, and the state read is charged.

The amendment governs where the frozen text and it disagree, and the frozen files
are not edited (§4 below proves it).

**Withdrawn wording.** The sentence that the route "reads `F`, `k`, `mean_id` and
nothing else" is withdrawn as a statement about the route, in Amendment 4 §2.2,
in §1c, and in the `fitted_features.note` of `results/routing.json`. No live
claim of that kind survives.

**What is still an assumption, and is now priced as one.** The page-cache profile
is not measured, and the record does not pretend that it is. It gives the price
at which the warm negative would stop holding: 0.1166 µs per unit. That is the
right form for an unmeasured input.

**Result of check 3: passed.** One stale code comment is named in §5, item N1.

---

## 4. The evidence is unchanged

### 4.1 Every measured file is byte-identical to `1739e9a`

| file | git blob at `1739e9a` | git blob at `a416646` | same |
|---|---|---|---|
| `results/decision-cost.json` | `eaea84c4` | `eaea84c4` | **yes** |
| `results/routing.json` | `3f7f4f33` | `ebd5d907` | no, see 4.2 |

`git diff --name-only 1739e9a a416646 -- results/` names only `routing.json`.
`decision-cost.json` is the only committed measurement file, and it did not
change: same blob, same digest
`373ce009d58319571e74a3f6361e040f23daee62d5dc2af95a7b4f4d88191b9f`, same entry
in `HASHES.txt` at both heads.

### 4.2 `routing.json` changed, and no measured number moved

`routing.json` is the derived output of `router.py`, not a measurement. Its diff
is three hunks and nothing else:

1. `fitted_features`: `full_arm`/`partial_arm` renamed to
   `regression_inputs_*`, `uses_cache_flag` removed, `model_selection_inputs`,
   `unmeasured_costs`, `models_fitted` and a new `note` added.
2. a new `state_read_sensitivity` block, added.
3. `stop_conditions`: `label` set to `NEGATIVE-BASELINE`,
   `label_at_charged_charge` renamed to `label_at_minimal_charge_counterfactual`,
   and the two E2 keys reordered.

No other key changed. All measured totals are identical to `1739e9a`:

| quantity | warm | dropped |
|---|---:|---:|
| `always_full` regret | 6,448,801.159 | 6,521,006.428 |
| `always_partial` regret | 6,952.771 | 7,575.615 |
| `selectivity_only` regret | 8,097.391 | 8,890.788 |
| `token_count_only` regret | 457,484.550 | 461,124.862 |
| `conventional_cost_model` regret | 84,184.447 | 83,356.473 |
| route regret at the minimal charge | 3,904.745 | 3,829.439 |
| route advantage at the minimal charge | 3,048.026 | 3,746.176 |
| two-line rule regret (post-hoc) | 1,909.263 | 2,448.060 |
| two-line rule wrong choices | 53 | 50 |
| cells / units | 540 | 1,080 |

Per state and per class: `always_partial` cold 3,557.905, `always_full` resident
456.159, route at the minimal charge cold 4,168.016 and resident 3,566.167, and
the five class totals 750.0 / 830.063 / 2,263.039 / 1,670.630 / 2,220.451 are all
unchanged. The sensitivity grids and their break-even factors are unchanged
(0.9652, 1.7261 warm; 1.0565, 1.8985 dropped; 1.0216, 1.8268 and 1.1165, 2.0064
at the minimal charge).

### 4.3 The frozen files were not edited in place

| file | digest in `HASHES.txt` | digest of the file at the head | frozen digest |
|---|---|---|---|
| `PROTOCOL.md` | `b2fbdd50…59c18` | `b2fbdd50…59c18` | `b2fbdd50…59c18` |
| `PRIOR-ART.md` | `d9f4eff4…f6cdb` | `d9f4eff4…f6cdb` | `d9f4eff4…f6cdb` |
| `FROZEN.json` | `f23c968d…1e1e1` | unchanged from `1739e9a` | — |
| `PROTOCOL-AMENDMENT-1/2/3.md` | unchanged | unchanged from `1739e9a` | — |

`git diff --stat 1739e9a a416646` for those six paths is empty.
`sha256sum -c HASHES.txt` passes **12 of 12** at the head.
`router.py` exits 0, and it refuses to run if either frozen digest differs.

**Result of check 4: passed.**

---

## 5. The sha handling, and three non-blocking items

### 5.1 The "written before the run" claim is verifiable

`PROTOCOL-AMENDMENT-4.md` states that at commit `8212a76`
"`results/routing.json` holds the numbers of head `1739e9a` and the corrected run
has not happened." I checked that claim against git, not against the prose:

```
git show 8212a76:…/results/routing.json | sha256sum
  bbf27424e0f4c1c8fcdf9e52f0b02aac3cdd52080efd39114ed01bfc43f69cd9
git show 1739e9a:…/results/routing.json | sha256sum
  bbf27424e0f4c1c8fcdf9e52f0b02aac3cdd52080efd39114ed01bfc43f69cd9
```

The two are identical, and the run happened at the next commit, 4 minutes 25
seconds later. `8212a76` adds one file, the amendment, and changes nothing else.
The declaration therefore describes what the history shows. That is honest sha
handling.

The amendment quotes `PROTOCOL.md`'s digest as `b2fbdd50…59c18`; the file at the
head hashes to that value. `HASHES.txt` adds `PROTOCOL-AMENDMENT-4.md` with
digest `819bf827…06b15` and that entry verifies. `HASHES.txt` is regenerated at
the final commit, so its own digest is not self-referential; it is stated in the
commit message, as §10 of the report says.

No commit was rewritten: the chain is linear and each commit's parent is the
previous head. No force-push was needed for either commit.

### 5.2 Items that do not block

**N1, a stale comment in `router.py`.** Lines 473–477 still say: "It never reads
`S` and never reads the cache flag, so the cache-membership part of the cheap
decision is not its charge. The minimal charge is primary and the label is
derived from it". That is the Amendment 3 position, and Amendment 4 reverses it.
The code below the comment is correct — the label is derived from the charged
accounting — so the emitted artifacts are right and no number moves. A reader of
the source is misled about which accounting governs. Fix the comment at the next
touch. Line 620 has the same problem in smaller form ("the route at its own
charge (Amendment 3)").

**N2, the per-unit arithmetic in the prose.** `REPORT.md` §1c gives the charge as
"170.52 µs warm and 172.74 µs dropped (0.29–0.31 µs per unit × 540)". That
product is 156.6 to 167.4 µs, not 170.52. The measured per-unit state read over
the 1,080 units runs from 0.28 to 0.40 µs, and the sums over 540 units give means
of 0.3158 warm and 0.3199 dropped. The 0.29 and 0.31 figures are the **per-state
medians** in `PROTOCOL-AMENDMENT-1.md`, not the per-profile mean. `REPORT.md` §6.6
has the same slip: it gives the two-line rule's charge as "(0.31 µs)" while the
charged total beside it is 170.5 µs. The same product appears in the draft PR
#182 description ("at 0.29-0.31 us per unit over 540 units"). The charge that is used is the true sum, so
the error understates the price and cannot favour the route. Correct the wording;
no number in the verdict moves.

**N3, the margin, which is disclosed and is the reason for the disposition.** The
negative rests on the absolute clause in one profile, and the warm break-even
factor is 0.9652: a decision cost 3.5% lower would remove the negative. The
record states this three times (§1c, §7a, §9.2) and does not claim otherwise.
This is not a defect. It is the reason the record must stay a **bounded** negative
and must not be read as a general statement that routing cannot pay.

---

## 6. Verdict

**ACCEPT AS BOUNDED NEGATIVE RECORD.**

For the exact head `a416646527d1c3a108f11bb8e4658b25f367a1c2`:

1. The state read is in the model and in every number it feeds. The charged
   decision cost is 3,092.595 µs warm and 3,210.768 µs dropped, and the route
   does not pay in the warm profile (advantage 2,877.506 µs against 3,092.595 µs
   of cost). The previous blocker B1 is closed.
2. `NEGATIVE-BASELINE` is the primary label in the artifact and in the report,
   and `CANDIDATE_FOR_INDEPENDENT_REVIEW` appears only as a counterfactual, as a
   dated revision-3 record, or as a conditional on a hypothetical cost factor.
3. The three kinds of input are named and kept apart, the unmeasured production
   cost of the page-cache profile is declared, and Amendment 4 carries the
   correction to `PROTOCOL.md` §3.3 item 8 and §4.4 without editing either file.
4. The evidence is unchanged: `decision-cost.json` is byte-identical, no measured
   number moved in `routing.json`, and both frozen digests still verify.

Three non-blocking items remain: N1, N2 and N3 above. N1 and N2 are corrections
to words, not to numbers. N3 is a disclosed limit, not a fault.

This record closes the routing line as a bounded negative at this store, on this
synthetic family, with these measured costs. It does not show that routing cannot
pay under other conditions, and it does not clear a merge. PR #182 stays draft
and does not bypass PR #181's acceptance gate.

Zero spend. No new measurement. No edit to the author's files.
