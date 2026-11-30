# R237 review artifact

A self-contained route through the historical evidence-retrieval record: rebuild
the two C extensions from source, run the correctness tests, audit every published
number against raw result JSON, then re-execute the measured experiments on the
cohorts that can be reconstructed from public Git pins.

## Quick start (offline after `pip`)

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r artifact/requirements.lock
make -f artifact/Makefile smoke     # extensions + 24 tests + audit + cohort/receipt check
```

`smoke` and `audit` make **no network calls**. They need no corpus checkout: they
read only committed result JSON and the two C sources.

## Targets

| target | what it does | needs network / corpora |
|---|---|---|
| `make extensions` | rebuilds `cdgfts.so` and `cdgbp.so` from the vendored SQLite 3.45.1 amalgamation, verifies its pinned SHA-256, proves the extension loads and counts a native phrase | no |
| `make test` | the 13 formal/adversarial tests + 11 fail-closed audit/evidence tests | no |
| `make audit` | `audit.py` (36 recomputed + 8 located claims; nonzero on any mismatch) and `verify_evidence.py` (seven cohort identities, seven receipt sets) | no |
| `make reproduce-small` | Flask documentation cohort (`pallets/flask` at the pinned commit) | yes |
| `make reproduce-all` | six executable cohorts, then reports the AP cohort as not executed and exits 3 | yes |
| `make baselines` | prints the Gate-2 scope matrix; native Git pack arms come from the cohort runs | no |
| `make tables` | CSV + LaTeX tables generated from raw JSON | no |
| `make reviewer-archive` | sanitized reviewer tarball: no `.git`, no identity, no remote URLs, no absolute paths | no |
| `make docker-build` | container build; requires a Docker daemon (**not available where this was prepared**) | base image pull |

Corpus layout expected at `./corpora/<name>`; see `DATA_ACQUISITION.md` for the
exact clone and pin commands, or pass `CORPORA=/path/to/checkouts`.

## What is verified, and what is not

Verified here: extension build, 24 tests, 44 audited claims, seven cohort input
identities, seven receipt-commitment sets, Flask and Django four-arm archives
(byte-exact), four R160 cohorts (byte-exact), a second independently implemented
native-FTS5 oracle over real revisions.

Not verified here: the AP/NewsEdits cohort (data not available, not re-run), the
Docker image (no daemon), TimIR/MonetDB/Lucene and WikECD component baselines
(dependencies unavailable), cold-cache/device I/O, and independent human
reproduction. `validation/EVIDENCE_REPORT.md` has the full table.

## Reading order

1. `validation/EVIDENCE_REPORT.md` — claim-to-file map, commands, outcomes, failures.
2. `validation/REPRODUCE.md` — resolved commits and exact commands per round.
3. `validation/INDEPENDENT_REVIEW.md` — the handoff for an unaffiliated reviewer.
4. `validation/cohort_manifest.json` — frozen input/plan/receipt identities.
5. `THIRD_PARTY_NOTICES.md`, `LICENSE`, `DATA_ACQUISITION.md` — rights and data.
