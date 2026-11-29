# R229 — native execution and codecs: what the profile says

Status: **profiling executed; native kernels and external codecs deferred (with cause).**

## Profile (cProfile, proj-P, zero cache, 153 term queries over 120 active documents)

```
24.10 s total
21.85 s  shared.decode_vector     18,360 calls   (120 docs x 153 term queries)
10.56 s    read_uvarint          27.4M calls
 2.53 s    list.append           20.8M calls
 0.86 s  proj.dec_map            18,360 calls
 0.36 s  sqlite3 execute         36,873 calls
```

Stage split from the benchmark (4 MiB / 0 cache, median µs):

| arm | snapshot | lookup | decompress | stats | score | topk |
|---|---:|---:|---:|---:|---:|---:|
| pos_compact_fast | 175 / 240 | 0 / 70 | 0 / 1,920 | 199 / 217 | 6 / 17 | 9 / 17 |
| proj-P | 206 / 233 | 1,049 / 13,307 | 0 / 107,169 | 118 / 183 | 13 / 15 | 12 / 18 |
| proj-P2 | 262 / 234 | 2,522 / 21,922 | 0 / 113,715 | 143 / 178 | 17 / 17 | 16 / 20 |

Reading: at zero cache the projection spends 88% of its time decoding whole-document
checkpoint vectors (27.4M varint reads in 153 queries). At 4 MiB the same work becomes
lookup (cache hits) — 120 documents × 2 lookups per term — and decompression disappears.
SQLite statement execution is 1.5% of the zero-cache profile.

## Consequence for R229's premise

The brief's premise was that "Python decoding overhead and SQLite access patterns dominate".
For the positional arms they do not: SQLite is 1.5%, and the varint decoding that does
dominate is decoding *irrelevant* data (other terms' positions in the same document
checkpoint). A faster varint or a SIMD intersection would reduce the constant on work that
a format change removes entirely. That is why no native kernel was written.

A faithful native comparison would also require giving the control comparable treatment,
and the control's work at 4 MiB is already 440 µs, below the cost of crossing into a native
extension for a 120-document scan.

## Codecs not executed

Stream VByte, FastPFor, SIMD-BP128, Elias-Fano/partitioned Elias-Fano, Roaring: none were
available offline and none were vendored in this workspace. No number for them is reported
or estimated. The storage ledger uses delta-varint + zstd level 6 for every arm, including
the control, so no codec claim is made in either direction.
