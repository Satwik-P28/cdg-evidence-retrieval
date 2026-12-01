# R248: reproduction of R247 and residue certificates inside the R173 positional index

Parent `01a516f`. Publication branch `54e9ac1` untouched. Protocol
[`PROTOCOL.md`](PROTOCOL.md). Raw results `raw/repro-r247.json`,
`raw/pilot-stdlib.json`, `raw/main-ap.json`.

## 1. R247 reproduction

`experiments/round-247/residue_probe.py` is executed unchanged
(`run.py repro`, 10.1 s, exit 0). Environment differs from the round that produced
R247's table, so **corpus identity is compared before any number is**:

| | R247 reported | this host |
|---|---|---|
| Python | 3.13.5 | 3.12.3 |
| libzstd | 1.5.7 | 1.5.5 |
| corpus sha256 | `9e133ca3…5ef2d2` | `8629a8dc…20492` |
| documents | 1269 | 1265 |
| queries / cases | 1200 / 60833 | 1200 / 59792 |

The corpus hash does not match because the standard library differs, so identical
numbers are not required and are not obtained. Every structural feature of R247's
result reproduces: exact offsets reject 54321 of 59792 cases; each modulus set rejects
fewer; rejection rises monotonically with mask width (44966 → 45531 → 51053 → 51601 →
53687 → 53786); adding a second modulus improves rejection at matched raw bytes
(`32` 44966/253523 B vs `13+19` 45531/253523 B); and in every approximate arm the
negative-fallback count exceeds nothing (all fallbacks exceed exact positives by
roughly 5–11×). The direction of every reported effect survives the corpus change;
the magnitudes move by 1–16% because the token stream differs.

## 2. Integration

The residue payload is carried by R173's own container: `blocked_positions` supplies
`enc_stream`/`dec_stream`, `encode_dir`/`decode_dir`, the varint helpers and the Zstd
bindings, and the block layout keeps R173's three streams (document-id deltas,
per-document counts, payload lengths) with the payload stream holding either
self-delimiting exact records or fixed-width residue masks. Term directory framing,
`bisect` block lookup and per-block random access are unchanged, so a unigram still
reads no position stream and a phrase reads only covering blocks.

Two decisions were forced by soundness rather than by convenience:

* A homogeneous block's representation is read from the encoded term header. An
  earlier revision inferred it from payload length; a 4-byte mask and a 4-byte exact
  record are indistinguishable by length, and treating the mask as exact would report
  an approximate positive as exact.
* Selection is a function of term frequency only, or of tf-predicted size; nothing
  inspects the actual position set at query time.

## 3. Correctness

`experiments/round-248/test_core.py` exercises mask superset-hood over all modulus
sets and document lengths, the documented `13+19` false start at position 0,
upper-bound dominance over exact counts, exact payload round-trip, container
round-trip in both representation modes, term-mode homogeneity, source codec
round-trip for `raw` and `group`, R246 window projection, token-map round-trip,
corrupt-certificate detection and empty postings. All 13 checks pass.

| corpus | arms | queries | exact-output mismatches |
|---|---|---:|---:|
| stdlib pilot | 21 | 137 | 0 |
| AP development | 24 | 216 | 0 |

Zero incorrect exact outputs on both corpora. The defects found while gating were all
in the experiment harness, not in the certificate mechanism: lexicographic document
ordering, a zero base for block doc-id deltas, a bytes/str tokenizer mismatch in
reconstruction, a dropped codec tag in the gap control, FTS5 tokenizing `_` as a
separator so its offsets diverged from the corpus token stream, and self-referential
and out-of-archive source deltas.

## 4. AP development result (1000 revisions, 183 articles, 216 queries)

`total` is the complete serialized archive; `pos` is the positional payload alone.
CDG arms and the frequency control pay for a source archive because they need
fallback; the exact positional controls do not.

| arm | total B | pos B | source B | fallbacks | source B read | decompressed B |
|---|---:|---:|---:|---:|---:|---:|
| baseline-fts5-pos | 462,848 | 462,848 | 0 | 0 | 0 | 0 |
| baseline-gap-varint | 594,253 | 204,661 | 0 | 0 | 0 | 0 |
| baseline-bitpacked | 716,678 | 324,276 | 0 | 0 | 0 | 0 |
| baseline-adaptive-bitmap | 7,840,683 | 7,415,534 | 0 | 0 | 0 | 0 |
| baseline-freq-only | 777,263 | 284,203 | 330,575 | 0 | 7,573,044 | 18,000,323 |
| baseline-biword | 1,890,767 | 284,203 | 330,575 | 0 | 5,254,080 | 12,498,911 |
| baseline-bloom-8b3h | 1,457,155 | 284,203 | 330,575 | 2,814 | 5,934,395 | 14,138,067 |
| cdg-exact-b128 | 1,304,531 | 609,787 | 330,575 | 0 | 0 | 0 |
| cdg-exact-b512 | 1,303,134 | 608,595 | 330,575 | 0 | 0 | 0 |
| cdg-32-b128-K8 | 1,209,045 | 514,338 | 330,575 | 1,700 | 3,562,740 | 8,482,270 |
| cdg-64-b128-K8 | 1,225,725 | 531,005 | 330,575 | 1,561 | 3,246,392 | 7,721,925 |
| cdg-128-b128-K8 | 1,245,232 | 550,490 | 330,575 | 1,464 | 3,040,732 | 7,236,315 |
| cdg-13+19-b128-K8 | 1,214,804 | 520,093 | 330,575 | 1,729 | 3,615,119 | 8,602,916 |
| cdg-29+35-b128-K8 | 1,240,544 | 545,811 | 330,575 | 1,560 | 3,279,856 | 7,815,905 |
| cdg-61+67-b128-K8 | 1,271,355 | 576,583 | 330,575 | 1,407 | 2,920,008 | 6,951,306 |
| cdg-13+19-b128-K4 | 1,196,721 | 502,050 | 330,575 | 2,233 | 4,636,942 | 11,020,633 |
| cdg-13+19-b128-K16 | 1,235,216 | 540,486 | 330,575 | 1,415 | 2,932,922 | 6,978,936 |
| cdg-13+19-b128-posting | 1,286,279 | 591,521 | 330,575 | 946 | 2,091,504 | 5,029,894 |
| cdg-13+19-b128-bytesel | 1,182,457 | 487,838 | 330,575 | 2,748 | 5,777,109 | 13,739,789 |
| cdg-hier-13-b128-K8 | 1,192,463 | 497,789 | 330,575 | 1,902 | 3,987,788 | 9,498,734 |
| cdg-hier-13+19+29-b128-K8 | 1,248,335 | 553,593 | 330,575 | 1,568 | 3,297,893 | 7,859,573 |

What the representation actually does: it cuts the CDG positional payload from
609,787 B (exact) to 520,093 B at `13+19`/`K=8` (**−14.7%**) and to 487,838 B with
the byte-predicted rule (**−20.0%**), and it does so by spending that space on source
reads instead: 0 → 3.6 MB and 0 → 5.8 MB of serialized source, 0 → 8.6 MB and
0 → 13.7 MB of decompressor output, over 216 queries.

Dual moduli do beat a single modulus at matched mask width (`13+19` 520,093 B vs `32`
514,338 B is *not* better; `61+67` 576,583 B is worse), so the R247 claim that a second
modulus helps only holds against a modulus of the same total width, and it does not
hold against `32` at K=8 on this corpus. Hierarchical refinement is monotone in the
obvious direction: `13` (497,789 B) < `13+19` (520,093 B) < `13+19+29` (553,593 B),
with fallbacks falling 1,902 → 1,729 → 1,568, i.e. each refinement level buys 173 and
161 fewer fallbacks for 22,304 and 33,500 extra payload bytes.

Per-posting selection is worse than per-term selection at equal configuration
(591,521 B vs 520,093 B) because the tag vector costs more than the finer decision
saves; it does cut fallbacks to 946.

## 5. R246 indexed patch projection

`cdg-13+19-b128-K8-group` and `…-group-proj` produce byte-identical totals to the
`raw` arm (1,214,804 B, 1,729 fallbacks). At a single-revision snapshot the parent
version of a document is not in the active set, so no delta record can be formed and
every source record falls back to an independent Zstandard frame. The projection is
therefore **implemented and unit-tested but never engaged in this comparison**; it is
exercised in the temporal experiment, where whole revision chains exist. This is a
negative result about the snapshot archive, not evidence that projection helps.

## 6. Reproduction

```sh
python3 -m venv .venv && .venv/bin/pip install rapidfuzz zstandard
.venv/bin/python experiments/round-248/test_core.py
.venv/bin/python experiments/round-248/run.py repro
.venv/bin/python experiments/round-248/run.py pilot
.venv/bin/python experiments/round-248/run.py main --ap-revisions 1000 --per-class 24
```

`run.py` never rewrites an earlier stage's raw file.
