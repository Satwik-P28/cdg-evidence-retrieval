# TEMPORAL_BASELINE_REPORT.md — R242

Raw evidence: `raw/timir-capability.json` (this round's environment probe),
`research/round-240/raw/timir.json` (pinned build and capability reading),
`experiments/round-140/results-{bips,gitdocs}.json` (component recount).

## 1. Attempt in this environment

The request asked for a native TimIR attempt before falling back to a capability matrix.
The attempt was made and the environment cannot host it:

| requirement | observed on this host |
|---|---|
| JDK / `java` / `javac` | absent |
| Maven | absent |
| Docker daemon | absent (no daemon, no root) |
| MonetDB (`monetdbd`) | absent |
| root | no (uid 133364754) |
| MariaDB / JDBC service | absent |

Without a JVM the pinned backend cannot even be compiled here, and without MonetDB and
MariaDB it cannot be started. The honest result is therefore a capability matrix plus
the component-level comparison R140 already produced. No R242 number is a TimIR service
result.

R240 did compile the pinned backend on a host that had a JDK: JDK 11.0.33.1 + Maven
3.9.9 gave `BUILD SUCCESS`, jar 60,915,189 B, SHA-256 `245be866…f0e1`; JDK 17 failed at
compile (Lombok module access), and the aggregator failed on a pom-only Jackson
artifact. R242 did not re-run that build and does not claim to have.

## 2. Capability matrix (read from the pinned source, not from a running service)

| capability | present | evidence |
|---|---|---|
| verbatim content archive | **no** | documents are indexed as non-stored Lucene fields (`TextField` with `Field.Store.NO`) and content is retrieved from MonetDB; the service keeps no source copy of its own |
| source provenance / content digest | **no** | the only `MessageDigest` use in `backend/src/main/java` is the result-name MD5; no document content digest is computed or stored |
| result commitment | **partial** | MD5 over the concatenation of ordered result names (`SearchService.java:136`); it does **not** commit to scores, document frequencies, the cutoff value, source bytes or the query plan |
| native ingestion from a shared history | not exercised | no service |
| native retrieval over CDG's corpus | not exercised | no service |

The matrix is the correct object for the manuscript: it states what the pinned system
does and does not guarantee, without pretending a service run occurred.

## 3. Component recount (R140, re-read in R242)

R140 compared upstream's SQL and Lucene schema against a component-level reference, not
the Spring service:

| corpus | revisions | documents | dictionary terms | postings | comparisons | rank exact | median query µs | p95 µs |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bips | 395 | 80 | 11,506 | 282,357 | 288 | 288/288 | 2,881.9 | 3,141.9 |
| gitdocs | 667 | 160 | 8,909 | 365,828 | 288 | 288/288 | 2,396.3 | 2,700.1 |

Versions: Lucene 8.4.1, MonetDB driver 11.55.7, upstream pin
`90df24ba022f18280c30ffcf68fcbd0f4b7685a6`, upstream SQL SHA-256
`413bd1bf…58c7`. The bips manifest digest `4108f00c…239b` is the same digest recorded
for the R242 bips corpus, so the recount and the R242 measurements share a cohort.

## 4. Verdict and manuscript consequence

* The manuscript may say: "a component-level reproduction of TimIR's SQL and Lucene
  scoring path, with 288/288 exact rankings on two corpora".
* It may **not** say: "a TimIR service reproduction", "native ingestion", or "native
  retrieval over the same history".
* L7 is closed as a documented capability restriction, not as a service result. A real
  service run requires a host with JDK 11, Maven, MariaDB and MonetDB and is listed as
  incomplete (P1).

## 5. Limits

* Capability statements come from reading the pinned source; only the R240 build and the
  R140 component runs executed code.
* R140's timings are single-host descriptive numbers, like every timing in this round.
* Nothing here evaluates TimIR's quality or its authors' claims; the scope is what CDG's
  comparison can and cannot attribute to a running baseline.
