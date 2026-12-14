# CDG-ROUTE-001 — exact-head check at `f9ae0bf`

Reviewer: independent review, draft PR #185 against `main`. Subject: draft PR #182
(`research/cdg-route-001`, base `main` at `f3c89b8`).

- **Head reviewed:** `f9ae0bf4de599ca4dde3e47353acc08a9849d925`
- **Parent:** `a416646527d1c3a108f11bb8e4658b25f367a1c2` — one parent, so a linear
  commit, not a merge or a rebase
- **Commit:** "CDG-ROUTE-001: correct the stale state-charge comment and the per-unit
  wording", 2026-12-14 23:26:51 +0000
- **Diff against `a416646`:** 3 files, +47 −11 — `HASHES.txt` (+2 −2),
  `REPORT.md` (+38 −4, three hunks plus a new §1d), `router.py` (+7 −5, the
  comment above the minimal-charge block)
- **Earlier reviews:** `REVIEW-rv182-route-001-state-charge.md` at `1739e9a`
  (ACCEPT WITH CHANGES, blocker B1), `CHECK-rv182-route-001-a416646.md` at
  `a416646` (ACCEPT AS BOUNDED NEGATIVE RECORD, B1 closed, nits N1–N3)

## Verdict

**ACCEPT WITH CHANGES — one remaining item, R1, in two parts.** The charge, the
label, the evidence and the arithmetic are correct and unchanged. R1 is about the
new median wording: it ties the two medians to the warm and dropped profiles, and
they belong to the cold and resident cache states (R1a); and the new comment names
only the cache state as the model-selection input, where Amendment 4 §2.2 names
the page-cache profile too (R1b). No number moves. Both are one-line edits.
Nothing here blocks the negative itself.

No merge clearance is granted by this document. The owner decides with the
consultant. No new measurement, zero spend, no edit to the author's files, no
merge, no force-push.

## 1. The comment now matches the code and Amendment 4 — passes on the charge, one wording point (R1b)

`router.py` lines 473–479 at this head read:

> The route's regression inputs are F, k and mean_id, but it fits 20 models
> (5 folds x 2 profiles x 2 cache states) and selects one of them from the cache
> state. So the whole cheap decision, state read included, is its charge: the
> charged accounting is primary (Amendment 4) and the label comes from it. The
> block below computes the minimal charge of Amendment 3, which leaves the state
> read out; it is kept beside the charged accounting as a counterfactual only and
> is not the verdict.

Checked against the code, not the comment:

- **20 models.** `results/routing.json` has a `folds` list of exactly 20 entries
  and `fitted_features.cdg_cheap_route.models_fitted` is 20, over 5 folds x 2
  profiles x 2 states.
- **Selection from the cache state.** `evaluate` fits one model set per
  `(held-out class, profile, state)` — 5 × 2 × 2 = 20 — and each test unit is
  decided with the model for its own bucket. `fit_cheap` regresses on `F`, `k`,
  `mean_id` only, so "regression inputs" and "model-selection inputs" stay apart
  as Amendment 4 §2.2 requires. Note for **R1b**: the selection also uses the
  profile, and the new comment names only the cache state.
- **Charged accounting is primary.** `primary[profile]` is built from the charged
  decision cost (`outcome[1]`, state read included), and `label` is set from
  `e2_charged_any`, computed on `primary`.
- **The minimal block is a counterfactual.** The block below the comment fills
  the `minimal` dict and the `minimal_charge` key. It feeds
  `label_at_minimal_charge_counterfactual` and the `E2_*_at_minimal_charge`
  fields, and no branch of the primary label reads it.

**Run.** `python3 router.py` at this head: exit 0. Last line before the write:
`label: NEGATIVE-BASELINE`. It wrote `results/routing.json` at
`ee41233f794fdcc7aa8223394e1538e3a122236a4673b9601ebc0f0d402bb11d`, and `cmp`
shows that file is byte-identical to the committed one. So the comment now
describes what the code does, and the code still does what it did at `a416646`.

## 2. The medians and the aggregate — **the product is gone, the attribution is wrong**

### 2.1 The product is gone — passes

No place in the record or the PR description now multiplies a median by 540.
`REPORT.md` §1d states the wrong product only to reject it ("0.29 × 540 gives
156.6 µs, not 170.52 µs"), and the PR #182 body does the same. `HASHES.txt`,
§1 blocker table, §3.3, §6.1a and §6.6 all give the aggregate as a sum of the
per-unit charges. `PROTOCOL-AMENDMENT-4.md` lines 41–42 keep their own sentence,
"0.29 to 0.31 µs per unit ... 170.52 µs warm and 172.74 µs dropped over 540
units"; that is a range per unit and totals per profile, which is not the product,
and the file is a dated amendment that the record does not edit. Correct.

### 2.2 The aggregate is right — passes

Recomputed from the committed files with `router.py`'s own loaders (`load_published`,
`load_decisions`, `build_units`), no new measurement:

| grouping | units | sum, µs | mean, µs | median, µs | min | max |
|---|---:|---:|---:|---:|---:|---:|
| warm | 540 | **170.52** | **0.31578** | 0.31 | 0.28 | 0.39 |
| dropped | 540 | **172.74** | **0.31989** | 0.31 | 0.28 | 0.40 |
| cold state | 540 | 165.75 | 0.30694 | **0.29** | 0.28 | 0.39 |
| resident state | 540 | 177.51 | 0.32872 | **0.31** | 0.28 | 0.40 |

The totals, the means and the charge the verdict uses all match the record:
170.52 / 172.74 µs, means 0.3158 / 0.3199, and 165.75 / 177.51 µs for the
state-pricing sensitivity. `0.29 × 540 = 156.6` and `0.31 × 540 = 167.4`, so
neither median is a per-unit factor.

### 2.3 The attribution is wrong — **R1a**

`REPORT.md` §1d line 172–176 says:

> The 0.29 µs warm and 0.31 µs dropped are **medians of the per-state pilot
> charges**, and `0.29 × 540` gives 156.6 µs, not 170.52 µs.

"Per-state" is the right word for the source, but the adjectives on the numbers
are the cache states, not the profiles. The table above shows the medians of the
**warm** charges and of the **dropped** charges are both **0.31 µs**; 0.29 µs is
the **cold** state's median and 0.31 µs the **resident** state's. Of the 540 warm
units, 144 carry 0.29 µs, which is a plurality but not the median.

The same pairing repeats in §6.6: "with a measured charge of the cache-membership
part only (per-unit medians 0.29 and 0.31 µs, which sum to 170.5 and 172.7 µs over
540 units)". Two medians do not sum to the totals, and the medians are not the
profiles' medians.

The source of the two numbers is clear and correct where it is stated: §3.2 and
`PROTOCOL-AMENDMENT-1.md` §1 tabulate 0.29 µs in the **cold** column and 0.31 µs
in the **resident** column. So the fix needs one rewrite, not new arithmetic:

- Say the medians belong to the cache state: "the pilot's cache-state check has a
  median of 0.29 µs in the cold state and 0.31 µs in the resident state".
- Say the aggregate belongs to the profile: "summed over 540 units that is
  170.52 µs warm and 172.74 µs dropped, at means of 0.3158 and 0.3199 µs per unit".

R1a is a wording change in one sentence of §1d and one parenthetical in §6.6. It
moves no number, no label and no conclusion. But it is the exact claim the
revision says it corrected, and as written the record still states the two
medians for something they are not, so this check cannot sign item 2 off.

**R1b** is the same kind of leftover, one file over. The new comment says the
route "selects one of them from the cache state". The code selects from the cache
state **and** the profile, and Amendment 4 §2.2 lists both as model-selection
inputs. The profile is the harness-supplied assumption, so it adds no charge, but
a comment on the charging should name it. One line: "from the cache state and the
profile".

## 3. Hashes, byte identity and the measured numbers — passes

- `sha256sum -c HASHES.txt`, run with the working directory at
  `research/cdg-route-001`: **12 of 12 OK**, exit 0 — `FROZEN.json`, `PRIOR-ART.md`,
  amendments 1–4, `PROTOCOL.md`, `REPORT.md`, `pilot_decisions.py`,
  `results/decision-cost.json`, `results/routing.json`, `router.py`.
- `HASHES.txt` itself hashes `5130a9d7a61bcb93877d32b8e2c52eabf8f12bd4495b3202398e8cfc063d78ad`,
  the digest the PR body reports. Its two changed lines are `REPORT.md`
  (`69e66642…`) and `router.py` (`1abbb6b7…`), the two files that changed. The
  `results/routing.json` and `results/decision-cost.json` lines keep
  `ee41233f…` and `373ce009…`.
- **Every file of the record, blob by blob, against `a416646`:** only
  `HASHES.txt`, `REPORT.md` and `router.py` differ. `results/` is empty in the
  diff. `PROTOCOL.md`, `PRIOR-ART.md`, `FROZEN.json` and amendments 1–4 have the
  same blob ids at both commits, so no frozen or dated file was edited in place.
- **No measured number moved:** `results/routing.json` is byte-identical, so every
  regret total, share, break-even factor and slope is the same object. The 20
  fold slopes are still 0.9729–0.9888 cold and 0.2956–0.3673 resident. The report
  edits are the §1 status line, the §1 blocker-table row, the new §1d, one
  sentence in §6.1a and one parenthetical in §6.6. The only table cell that
  changed is a wording cell in the §1 revision table; no measured number did.
- History: `a416646` is still an ancestor of `f9ae0bf`, with one parent and one
  new commit. No force-push, no rebase.

## 4. Scope of the diff and the label — passes

- The three changed files are the comment, the wording and the hash list. No
  script other than the comment changed, no result changed, no protocol or
  amendment changed, no new file except this one on the reviewer's branch.
- `stop_conditions` at this head:

  | key | value |
  |---|---|
  | `label` | **`NEGATIVE-BASELINE`** |
  | `label_at_minimal_charge_counterfactual` | `CANDIDATE_FOR_INDEPENDENT_REVIEW` |
  | `E1_fired` | false |
  | `E2_fired_at_charged_charge` | true |
  | `E2_fired_at_minimal_charge` | false |
  | `E3_novelty_unavailable` | true |

  `NEGATIVE-BASELINE` stays primary in §1, §1c, §6.1, §7 and §11 of the report;
  the diff adds no competing primary claim, and the new §1d says the minimal
  charge "is not the verdict". The counterfactual is still marked wherever it
  appears. `fitted_features` carries the three-way assumption split unchanged.
- N3's disclosure is retained in §7a and §9.2 (break-even factor 0.9652, 3.5%
  margin); the diff does not touch it.

## 5. What this check does not cover

- No new measurement was taken and no paid service was used. Every number above
  comes from a committed file or from arithmetic over it.
- The per-unit value in `results/decision-cost.json` is itself the pilot's median
  over repetitions inside one unit; this check treats those committed values as
  given, as the record does.
- No review of PR #181's record. No opinion on merge.
- I did not re-derive the pilot's timings, the fold fits or the E2 rule; those
  were checked at `a416646` and the objects that carry them are byte-identical.

## 6. Answer to the author's list

| the author says | the files show |
|---|---|
| the comment now states the regression inputs, the 20 fitted models and the state selection | yes, lines 473–479; 20 fold entries, label from the charged accounting; the profile is missing from the list (**R1b**) |
| the record keeps per-state medians apart from the aggregate decision charge | partly — the aggregate is right and the product is gone, but §1d and §6.6 give the medians the **profiles'** names (**R1a**) |
| the PR description carries the corrected wording, a revision-4.1 note, the new head and a new `HASHES.txt` digest | yes; the digest `5130a9d7…` matches, the head matches, and the body's own median wording is not the wrong product |
| N3's sensitivity disclosure is retained | yes, §7a and §9.2 |
| `router.py` still exits 0 and reproduces `routing.json` at `ee41233f…` | yes, exit 0, `label: NEGATIVE-BASELINE`, byte-identical output |
| no measured number moved | yes, `results/` unchanged, frozen and dated files unchanged, 12/12 hashes OK |

## 7. Result

- **B1** (state selector uncharged, at `1739e9a`): closed at `a416646`, still
  closed here.
- **N1** (stale comment): fixed. The comment matches the code and Amendment 4.
- **N2** (the 0.29–0.31 × 540 product): the product is removed and the aggregate
  is correct, but the replacement sentence attributes the medians to the profiles.
  **Open as R1a.**
- **R1b** (new at this head): the corrected comment names the cache state only as
  the model-selection input; the profile selects the model too (§2.2).
- **N3** (3.5% margin on one clause in one profile): kept, disclosed, no change.

**Verdict for head `f9ae0bf4de599ca4dde3e47353acc08a9849d925`: ACCEPT WITH
CHANGES — one remaining item, R1: (a) the medians belong to the cold and resident
cache states, not to the warm and dropped profiles; (b) the comment should name
the profile beside the cache state as a model-selection input. No merge
clearance.**

🤖 Generated with [Codebuff](https://codebuff.com)
