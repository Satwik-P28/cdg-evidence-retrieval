# FINAL_RESEARCH_SUMMARY

## The question

Can a versioned document archive exploit redundancy across sources and searchable
representations while keeping exact historical retrieval and bounded reconstruction costs,
without prohibitive query-time decompression?

## The answer this programme can defend

Exact historical retrieval is achievable at 20–24% smaller complete archive than the
strongest compact positional baseline, and it is *not* achievable at that size within 20% of
that baseline's latency. The reason is now a single, measured mechanism rather than a
collection of failed arms: every representation that wins storage shares one edit
description across all terms, and every read of a shared description that is anchored at
document level must decode the whole document before answering for one term.

## Established before this sprint (unchanged)

* Resource-bounded source reconstruction, content-quotient indexing, exact historical
  lexical retrieval, transactional source/index consistency, historical evidence commitments,
  matched factorial experiments, real Git history validation, native Git packfile comparison,
  historical evidence drift (R148–R160, R206) — the ACMSE paper.
* Compression improves retained evidence under storage constraints; aggressive source
  grouping harms accessibility; joint partition optimisation helps against a matched schema;
  a stronger compact independent baseline defeats most grouped alternatives (R95, R98,
  R194–R196) — the poster.
* Compact TF/positional indexes beat more complicated representations (R212–R216); temporal
  TF events cut index storage ~56% and leave phrase verification expensive (R217–R218).

## Established in this sprint (R224–R232)

1. **Audit.** The R219 storage claims recompute exactly; two prose claims do not (budget
   mismatch in the 1.13× sentence; a `+?` placeholder). Four accounting defects limit earlier
   comparisons: a doubled candidate/verified counter, flat 64/96 B charges that make four
   arms effectively uncapped at 4 MiB, a slow loop in the compact control, and a holdout that
   was inside every measured snapshot.
2. **The control was understated.** Fixing an avoidable loop in the compact positional arm
   takes its 4 MiB P95 from 3,851 to 1,833 µs. This is the strongest baseline in the
   programme and it is what the new mechanism is measured against.
3. **Projection.** A term-addressable read of the shared alignment (monotone interval map
   composed from the anchor + absolute term-major exceptions) is exact and gives
   −20.1% (depth 1) and −23.9% (depth 8) complete archive on AP, −27.0% / −30.0% on Flask,
   with ranking parity and zero false negatives everywhere. Against R219's shared-transform
   arm it is 83×/169× faster at the median/P95 at 4 MiB — the "10× decompression reduction"
   target is met by a wide margin.
4. **It still loses to the control** by 2.49× P95 on AP and 2.18× on Flask. The profile says
   why: 88% of zero-cache time is decoding 120 document checkpoint vectors per term query
   (27.4M varint reads in 153 queries), and SQLite is 1.5%. The remaining cost is the
   document-wide anchor, not replay, not Python overhead, not SQLite.
5. **A contract that is stated, not chosen after the fact.** Depth 2 (P) / 8 (P2);
   compressed bytes activated per term query median 174 KB at zero cache and 0 at 4 MiB
   (P95 709 B); bytes per returned position 479 at zero cache. Depth bounds do not bound
   work; activation is additive in the number of active documents.
6. **Frontier.** {compact positions, projection} are the Pareto set in (bytes, P95);
   the crossing moves into the tail: proj-P's P99 (5,816 µs) is below the control's
   (6,127 µs) while its median and P95 are worse.

## What was not done, and why

No genuinely unused corpus (tier 4) was reachable, so no unseen-history claim. No external
compressed-index implementation (PISA/FastPFor) was executable offline, so no external
baseline. No native kernel: the profile shows the dominant work is decoding irrelevant
positions, which a format change removes and a faster decoder does not. No phrase-halo
projection: its premise (position intersection is the cost) was falsified by the profile.
No learner: R197–R205 already showed selection over an inferior space does not help.

## The one next experiment worth running

A **term-sliced document checkpoint** — one directory of per-term offsets inside each
checkpoint plus one position stream, read by range — would remove the 120-document anchor
decode. If it works, projection lands near the control's P95 with 20–24% of the archive
retained, which would be the first dominating configuration in this programme. If it does
not, the conclusion is that document-shared positional compression cannot be made
term-addressable at SQLite page granularity, and the negative result is complete.
