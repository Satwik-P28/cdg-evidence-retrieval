# R221 — the physical cap frontier for selective positions

The controller is R217's and is unchanged in principle: a cap is a fraction of the measured
source archive, a configuration is built, `VACUUM`ed, closed, and measured with `os.stat`.
A configuration whose measured file exceeds its cap is reported **infeasible**, never
re-labelled at a larger premium.

What is selected: terms whose exact position lists are stored (arm J, checkpoint 8). Coverage
is conjunctive — a phrase is answered from positions only when every one of its terms is
selected; otherwise the query falls back to a source scan. Partial coverage never produces a
count.

Policies are fitted on one half of the frozen queries (100 instances, 50 distinct phrases)
and evaluated on the other half (100 instances). Six policies: `df` (rarest terms first),
`stability` (least churn), `greedy-benefit` (measured latency saved per measured byte),
`greedy-verify` (verifications avoided per byte), `local-swap` (greedy plus at most 300
one-for-one improving swaps), and `exact` (exhaustive over the terms of the training phrases,
truncated to 14 terms).

## Frontier (AP, source 1,122,304 B; pos_compact index 1,560,576 B)

| cap | fraction | best feasible policy | measured | coverage | median | P95 |
|---:|---:|---|---:|---:|---:|---:|
| 56,115 | 5% | — (all six infeasible; floor 73,728) | 73,728 | — | — | — |
| 112,230 | 10% | `df` | 106,496 | 0.04 | 41,611 | 63,989 |
| 224,460 | 20% | `greedy-benefit` | 172,032 | 0.32 | 45,321 | 76,978 |
| 448,921 | 40% | `greedy-verify` | 172,032 | 0.32 | 40,557 | 47,120 |
| 673,382 | 60% | `greedy-benefit` | 172,032 | 0.32 | 41,477 | 52,020 |
| 1,122,304 | 100% | `greedy-verify` | 172,032 | 0.32 | 39,453 | 43,610 |
| 1,560,576 | 139% | `stability` | 1,114,112 | 0.39 | 39,563 | 55,656 |

Reference: the uncached source scan on the full workload is 42,752 µs median / 80,602 µs
P95. The evaluation half of the workload is a different (easier) subset, so the frontier's
medians are compared only to each other and to their own fallback path, not to the full-set
numbers.

## Findings

1. **The 5% cap is physically infeasible.** The smallest buildable configuration measures
   73,728 bytes — 6.6% of source — because a SQLite database with the dictionary floor
   cannot be smaller. R217 reported the same floor; this round confirms it at a second cap
   resolution and with a different index family.
2. **Coverage saturates at 32%.** Greedy policies stop at 91 terms and 172,032 bytes no
   matter how large the cap is, because they have covered every training phrase they can.
   On the held-out half they cover 32% of phrases. Selection fitted on one query half does
   not transfer to the other: the terms that help are query-specific.
3. **No cap improves P95.** The best P95 in the frontier is 43,610 µs (100% cap,
   `greedy-verify`) against 80,602 µs for the uncached scan on the full set and ~47 ms for
   the same fallback path on the evaluation subset. The fallback share dominates: 68% of
   evaluation phrases still scan.
4. **`df` and `stability` are the wrong rules.** Rare terms are cheap to store but rarely
   appear in phrases; stability selects 8,842 terms at the largest cap (761,856 B) and still
   covers 4%. Selecting by what phrases need beats selecting by what postings look like.
5. **`exact` is not a usable policy.** The training phrases use more than 14 distinct terms,
   so the exhaustive search is truncated and its coverage is 0. It is reported as infeasible
   to apply, not as a poor policy.
6. **Integration saves a constant 28,672 bytes.** Every configuration's complete archive is
   exactly one database overhead smaller when the index tables live inside the source file,
   with `reopen_ok: true` and identical query results after reopening. The saving is a
   property of the file layout, not of the selection.

## Verdict

Selective positional coverage does not buy a latency reduction at any physical cap that is
smaller than the full index, and it does not buy one at the full index either. The mechanism
is sound and exact — zero parity mismatches, zero false negatives in every feasible
configuration — but the conjunctive coverage requirement means the tail is decided by the
uncovered majority. Nothing is promoted.
