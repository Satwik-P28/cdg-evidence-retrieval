# R251 protocol: exact temporal coordinate transport and joint representation

Parent commit `7a49801` on `research/round-248-250-temporal-quotient`. This protocol was
written after the code and before the runs; deviations are recorded in each report.

## Scientific decision inherited from R250

Modular residue certificates are not competitive with exact gap-coded postings on the
tested workloads. No further modulus tuning is performed. The subject is **exact**
temporal coordinate transport, shared source/index transformations and bounded
historical reconstruction.

## Phase A: repair R249 accounting

R249 stored independent snapshots raw and gave only XOR/sparse corrections a DEFLATE
wrapper, so its measured reuse benefit mixed compression with reuse. `qcodec.py` gives
every record — snapshot, correction, dictionary-compressed record, content-addressed
blob — one flag, one length field and one codec at one level, so the only difference
between layouts is the representation decision.

Layouts (all charge flags, lengths, references, content keys, directories and the
dictionary, and fall back to an independent snapshot when a correction is larger than
the snapshot or would exceed a read budget):

`full-raw`, `full-comp`, `dedup-raw`, `dedup-comp`, `xor-comp`, `sparse-comp`,
`dict-comp`, bounded `ckpt-k` for k in 1,2,4,8, and `record-delta` (keyed per-term
record corrections, so an inserted term does not shift later records).

Two representations: `residue` (13+19 certificates as R249 stored them) and `exact`
(gap-coded position lists). Every version is materialised and byte-compared. Mean and
maximum serialized bytes read, total decompressor output and maximum dependency depth
are reported over **all** versions, not only the final one.

## Phase B: exact coordinate transport

For parent tokens `A` and child tokens `B`, `rapidfuzz` opcodes (the R165/R169 kernel)
give exact matching intervals `(a, b, length)`. Parent positions inside `[a, a+len)`
map to `b + x - a`; child positions outside every matched interval are stored as
residual postings. The result must equal an independently constructed child posting
list exactly.

The map is stored once per revision. Three encodings, all decoding to the same
interval list: absolute `raw`, shift-run `shift-rle` (runs of equal `b-a`), and
`windows` (edit windows only — the matched intervals are their complement, so one
entry per edit rather than per match), each with and without the uniform codec.

Source scripts are token-aligned copy/literal runs. A copy is emitted only when the
parent and child byte ranges of every token cell in the run compare equal, so a
normalized token match never implies byte equality. Standalone
serialization/deserialization; queries read serialized representations, never
build-time objects.

## Phase C: strong exact controls

`gap-comp`, `gap-dedup` (content-addressed per-term records), `gap-dict` (one
corpus-wide zstd dictionary), the R173 block-addressable index (`best`, zstd, block
128), R165-style signed corrections (shift runs plus the token text of changed
windows, residual positions recovered by tokenizing the window at read time), and
native positional FTS5 over every historical content id. Every arm keeps the identical
source archive and the same head-revision df index, so the difference is the positional
representation only. Index-only and complete-archive totals are reported separately.

## Phase D: real temporal evaluation

All 529 AP content ids reachable in the 1,000-revision cohort, plus this repository's
own commit history as a prospective holdout whose manifest (`HOLDOUT_MANIFEST.json`)
is written by `run.py freeze` before any candidate runs. Development and final query
salts are disjoint. Classes: unigram buckets, phrases of length 2–4, non-adjacent
tuples, repeated terms, absent phrases, overlapping occurrences. Every revision's
positional and source reconstruction is verified.

## Phase E: joint optimisation

`independent` (zstd source frames + separately stored map), `shared-compute` (one
alignment feeds a token-aligned script and a separately stored map), `shared-persist`
(only the script is persisted; the map is derived from its copy instructions at read
time). Checkpoints 2, 4, 8 and a one-hop policy. Every retained byte is charged.

## Measurements

Complete archive bytes, per-component bytes, bytes read, decompressor output, maximum
dependency depth, query latency (five paired counterbalanced repetitions with caches
cleared per repetition), correctness failures. Ingestion time is reported as build
seconds; peak memory and update amplification were **not** instrumented (see limits).

## Budget

2 workers, 3 GB RAM verified (`nproc`=2, `MemTotal` 3 GB). Maximum 32 configurations
and 90 minutes wall clock. A correctness pilot precedes the scaled runs; a
configuration is dropped on any correctness failure.

## Acceptance

Zero incorrect exact outputs, feature-matched controls, complete retained-byte
accounting, actual serialization and reconstruction, all negative results preserved.
An improvement is not required. Publication branch `publication/acmse-2027` is not
modified.
