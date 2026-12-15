# CDG-FB-003-R1 — evidence reconciliation addendum

Status: **provisional negative-result record. Evidence reconciliation only.**
No new measurement was run for this addendum. No workload, policy, threshold or
representation was changed. No confirmation family was read again. Every number
below is read or re-derived from an artifact committed at evidence revision
`c74eb25ea167a2b351a11a9e9f3189023397a442`.

Revised by CDG-FB-003-R2, documentation only. The R1 blocker closure table and
the full correction ledger are in `reconciliation-r2.md`; every number below was
re-checked against `c74eb25` for R2.

This addendum answers the independent review of `c74eb25`. It corrects one
wrong comparison in the author handoff (FB003-B1), downgrades the confirmation
classification (B2), corrects the statistical interpretation (B3, B4, B6), scopes
the baseline claim (B5), audits adaptive cost accounting statically (B7), and
audits migration implementation and test coverage statically. The negative
performance result does not change: **the joint target of 1.25x count speed and
20% lower durable storage against native FTS5 on the frozen `bips` cohort was
not achieved.**

## 1. Evidence identity

| item | value |
|---|---|
| branch | `freebuff/6f1f2d6c0382beb73a39b972` |
| evidence revision | `c74eb25ea167a2b351a11a9e9f3189023397a442` |
| tree | `f91a66af0d844068cefda9cbee3c5cf323684706` |
| start commit is an ancestor | `44c86326af2a8c2fea1b73f6a412e041bc7c8d86` (yes) |
| commits from start to evidence revision | 26 |

Artifact digests at the evidence revision. The blob identifiers are Git object
names (SHA-1 over the blob). They authenticate *identity in Git*, not authorship
and not correctness. The SHA-256 values were computed from the working tree and
match the same bytes.

| artifact | Git blob | SHA-256 |
|---|---|---|
| `results.md` | `707ffb22b2053f3ce16fc7118a3f10c4acbbc8a1` | `ac62b02b6d4e340372f828c74db4faf4b9291d49e726b1bc6868cae45f8e04d6` |
| `cohort.json` | `63212c1b02a2a9a796eb1bd2396436e77f6dc36c` | `a42bcfd7f0987b4c527086fb63aecfaae6de252e4d099cc1249233a99df12f10` |
| `equiv-bips-zstd.json` | `466e455c3933e239202b461b1aafc529937c46dc` | `71147e05210480b0490ef03df1375de0a321d34dca8b9ba3837dfb1351e2001b` |
| `paired-ci.json` | `92d43c4579143c67a294088b927952c92f7e0673` | `1d53558a2f063711e1b354a58e7c40d0a60c062e622fa9fbb22ef7d35a8e7f62` |
| `adaptive-select.json` | `30aa5efea4c55303a67f46177a800188a59336b5` | `c8bdf0d600c68f3d3fb89b91694358f237d00196a140e84833d5dea446460384` |
| `adaptive-confirm.json` | `c243558845c841c752e09c6e13a1e01688e95268` | `e713ae49ad002b28ae17c36aad88034a9eaf08c08387f130c2c0222efebd26a4` |
| `isolated.json` | `d454ab60bd9fa72338417a45ffbd5778f98857be` | `b589bedbc955edf3aaa220f9e411165d9659098037949773cd0350a8413fd372` |
| `randomized.json` | `c3355e07158bed0c24547ebebc3b765df8ecfcba` | `c735f70e829e634bbdacfa9e677fa967f5dc19a6176baf177963b71631417f45` |

There is no execution receipt, wall-clock log or CI run attached to any
artifact. Git commit times are the only chronology that exists.

This addendum and the corrected `results.md` were written at a later revision.
The digests above identify the reviewed evidence revision `c74eb25`, not the
reconciliation revision; the corrected prose changes no artifact and no number.

Publication. The reconciliation is published on `research/cdg-fb-003-r1`; the
branch tip that carries this note is the publication head. The chat branch `freebuff/6f1f2d6c0382beb73a39b972` exists locally.
When checked, origin's ref of that name pointed to `12e9c75`, a history with no
merge base with `c74eb25` that does not contain it; no remote ref contained the
evidence revision. The new branch carries `c74eb25` as an ancestor, so a
reviewer can fetch both revisions from one ref.

## 2. FB003-B1 — the gap arm is a trade-off, not a dominated arm

The earlier author handoff said the R300 gap arm was "neither faster nor
larger". That is wrong. It is slower and smaller. With `zstd_varint` spans
(`equiv-bips-zstd.json`, `families.bips`):

| arm | count p50 (ms) | p50 ratio to CDG | durable bytes | durable vs CDG |
|---|---:|---:|---:|---:|
| CDG positional | 0.018313 | 1.000 | 567,606 | — |
| native FTS5 + zstd spans | 0.020813 | 1.137x slower | 588,290 | 3.64% larger |
| R300 gap + zstd spans | 0.029060 | **1.587x slower** | 531,692 | **6.33% smaller** |

CDG is 6.75% larger than the gap arm; the gap arm is 6.33% smaller than CDG
(the two percentages use different denominators). Block-level
`gap/cdg` is 1.648 mean (95% CI [1.615, 1.681]) and 1.623 median. The correct
statement is: **CDG is about 1.587x faster than the gap arm on this count
workload and 6.75% larger; the gap arm is 6.33% smaller and slower. This is a
latency/storage trade-off. Neither arm dominates the other.** The strongest
FTS5 arm remains slower and larger than CDG, which is the only dominance the
artifact supports, and it is limited to count latency and durable bytes on
`bips`.

## 3. Reconciled numbers

The principal figures in `results.md` and where they come from. Fields are JSON
paths under `research/campaigns/freebuff-cdg-003/`. These are the figures that
carry the target, the dominance question and the statistical claims. The
remaining rows (p95/p99, span-codec bytes and reopen decode times, update costs,
the query-cache row) are read directly from the artifacts named beside them in
`results.md`.

| reported | value | artifact | field / denominator |
|---|---:|---|---|
| CDG count p50 | 0.018313 ms | `equiv-bips-zstd.json` | `families.bips.timings.cdg.p50_ms` (p50 over 300 observations: 60 queries x 5 blocks) |
| FTS5 count p50 | 0.020813 ms | same | `...timings.fts5.p50_ms` |
| gap count p50 | 0.029060 ms | same | `...timings.gap.p50_ms` |
| CDG durable bytes | 567,606 | same | `...storage.cdg.durable_bytes` |
| FTS5 durable bytes | 588,290 | same | `...storage.fts5.durable_bytes` |
| gap durable bytes | 531,692 | same | `...storage.gap.durable_bytes` |
| CDG speed over FTS5 | 1.137x | derived | `fts5.p50 / cdg.p50` |
| CDG speed over gap | 1.587x | derived | `gap.p50 / cdg.p50` |
| CDG storage vs FTS5 | 3.52% smaller | derived | `1 - 567606/588290` |
| FTS5 storage vs CDG | 3.64% larger | derived | `588290/567606 - 1` |
| CDG storage vs gap | 6.75% larger | derived | `567606/531692 - 1` |
| paired mean / median FTS5 vs CDG | 1.402 / 1.204, CI [1.1996, 1.7873] | `paired-ci.json` | `equiv_latency_ratio.fts5_vs_cdg` |
| paired mean / median gap vs CDG | 1.648 / 1.623, CI [1.6149, 1.6807] | same | `equiv_latency_ratio.gap_vs_cdg` |
| oracle checks | 180 checked, 0 failures | `equiv-bips-zstd.json` | `validation.checked` = 3 arms x 60 queries |
| isolated compact p50 | 0.037033 ms vs 0.018101 | `isolated.json` | `families.bips.arms.compact.percentiles_ms.p50` |
| isolated compact storage | 781,380 vs 1,139,870 B (31.45% lower) | same | `...arms.*.durable_bytes` |
| compact p50 ratio | 2.046x (reported 2.05x) | derived | `0.037033 / 0.018101` |
| adaptive selected validation | 1.905x, 31.17% | `adaptive-select.json` | `validation_evaluations.lagrangian_2` |
| confirmation PEPS selected | 2.309x, 27.51% | `adaptive-confirm.json` | `families.peps.evaluations.selected` |
| confirmation RFCS selected | 3.221x, 31.88% | same | `families.rfcs.evaluations.selected` |
| span codec savings | bitpacked 21.1%, zstd 45.1% vs varint | `span-bench.json` | per-codec `durable_bytes` on `bips` |

Note on the timing denominator: each arm stores 60 query timings per block for
5 blocks, so `p50_ms` is taken over 300 observations, not 60. The artifact keeps
only the p50, the mean and the five block totals. The 300 individual
observations were discarded by the reporter and **are unavailable** (section 6).

The 63.2% compact-storage figure in `results.md` did not belong to this
campaign. It is the `bips` row of the earlier CDG-002 campaign:
`research/campaigns/freebuff-cdg-002/shared.json`,
`corpora.bips.configs.positional.storage.durable_bytes` = 567,472 and
`corpora.bips.configs.shared_compact.storage.durable_bytes` = 208,982, which is
63.2% lower. That is a different workload, store configuration and denominator
from the CDG-003 isolated result (1,139,870 -> 781,380 B, 31.45%). The 82.9%
serialized-index figure is real but also belongs to a different store: it is
`1 - 74178/432666` from `adaptive-select.json`
`validation_evaluations.all_compact.serialized_index_bytes` versus
`validation_evaluations.positional.serialized_index_bytes`. It must not be
quoted next to the 63.2% or the 31.45% as if it were the same measurement.

## 4. Confirmation chronology and downgrade (FB003-B2)

Only committed history exists. There are no run logs. The artifacts were
rewritten in three commits, and the selection result changed between them:

| commit (time UTC) | selected policy | validation ratio / storage | confirmation records |
|---|---|---:|---|
| `cd58149` 03:14 | `ridge` | lagrangian_2 = 1.971x / 31.16% | PEPS selected 8/17 compact, 18.3% storage; RFCS 33/100, 10.3% |
| `3b2ae7a` 03:25 | `ridge` | lagrangian_2 = 2.037x / 31.16% | PEPS selected 8/17; RFCS 35/100 |
| `812ec6a` 03:37 | `lagrangian_2` | lagrangian_2 = 1.905x / 31.17% | PEPS 13/17, 27.51%; RFCS 96/100, 31.88% |
| `c74eb25` 03:54 | `lagrangian_2` | unchanged | unchanged from `812ec6a` |

`adaptive-select.json` and `adaptive-confirm.json` were written together in
each of `cd58149`, `3b2ae7a` and `812ec6a`. So the confirmation families were
evaluated at least three times, and at least twice **before** the final
`lagrangian_2` selection existed. The commit messages attribute the changes to
target accounting ("Charge shared bytes only to the compact arm") and target
extraction, and the artifact differences are consistent with that: the
PEPS/RFCS selected arm moved from 8/17 and 33/100 compact revisions to 13/17 and
96/100, and PEPS storage reduction moved from 18.3% to 27.5%. The commit message
for the accounting change names `_marginal_bytes_at`, which originally charged
the shared blob to both arms.

Consistency with the commit messages is not evidence of independence. Nothing
in the repository records who looked at the confirmation output, or when,
between runs. Therefore:

- The final result must be described as **repository-disjoint, repeatedly
  evaluated out-of-family results**.
- It must **not** be described as untouched prospective confirmation, a single
  confirmation access, or a preregistered holdout.
- The confirmation implementation consumes an existing selection file. The
  final committed selection and confirmation artifacts agree, but their exact
  execution chronology is not independently established. Two earlier
  confirmation artifacts already existed when the final selection was
  committed.

Model fitting used `dev_docs` only and policy choice used `bips` only, as the
code shows. That narrower statement survives.

## 5. Statistical re-derivation (FB003-B3, B4, B6)

I re-ran the published bootstrap from the retained block totals with the
published seed and resample count. Every value matches `paired-ci.json` exactly:

| comparison | mean | median | 95% CI | blocks |
|---|---:|---:|---|---:|
| PEPS selected/fixed | 0.9929 | 1.0117 | [0.9389, 1.0469] | 5 |
| PEPS selected/all-compact | 0.8934 | 0.8574 | [0.8548, 0.9641] | 5 |
| PEPS all-compact/fixed | 1.1144 | 1.0792 | [1.0564, 1.1754] | 5 |
| RFCS selected/fixed | 0.9637 | 0.9550 | [0.9451, 0.9832] | 5 |
| RFCS selected/all-compact | 0.9985 | 1.0001 | [0.9795, 1.0190] | 5 |
| RFCS all-compact/fixed | 0.9657 | 0.9719 | [0.9379, 0.9934] | 5 |
| FTS5/CDG block totals | 1.4018 | 1.2037 | [1.1996, 1.7873] | 5 |
| gap/CDG block totals | 1.6477 | 1.6227 | [1.6149, 1.6807] | 5 |

Three corrections follow.

1. **The intervals are not proven to control machine drift.** Each arm ran in
   its own subprocess, and the outer loop finished one arm before starting the
   next (`cohort_equiv.run`, `adaptive_bench.confirm`). Matching block index
   does not pair hardware or page-cache drift when all CDG blocks run before all
   FTS5 blocks. The bootstrap interval describes resampling of five matched
   block-index ratios only. There is no interleaving, no arm-order
   randomisation and no cross-run replication.
2. **Five blocks is the whole sample, and the bootstrap resamples those five
   block-index ratios.** It does not estimate run-to-run variation. This
   experiment's replication and uncontrolled arm order do not support a small
   superiority or equivalence claim. That is a limit of this experiment, not a
   universal rule about five-block designs.
3. **The PEPS comparison shows that an interval can exclude 1.0 without a
   representation difference.** On PEPS, `fixed`, `selected` and `all_compact`
   each recorded 13 compact and 4 full revisions
   (`adaptive-confirm.json`, `families.peps.evaluations.*.representations`) and
   identical serialized index sizes of 134,909 bytes. Their p50 values were
   0.045267, 0.044011 and 0.046662 ms, and `selected/all_compact` was 0.8934
   with CI [0.8548, 0.9641]. The matching aggregate counts are directly
   observed; exact revision-level decision identity is an inference from the
   implementation and eligibility conditions, not a retained decision trace.
   The interval cannot be read as a representation effect, but the experiment
   does not isolate configuration effects from measurement variation and does
   not establish a calibrated noise floor. Separately, the BIPs FTS5/CDG mean is
   sensitive to its unusually slow second FTS5 block (block ratio 2.16576); that
   is a different experiment from the PEPS comparison.

Consequently the result is a **failure to demonstrate** a selected-policy
advantage, not a demonstration of equivalence. No equivalence margin was set or
tested. The supported statements are: the selected policy did not show an
advantage over the all-compact control on the measured out-of-family workloads;
learning was not shown to be necessary; and a constant all-compact policy shows
similar aggregate representation counts and a similar measured outcome. That is
not independent reproduction or demonstrated equivalence.

## 6. Data that no longer exists (FB003-B4)

`cohort_equiv.py` computes per-query timings and returns them from the worker,
then `run()` keeps only `p50_ms`, `mean_ms` and `block_totals_ms`. The committed
`equiv-bips-zstd.json` therefore contains no individual query rows, and the
read-back p50 cannot be reconstructed from the artifact. The same holds for the
180 oracle checks: the artifact keeps `checked` = 180 and an empty failure list,
not per-query expected/actual records.

These rows are **unavailable**. They are not reconstructed here, and no claim in
this campaign should be presented as if they were retained. A future run that
keeps the rows would need a new artifact and a new evidence revision.

## 7. Scope of the baseline claim (FB003-B5)

`cohort_equiv.worker` validates active-scope counts and byte spans, then times
one operation only:

```python
started = time.perf_counter_ns()
arm.count(phrase, tokens)
elapsed = (time.perf_counter_ns() - started) / 1e6
```

Therefore the 1.14x, 1.20x, 1.40x and 1.587x figures are **active-scope phrase
count latency** results. They are not end-to-end evidence retrieval, span
delivery, historical retrieval, update latency or receipt generation. The
artifact marks FTS5 and gap as `historical: false` and `receipts: false`, so the
comparison is a common-operation comparison, not feature equivalence. The
all-history oracle checks quoted in `results.md` come from the adaptive
harness, not from `cohort_equiv.py`.

## 8. Adaptive cost accounting, static audit (FB003-B7)

Traced through `cdg/adaptive.py`, `cdg/engine.py` and
`benchmarks/integrated/adaptive_bench.py`, and checked against
`adaptive-select.json`.

| cost | charged? | evidence |
|---|---|---|
| feature extraction while adding a revision | yes, inside the store build/update path | `cdg/engine.py` calls `adaptive.features_from_shared` in the add path; `build_ms` includes it |
| feature extraction measured separately for training rows | recorded | `development.feature_extraction_ms` = 0.105 ms, `validation` = 0.313 ms |
| ridge fit | recorded, offline | `model_fit.ridge_fit_ms` = 0.1872 ms |
| GBDT fit | recorded, offline | `model_fit.gbdt_fit_ms` = 0.4788 ms |
| inference | recorded, offline | `model_fit.inference_ms` = 0.0375 ms (ridge), 0.0362 ms (GBDT) over 9 rows |
| serialized model state | **yes, in durable bytes** | the model is written into the manifest (`engine._manifest`), and `lagrangian_2` durable bytes 784,628 exceed `all_compact` 781,380 by 3,248 B, matching `model_bytes` 3,247 |
| update latency of the selected policy | **no** | `update_cost_ms` was measured on a constant compact engine built without a policy; it includes no policy decision |
| target construction (two stores per document, 3 timing repetitions per query, 37 rows) | **no total** | only the feature-extraction subtotal is recorded |
| candidate configuration search | **not aggregated** | 11 evaluated configurations including two controls; their reported `build_ms` values sum to 10,582 ms on validation, reconstructable from `validation_evaluations.*.build_ms`. That is a sum of build durations, not a complete search wall-clock cost, and it is never charged to a reported total |

So the accounting is **partial**. Training, inference, model bytes, feature
extraction and compact update cost are recorded; the selected policy's own
update overhead, the full target-construction cost and the configuration-search
cost are not charged into any reported total. No claim that all relevant costs
are charged is supported.

## 9. Migration implementation and test coverage, static audit

Implementation (`cdg/engine.py`, `cdg/compressed_store.py`, `cdg/cli.py`):

- `migrate_legacy_source_mappings` refuses pending revisions and binds eligible
  non-deleted compressed-source records that lack `source_map_sha256` to the
  store's own mapping digest. It publishes applicable bindings through atomic
  manifest replacement (`_write_manifest` / `_atomic_write`,
  write-then-`os.replace`). The retained interruption test injects a failure
  before publication and checks that the previous manifest remains unchanged.
  Failures during or after replacement, concurrent migration and power-loss
  behaviour are not established by that test. Deleted records are skipped, so
  migration covers eligible non-deleted compressed-source records, not every
  committed record that lacks the digest.
- The digest is `sha256` over the canonical JSON of the source record
  (`{"source", "mode", "length", "frames"}`), keyed by nothing. It is an
  integrity binding to the store's own index, **not authentication**: an actor
  who rewrites manifest and source index consistently is not detected.
- Readers verify the digest on open and raise `CorruptionError` on a mismatch.
- Migration is idempotent by construction (records with the field are skipped).

Tests (`tests/integrated/test_compressed_store.py`), all author-reported, not
executed for this addendum:

| test | what it establishes |
|---|---|
| `test_legacy_mapping_migrates_atomically_and_is_idempotent` | 3 records migrated, second call migrates 0, store still queryable |
| `test_interrupted_legacy_migration_leaves_previous_manifest` | with `_write_manifest` raising, the manifest bytes are unchanged and the store still opens |
| `test_migrated_mapping_rejects_a_later_swap` | a post-migration frame swap is rejected on open |
| `test_swapped_source_mapping_is_rejected_on_open` | the same check without migration |

Not covered: concurrent migration, power loss during `os.replace`, migration of
a store with deleted records, and any cryptographic authentication of the
mapping. No durability guarantee beyond the documented `fsync`/replace ordering
is claimed.

## 10. Claims corrected in `results.md`

| location at `c74eb25` | old claim | corrected claim |
|---|---|---|
| status line | "positive on ... reproducibility" | author-reported exactness and migration; not independently reproduced |
| exactness bullets | every timed arm checked on active and all-history scopes | `cohort_equiv.py` checks the active scope only; all-history checks come from the adaptive harness |
| exactness bullets | selection file written before confirmation | the implementation consumes an existing selection file; the final artifacts agree but execution chronology is not established |
| confirmation heading | "never used for ... policy selection" | repository-disjoint and repeatedly evaluated out-of-family |
| rfcs paragraph | keeping full frames "bought no measurable latency" | no measurable latency benefit was detected |
| rfcs paragraph | all-compact "equally good" | no advantage demonstrated; no equivalence margin |
| equivalent baseline | 63.2% and 82.9% attributed to this campaign | 31.45% (isolated) and 82.86% (adaptive validation) belong here; 63.2% is CDG-002 |
| retained negatives | apparent win "is really a win for" compacting everything | the constant control reproduces it; the cause is not isolated |
| equivalent baseline | "speed advantage" without scope | active-scope count latency only |
| paired_ci.py header | machine-level drift "paired" | resampling of matched block-index ratios only |
| cohort_equiv.py header | implied retrieval equivalence | timed operation is `arm.count()` only |

## 11. Commands used for this reconciliation

```bash
git rev-parse HEAD
git rev-parse HEAD^{tree}
git merge-base --is-ancestor 44c86326af2a8c2fea1b73f6a412e041bc7c8d86 HEAD
git log --oneline 44c8632..HEAD | wc -l
git rev-parse HEAD:research/campaigns/freebuff-cdg-003/<artifact>
sha256sum research/campaigns/freebuff-cdg-003/<artifact>
git log --format='%h|%ad|%s' --date=iso -- research/campaigns/freebuff-cdg-003/<artifact>
git show <commit>:research/campaigns/freebuff-cdg-003/adaptive-select.json
git show <commit>:research/campaigns/freebuff-cdg-003/adaptive-confirm.json
```

The bootstrap re-derivation used `benchmarks/integrated/paired_ci.py`'s
`bootstrap_ratio` unchanged (seed 20261203, 20,000 resamples) on the
`block_totals_ms` arrays already in `adaptive-confirm.json` and
`equiv-bips-zstd.json`. It wrote no new artifact and read no corpus. The exact
recomputation:

```python
import json, random, statistics
from pathlib import Path

def bootstrap_ratio(numerator, denominator, seed=20261203, rounds=20000):
    ratios = [a / b for a, b in zip(numerator, denominator)]
    rng = random.Random(seed)
    draws = []
    for _ in range(rounds):
        sample = [ratios[rng.randrange(len(ratios))] for _ in ratios]
        draws.append(statistics.fmean(sample))
    draws.sort()
    return {
        "blocks": len(ratios),
        "mean_ratio": statistics.fmean(ratios),
        "median_ratio": statistics.median(ratios),
        "ci95": [draws[int(0.025 * rounds)], draws[int(0.975 * rounds) - 1]],
    }

root = Path("research/campaigns/freebuff-cdg-003")
conf = json.loads((root / "adaptive-confirm.json").read_text())
for family, payload in conf["families"].items():
    e = payload["evaluations"]
    for num, den in (("selected", "fixed"), ("selected", "all_compact"),
                     ("all_compact", "fixed")):
        print(family, num, den,
              bootstrap_ratio(e[num]["block_totals_ms"], e[den]["block_totals_ms"]))

eq = json.loads((root / "equiv-bips-zstd.json").read_text())["families"]["bips"]["timings"]
print(bootstrap_ratio(eq["fts5"]["block_totals_ms"], eq["cdg"]["block_totals_ms"]))
print(bootstrap_ratio(eq["gap"]["block_totals_ms"], eq["cdg"]["block_totals_ms"]))
```

This prints the eight rows of the table above. It matches `paired-ci.json`
except for IEEE-754 last-digit differences in the printed floats.

## 11a. Cohort hash and leakage audit

Static check of `cohort.json` only; no upstream clone was read, so the revision
digests are not recomputed against the pinned repositories.

- Manifest status: `frozen before adaptive model fitting`; schema 1.
- Splits: development `dev_docs`; validation `bips`; confirmation `peps` and
  `rfcs`.
- Revisions and unique source digests: `bips` 32/32, `dev_docs` 13/13, `peps`
  17/17, `rfcs` 100/100.
- Pairwise source-digest intersection across all six family pairs: **0**.
  `overlap.shared_source_digests_across_splits` is 0.
- Shared queries removed before freezing: 3 development, 1 validation, 0
  confirmation. Each family has its own `query_set_sha256`.
- Base commits are distinct repositories: `78255e0` (bips), `44c8632`
  (dev_docs, this repository), `11c90dd` (peps), `3413cff` (rfcs).

Limit: this proves the manifest is internally disjoint. It does not prove the
recorded digests match upstream bytes, because the pinned clones are outside
version control and were not available for this audit.

## 12. What remains blocked for the owner

1. **No hosted CI run has been independently verified for this evidence
   revision.** No authenticated `gh` exists in this workspace, so the workflow
   was not run or observed. Merge clearance still needs a green hosted run.
2. Independent execution of the 174 tests, the 100,000-comparison randomized
   campaign and the 180 oracle checks has not happened. All are author-reported.
3. The confirmation families cannot be certified as prospective without external
   records. If that classification is needed, a new untouched family is the only
   clean evidence.
4. Per-query timing rows and per-query oracle records do not exist for
   `bips`; numerical reproduction is limited to block totals and aggregates.
5. Statistical superiority and equivalence claims are blocked by sequential arm
   execution, five blocks and the PEPS matching-representation example. An
   interleaved, order-randomised rerun would be required.
6. True page-cache-cold and power-loss behaviour remain untested. Only
   `posix_fadvise` and process-interruption semantics exist.
7. Migration has integrity binding, not authentication; concurrent migration and
   power loss are untested.
8. Adaptive cost accounting is partial: selected-policy update overhead, target
   construction and configuration search are not charged to any reported total.
9. `shared_bench.py` cache ablation still runs in one process and is exploratory
   only.
10. The cohort manifest is internally disjoint, but its revision digests were
    not recomputed against the pinned upstream clones (not present).
11. R2 re-checked every table cell against the artifacts, but per-query rows are
    unavailable, so p95/p99 and span-codec rows cannot be re-derived from raw
    samples.
12. The R2 documentation revision is published on `research/cdg-fb-003-r1`.
    The independent review of `68470bf` accepted the bounded negative result;
    see `independent-review-r2.md`.

## 13. Provisional register entry

The following wording is entered in `research/campaign-register.md` as a
**provisional** negative-result entry, not a certified final result. The entry
is maintained in `research/campaign-register.md` and is not duplicated here, so
there is one source of truth.
