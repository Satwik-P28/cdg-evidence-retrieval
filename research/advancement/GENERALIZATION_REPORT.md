# Generalization report

**Bottom line: this sprint produced no new-domain evidence. Every result is on the two
corpora the programme has used throughout, and both were already examined. No prospective
(tier 4) claim is made, and no cross-domain transfer is claimed.**

## 1. Datasets, provenance, identities

| | AP | Flask docs |
|---|---|---|
| corpus file | `experiments/round-207/corpora/ap.sqlite` | `experiments/round-207/corpora/flaskdocs.sqlite` |
| sha256 | `698dffee7b65fcf05e434403bcfda18f2bb82b5ed6322dd492029cb3746b3d4e` | `92a3e5898c459ee872ea4f17d1a7b52ab7dc2b5f3c9f143eace3930aaa47c8b7` |
| source archive | `experiments/round-213/out-ap/arm-A.sqlite` | `experiments/round-213/out-flaskdocs/arm-A.sqlite` |
| source sha256 | `678a5ec7c98eb5a91e722f403ff0d48a095e764fda2a013edbe8453040be7903` | `8dff2879716bdde66065fc4b1484514d08987a32a8e0249e050dc7fc20783ebe` |
| source bytes | 1,122,304 | 323,584 |
| documents | 120 | 40 |
| revisions | 685 | 273 |
| revisions / document | 5.71 (max 8) | 6.83 (max 8) |
| unique revision contents | 379 (55.3% distinct) | 273 (100% distinct) |
| terms | 13,180 | 3,409 |
| stored positions | 563,935 | 210,264 |
| mean / median document length (tokens) | 823.3 / 787 (max 4,202) | 770.2 / 571 (max 2,995) |
| mean distinct terms per revision | 352.5 | 270.3 |
| inserted / deleted tokens over all edits | 75,939 / 72,019 | 8,516 / 7,258 |
| insertion : deletion ratio | 1.054 | 1.173 |

Provenance (from `research/REPRODUCE.md`): both corpora are built by
`experiments/round-207` from pinned upstream sources (AP: the antique-physics document
collection used by the RAG experiments; Flask: the Flask documentation repository history),
with `--documents 120 --max-revs 8` and `--documents 40 --max-revs 8` respectively. The
tokenizer is `archive.TOKENIZER`, recorded in each archive's `meta`.

## 2. Split tiering (the discipline the brief demands)

| tier | definition | AP | Flask |
|---|---|---|---|
| 1 | previously used development data | yes (R207–R224) | yes |
| 2 | previously examined project-level replication data | yes | yes |
| 3 | document-disjoint evaluation data | **yes**: R219/R224 holdout shares 0 revision hashes with development and 5-gram Jaccard 0.0065 | not applicable (whole corpus used) |
| 4 | genuinely unused prospective corpus | **no** | **no** |

The 696-instance frozen workload (`experiments/round-217/frozen/workload-ap.json`, sha
recorded in every result JSON) is a tier-3 document-disjoint split. Every number in this
sprint uses it. R224's audit already corrected the record on this point: content
disjointness does **not** make a split unused, and all 696 instances were measured in R219 and
R224 before this sprint measured them again. This sprint inherits tier 3 and claims nothing
more.

## 3. What the two corpora can and cannot show

They differ in ways that matter for the mechanism:

* AP has 55% duplicate revision *contents* (379 distinct of 685 revisions) and a vocabulary
  3.9× larger; Flask is fully distinct content with a much smaller vocabulary.
* The anchor-set size differs disproportionately: 92,465 anchor positions of 563,935 on AP
  (16.4%) versus 28,636 of 210,264 on Flask (13.6%), while the *index* premium differs more
  (AP complete −19.1% at `SL16`, Flask −26.0%), which says the saving is driven by
  position-list volume per revision, not by revision count.
* Term-major framing hurts Flask relatively more: `SL1` loses 344,064−274,432 = 69,632 B
  (25%) on Flask against 1,269,760−1,019,904 = 249,856 B (24%) on AP — the same relative
  framing cost, on a much smaller absolute base, so the *choice of k* transfers but the
  *optimal k* may not.

That is the whole of the transfer evidence: two corpora, same direction, similar relative
magnitude, different absolute scale. It is not a generalization study.

## 4. What would be needed, and why it is not here

The brief asks for at least four domains with pinned public datasets (documentation,
encyclopedic revisions, structured/regulatory text, news, source code). This environment has
no network access to those datasets, and the phpBB/NewsEdits material used earlier in the
programme (R136, R142) is not present in this workspace. Fabricating or substituting a
synthetic corpus for a real revision history is explicitly forbidden by the brief and would
also be useless: the mechanism's behaviour depends on real edit locality.

Concretely, the missing experiment would be: freeze `K`, `k`, the tokenizer and the
workload construction on AP/Flask, then run the identical configuration on at least four
pinned corpora, and report the storage/latency frontier *without retuning*, together with
the corpus statistics in §1 computed the same way. The mechanical recipe exists in
`REPRODUCTION_PACKAGE/run.sh` and takes about 30 s per corpus of this size.

## 5. Limitations that a reader must carry forward

1. Two domains, both natural-language-ish technical text; no source code, no non-English, no
   news. The tokenizer is word-based and would be wrong for code.
2. Revisions per document are bounded by the corpus construction (max 8), so the
   checkpoint stride `K = 8` is effectively "one anchor per document" — long histories
   (25–250 revisions) were exercised only in the earlier synthetic R219 arms and are not
   re-tested here. **A projection with several anchors per document is therefore barely
   exercised**: AP has 120 anchors for 685 revisions, i.e. ~1.0 per document.
3. The workload is 153 distinct terms and 696 instances over 120 documents; per-family
   aggregates have 24–192 samples, which is enough for medians and not enough for tails.
4. No corpus in this sprint has a duplicate anchor (measured: 0), so the dedup mechanism is
   untested rather than refuted in general.
