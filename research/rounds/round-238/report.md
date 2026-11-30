# R238 — the AP cohort finally runs, and the archive proves itself from its own extraction

Status: **executed**. Every number below comes from a run directory under
`validation/evidence/runs/R238-*`, recorded by `validation/run_record.py` with the
exact argv, code SHA, environment fingerprint and stdout/stderr digests. Nothing is
projected, and nothing is inherited from the manuscript.

| | |
|---|---|
| base | `research/round-237-repro-verification` @ `200d50281825f96a5f7e1eb7260a2a47c5238f0d` |
| work branch | `research/round-238-deadline-repro` |
| round number | 238 (highest round directory before this work: 237) |
| executed in this round | 7 cohorts + 2 oracles + the reviewer archive |

## Scope, stated precisely

The R238 instruction document referred to in the request was not present in the
repository or in the conversation, so this round executes the four priorities that
request names, in the order it names them, and nothing else:

1. **AP acquisition**, so the 74,364-revision cohort is executed rather than excused.
2. **Full benchmark re-execution** of every executable cohort, from fresh checkouts.
3. **Fail-closed reviewer tooling**, so an archive that cannot be verified cannot
   be produced or accepted.
4. **Clean extracted-archive reproduction**, from the tarball and not from the tree.

No historical result file was edited. R237's `validation/EVIDENCE_REPORT.md` is
unchanged; this round adds `validation/EVIDENCE_REPORT_R238.md` beside it.

## 1. AP acquisition — R237's blocker was acquisition, not licensing

R237 reported the AP cohort as not executable because "the NewsEdits AP database is
not present and is not obtainable in this environment". The first half was true. The
second was not: the release is a public Google Drive folder, reachable with `gdown`.

`validation/acquire_ap.py` now performs the acquisition and refuses to accept a
different cohort:

* selects one file by id — `17hPEVAkTPb72vFSKhhX-v342JkDExUHZ`,
  `matched-sentences/ap-matched-sentences.db.gz` — rather than by name pattern;
* records 184,920,586 B gzip, SHA-256 `af36475b…`;
* decompresses to 425,648,128 B, SHA-256
  `005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e`;
* **fails closed** unless that digest equals the `SOURCE_SHA` hard-coded in
  `experiments/round-138/news_retrieval.py`, which every committed AP result was
  produced from. It does match, so this is the same cohort, not a lookalike;
* records the schema it found: 12,841 eligible articles, 74,364 versions, 2,385,991
  sentence rows — the article and revision counts the manuscript states.

The database itself is not committed (`corpora/` is gitignored; the text derives
from copyrighted wire stories). `validation/evidence/ap-acquisition.json` holds the
provenance and digests.

A real defect surfaced while doing this: `experiments/round-136/download_source.py`
passes `remaining_ok=` to `gdown.download_folder`, and gdown 6.5.2 removed that
keyword, so the historical collector raises `TypeError` today. It is left as it is
(historical code), and `acquire_ap.py` is the working path. It also adds the digest
assertion the historical script never made.

## 2. Full benchmark re-execution — seven cohorts, every byte identical

Fresh `--filter=blob:none --no-checkout` clones at the pins in
`artifact/DATA_ACQUISITION.md`, one detached commit each, asserted before measuring.
The dataset manifest digest is compared before any outcome, and the frozen query
plan after it. `validation/r238_full_rerun.sh` drives all of it; each cohort is a
separate `run_record` id, so a re-run never overwrites an earlier attempt.

### 2.1 R206 unseen histories (four integrated arms, five native pack arms)

| cohort | rev | snapshot/rev | snapshot/quot | marginal/rev | marginal/quot | verdict |
|---|---:|---:|---:|---:|---:|---|
| flaskdocs | 609 | 5,070,188 | 5,148,012 | **3,383,025** | 3,460,849 | exact |
| djangodocs | 621 | 11,779,776 | 11,845,312 | **6,834,858** | 6,900,394 | exact |

Native Git pack control, same matched schema, never mixed into the integrated
totals: Flask 6,045,696 / 3,776,512 / 3,184,306 / 2,758,620 / 2,750,129; Django
12,746,752 / 7,344,128 / 6,624,082 / 6,380,199 / 6,375,930. All ten pack totals and
all eight integrated totals matched the committed values.

### 2.2 R160 four real Git cohorts

| cohort | rev | snapshot/rev | marginal/rev | marginal/quot |
|---|---:|---:|---:|---:|
| cpython | 355 | 8,601,555 | 4,992,072 | 4,975,688 |
| bips | 395 | 7,033,959 | 4,557,927 | 4,611,175 |
| gitdocs | 667 | 8,440,385 | 5,148,763 | 5,242,971 |
| k8sdocs | 378 | 2,912,939 | 2,036,656 | 2,094,000 |

For these four, `validation/verify_reproduction.py --corpora` also **recomputed the
dataset manifest from the checkout** rather than reading it from the result file, and
all four matched: `dataset_source: "recomputed from checkout"`.

### 2.3 Independent native-FTS5 oracle

160 queries per corpus (term / two-phrase AND / two-phrase OR), four cutoffs, plus
224 document-frequency checks and a negative control that must notice a dropped hit:

| corpus | queries | rank mismatches | score errors | df errors | control |
|---|---:|---:|---:|---:|---|
| flaskdocs | 160 | 0 | 0 | 0 | 8/8 detected |
| djangodocs | 160 | 0 | 0 | 0 | 8/8 detected |

## 3. AP at 74,364 revisions — executed, byte-exact, twice

`R238-AP-74364`, 707.6 s, exit 0, four arms, one fresh database build per arm,
74,364 source readbacks and 256 native rank checks and 64 receipt replays per arm.
A second generation, `R238-C2-AP74364` (776.8 s) on the clean tree at `86bad676a873`,
reproduced all four totals and both payload totals to the byte. That repetition is
what makes the AP number a reproduction rather than a single execution.

| arm | payload B | complete B | append median µs | append p95 µs |
|---|---:|---:|---:|---:|
| snapshot / revision | 77,308,655 | 245,412,623 | 1,091.31 | 3,647.95 |
| snapshot / quotient | 77,308,655 | 182,743,823 | 1,115.06 | 3,782.86 |
| marginal / revision | 51,804,679 | 219,925,031 | 1,410.66 | 4,700.47 |
| marginal / quotient | 51,804,679 | **157,256,231** | 1,140.07 | 3,854.96 |

All four totals and both payload totals equal the committed R159 result, and the
matrix additionally chains the arms to the rounds that first froze them:
`snapshot_revision` = R148 `snapshot` = 245,412,623; `marginal_revision` and
`marginal_quotient` = R151 = 219,925,031 and 157,256,231. Those four integers are
exactly what manuscript §4.36 cites, so §4.36 is now a re-executed table rather than
an audited one.

Derived, recomputed here from the fresh bytes:

| quantity | R238 | manuscript |
|---|---:|---:|
| combined reduction, snapshot/rev → marginal/quot | 35.9217% | 35.92% |
| marginal coding at fixed revision index | 10.3856% | 10.39% (audit M21B) |
| quotient index at fixed marginal coding | 28.4955% | 28.50% (audit M21C) |
| marginal coding at fixed quotient index | 13.9472% | 13.95% |

**What did not reproduce, and must not be reported as reproduced:** the process-I/O
counters. R238 measured ingestion `write_bytes` 13,172,023,296 (snapshot/revision)
and 10,874,417,152 (marginal/quotient); the committed run recorded 12,808,536,064 and
10,874,417,152. Reopen-advised rank `read_bytes` were 254,758,912 and 213,794,816
here versus 74,625,024 and 58,961,920 committed. These are page-cache write-back and
page-cache-miss counters whose values depend on what else the machine was doing —
this run shared a 3.9 GiB box with no other measurement, but the kernel's reclaim
behaviour is not a reproduction target. Byte totals are; counters are descriptive.
No I/O claim is made from them, and the divergence is stated rather than smoothed.

Also unchanged and still true: the AP schedule is a synthetic round-robin ordinal
order, the provenance ids are synthetic, and the text is derived sentence text, not
original news bytes.

## 4. Fail-closed reviewer tooling

`validation/make_reviewer_archive.py` (R237) already exited nonzero on an identity
leak. It had three gaps, all of which produced a *usable-looking* artifact instead of
a refusal, and all three are closed:

* **Missing input.** It would happily build an archive without `artifact/Makefile`,
  the vendored amalgamation or the evidence report. It now declares eleven required
  members and exits **2**, naming them, without writing a tarball.
* **Unscanned binary channel.** Non-UTF-8 members were skipped, so a binary could
  carry an identifier through unexamined. Every member is now decoded (latin-1 when
  UTF-8 fails) and scanned, member paths are scanned too, and links, absolute paths,
  traversal, `.git` members and empty members are structural failures.
* **Output directory.** `--out` outside the repository crashed with `ValueError`
  instead of working; that is the case the verifier needs, and it now reports the
  path as given.

`validation/verify_reviewer_archive.py` is new and is the fail-closed gate the
request asked for. It builds the tarball, then treats it as hostile input:

1. tarball exists and its SHA-256 equals the shipped sidecar;
2. all sixteen required members present;
3. no `.git`, no links, no absolute or traversing paths;
4. eight pinned evidence files byte-identical inside and outside the archive (this
   also proves the redaction pass never touched measured data);
5. the extracted copy runs **its own** `make -f artifact/Makefile smoke` in place.

Verdict at the head of this round: `PASS`, 10 checks, 0 failures. `make
verify-archive` and the new `R238 artifact checks` workflow run it, so it is not a
local-only claim: on `ubuntu-latest` at `aa95ee0c6a17` the workflow's own step
"Reviewer archive reproduces from a clean extraction" passed (run
[46397885014](https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46397885014)),
and the pre-existing research suite passed in the same push (run
[46397884898](https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46397884898)).
CI has no corpus data, so nothing there is a cohort reproduction.

## 5. Clean extracted-archive reproduction

The archive is extracted into a fresh temporary directory and the offline core is
run there, not in the working tree: extensions rebuilt from the vendored SQLite
3.45.1 amalgamation (digest `5592243c…`), both `.so` files rebuilt (identical digests
`6e432d94…` and `96ce3e05…`, the same as R237's builds), 24 tests, the fail-closed
audit at `{"MET": 36, "LOCATED": 8}`, and the seven-cohort/seven-receipt-set check.
Inside and outside digests agree for `results-flaskdocs.json`,
`results-djangodocs.json`, `results-74364.json`, `results-74364.json` from R148 and
R151, `cohort_manifest.json`, `requirements.lock` and the vendored amalgamation.

What the extraction check does **not** do is re-execute a cohort: no corpus data is
in the archive by design, so `reproduce-small`/`reproduce-all` cannot run there. That
is the honest boundary of an extraction check, and the report says so rather than
implying the archive is a self-contained replication kit.

## 6. Still not executed

Unchanged by this round, and listed so no one infers otherwise: TimIR/MonetDB/Lucene,
WikECD, the licensed Wikipedia holdout, the alpha×beta sweep (knobs do not exist in
the frozen writer), the container image (no daemon here), cold-cache or device-level
I/O, and **independent human reproduction**. `validation/scope_matrix.py` records
`{"EXECUTED": 3, "NOT_RUN": 7}` — AP moved from `NOT_RUN` to `EXECUTED` and
everything else stayed where it was.

## 7. What this round changes

* AP is no longer an excuse: `make reproduce-all` runs it when the database is
  present and exits **3** only when it is genuinely absent, so exit 0 still cannot be
  produced by skipping the hardest cohort.
* The manuscript's §4.36 table has fresh evidence; no number in it changed.
* The reviewer archive cannot be produced or accepted while a check fails.
* Historical evidence is untouched: R237's report, every committed result JSON and
  every R237 run directory are exactly as they were.

This is automated re-execution by the same tooling and the same agent that produced
the original results. It is **not** independent reproduction, and no ACM badge or
human-review claim follows from it.
