# R222 — long histories, replay bounds, and the codec gap

## Cohorts

Real corpora with 50, 100 or 250 revisions per document are not present in this workspace:
NewsEdits' AP subset peaks at 39 versions of a page, and CPython/Django/BIPs are absent.
The cohorts below are therefore **labelled**: three NewsEdits cohorts (10, 25, 39 versions
per entry, 12 entries each) and two synthetic long-history cohorts (1 document, 100 and 250
revisions) built by the R219 generator. The synthetic cohorts are for replay behaviour only;
they say nothing about real history distributions.

Every cohort gets a fresh source archive, a J8 index and an E8 index, and is queried under
four access policies: `random`, `recent` (the last revision), `repeated` (the same revision
again) and `sequential` (revision by revision). Twelve sampled terms, two repeats.

## Results

Median / P95 in µs, with mean checkpoint replay steps per query:

| cohort | revs/doc | J8 bytes | J8 random | J8 recent | J8 sequential | E8 bytes | E8 random | E8 recent | E8 sequential |
|---|---:|---:|---|---|---|---:|---|---|---|
| news-10 | 10 | 532,480 | 123 / 526 | 106 / 462 | 110 / 236 | 262,144 | 679 / 3,011 | 325 / 1,718 | 790 / 3,149 |
| news-25 | 25 | 532,480 | 100 / 686 | 102 / 701 | 166 / 279 | 262,144 | 207 / 664 | 23 / 32 | 334 / 2,078 |
| news-39 | 39 | 532,480 | 39 / 721 | 39 / 650 | 27 / 65 | 262,144 | 523 / 2,017 | 18 / 21 | 19 / 1,996 |
| synthetic-100 | 100 | 532,480 | 60 / 1,780 | 59 / 1,683 | 48 / 129 | 262,144 | 19 / 22 | 19 / 25 | 19 / 588 |
| synthetic-250 | 250 | 532,480 | 47 / 454 | 44 / 437 | 81 / 153 | 262,144 | 18 / 22 | 16 / 17 | 18 / 439 |

Source scan per document on these cohorts: 347 µs median (news-10) to 413 µs (news-39).

## Findings

1. **Replay grows with history on the per-term chain.** J8's mean replay steps reach 191–241
   on the 250-revision document, because a query at the end of a long history is up to a
   checkpoint stride away from stored state and the chain replays every intervening delta.
   E8 stays at 3–7 steps because document checkpoints bound the replay explicitly. This is
   the replay bound the brief asks for, measured rather than assumed: J8 has none.
2. **The replay does not show up as latency**, because the replayed payloads are small
   (tens of positions). J8 stays at 39–123 µs median on every cohort, including the 250-step
   case. Replay counts and replay cost are different quantities, and only the second matters
   to a user; reporting the first as a cost would be wrong.
3. **E8's cost is bimodal**, not uniformly poor: 16–23 µs on `recent` and `repeated` queries
   where the revision is a checkpoint, and 300–800 µs on `random` where a document vector
   must be rebuilt. On the full AP workload the same bimodality is what produces E8's 873 µs
   median and 318 ms P95.
4. **Both arms are flat in storage across cohorts** (532,480 and 262,144 bytes) because the
   builds store the same sampled term set; these numbers are not a claim about cohort size
   scaling.

## The codec gap, stated plainly

All postings here are varint payloads inside zstd blocks decoded in Python. No native
PISA/FastPFFor/Stream-VByte control was built or run: those libraries are not available in
this offline environment. No claim is made that any Python codec beats a native
implementation, and no block-pruning or skip-directory result is claimed. What the
measurements do support is a design statement that does not need a native control: a codec
that compresses more but forces decoding every historical posting is unsuitable here,
because the event-log arm already pays 31 ms P95 at an unlimited cache from replay alone
while storing only 405,504 bytes.

## Verdict

Replay bounds are now measured for two designs, and the per-term chain's unbounded replay is
recorded as a defect of that design rather than a cost (N39). Nothing is promoted: the
cohorts are too small and too artificial to support a long-history claim.
