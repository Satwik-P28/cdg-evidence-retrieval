# CDG-ROUTE-001 — protocol amendment 2, before the corrected run

Status: **amendment, timestamped, retained.** `PROTOCOL.md` (sha256
`b2fbdd50f01043da19dd1a0c575e717a7491c0535d98602358be573ecdc59c18`) and
`PROTOCOL-AMENDMENT-1.md` are unchanged and still govern everything this file
does not amend.

Written and committed **before** `router.py` is run again at this revision. At
this commit `results/routing.json` holds the numbers of head `52c6103` and the
corrected run has not happened.

## 1. What the review found

The consultant inspected PR #182 at `52c6103` and ruled CHANGES REQUIRED. Three
findings, and one assertion to withdraw:

* **S-B1, sign error.** `router.py` computed the E2 absolute clause as
  `router_regret - baseline_regret`, which is negative whenever the route is
  better than the baseline, so the clause fired for the wrong reason. The frozen
  rule in `PROTOCOL.md` §6 says "the absolute gap" between the baseline's regret
  and the route's, which is `baseline_regret - router_regret`.
* **S-B2, percentage.** The record said the decision cost consumes 76% of the
  benefit. 76% is its share of the route's **final regret**; its share of the
  **gross savings** is 51.8%. Both are true of different denominators, and the
  record named the wrong one.
* **S-B3, cost accounting.** The record quoted a 2.83 µs per-query median beside
  a 3,092.6 µs total over 540 units without reconciling them, and it repeated
  CDG-COST-002's "324 cells" where the committed files hold 540.
* **Withdrawal.** The record asserted that mixing two machines "likely
  understates the decision cost, which favours the routes under test". That
  direction is plausible and unverified, and it is withdrawn.

## 2. What this amendment changes

### 2.1 A code defect, not a rule change

The E2 test in `router.py` is corrected to the sign the frozen rule states. No
stop condition, threshold, comparator, charge, cell, fold or endpoint changes.
The rule as written in `PROTOCOL.md` §6 is the rule that is now applied.

### 2.2 Two report items added, neither a stop condition

1. **Cost reconciliation.** For each profile the record must show the arithmetic
   that turns the per-unit measured charge into the profile total: the unit
   count, the total, the mean, the median, the maximum, the total that the
   median would give, and the share of the total contributed by units with
   `k >= 100`. The per-unit charge grows with `k` because the token inspection
   is linear in the number of token ids, so the mean and the median are not the
   same number and the record must say which is which.
2. **Sensitivity to the decision cost.** Because the warm E2 margin is small,
   the record must report the verdict as a function of a multiplicative factor
   on the whole decision cost, on a fixed grid, and must report the exact factor
   at which each clause stops firing. This is a report item: it does not change
   the label, which is computed at factor 1.00 from measured values only.

### 2.3 A corrected count

The number of published cells this record consumes is **540**, which is what
`router.py` asserts and what the six committed files hold (5 classes × 6 levels
× 3 documents × 3 rounds × 2 profiles). CDG-COST-002's own report says "324
cells" in several places; that is that record's defect, it is not repeated here,
and this record states 540 wherever it refers to the cells it read.

## 3. What does not change

The comparators and their inputs; the charging rules A and B; the 1,080 decision
units; the leave-one-class-out folds; the primary and secondary endpoints; stop
conditions E1, E3 and E4; the label rule; and the caps. No number in
`PROTOCOL.md` §6 is edited.

## 4. How the verdict is applied at this revision

E2 fires in a profile when either of its clauses fires. The overall label is
`NEGATIVE-BASELINE` when E2 fires in **at least one** profile, which is what
`PROTOCOL.md` §6 fixes and what the corrected code implements. The record must
then say in which profile it fired and in which it did not, and must not describe
the result as a negative in both profiles unless both fire.
