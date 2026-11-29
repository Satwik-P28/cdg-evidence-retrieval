# Claim ledger: R207–R209 after the R211 audit

Every claim the three earlier reports made about measurement, with its status after the code
was read and re-run. "Retained" means the mechanism and the direction survive; the number
may still have moved. "Withdrawn" means the measurement does not support the claim at all.

| # | claim | source | status | corrected value / evidence |
|---|---|---|---|---|
| 1 | independent anchors save 11.55% (AP) / 32.94% (Flask) vs the fixed baseline | R207 §4 | retained, re-measured | −11.19% / −32.96% after vocabulary and dictionary charging |
| 2 | joint representation saves 18.67% (AP) / 3.07% (Flask) | R207 §4 | AP retained; Flask corrected | −18.94% / **−10.93%** (the Flask joint arm was penalised by 8-byte digest windows) |
| 3 | selective saves 29.54% / 34.39% | R207 §4 | retained, re-measured | −28.74% / −34.90% |
| 4 | forcing one anchor saves 0.27% / 0.00% | R207 §4 | retained | −0.27% / −0.07% |
| 5 | the source and index layers pick the same anchor in only 55.1% / 8.0% of revisions | R207 §4 | **withdrawn** | 90.1% / 98.7% when both layers are restricted to delta anchors and windows are costed exactly; the old figure was an artifact of the digest-per-gram window cost |
| 6 | the joint record eliminates the token tape (696,024 B / 245,371 B) | R207 §4 | **withdrawn as a saving** | the tape is gone, but a retokenization baseline removes it too: E is 23.3% smaller than the best indexed arm on AP and 41.5% smaller on Flask |
| 7 | all 685 / 273 revisions reconstruct exactly | R207 §4 | retained, now actually executed | decode + sha256 per stored revision in every arm; R207 only incremented a counter |
| 8 | phrase frequencies remain exact | R207 §4 | **withdrawn as stated** | R207 used an unverified 8-byte digest; a forced collision merges 270 phrases into one key. Exact ids + dictionary now, charged |
| 9 | 80.44% / 72.86% of byte-copy boundaries fall inside a token | R208 §2 | **withdrawn** | 10.15% / 8.57% strictly interior; 538 / 1,106 of the remainder are separator cuts and 716 / 338 are document edges |
| 10 | repair bytes required: 31,788 (AP) / 18,015 (Flask) | R208 §2 | **withdrawn** | 535 B / 108 B; the old figure was distance to the previous token start |
| 11 | every sampled revision contains at least one cut | R208 §2 | **withdrawn** | 183/438 (41.8%) and 111/191 (58.1%) contain at least one *interior* boundary |
| 12 | token-aligned segmentation costs +54.40% / +472.78% literal bytes | R208 §3 | retained as measured, **moot** | the measurement stands, but token alignment is not required: only ~10% of boundaries need repair and the repair bill is under 1 KB |
| 13 | representation selection is separable under a fixed schedule (0/60 mismatches) | R209 §2 | unverified after repair | not re-derived; the R211 cost model changes the options' costs |
| 14 | checkpoint schedules leave 26.05% / 11.48% headroom | R209 §3 | unverified after repair | same; must be re-run before R215 |
| 15 | no ML is needed | R209 §4 | retained | the retokenization baseline is simpler still and dominates on bytes |

## Promotion gates after R211

| gate | status |
|---|---|
| 1. independently reopened decoding works without original data | **passes** (fresh-process SQLite test) |
| 2. phrase identity is collision-safe | **passes** (dictionary with equality; forced-collision test) |
| 3. supported tokenization and phrase semantics are exact | **passes** for the ASCII contract only; not `unicode61` |
| 4. historical ranking parity | **not measured** — no query layer exists |
| 5. actual complete persistent bytes measured | **passes** (payload + vocabulary + dictionary) |
| 6. all vocabulary and metadata costs charged | **passes** |
| 7. reconstruction constraints enforced | **passes** (2.5× logical, 1.5× frame activation) |
| 8. strong feature-matched controls | **passes on storage** (arm E dominates); no latency control |
| 9. survives source-disjoint evaluation | **not run** (R216 gated) |
| 10. benefit not bought with unreasonable query cost | **not measured** — this is now the deciding question |

The joint representation is not promoted. It is not terminated either: gates 4 and 10 are the
only ones it could still win, and both require a real searchable archive with latency
measurement (R214), not another storage-only round.

## R212 corrections to this ledger

R212 read `experiments/round-211/run2.py` and `core.py` again and found eight accounting
defects (full list: `research/rounds/round-212/report.md`). Their effect on the rows above:

| # | R211 claim | R212 status |
|---|---|---|
| 2 | joint saves 18.67% (AP) / 3.07% (Flask) | **withdrawn as a comparison.** R211 charged the joint arm its byte script, not the joint record, and compared against a baseline carrying a tape. Against the byte-optimal source archive in R213, the joint record is **+1.1% (AP)** and **+11.4% (Flask)** larger. |
| 6 | the joint record eliminates the token tape (696,024 B / 245,371 B) | **withdrawn as a saving** (unchanged from R211): a no-index source archive removes the tape for free. Measured in R213: H 1,134,592 B vs A 1,122,304 B (AP). |
| 7 | all revisions reconstruct exactly | **retained, now enforced in a persistent archive**: every revision of every arm is decoded from the database and sha256-checked in a fresh process. |
| 8 | phrase frequencies remain exact | **retained and now verified in the archive**: exact equality-verified ids, charged dictionary, forced-collision test. |
| 13 | representation selection is separable under a fixed schedule | **still unverified.** R214/R215 did not re-run R209. |
| 14 | checkpoint schedules leave 26.05% / 11.48% headroom | **still unverified**, and R212 defect 7 shows dictionary growth was order-dependent; no schedule optimisation is claimed. |
| 15 | no ML is needed | **retained.** R214's only selection policy is document frequency; no workload-trained policy was run. |

Two further defects were found while building the corrected layer: `decode_vocab` had a
wrong call signature, and full-frame revisions were charged a source-anchor dependency.
Both are fixed and covered by R213 tests.
