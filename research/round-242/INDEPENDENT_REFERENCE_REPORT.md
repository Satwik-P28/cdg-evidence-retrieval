# INDEPENDENT_REFERENCE_REPORT.md — R242

Raw evidence: `raw/production-histories.json` (production), `raw/reference-histories.json`
(Node reference), `fixtures/histories.json`. Code:
`experiments/round-242/reference/gen_histories.py`,
`production_histories.py`, `reference_v2.mjs`.

## 1. What was under test

L4: the manuscript calls `prefix_sha256` a chained prefix commitment, but R240 could not
state the construction, and its own reference differed from production in 44 of 44
receipts. A commitment that only its producer can compute is not independently
checkable, so the claim had to be either specified and reproduced, or withdrawn.

## 2. The published specification

Read from `experiments/round-119/atomic_receipts.py` and now stated in the R242
protocol:

```
SEED  = SHA256("CDG-R119-prefix-commitment-v1")
entry = SHA256("CDG-R119-entry-v1\0" || previous ||
               json.dumps([g, article, ordinal, digest.hex(), dl, total],
                          sort_keys=True, separators=(",", ":"),
                          ensure_ascii=True, allow_nan=False))
```

`previous` is the 32-byte prefix of the preceding ledger row, `digest` is the
revision's content digest, `dl` and `total` are the length fields. The separator is a
literal NUL byte; the JSON is ASCII, sorted and compact.

R240's reference used its own domain separator, which is why every receipt differed.
That is a defect of the R240 reference and a gap in the R240 specification, not an
inconsistency in production; the production chain recomputes exactly for 31 of 31
committed ledger rows (`raw/defect-audit.json`, D4).

## 3. Independent implementation and result

`reference_v2.mjs` is a Node implementation that imports none of the production Python
modules. It recomputes the prefix chain, receipts, ranking replay and frame decoding
from the fixture and the production output.

| check | count | failures |
|---|---:|---:|
| histories | 100 | 0 |
| ledger entries compared | 954 | 0 |
| prefix comparisons (chained + first) | 2,308 | 0 |
| receipt comparisons | 1,354 | 0 |
| ranking comparisons | 1,354 | 0 |
| independent source decodes | 954 | 0 |
| negative controls (altered prefix / corrupted frame) | 200 | 0 accepted |
| **verdict** | | **PASS** |

Fixture: 100 randomized histories, 954 revisions, 1,367,238 B. Production: 954 ledger
entries, 1,354 receipts (a revision with two rankable queries issues two receipts).
The reference output is `raw/reference-histories.json`; its SHA-256 is reproduced in
the clean-extraction run (`PORTABILITY_REPORT.md`).

## 4. What this establishes and what it does not

Establishes: an implementation that shares no code with production, given the same
inputs and the written rule, reproduces every receipt, every prefix, every ranking and
every reconstructed source byte, and rejects both declared corruptions.

Does not establish:

* independence of *author*: both implementations were written in this project. This is
  an independent implementation, not an independent reviewer (L18 stays PENDING).
* coverage of the bounded-anchor writer's delta frames: the reference decodes the
  literal and delta frame fixture, not every source policy. The snapshot policy is
  stated as a limit in the production payload.
* anything about a third-party implementation; the specification is now precise enough
  for one, but none exists.

## 5. Reproduction

```
python experiments/round-242/reference/gen_histories.py --out /tmp/fixture.json
python experiments/round-242/reference/production_histories.py \
    --histories /tmp/fixture.json --extension artifact/build/cdgfts.so --out /tmp/prod.json
node experiments/round-242/reference/reference_v2.mjs /tmp/fixture.json /tmp/prod.json /tmp/ref.json
```

The clean-copy run of these three commands, with a freshly built extension, returned
exit 0 and the same reference digest as the development run.
