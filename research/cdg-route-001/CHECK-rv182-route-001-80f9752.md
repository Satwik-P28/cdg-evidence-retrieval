# Exact-head check at `80f9752` — CDG-ROUTE-001, revision 4.2

Review head: `80f9752b43afed1d9eb0809e137a002b28a815f8` (two commits on
`f9ae0bf`: `47403d6`, the R1 fix, and `80f9752`, a normal merge of `main` at
`4e26a82`). Checked against the files at that head, not against the report's own
account of them. Zero spend, no new measurement, no edit to the author's files,
no merge, no force-push.

**ACCEPT AS BOUNDED NEGATIVE RECORD — no remaining blockers.**

**In my view the head is ready for the owner to merge.** The charge, the label,
the assumption disclosure and the evidence are unchanged and correct, and the two
wording items R1a and R1b are closed. The owner decides with the consultant; this
document merges nothing and edits nothing of the author's.

| # | the author's item | result |
|---|---|---|
| 1 | R1a: per-state medians labelled as the cold and resident **state** medians; the aggregate charge (170.52 µs warm / 172.74 µs dropped over 540 units) a separate figure with its own label; no sentence mixing them; no live product like "0.29–0.31 × 540" | **pass** |
| 2 | R1b: the `router.py` comment names the profile beside the state | **pass**, with one wording note (§2.2) |
| 3 | the diff against `main` holds the routing files of this record only; no CDG-COST-002 file, no other record; the CDG-COST-002 files in the branch are identical to `main` | **pass** |
| 4 | artifacts unchanged: `sha256sum -c HASHES.txt` passes, every measurement file byte-identical to `a416646`, `router.py` exits 0, prints `label: NEGATIVE-BASELINE`, rewrites `routing.json` at `ee41233f…`, N3's disclosure retained | **pass** |

## 1. R1a — the two kinds of number, kept apart

### 1.1 The numbers, recomputed from the committed files

No measurement was taken. The per-unit cache-state charges were read from
`results/decision-cost.json` through `router.py`'s own loaders, and grouped by
the unit's `state` and by the unit's `profile`:

| grouping | n | median | sum | mean |
|---|---:|---:|---:|---:|
| `state = cold` | 540 | **0.29 µs** | 165.75 | 0.30695 |
| `state = resident` | 540 | **0.31 µs** | 177.51 | 0.32872 |
| `profile = warm` | 540 | 0.31 | **170.52** | **0.31578** |
| `profile = dropped` | 540 | 0.31 | **172.74** | **0.31989** |

So 0.29 and 0.31 are the medians of the **cold and resident cache states**, and
the 170.52 and 172.74 are **sums over the 540 units of each page-cache profile**.
The median of the warm charges and of the dropped charges is 0.31 for both
(144 of the 540 warm units carry 0.29, 87 of the dropped units do). The two
statistics are different objects, and the record must not use the medians as a
factor.

### 1.2 The record states them that way

| place | what it says |
|---|---|
| `REPORT.md` line 145, §1 blocker row | "Aggregate charge: **170.52 µs** warm and **172.74 µs** dropped, the sum of the per-unit charges over 540 units, at a mean of 0.3158 and 0.3199 … The per-state medians are a different pair: 0.29 µs cold and 0.31 µs resident. The medians are not a per-unit factor, they are not profile totals, and 540 × 0.29 gives 156.6 µs" |
| lines 168–188, §1d item 2 | records the old product as wrong, gives the correct sum and means, and states "the medians belong to the cold and resident cache states (the two columns of §3.2), and the 170.52 and 172.74 µs totals belong to the warm and dropped page-cache profiles" |
| lines 190–194, §1d, the post-fix paragraph | "The 0.29 and 0.31 µs are the **cold and resident state** medians, not the warm and dropped **profile** numbers" |
| line 256, §3.2 table | the cache-state check row is the columns **cold 0.29 µs / resident 0.31 µs**; the table's header names the columns as cache states |
| lines 272–277, §3.3 | model-selection input 2 is "the **cache state** (cold or resident … measured at 0.29 µs cold and 0.31 µs resident)" and, separately, the page-cache profile |
| lines 445–451, §6.1a | the aggregate under its own label: "**summed over the 540 units**, at a mean of 0.3158 µs per unit warm and 0.3199 µs dropped. That is the aggregate charge, and it belongs to the warm and dropped profiles"; then "The 0.29 and 0.31 µs of §3.2 are a different pair: the medians of the per-state pilot charges … They are not a per-unit factor, and 540 × 0.29 would give 156.6 µs" |
| line 565, §6.6 | "per-state medians 0.29 µs cold and 0.31 µs resident; the charge summed over 540 units is 170.5 µs warm and 172.7 µs dropped" |
| line 586, §6.6 | "a cache-state read of 0.29 or 0.31 µs", which is a state-dependent per-read cost and not a product |
| line 802, §11 | "state read 170.52 and 172.74 µs", the aggregate, in the list of charges the check should verify |

The PR #182 description (revision 4.2) says the same in its own words: the
aggregate charge is labelled "the sum of the per-unit charges over 540 units …
That is the profile figure and it belongs to the warm and dropped profiles", and
the medians are labelled "a different pair: the **0.29 us cold and 0.31 us
resident** medians. They are not warm-profile or dropped-profile numbers, and
they are not a per-unit factor: 540 x 0.29 gives 156.6 us".

No live sentence in the report or the description puts the medians on the
profiles, and none multiplies a median by 540 to reach a total.

### 1.3 What still contains the old string, and why it is not a live claim

Two places still print the wrong product, and one frozen file still prints the
loose phrase:

1. `REPORT.md` line 172, §1d item 2: "This report and the draft PR wrote
   \"0.29–0.31 µs per unit × 540 = 170.52\". That product is wrong." The string is
   the object of the correction, in the same sentence followed by the correct
   arithmetic.
2. The PR #182 description, revision 4.1 note: "this description and the report
   wrote \"0.29-0.31 us per unit x 540 = 170.52\", which is wrong — the per-state
   medians are stated as medians". Same form: a quotation of the fixed error in
   the change log.
3. `PROTOCOL-AMENDMENT-4.md` lines 41–42, a dated amendment committed at
   `8212a76`: "The state read is 0.29 to 0.31 µs per unit as this record measures
   it, which is **170.52 µs** warm and **172.74 µs** dropped over 540 units." The
   file is byte-identical to `a416646` and its digest is enforced, so it was not
   edited; §1d states how it is read (medians per state, totals by summation).

I read items 1 and 2 as correction history, not as surviving claims: neither is
used to carry a number, and each is marked wrong on the spot. Item 3 is the one
place where the loose phrasing remains in the record, and it remains because the
file is frozen and digest-enforced by design. That is disclosed in §1d and it
changes no number, so I do not count it as a blocker. If the owner wants the
quoted string gone as well, the two change-log paragraphs are the only place to
touch, and that is an editorial choice, not a defect I ask for.

## 2. R1b — the comment names the profile beside the state

`router.py` lines 473–484 at this head read:

> The route's regression inputs are F, k and mean_id, but it fits 20 models
> (5 folds x 2 profiles x 2 cache states) and selects one of them from the cache
> state.  So the whole cheap decision, state read included, is its charge: the
> charged accounting is primary (Amendment 4) and the label comes from it.  The
> state read is measured per cache state: 0.29 us cold and 0.31 us resident.
> Those two medians belong to the cold and resident states, not to the warm and
> dropped page-cache profiles; the profile figures are sums over 540 units
> (170.52 us warm, 172.74 us dropped).  The block below computes the minimal
> charge of Amendment 3, which leaves the state read out; it is kept beside the
> charged accounting as a counterfactual only and is not the verdict.

The profile now stands beside the state twice: in the model count
"2 profiles x 2 cache states", which is the same 20 that
`results/routing.json` reports, and in the sentence that sends the medians to the
states and the sums to the profiles. R1b, as the check stated it ("names the
profile beside the state"), is met.

### 2.1 The comment still matches the code

- `evaluate` fits one model set per `(held-out class, profile, state)` — 5 × 2 × 2
  = 20 — and each test unit is decided with the model of its own bucket. The
  `folds` list has 20 entries and `fitted_features.cdg_cheap_route.models_fitted`
  is 20.
- `fit_cheap` regresses on `F`, `k` and `mean_id` only, so "regression inputs" and
  "model-selection inputs" stay apart, as Amendment 4 §2.2 requires.
- `primary[profile]` is built from the charged decision cost, and `label` is set
  from `e2_charged_any` on `primary`. The minimal block fills only
  `label_at_minimal_charge_counterfactual` and the `E2_*_at_minimal_charge` keys.

### 2.2 One wording note, not a blocker

The selection clause still reads "selects one of them from the cache state", and
§3.3 lists the page-cache profile as a model-selection input beside the state.
Within a run the profile is the harness-supplied condition (report §3.3 item 2,
§9.9; PR #182 body), so the state is what the route reads at decision time and the
fold and the profile are fixed for the run. Read that way the sentence is not
false, and the comment names the profile two lines later. A future edit could say
"from the cache state within the profile" and remove the last ambiguity; that is
style, it moves no number, and I do not make it a condition of this verdict.

## 3. Scope — the diff against `main`

`git diff --name-status origin/main 80f9752` lists **13 files, all additions, all
under `research/cdg-route-001/`**, with no modification, deletion or rename
anywhere:

```
A research/cdg-route-001/FROZEN.json
A research/cdg-route-001/HASHES.txt
A research/cdg-route-001/PRIOR-ART.md
A research/cdg-route-001/PROTOCOL-AMENDMENT-1.md
A research/cdg-route-001/PROTOCOL-AMENDMENT-2.md
A research/cdg-route-001/PROTOCOL-AMENDMENT-3.md
A research/cdg-route-001/PROTOCOL-AMENDMENT-4.md
A research/cdg-route-001/PROTOCOL.md
A research/cdg-route-001/REPORT.md
A research/cdg-route-001/pilot_decisions.py
A research/cdg-route-001/results/decision-cost.json
A research/cdg-route-001/results/routing.json
A research/cdg-route-001/router.py
```

- **No CDG-COST-002 file, no other record.** `git diff origin/main 80f9752 --
  research/cdg-cost-002` is empty: the branch's CDG-COST-002 tree is the byte-exact
  `main` tree, so the merge brought `main` in and changed none of it.
- Git reports PR #182 as 13 changed files, 12 commits, `mergeable_state` clean.
- **History as the author describes it.** `47403d6` has the single parent
  `f9ae0bf`; `80f9752` has the two parents `47403d6` and `4e26a82` (the CDG-COST-002
  merge on `main`). Linear, then a normal merge: no rebase, no amend, no
  force-push.
- The fix commit alone, `git diff --numstat f9ae0bf 47403d6`, is
  `2 2 HASHES.txt`, `40 19 REPORT.md`, `7 3 router.py` — comment, wording and hash
  metadata only.

## 4. Artifacts — unchanged

- `sha256sum -c HASHES.txt` in `research/cdg-route-001`: **12 of 12 OK, exit 0**.
- `HASHES.txt` sha256 `7d220f3c63822009751e6e967775027127393cf9c32776ae340242861c4680c5`,
  the digest in PR #182's description; the `REPORT.md` and `router.py` lines moved
  because those two files changed, and nothing else in the list did.
- **Every measurement file is byte-identical to `a416646`**: `results/routing.json`,
  `results/decision-cost.json`, `pilot_decisions.py`, and the frozen and dated files
  `FROZEN.json`, `PROTOCOL.md`, `PRIOR-ART.md` and amendments 1–4 all compare equal
  with `git diff --quiet a416646 80f9752 -- <file>`. No measured number moved.
- **`router.py` at this head**: exit 0, no stderr, prints `label:
  NEGATIVE-BASELINE`, and writes `results/routing.json` at
  `ee41233f794fdcc7aa8223394e1538e3a122236a4673b9601ebc0f0d402bb11d` — the
  committed blob, with `git status` clean after the run, so the rewrite is
  byte-identical.
- **Labels.** `stop_conditions.label` is `NEGATIVE-BASELINE`;
  `label_at_minimal_charge_counterfactual` is `CANDIDATE_FOR_INDEPENDENT_REVIEW`;
  `E2_fired_at_charged_charge` is true and `E2_fired_at_minimal_charge` is false.
  The diff adds no competing primary claim.
- **N3's disclosure is retained.** §7a gives the sensitivity grid and the exact
  break-even factors (`0.9652` absolute, `1.7261` relative warm; `1.0565`,
  `1.8985` dropped), and §9.2 says the direction of the machine-mixing bias is not
  established and not claimed: "a decision cost 3.5% lower would give the label
  `CANDIDATE_FOR_INDEPENDENT_REVIEW` instead of `NEGATIVE-BASELINE`". The same
  sentence is in the PR description.

## 5. What this check did not cover

- **No measurement.** Nothing was timed; every figure above comes from a committed
  file or from arithmetic on it. The pilot was not re-run.
- **No merge and no merge rehearsal.** `mergeable_state` was read from the API; I
  did not create the merge commit and did not evaluate anything downstream of it.
- **Nothing about the line itself.** The disposition stays the bounded negative of
  §1 and §8 of the report: one store, one synthetic family, one clause in one
  profile with a 3.5% margin. This check says the record is internally correct and
  unchanged; it does not say the routing line is worth reopening.
- **No review of CDG-COST-002.** That record was merged on `main` before this
  head; only the equality of the branch's copy with `main` was checked.

## 6. Result

Head `80f9752b43afed1d9eb0809e137a002b28a815f8`, revision 4.2:

- **R1a — closed.** The medians are labelled as the cold and resident state
  medians wherever they appear; the aggregate charge is a separate figure under its
  own label; no live sentence mixes them and no product survives as a claim.
- **R1b — closed.** The `router.py` comment names the profile beside the state, and
  it still matches the code and Amendment 4.
- **Scope — as described.** The diff against `main` is the 13 files of this record,
  and the CDG-COST-002 files are `main`'s.
- **Artifacts — unchanged.** 12/12 hashes, measurement files byte-identical to
  `a416646`, `router.py` exit 0, `label: NEGATIVE-BASELINE`, `routing.json` at
  `ee41233f…`, N3 retained.

**ACCEPT AS BOUNDED NEGATIVE RECORD. No remaining blockers.** In my view the head
is ready for the owner to merge. This document grants no merge clearance of its
own: the owner decides with the consultant. Nothing was merged, no author file was
edited, no measurement was taken, zero spend, no force-push.
