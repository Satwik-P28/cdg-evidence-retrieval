# Independent review — CDG-ROUTE-001 at `1739e9a`

Scope: one targeted review of PR #182, branch `research/cdg-route-001`, head
`1739e9a5e88a5974dc93815d2e7a303019041382`. The single question is the one the
record itself leaves open: the fitted model is selected by page-cache profile and
by cache state, neither of which enters the regression, and both of which decide
which fitted model is used.

Not reviewed here: PR #181's record, the product code, the manuscript. No new
measurement was made, no paid API was used, no timing was run. `router.py` was
executed twice headlessly (it does no timing and writes no timestamp) to check
reproducibility. Every number below was recomputed from the committed files at
this head, not taken from `REPORT.md`.

Verdict: **ACCEPT WITH CHANGES**. One blocker, B1 below. The disposition —
bounded negative — survives, and the state comparison that carries it gets
stronger. The charge that produces the headline label does not survive.

No merge clearance is granted.

## 1. What the code does at this head

`router.py:326-363` (`evaluate`) fits a separate model for each
`(profile, state)` bucket: `for profile in PROFILES: for state in STATES:` builds
`train_bucket` and `test_bucket` with *both* fields in the filter, then fits
`theta_star`, `k_star`, the conventional model and the cheap model on that
bucket. That is 5 folds × 2 profiles × 2 states = 20 fits, and every unit is
decided by the model belonging to its own profile and state.

What the two selectors are, from CDG-COST-002's own definitions
(`research/cdg-cost-002/PROTOCOL.md` §6.1):

* **profile** `warm` / `dropped` — the operating-system page-cache profile:
  `dropped` runs `posix_fadvise(POSIX_FADV_DONTNEED)` on the frame and its
  side-car before every read;
* **state** `cold` / `resident` — the in-process caches, cleared before the cold
  read and populated for the resident repeat.

So one selector is a process-local cache state and the other is an OS
page-cache condition. Neither is a feature of the frame or the query. Both are
attributes of the measurement, supplied to the runner by the published cells.

The charge (Amendment 3, `router.py:519-600`, `results/routing.json`
`minimal_charge`) removes the measured cache-membership part, 170.52 µs warm and
172.74 µs dropped, on the stated ground that the fitted model never reads the
cache flag. The coefficients are indeed fitted on `F`, `k` and `mean_id` only
(`router.py:233-247`, `fitted_features` in the results). But the route, as
scored, reads the state to choose those coefficients. The record's principle,
"A comparator must pay for the information it reads and for nothing else"
(Amendment 1 §3, restated in Amendment 3 §2.2), is applied to the features
inside one arm and not to the variable that picks the arm.

## 2. The single question, answered

### 2.1 Is excluding the cost of acquiring cache state justified for the route as defined?

**No, not at the charge the record calls minimal, and what it would cost is
already in the record.**

The state is not decorative. The fitted arms differ materially by state: in the
fold table the cheap model's full-arm slope on `log F` is about 0.97–0.99 in the
cold folds and 0.30–0.37 in the resident folds, and the partial-arm slopes and
intercepts differ in the same way (`results/routing.json` `folds`). A router that
does not know the state cannot pick between them.

Two prices are possible, and the record measures the first one:

1. **In-process state, the cheap case.** The pilot measured the membership test
   at 0.29 µs cold and 0.31 µs resident (`REPORT.md` §3.2), 170.52 µs and
   172.74 µs over 540 units. That is exactly the part Amendment 3 removed.
   Charging it back to the route gives 3,092.595 µs warm and 3,210.768 µs
   dropped, and the route's regret becomes 4,075.265 / 4,002.180 µs — the
   revision-2 numbers, to the digit. The E2 absolute clause then fires in the
   warm profile (2,877.506 µs of advantage against 3,092.595 µs of cost), and
   the frozen label becomes `NEGATIVE-BASELINE`.
2. **OS page-cache state, the expensive case.** No cost for establishing it
   exists anywhere in this record. The protocol says why (`PROTOCOL.md` §3.3
   item 8): `mincore` is itself a syscall and is not a portable answer, and
   `fadvise` cannot report. If a route had to establish it, it would pay at
   least a syscall per decision. The record measures a `stat` plus two manifest
   lookups at 1.96 µs (§3.2), so a probe is not free at this scale — but I give
   no number, because none was measured.

The record does not need a number to settle this. The charge sits 2.2% below the
warm E2 boundary, and the boundary in terms of a per-unit state price is
arithmetic:

| profile | measured advantage | measured cost | E2 absolute fires when the state costs more than |
|---|---:|---:|---:|
| warm | 3,048.026 µs | 2,922.075 µs | **0.1166 µs per unit** (125.951 / 1,080) |
| dropped | 3,746.176 µs | 3,038.028 µs | **0.6557 µs per unit** (708.148 / 1,080) |

So a state acquisition costing 0.12 µs per query — one eighth of the record's
own cheap membership test — fires E2 in the warm profile and gives
`NEGATIVE-BASELINE`. Excluding the state cost is therefore not a conservative
choice that only makes the route look better by 5.5%; it is the whole of the
2.2% margin that carries the headline label.

**Judgement.** Excluding the cost is justified only under a definition the
record does not spell out: the route is *told* the state and the profile, and
that is an assumption of the experiment. It is not justified as a property of
the route, because the route consumes the state and pays nothing for it.

### 2.2 Is the supplied profile declared explicitly as an experimental assumption?

**No.** The words "assumption", "assumed" and "supplied" do not appear in
`PROTOCOL.md`, `REPORT.md` or any amendment. What the record has instead:

* `PROTOCOL.md` §4.4 states that the fits are per profile and per cache state
  "because a cold decision and a resident decision are different cost problems".
  That is a justification for the stratification, not a declaration that the
  strata are free inputs a router cannot obtain;
* `PROTOCOL.md` §3.3 item 8 names OS page-cache residency as not knowable before
  traversal and says "This record therefore never uses it as a feature". The
  runner does use it: `profile` is the OS page-cache profile, and it selects the
  model. The report's §3.3 repeats the claim in the form "What the fitted route
  actually reads: `F`, `k` and `mean_id` — nothing else", and `REPORT.md:34` and
  the PR body repeat it. That sentence is true of each arm's coefficients and
  false of the route;
* `REPORT.md` §6.6 says the in-process cache flag equals the cache state in all
  1,080 units, and I confirm the construction: the pilot derives
  `index_resident = digest in engine._frame_index_cache`
  (`pilot_decisions.py:109`), and it equals `state == "resident"` in all 360
  measured unit-states, with no exception. That is an identity by construction,
  not evidence that a router can know the state for free.

So the record declares neither selector as an assumption and charges neither.
It asserts the opposite for the state ("the route pays for the information it
reads and for nothing else") while reading the state to pick the model.

### 2.3 What happens if the route and the two-line rule both pay for the state?

Let the common price be `c` µs per unit. Both totals rise by `540c`, so the
*order* does not change and the *gap* is fixed:

| quantity | warm | dropped |
|---|---:|---:|
| route regret, both paying `c` | 3,904.745 + 540c | 3,829.439 + 540c |
| two-line rule regret, both paying `c` | 1,738.743 + 540c | 2,275.320 + 540c |
| **fixed gap, route minus rule** | **2,166.0 µs** | **1,554.1 µs** |
| ratio at the measured 0.3158 / 0.3199 µs | 2.13× | 1.64× |
| ratio as `c` grows | → 1 | → 1 |

Consequences, stated plainly:

* The two-line rule still wins at every price. The route is never cheaper.
* The "2.0× better at 1/17 of the decision cost" framing does **not** survive
  equal pricing. The regret ratio falls toward 1 because both now pay the same
  acquisition, and the cost ratio
  `(2,922.075 + 540c) / (170.52 + 540c)` falls toward 1 as well. Only the
  absolute gap, 2,166.0 µs warm, is robust.
* The route's loss to the state-appropriate trivial choice gets worse, not
  better, because `always_partial` and `always_full` pay nothing for a state
  they do not need: cold, behind `always_partial` by 610.1 + 540c µs; resident,
  behind `always_full` by 3,110.0 + 540c µs.
* The frozen label under equal pricing at any `c > 0.1166` µs is
  `NEGATIVE-BASELINE` in the warm profile, and `NEGATIVE-BASELINE` overall by
  the frozen rule (E2 in at least one profile). The revision-2 label is the
  price-honest one.

So the comparison the record rests on is sound in direction and stronger in
margin; the label it headlines is not.

## 3. Confirmation of the record's claims at this head

All verified from the files at `1739e9a`, and by running `router.py`.

| claim | result |
|---|---|
| corrected decision cost 2,922.075 µs warm, 3,038.028 µs dropped | **match** (`minimal_charge.decision_cost_minimal_us`) |
| removal of the 170.52 µs and 172.74 µs cache-membership parts | **match**: 3,092.595 − 2,922.075 = 170.520; 3,210.768 − 3,038.028 = 172.740 |
| both E2 clauses do not fire in either profile at the minimal charge | **match**: all four flags false; `E2_fired_at_minimal_charge: false` |
| label `CANDIDATE_FOR_INDEPENDENT_REVIEW` at the minimal charge | **match**: `stop_conditions.label` |
| `NEGATIVE-BASELINE` preserved as the revision-2 result | **match**: `label_at_charged_charge: NEGATIVE-BASELINE`, `E2_fired_at_charged_charge: true`; `REPORT.md` §7 reports both |
| cold 4,168.0 against 3,557.9 | **match**: 4,168.016 against 3,557.905 |
| resident 3,566.2 against 456.2 | **match**: 3,566.167 against 456.159 |
| `PROTOCOL.md` and `PRIOR-ART.md` byte-identical and unchanged | **match**: digests `b2fbdd50…` and `d9f4eff4…` equal `FROZEN.json`, `HASHES.txt` and `REPORT.md`; `sha256sum -c HASHES.txt` passes for all 11 files |
| Amendment 3 committed before the corrected result | **match**: `154b547` adds only `PROTOCOL-AMENDMENT-3.md`; `results/routing.json` at `154b547` is still `d679f29`'s copy (sha256 `da6d71f8…`); the corrected file appears only at `1739e9a` |
| no new measurement at this revision | **match**: `router.py` times nothing and writes no timestamp; it reads the published cells and the pilot's file |
| two runs of `router.py` agree | **match**: exit 0 twice, byte-identical to each other and to the committed `results/routing.json` (sha256 `bbf27424…`) |
| PR #182 points at this head | **match**: head sha `1739e9a5…`, base `main`, draft, mergeable but not merged |

The controls and stop conditions also hold as reported: E1 not fired, E3 true in
advance, E4 not fired, five of five pilot controls passed.

The record's own open question, whether the state-by-state comparison is a sound
basis for a negative when E2 does not fire: **yes, it is**, and it is the part of
this record I would keep unchanged. It compares each state against the trivial
choice that is correct there, and it does not depend on the charge defect. The
defect only makes that comparison more negative.

## 4. Blocker

**B1 — the charge excludes the variable that selects the model.**

Required before this record can be accepted as accurate:

1. Either (a) charge the route the measured state-membership part, 170.52 µs and
   172.74 µs, as primary. That restores 3,092.595 / 3,210.768 µs of decision
   cost, 4,075.265 / 4,002.180 µs of regret, and the label `NEGATIVE-BASELINE`;
   or (b) declare both selectors explicitly as experimental assumptions — the
   route is handed the OS page-cache profile and the in-process cache state, and
   pays nothing for either — in `REPORT.md` §1/§3.3/§4 and in the PR body, with
   the break-even price, 0.1166 µs per unit in the warm profile, and the note
   that a real router pays a syscall (unmeasured) or the 0.29–0.31 µs membership
   test.
2. Correct the feature statements in `REPORT.md:34`, `REPORT.md:178`, §1b and the
   PR body. "The fitted route reads `F`, `k` and `mean_id` — nothing else" is
   true of the coefficients and false of the route; the route also reads
   `profile` and `state` to choose them. Amendment 3's "the cache-membership part
   … is not part of this route's cost" must be withdrawn or qualified for the
   same reason.
3. State the consequence in §7 and §11: the frozen label `CANDIDATE…` holds only
   at zero state cost, and any state cost above 0.1166 µs per unit gives
   `NEGATIVE-BASELINE`. It is acceptable to keep the negative on the state
   comparison; it is not acceptable to keep the label without saying what it
   rests on.

No other blocker. The arithmetic, the hashes, the commit order, the
reproducibility, the removal of the cache-membership part as an arithmetic
matter, and the state comparison all check out. The disposition — a bounded
negative that stops this line — is supported by the evidence, including under
the corrected charge.

## 5. Non-blocking

1. `REPORT.md` §9 says the direction of the machine-mixing bias "is not
   established and is not claimed"; good, and this review does not supply one.
2. The two-line rule is reported honestly as the state-appropriate trivial
   choice, not a predictor (§6.6). The "two-line" label still overstates it: it
   is a one-bit state read. Not a blocker.
3. The per-state charge of 170.52 / 172.74 µs is the pilot's membership test at
   0.3158 / 0.3199 µs per unit; the `by_state_at_minimal_charge` fields use
   165.75 / 177.51 because they pool the profiles differently. Both are
   internally consistent; a reader may confuse them. Not a blocker.

## 6. Verdict

**ACCEPT WITH CHANGES.** Blocker B1 only. The bounded negative stands; the
primary charge, the feature claim it rests on and the headline label do not.
No merge clearance.
