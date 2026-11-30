# R240 literature and baseline audit

Round 240, branch `research/round-240-external-baseline-verification`, base
`03257b6c35f94230c39a81a730dd383ebf52dfd8`. Protocol frozen before measurement in
`PROTOCOL.md` (commit `4af4e4a`); amendments recorded in its §12.

The rule for this file: a method is listed only if its implementation is either
*executed here* or its status is stated. Nothing is listed as a baseline on the strength
of a number copied from a paper.

## 1. What was executed in this environment

| # | System | Version / pin | Licence | Availability used | Executed here |
|---|---|---|---|---|---|
| 1 | WikECD | PyPI `wikecd==0.1.1` | MIT | wheel from PyPI, hash in `raw/wikecd-pip-freeze.txt` | yes, 42 configurations × 3 corpora |
| 2 | Git packfiles | Git 2.43.0 (`pack-objects --depth --window --no-reuse-delta`) | GPL-2.0 | system binary | yes, 54 offline arms + 6 segmented, 3 corpora |
| 3 | xdelta3 (VCDIFF) | 3.1.0 built from upstream tag `v3.1.0` | GPL-2.0 | source build, recipe in `build_xdelta3.sh` | yes, 4 arms, 3 corpora |
| 4 | Zstandard (snapshots + trained dictionaries) | python-zstandard 0.25.0 / libzstd 1.5.x | BSD-3-Clause | wheel | yes, snapshot ladder 1/2/4/8, dictionary arms |
| 5 | Content-defined chunking (FastCDC-style gear) | implemented in `external_codecs.py` | in-repo | code | yes |
| 6 | Fixed 16 KiB chunking + dedup | implemented in `external_codecs.py` | in-repo | code | yes |
| 7 | Periodic zstd checkpoints | implemented in `external_codecs.py` | in-repo | code | yes, k = 1/2/4/8 |
| 8 | TimIR backend (compile only) | `90df24ba022f18280c30ffcf68fcbd0f4b7685a6` | MIT | source clone | partly — see §3 |

## 2. What was not executed, and exactly why

| System | Status | Reason | Evidence |
|---|---|---|---|
| TimIR full service | **not executed** | Spring Boot service requires a MariaDB JDBC endpoint *and* a MonetDB instance; neither is installed, there is no Docker daemon and no root | `raw/timir.json` → `build.full_service`; `research/round-240/logs/` |
| TimIR native ingestion/retrieval | **not executed** | same dependency; the R140 component comparison remains the only executed evidence and is recounted, not re-run, in §3 | `raw/timir.json` → `component_recount` |
| MonetDB-resident dictionary/postings | **not measured** | requires the service | `raw/timir.json` → `lucene.*.scope` |
| Docker image from the documented Dockerfile | **not built** | no daemon (`docker --version` absent) | `raw/cross-environment.json` → `environment.docker` |
| ARM64 / second distribution | **not executed** | single x86-64 host, no emulation available | `raw/cross-environment.json` → `not_executed` |
| GitHub-hosted runner | **not executed** | workflow definition written, not run in this round | `research/round-240/ci/r240-cross-environment.yml` |
| WikECD's own compressor internals | **not reimplemented** | see `EXTERNAL_BASELINE_RESULTS.md` §4 | — |

## 3. TimIR: what the pin actually allows

* The backend module compiles with JDK 11 + Maven 3.9.9 (Ubuntu 24.04): `BUILD SUCCESS`,
  fat jar 60,915,189 B, SHA-256 `245be866…f0e1`. With JDK 17 the same source fails at
  compile time (Lombok's processor cannot reach `com.sun.tools.javac.processing`), and
  the repository-root aggregator fails dependency resolution on the pom-only artefact
  `com.fasterxml.jackson:jackson-base:jar:2.10.3`. Both logs are committed. This is a
  toolchain fact about the pin, not a defect claim about TimIR.
* The 576 historical ranking comparisons claimed by R140 are **recounted** here from the
  raw per-query records (`experiments/round-140/results-{bips,gitdocs}.json`):
  576 declared, 576 records, 576 with `rank_exact = true`, 576 repeat checks, and 576
  records carrying a 32-hex result digest. Recounting committed evidence is not a new
  execution and is labelled as such in the JSON.
* Capability reading from the pinned source: the only commitment is
  `MD5(concat(result names))` in `SearchService.java:136`; it covers neither scores,
  nor document frequencies, nor the cutoff as a value, nor source bytes. No document
  content digest exists anywhere under `backend/src/main/java`. Lucene fields are
  `Field.Store.NO`, so the service keeps no verbatim source copy of its own.

## 4. Literature position (what the comparison is against)

The manuscript compares against sparse-version IR (TimIR and its predecessors),
delta-based encyclopedia storage (WikECD), version-aware positional compression
(He and Suel), constrained version-storage optimisation (Guo et al.; Principles of
Dataset Versioning), Git packfiles, VCDIFF/xdelta3, Zstandard dictionaries and
content-defined chunking. R240 executes five of those eight families directly and, for
the first time in this repository, measures all of them under one accounting schema on
the same three corpora.

Two additions matter for the manuscript's fairness argument:

1. **Content-defined chunking dominates CDG on the flask corpus** (`tables/external_baselines.csv`,
   `flaskdocs`, `cdc-gear` = 230,737 B at worst-case decoded ratio 1.0 versus CDG's
   837,500 B at 2.145). No budget-bounded CDG cell closes the gap. This is the single
   most important adverse baseline result in the round.
2. **Git packs at depth 50/window 250 beat CDG on payload on all three corpora**
   (cpython 602,797 B vs 745,283 B; bips 476,888 B vs 568,414 B; flask 240,207 B vs
   837,500 B), but they use future revisions (offline) and reach worst-case decoded
   ratios of 4.28–11.93×. They are not an online archive and the manuscript must not
   present them as one.

## 5. Sources, identifiers and licences

| Item | Identifier |
|---|---|
| TimIR | `https://github.com/MoritzStaudinger/TimIR` @ `90df24ba022f18280c30ffcf68fcbd0f4b7685a6`, MIT |
| WikECD | `https://pypi.org/project/wikecd/0.1.1/`, MIT; upstream repository recorded in `raw/wikecd-pip-freeze.txt` |
| VCDIFF / xdelta3 | RFC 3284; `https://github.com/jmacd/xdelta` tag `v3.1.0`, GPL-2.0 |
| Git packfile format | `Documentation/gitformat-pack.txt`, Git 2.43.0, GPL-2.0 |
| Zstandard | RFC 8878; `python-zstandard` 0.25.0 wrapping libzstd, BSD-3-Clause |
| WikECD paper | *Wikipedia Edit Chain Driven…* (see manuscript §2 for the citation tuple) |
| Constrained version storage | Guo et al., and *Principles of Dataset Versioning* (manuscript §2) |
| Version-aware positional compression | He and Suel (manuscript §2) |

Corpora licences are recorded per corpus in `PROTOCOL.md` §4 and in each raw file's
`spec.license`; no corpus is redistributed (`corpora/` is gitignored).
