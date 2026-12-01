# R248–R250 protocol: temporal quotient certificates and selective exact reconstruction

Status: **written during execution, not frozen in advance.** This file records the
design decisions that the code implements and marks the two places where the split
between development and evaluation data is weaker than a prospective registration.
Those weaknesses are stated here rather than repaired after the fact.

Base commit `01a516f` (`research/round-247-residue-certificates`). The ACMSE
publication branch `publication/acmse-2027` (`54e9ac1`) is an ancestor of the base
commit and is **not** modified by this work: every change lands on
`research/round-248-250-temporal-quotient`.

## 1. Question

Can compact modular positional upper bounds, combined with exact sparse postings and
selective source reconstruction, improve the *complete* temporal retrieval
storage-versus-query-cost Pareto frontier relative to exact positional FTS5, the
strongest CDG positional index, and compressed gap or bitpacked postings?

## 2. Representation under test

For a term's position set `S` in a document of length `dl` and a modulus set `M`
(one or more moduli, not necessarily coprime), the certificate is the vector of
occupancy masks `{S mod m : m in M}`.  Its expansion

```
U = { p in [0,dl) : for every m in M, p mod m is occupied }
```

is a superset of `S`.  Shifted intersection of the expansions of a phrase's terms is
therefore a **sound upper bound** on the phrase's occurrence count in that document:
zero permits rejection, any positive never certifies presence.  A document is reported
as an exact positive only when every one of its postings was stored with exact
positions.  Every other surviving candidate is resolved by decoding its source and
counting exactly.

Modulus sets exercised: `32`, `64`, `128`, `13+19`, `29+35`, `61+67`, plus the
hierarchical refinement chain `13` → `13+19` → `13+19+29`.

Representation selection is decided from the posting's term frequency alone
(`exact-if-tf<=K`, `K in {4,8,16}`), from a tf-predicted byte comparison (`bytes`),
or per posting rather than per term (`posting` mode, charged a bit vector per block).

Container: R173's block-addressable posting framing, its stream codecs and its
directory encoder are reused unchanged (`experiments/round-173/blocked_positions.py`);
the residue payload replaces the exact position stream.

## 3. Corpora

| id | family | role | identity |
|---|---|---|---|
| `ap` | NewsEdits AP split sentences | development | `ap.db` sha256 `005cf42b…3e1e`, frozen by R136/R138 |
| `stdlib` | 100 lexically first stdlib modules | R247 reproduction and pilot | corpus sha256 recorded in `raw/repro-r247.json` |
| `git` | this repository's own commit history | corpus-family holdout | manifest in `raw/holdout-manifest.json` |

AP is loaded with the frozen R136 selection and round-robin ingestion.  Development
queries use salt `CDG-R248-dev-v1|`; evaluation queries on the holdout use salt
`CDG-R250-final-v1|`.  The two query families are disjoint by construction.

**Recorded weakness.** The holdout corpus family and query salt were fixed in code
before the holdout arms ran, and `raw/holdout-manifest.json` records the frozen split,
but that file is written by the same process *after* the arms are evaluated.  It is a
recorded split, not a prospectively registered one.  No holdout number motivated a
change to any configuration.

## 4. Baselines

Exact positional FTS5 (SQLite, `unicode61 tokenchars '_'` so that it tokenizes the
corpus token stream identically), CDG exact blocked positions (R173 framing, `best`
codec, per-block Zstandard), frequency-only retrieval with exact source fallback,
compressed gap varints, bitpacked postings, exact adaptive bitmaps, a bigram index,
and a Bloom filter over positions.  All baselines are gated by the same oracle.

## 5. Correctness oracle and gating

The oracle is an in-memory exact positional index evaluated with the same shifted
intersection kernel; it is the `cdg-exact` arm's data structure, and the FTS5 control
independently reproduces its counts on every query.  A configuration is discarded on
its first query whose exact per-document counts differ from the oracle.  Failed and
dominated configurations are kept in the raw results.

## 6. Measurements

Complete serialized archive bytes (position payload, position directory, term headers,
lexicon, df index, source payload, source headers, token maps), positional payload
bytes alone, source fallback rate, serialized source bytes consumed, actual
decompressor output bytes, per-query latency, ingestion throughput, and update
amplification.  Timings are warm in-process measurements on one host; **no cold-device
I/O is claimed and none was verified**.

## 7. Resource envelope

Declared maxima: 4 workers, 8 GB RAM, 5 GB new storage, 90 minutes wall clock, 40
candidate configurations.  The VM actually provided 2 cores and 3 GB RAM, which is
recorded in every raw results file.  Configurations evaluated: 24 on AP, 21 on the
stdlib pilot, 17 on the holdout, 5 timed.

## 8. Ambiguities resolved in implementation

* A phrase of length `k` is counted at start `s` when tokens `s..s+k-1` match; the
  start range is `[0, dl-k]`, matching the R172/R173 kernel.
* `term` mode decides once from the term's **largest per-posting** tf; `posting` mode
  decides per posting and pays a tag bit vector.
* A homogeneous block's representation is read from the encoded term header, never
  inferred from payload length, so a mask can never be mistaken for exact offsets.
* Source deltas may only reference a parent the archive stores; a parent outside the
  active revision forces an independent (Zstandard) record.
* Certificate blobs in the temporal experiment are the concatenation of a document
  version's per-term payloads under a fixed `13+19`, `K=8` configuration.
