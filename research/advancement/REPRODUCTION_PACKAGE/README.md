# Reproduction package (R233–R245 sprint)

Everything here runs offline from the repository root with **Python 3.12 and two
dependencies** (`zstandard`, `pytest`). No network, no native build, no external dataset.
Wall clock on the machine used for these results: about 4 minutes end to end.

## 0. Environment

```bash
python3 -m venv /tmp/v
/tmp/v/bin/pip install -r research/advancement/REPRODUCTION_PACKAGE/requirements.txt
```
`requirements.txt` pins `zstandard==0.25.0` and `pytest==9.2.0`, the versions every number in
this sprint was produced with. Python 3.12.3 was used.

## 1. One command

```bash
bash research/advancement/REPRODUCTION_PACKAGE/run.sh          # build + verify + measure
bash research/advancement/REPRODUCTION_PACKAGE/verify.sh       # tests + exactness only (~2 min)
```
Both scripts use `/tmp/v/bin/python` if it exists, otherwise `python3`, and both write only
under `experiments/round-235/out-*`, `experiments/round-236/out-ap` and `/tmp`.

## 2. What run.sh executes, in order

| step | command | expected result |
|---|---|---|
| 1 | build and verify `PB,SL1,SL4,SL16,SL64,SC` on AP | four `ok: true` verifications, 9,028,300 cells each, 0 diffs; `PB` file exactly 1,019,904 B |
| 2 | benchmark `pos_compact_fast`, `slice-SL1`, `slice-SL16`, `slice-SL64`, `slice-PB` at 0 and 4 MiB | per-arm JSON; parity 0, false negatives 0 in every cell |
| 3 | build and verify `PB,SL1,SL16,SC` on Flask docs | four verifications, 930,657 cells each, 0 diffs; `PB` exactly 274,432 B |
| 4 | benchmark Flask at 4 MiB | four JSONs, parity 0 |
| 5 | R236 length-controlled test | `time_ratio` ≈ 1.06 for `length_ratio` 1000 |
| 6 | activation per term | medians ≈ 897 / 10.5 k / 30.5 k / 169 k B for SL1/SL16/SL64/PB |

`run.sh` reproduces the *shape* of every reported result. Exact latencies differ by up to
±12% (measured between two runs of the same arm on the same machine); byte counts are exact
and must match to the byte.

## 3. Determinism and what is not deterministic

* **Deterministic**: archive bytes (build is a pure function of the corpus), verification
  counts and `diffs = 0`, component byte ledgers, activation byte counts (they are sums of
  frame sizes, and the frame sizes are deterministic), the R236 length-controlled ratios
  (within a few percent), corpus profile hashes.
* **Not deterministic**: wall-clock latencies, RSS, cache eviction order at a budget
  boundary.

## 4. Tests

```bash
/tmp/v/bin/python -m pytest experiments/round-235/tests experiments/round-224/tests \
  experiments/round-219/tests -q
```
64 tests: 20 R235 (block codec, layout parity, term isolation, directory coverage, corruption
of frames/rows/headers, no-future-information), 19 R224, 25 R219.

The R235 tests import by inserting paths relative to the repository, so no `PYTHONPATH` is
needed. The older rounds' tests do need it:

```bash
PYTHONPATH=experiments/round-224:experiments/round-219:experiments/round-213:experiments/round-214:experiments/round-217:experiments/round-218:experiments/round-212 \
  /tmp/v/bin/python -m pytest experiments/round-224/tests experiments/round-219/tests -q
```

## 5. Inputs and their identities

| input | sha256 |
|---|---|
| `experiments/round-207/corpora/ap.sqlite` | `698dffee7b65fcf05e434403bcfda18f2bb82b5ed6322dd492029cb3746b3d4e` |
| `experiments/round-207/corpora/flaskdocs.sqlite` | `92a3e5898c459ee872ea4f17d1a7b52ab7dc2b5f3c9f143eace3930aaa47c8b7` |
| `experiments/round-213/out-ap/arm-A.sqlite` | `678a5ec7c98eb5a91e722f403ff0d48a095e764fda2a013edbe8453040be7903` |
| `experiments/round-213/out-flaskdocs/arm-A.sqlite` | `8dff2879716bdde66065fc4b1484514d08987a32a8e0249e050dc7fc20783ebe` |
| frozen workload | `experiments/round-217/frozen/workload-ap.json` (`frozen_sha256` recorded in every result) |
| ranked oracle | `experiments/round-217/frozen/oracle-workload-ap.json` |
| source-level truth | `experiments/round-219/out-ap/truth-ap.json` |

`experiments/round-235/out-ap/proj-P.sqlite` is a **symlink** to R224's
`out-ap/k8/proj-P.sqlite` so that the R224 reader can be benchmarked beside the R235 reader.
If the symlink is missing, drop `proj-P` from the arm list; nothing else depends on it.

## 6. Clean-environment check

```bash
python3 -m venv /tmp/clean && /tmp/clean/bin/pip install -r requirements.txt
cd <repo root> && /tmp/clean/bin/python -m pytest experiments/round-235/tests -q
/tmp/clean/bin/python experiments/round-235/slice.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir /tmp/out --layouts PB --verify PB
```
Expected: 20 passed, then `PB 1019904 {'checked': 9028300, 'diffs': 0, ...}`. This is a clean
*environment* reproduction, not an independent implementation: every decoder here is written
by the same author as the encoder. The only genuinely independent check in the package is the
token-stream oracle in `slice.verify_all`, which recomputes positions from the corpus without
touching the archive's stored positions.

## 7. Honest limitations of this package

* It cannot reproduce the external-baseline comparison (none exists) or cross-domain results
  (no datasets).
* It cannot reproduce the figures (none were generated).
* A clean-environment run on different hardware will move every latency number by more than
  the differences this sprint argues about for the interior `SL` points; the byte counts and
  the exactness counts are the parts that travel.
