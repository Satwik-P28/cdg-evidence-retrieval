# Reproducing round 240

Every command below was executed in this round; the raw JSON each one writes is
committed under `research/round-240/raw/`. Corpora are **not** redistributed
(`corpora/` is gitignored): acquisition is part of reproduction and is gated on upstream
pins.

## 0. Prerequisites

* Linux x86-64, Python 3.12, gcc, git ≥ 2.31, `curl`, GNU make.
* ~2 GiB disk for the corpora, ~200 MiB for the five large histories.
* Network access for the corpus clones, PyPI and the TimIR/WikECD downloads.
* Optional: `node` ≥ 22 for the independent reference (SQLite 3.53.4 via `node:sqlite`).

## 1. Build the extensions (must be first)

```bash
make -f artifact/Makefile extensions
sha256sum artifact/build/cdgfts.so artifact/build/cdgbp.so
# expect 6e432d94b5e9a9bff48307a7deec865e8f6d34394965595c8da429e04f53a9b4
#        96ce3e05142770f755926cd9d8edd7a8cd608763313323042cb69636b3a1850a
```

## 2. Acquire the corpora

```bash
bash experiments/round-240/acquire_corpora.sh          # cpython, bips, flask, git, numpy, postgres, rust-book
.venv/bin/python experiments/round-240/fetch_wikipedia.py --out corpora/wikipedia   # 9 articles x 100 revisions
cat corpora/resolved-pins.txt                          # the pins every raw file asserts
```

## 3. Phase 1 — TimIR

```bash
# compile matrix (JDK 11 succeeds, JDK 17 fails at Lombok; both are recorded)
git clone https://github.com/MoritzStaudinger/TimIR /tmp/TimIR
git -C /tmp/TimIR checkout --detach 90df24ba022f18280c30ffcf68fcbd0f4b7685a6
(cd /tmp/TimIR/backend && JAVA_HOME=<jdk11> mvn -B -DskipTests package)
.venv/bin/python experiments/round-240/timir_phase1.py --out research/round-240/raw/timir.json
```

The full service (MariaDB + MonetDB) is **not** started: see
`CROSS_ENVIRONMENT_REPORT.md` §4.

## 4. Phase 2 — WikECD

```bash
/tmp/venv-baselines/bin/python experiments/round-240/wikecd_frontier.py --corpus wikipedia --kind wiki --depth 100 \
  --out research/round-240/raw/wikecd-wikipedia.json \
  --tuning research/round-240/raw/wikecd-tuning.json
/tmp/venv-baselines/bin/python experiments/round-240/wikecd_frontier.py --corpus cpython --kind git \
  --out research/round-240/raw/wikecd-cpython.json \
  --tuning research/round-240/raw/wikecd-tuning.json
/tmp/venv-baselines/bin/python experiments/round-240/wikecd_frontier.py --corpus bips --kind git \
  --out research/round-240/raw/wikecd-bips.json \
  --tuning research/round-240/raw/wikecd-tuning.json
# partition-matched CDG side, on the same dev/eval split
.venv/bin/python experiments/round-240/wikecd_partition_cdg.py --out research/round-240/raw/wikecd-partition-cdg.json
```

`wikecd==0.1.1` and `zstandard==0.25.0` go into the baseline venv; the frozen list is
`raw/wikecd-pip-freeze.txt`.

## 5. Phase 3 — Git packs, VCDIFF, zstd, CDC, checkpoints

```bash
bash experiments/round-240/build_xdelta3.sh          # -> /tmp/xdelta/bin/xdelta3 (v3.1.0)
.venv/bin/python experiments/round-240/external_codecs.py --corpus cpython \
  --out research/round-240/raw/codecs-cpython.json
# repeat for bips and flaskdocs
```

## 6. Phase 4 — reconstruction-budget frontier

```bash
for c in cpython bips flaskdocs; do
  .venv/bin/python experiments/round-240/budget_frontier.py --corpus $c \
    --out research/round-240/raw/budget-$c.json
done
```

24 cells per corpus, plus the exhaustive small-history optimum (`≤ 6` revisions per
document) and the 2.5/1.5 regression control. Expect
`matches_frozen_writer: true` on every corpus.

## 7. Phase 5 — independent reference (Node)

```bash
.venv/bin/python experiments/round-240/reference/gen_fixture.py --out research/round-240/fixtures/fixture.json
.venv/bin/python experiments/round-240/reference/production_run.py \
  --fixture research/round-240/fixtures/fixture.json --db /tmp/prod.sqlite \
  --extension artifact/build/cdgfts.so --out research/round-240/raw/production-fixture.json
node experiments/round-240/reference/reference.mjs \
  research/round-240/fixtures/fixture.json research/round-240/raw/reference-fixture.json
.venv/bin/python experiments/round-240/reference/compare.py \
  --production research/round-240/raw/production-fixture.json \
  --reference research/round-240/raw/reference-fixture.json \
  --fixture research/round-240/fixtures/fixture.json \
  --out research/round-240/raw/reference-compare.json
```

## 8. Phase 6 — adversarial controls

```bash
.venv/bin/python experiments/round-240/adversarial.py --extension artifact/build/cdgfts.so \
  --out research/round-240/raw/adversarial.json
```

Expect `FAIL_WITH_DEFECTS`: 29 detected, `nan_score` accepted by the frozen comparator,
`duplicate_content_multiplicity` informational.

## 9. Phase 7 — prospective generalization

```bash
for c in rustbook numpydocs pgsqldocs; do
  .venv/bin/python experiments/round-240/generalization.py --corpus $c \
    --out research/round-240/raw/generalization-$c.json
done
```

## 10. Phase 8 — cross-environment

```bash
python3 experiments/round-240/cross_environment.py --out research/round-240/raw/cross-environment.json
```

Copies the tree to `/tmp/r240-env2`, builds there with a fresh venv and compares
deterministic outputs. Takes about four minutes.

## 11. Phase 10 — tables and plots

```bash
.venv/bin/python experiments/round-240/synthesis.py
```

Writes `tables/*.csv`, `figures/pareto-*.svg` and `raw/RESULTS_SUMMARY.json`. It reads
raw files only; a missing raw file is reported, never substituted.

## Expected wall clock

| phase | time |
|---|---|
| corpus acquisition (cold) | 25–40 min, network-bound |
| extensions | 20 s |
| WikECD (3 corpora, 42 cells each) | 40–70 min |
| codecs (3 corpora, 60 arms) | 20 min |
| budget frontier (3 corpora, 24 cells) | 3 min |
| reference + adversarial | 2 min |
| generalization (3 corpora) | 8 min |
| cross-environment | 4 min |
| synthesis | 5 s |

## Failure log from this round (do not skip these)

| symptom | cause | fix used |
|---|---|---|
| `xdelta3-3.1.0.tgz` 404 | upstream removed the release tarball | build from tag `v3.1.0` (`build_xdelta3.sh`) |
| `git repack --depth` rejected | Git 2.43 dropped the flags | `pack-objects --depth --window --no-reuse-delta` + `prune-packed` |
| TimIR build: `jackson-base:jar:2.10.3` missing | pom-only artefact resolved as a jar when building the aggregator | build `backend/` directly, as upstream CI does |
| TimIR build: Lombok/`jdk.compiler` on JDK 17 | old Lombok vs modern javac | use JDK 11 |
| WikECD run killed mid-way | long single-process run | restart; partial files are unused |
| Wikipedia "Zstandard" article | 1 revision returned, below the 3-revision floor | excluded and recorded in the corpus manifest |
| `wikecd-*` cells all identical | upstream value model rejects every delta | reported, plus a disclosed repaired composition |
| `budget_archive.compact` inside a transaction | `PRAGMA journal_mode` cannot change in a transaction | commit before compacting |
