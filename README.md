# CDG: Exact retrieval over compressed document histories

Experimental research in compressed data structures, temporal information retrieval and verifiable evidence. CDG investigates whether lossless source storage and exact historical retrieval can share computational structure. Python, SQLite FTS5, Zstandard and native extensions.

**Status:** research prototype; ACMSE submission is not an acceptance. No production service, universal compression advantage, end-to-end RAG quality improvement or top-tier performance claim.

## Start here

| Need | Location |
|---|---|
| Current scientific state and next experiment | [State](research/STATE.md) |
| Active audit, corrections and evidence boundaries | [Consolidation](research/CONSOLIDATION.md) |
| Claims and rejected hypotheses | [Claims](research/CLAIMS.md), [failures](research/FAILURES.md) |
| Mathematical model | [R269 proofs](research/round-268/PROOFS.md) (read with [R290 errata](research/round-290/ERRATA.md)) |
| Latest measured kernels and archives | [R302-R310 report](research/round-302/REPORT.md) (matched six-cohort comparison, native FTS5 exact counts, historical ranking, bounded sources), [R292 report](research/round-292/REPORT.md), [code](experiments/round-302/) |
| Baseline integrity | [R302 report](research/round-302/REPORT.md) §1: native exact counts, 628/628; the R292 highlight() control and the SQL positional timing are superseded |
| Strongest measured archive comparison | [R253 controls](research/round-253/REPORT.md), [R254 shared transport](research/round-254/REPORT.md) |
| Source codec and independent reference evidence | [R242 claim ledger](research/round-242/FINAL_CLAIM_LEDGER.md) (historical; CI mutation discrepancy remains open) |
| Reproducible earlier artifact | [Artifact instructions](artifact/README.md) |
| Prior art | [Literature](research/LITERATURE.md), [historical matrix](research/RELATED_WORK_MATRIX.md) |

## What the experiments show

* R242 bounded-anchor source payloads retained 4.98%, 5.62% and 12.36% of raw bytes on three named histories, with worst logical decode amplification 2.036–2.322x. Git packs are smaller on these histories but have greater logical decode amplification. This is a source-only comparison.
* R253 on the AP development cohort: exact coordinate transport retained 1,764,121 B (3.1203 ms/query), gap-comp 1,963,428 B (2.8387 ms), native FTS5 history 2,150,259 B (1.2313 ms), and R173 blocked positions 2,177,676 B (0.7670 ms). These are historical measurements, not new timings, physical I/O or proof-complete archives.
* R254 shared persisted maps reduced storage by exactly 25,045 B relative to its shared-compute control; a larger source-codec effect must be accounted separately. The shared-persist arm was 1,506,425 B on AP and 3,750,581 B on the frozen Git holdout; comparable latency not established.
* R270: serialized primal/differential/dual counting agrees with the independent destination scan on 5,209 AP query plans. This is an exactness result on short families, not a complete archive frontier point. Primary counting, real long histories, sparse execution and ranking need integration.

## Reproduce

For the historical review artifact (see its instructions and limitations):

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r artifact/requirements.lock
make -f artifact/Makefile smoke
```

For R268–R272, follow the [round report](research/round-268/REPORT.md) and acquire the hash-pinned AP cohort. Historical reproduction paths remain unchanged.

## Repository organization

`artifact/` and `validation/`: earlier reviewer package and audits.  
`experiments/`: versioned experimental implementations.  
`research/`: raw results, proofs, protocols, failures and reports.  
`source-archives/`: historical inputs and source packages.

The old cumulative README is preserved at [9e3b220](https://github.com/Satwik-P28/cdg-evidence-retrieval/blob/9e3b220414164c46b9a752d26917cc2c1927b654/README.md). The current root README is a navigation guide, not a running log. No raw evidence or old experiment is deleted in this cleanup.

Publication branch `publication/acmse-2027` remains frozen. See [licensing notes](LICENSE-NOTE.md) and [provenance](docs/provenance.md).
