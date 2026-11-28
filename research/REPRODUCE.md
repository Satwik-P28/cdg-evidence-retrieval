# Reproduce

Three levels, in increasing cost. Each level states what it actually verifies. Nothing here
requires a GPU, a service account, or a network connection except the two `git clone`s.

Verification status of everything in this repository is one of:

* **previously verified** — committed result files from earlier rounds (R129–R183).
* **newly verified** — produced by the R184 sprint in this branch, commands below.
* **pending** — designed but not executed (listed at the end).
* **unavailable** — cannot be executed in this environment (listed at the end).

## 0. Environment

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r research/requirements-publication.txt    # pytest==9.2.0, zstandard==0.25.0
```

Pinned versions actually used for the R184 numbers: Python 3.12.3, SQLite 3.45.1, zstandard
0.25.0, Git 2.43.0, Linux x86-64.

The two SQLite extensions are committed as Linux x86-64 shared objects:

```
experiments/round-152/cdgfts.so   # cdg_count / cdg_length FTS5 functions, built from cdgfts.c
experiments/round-173/cdgbp.so    # block-addressable position decoder, built from cdgbp.c
```

Rebuilding them requires the SQLite amalgamation with FTS5 and the extension headers
(`sqlite3ext.h`), which are **not** present in this image; the committed binaries are what the
numbers were produced with. If you rebuild, record the SQLite version, because the extension ABI
is version-sensitive.

## 1. Audit the manuscript numbers (≈5 s, no network)

```bash
python experiments/round-184/audit.py
```

Writes `research/FINAL_RESULTS.json`. It re-derives 34 published numbers from the raw result
files and locates 8 more in committed artefacts. A `MISMATCH`/`FAIL` line is a claim defect; the
script prints one line per problem and exits 0 either way, so read its summary line.

Expected: `{"MET": 34, "LOCATED": 8}`.

## 2. Regenerate the figures (≈1 s, no network)

```bash
python experiments/round-184/figures.py
```

Writes the SVGs in `research/PAPER_FIGURES/` and `research/POSTER_FIGURES/` from committed JSON.
No plotting library is used; the SVGs are emitted directly. Expected: `FIGURES_OK` plus a file
list.

## 3. Run the correctness tests (≈1 s)

```bash
CDG_FTS_EXTENSION="$PWD/experiments/round-152/cdgfts.so" \
PYTHONPATH=experiments/round-184:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117 \
python -m pytest -q experiments/round-184/tests
```

Expected: `11 passed`. These are the adversarial cases behind `FORMAL_CORRECTNESS.md`:
identical contents, active/inactive revisions, tiny child with a large parent, Unicode/NFC/NFD,
overlapping phrases, ranking ties, quotient multiplicity, corrupted frame, tampered receipt,
interrupted append, deterministic bytes.

## 4. Re-run the new-corpus validation (≈6–12 min, network for the clones)

The corpora are Git histories; their blobs are **not** redistributed. Clone them at the pinned
commits and point the harness at the checkout:

```bash
git clone --filter=blob:none --no-checkout https://github.com/django/django /tmp/corpora/django
git clone https://github.com/pallets/flask /tmp/corpora/flask
git -C /tmp/corpora/django rev-parse HEAD   # must be c896b3e536e55ca6cf55515b236ba11cfda072b0
git -C /tmp/corpora/flask  rev-parse HEAD   # must be 49943b5a94413a530761350f04e896f76e8d620e

python experiments/round-184/corpus.py --root /tmp/corpora/django --corpus djangodocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-184/results-djangodocs.json
python experiments/round-184/corpus.py --root /tmp/corpora/flask --corpus flaskdocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-184/results-flaskdocs.json
```

Each run prints `ARM_DONE=<arm>` four times and then a JSON line. It verifies, per arm: every
retained revision reconstructed byte-exactly against its Git/blob digest, every native ranking
comparison, every receipt replay, and byte totals from `dbstat` plus the sidecar.

Expected (exact integers, deterministic):

| corpus | manifest SHA-256 | marginal/revision total |
|---|---|---|
| djangodocs | `840b374436bfa1d5367e487395b2534db8e909c1d64a27eb845144e636fe9efe` | 6,834,858 B |
| flaskdocs | `afd3f992b3cb0e602c50d6e823b764b412931c5f09467011ce02188fd6f4e588` | 3,383,025 B |

Byte totals must match exactly; latencies will not (see `NEGATIVE_RESULTS.md` on timing
variance). The manifest digest is asserted by the harness: if the collector rule or a pinned
commit changes, the digest changes and the comparison is invalid.

## 5. Re-run the drift study (≈2–4 min)

```bash
python experiments/round-184/drift.py --root /tmp/corpora/django --corpus djangodocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-184/results-drift-djangodocs.json
python experiments/round-184/drift.py --root /tmp/corpora/flask --corpus flaskdocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-184/results-drift-flaskdocs.json --archive
```

`--archive` also builds the marginal/quotient archive and replays receipts through it (Flask
only, to keep the run short). Expected: `DRIFT_OK <corpus>`, with `oracle_mismatches: []`.

## 6. Reproduce a manuscript table end to end

The audit in step 1 is the table check. To inspect any single row:

```bash
python -c "
import json; d=json.load(open('experiments/round-160/results-gitdocs.json'))
for k,v in d['policies'].items(): print(k, v['total_archive_bytes'], v['source_payload_bytes'])
"
```

Every table in `research/PUBLICATION_EVIDENCE.md` names its source file; every numeric row in
`research/PAPER_CLAIM_LEDGER.md` is either recomputed by the audit or located by it.

## What this does **not** reproduce

* **Hosted CI.** Earlier rounds ran on GitHub Actions and their artefacts cannot be downloaded
  from this environment (no token). Those results are **previously verified** only in the sense
  that their committed JSON is audited; the CI claim is never re-derived.
* **Independent human reproduction.** Every command above is an automated rerun by the same
  tooling that produced the result. That is not independent replication, and the paper must not
  describe it as such.
* **Cold-cache or device-level IO.** Requires root-level instrumentation.
* **AP at 74,364 revisions.** Re-running the full AP cohort needs the NewsEdits download and
  roughly an hour of the original runner; it was **not** re-executed in this sprint.
* **PISA / FastPFor / full TimIR / WikECD parity.** Not executed here.
* **The poster's R194–R196 experiments.** They do not exist in the repository; see
  `research/POSTER_FIGURES/README.md`.

## Pending and unavailable, stated plainly

| item | status |
|---|---|
| AP 74,364 re-run in this environment | pending |
| cross-corpus transfer of a *fitted* rejection policy | pending, not attempted |
| non-root cold-cache measurement | unavailable |
| physical device IO counters | unavailable |
| full TimIR deployment parity | unavailable in this sprint |
| independent human reproduction | unavailable (no second person) |
| SciFact/QASPER poster measurements (R194–R196) | **absent** |
