# FINAL_CLAIM_LEDGER — sentence-level permissions

## Permitted, with the stated comparator and scope

1. "On AP (120 documents, 685 revisions), a compact positional index answering exact
   historical phrase queries has a 4 MiB P95 of 1,833 µs and a complete archive of
   2,682,880 B." — permitted; control `pos_compact_fast`, 696 instances, 1 pass,
   isolated process, warm OS cache.
2. "On AP, a stable-segment occurrence projection stores a complete archive 20.1% (depth 1)
   or 23.9% (depth 8) smaller than that compact baseline while returning exactly the same
   rankings and phrase counts on the frozen workload." — permitted; parity 0, FN 0.
3. "The same storage direction replicates on Flask docs: −27.0% / −30.0% complete archive,
   P95 2.18× the compact baseline." — permitted, as **cross-corpus replication**, not
   unseen validation.
4. "Against R219's shared document-level transform (E8), the projection reduces 4 MiB median
   and P95 latency by 83× and 169× (131,288 / 771,241 µs → 1,582 / 4,561 µs)." — permitted.
5. "Projection is 2.49× the compact baseline's P95 on AP and 2.18× on Flask at an equal
   4 MiB budget, so it does not dominate." — permitted and required whenever the storage
   figure is quoted.
6. "At zero cache a projected term query activates a median of 174,065 compressed bytes
   (max 177,718) and depth 2; at 4 MiB median 0, P95 709 B." — permitted; measured per term
   call over 732 calls.
7. "R219's arm E is dominated on both axes by the projection (fewer bytes and 169× lower
   P95), so its 'storage-only' verdict was a read-path result." — permitted.
8. "The R219 benchmark's candidate/verified counters are doubled, four arms are effectively
   uncapped at 4 MiB under the flat charge model, and the compact control was charged for an
   avoidable O(k·m) loop; correcting the loop moves the control's P95 from 3,851 to
   1,833 µs." — permitted; derived in R224.
9. "The AP holdout (docs 100–119) is content-disjoint (0 shared revision hashes, 0 shared
   token sequences, 5-gram Jaccard 0.0065) but was inside all 696 measured active
   snapshots." — permitted and required as a limitation.
10. "TF headers cost +22.7% bytes and are 18× slower than reading positions on the AP
    unigram workload (22,274 vs 1,212 µs median)." — permitted (R219, copied only with its
    comparator).
11. "No native codec/framework comparison was run; no codec claim is made." — required.

## Forbidden

* Any claim of an overall win, dominance, or a "better index" without the 2.5×/2.2× P95
  penalty in the same sentence.
* Any claim that a compact positional baseline is beaten on latency at 4 MiB.
* Any claim of unseen-corpus or tier-4 generalisation.
* Any claim that the AP holdout is untouched, or that frozen-manifest assignment makes
  previously inspected documents new.
* Any claim that R219's arms A/B/C/J were measured under a 4 MiB cap.
* Any claim of a new compression primitive, or of novelty for relative positions over
  versioned collections (He & Suel 2012 is prior art).
* Any claim that replay/depth bounds imply a work bound.
* Any claim that FTS5 has ranking parity with this archive (it has top-10 agreement 1.0 on
  33 unigram instances per cutoff; its BM25 and tokenizer differ).
* Any claim that a native kernel or external codec would or would not change the result
  (untested).
* Any claim that synthetic 100/250-revision cohorts demonstrate retrieval quality.

## Withdrawn / superseded (do not cite)

* "Shared document-level transformations make the temporal positional archive queryable"
  (R219 implies the opposite; superseded).
* "Adaptive per-term representation switching reduces storage" (R219-H, 5.1 MB, N34).
* "Signed n-gram phrase corrections are affordable" (R213).
* "Selective positional coverage transfers to new phrases" (R223/N33).
* "Compositional tokenization yields a runtime benefit" (R216; never established).
* Any R207–R211 joint-representation benefit claim (withdrawn in R211).
