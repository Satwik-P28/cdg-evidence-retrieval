# Final review rv178 — CDG-PRUNE-001 at 3ec544c

Follow-up to `REVIEW-rv178.md` (commit `1223a03`, draft PR #180). Read through
the GitHub API on 2026-12-14, then checked out detached at the head.

## 1. The head

| item | value |
| --- | --- |
| head SHA | `3ec544c1260abb9a564947cf1fa76b1d210fe7f8` |
| branch | `research/cdg-prune-001` |
| base SHA | `c02eef12ab8f907506e6d8387a5f334269ef7e4f` (`main`) |
| commit count | **3** |
| commits | `681b810` gate, `b1bf7ea` first record, `3ec544c` corrections |
| changed files | **4** added, 0 modified, 0 deleted |
| additions / deletions | **+1291 / −0** |
| PR state | #178 open, **draft** |

### File list and hashes

| file | git blob SHA-1 | content SHA-256 |
| --- | --- | --- |
| `research/cdg-prune-001/REPORT.md` | `661395705db1d56b107aa073336146fb561df52f` | `2b4fd6fc60023a35fc61990fc00cd70339dd98e427596da70666d83eea3b50b8` |
| `research/cdg-prune-001/PRIOR-ART.md` | `0fb53bfa4dc141c49126209954183a15c25d7b1d` | `45d82fddb65a1d1ceea72822571a8ca7505a1ed5527621c2dcd562d1833adb5a` |
| `research/cdg-prune-001/gate_check.py` | `5338ccc0e47300adf94241cb888a8cb63c40b118` | `51f0b4f6f71ab789b42e4020bdc7993313cf561a45e54cf6125cdc89631a35ae` |
| `research/cdg-prune-001/results/gate-check.json` | `290b2d413b05e425d96b026b370a1f02084b45b8` | `0c84e5feff066350099dc6418c1a2fca2c4b33cc2d389fffb605a06fbf11330f` |

The hash table in `REPORT.md` §6 lists the last three hashes; all three match
the content above. The third commit changes only these four files
(`git diff --numstat b1bf7ea 3ec544c`: PRIOR-ART 125/28, REPORT 76/27,
gate_check 33/9, JSON 4/1).

## 2. The three blockers

### B1 — Check C now compares class members pairwise. Fixed.

`gate_check.py` now builds `member_answers` for each state and appends the full
map to `class_answers[signature]`. The final loop compares every member against
every other member, key by key. It does not compare two queries of one member.
The JSON records 14,592 member pairs.

I re-ran my own member-wise recount against the new check on the same 1,600
states:

```
classes 212
classes with two or more states 148
member pairs compared 14,592
separating 148
non-separating 0
```

My recount and the new script agree exactly. I also replayed
`gate_check.py` in a scratch copy: exit 0, and its JSON is **equal** to the
committed `results/gate-check.json` (all counts, classes and machine fields).

`REPORT.md` Check C now has a "What this comparison establishes" paragraph and
a "What it cannot establish" paragraph. It says the count is a finite witness,
not the proof; that the partition is metadata+vocabulary, which is finer than
Theorem 1's metadata-only classes; that a metadata-only class can split into
singleton vocabulary sub-classes; and that the general claim is Theorem 1.
That is the right statement of what the comparison can and cannot establish.

### B2 — The Berenson DOI is corrected. Fixed.

`PRIOR-ART.md:146` and reference 8 (`:379-380`) now give
`doi:10.1145/223784.223785` and the SIGMOD Record version
`doi:10.1145/568271.223785`. Crossref resolves both to Berenson, Bernstein,
Gray, Melton, O'Neil and O'Neil, "A critique of ANSI SQL isolation levels",
SIGMOD 1995, pages 1–10 / SIGMOD Record 24(2):1–10. The wrong DOI
`10.1145/223784.223855` is gone from the record; §7 correctly identifies it as
Brin et al., "Copy detection mechanisms for digital documents".

I checked every citation again:

* **Crossref, all match title, authors, venue, pages and year:** refs 3, 4, 5,
  8, 8-record, 9, 12, 13, 15 and 16.
* **URLs, all 200:** Lucene `LeafReader` (text/html), the Elastic blog
  (text/html), PostgreSQL MVCC (text/html), PostgreSQL index-only scans
  (text/html), the VLDB 1990 Elmasri PDF (application/pdf, 1,074,484 bytes) and
  the Cambridge Fraser PDF (application/pdf).
* **No-DOI items:** Elmasri (VLDB 1990, pp. 1–12) and Yannakakis (VLDB 1981,
  pp. 82–94) match DBLP and the earlier web records. Fraser matches
  UCAM-CL-TR-579, 2004.
* **Local refs 17–20:** R120's `validity` table and interval query, the
  `formal-contract.md` §3 active-set contract, the algorithmic-gap audit's
  "No category D finding exists", and the research index's R112/R121 storage
  figures and closure are present as cited.

The ACM Digital Library landing page for Yannakakis
(`https://dl.acm.org/doi/10.5555/1286831.1286840`) returns 403 to my automated
client. This is a bot block, not a missing record: DBLP confirms the paper, and
the record's §7 already says the ACM redirects answer 403 to automated clients.
No bibliographic citation is left unverified.

### B3 — The prior-art claim is limited to the mechanism. Fixed.

`PRIOR-ART.md` §2 now says the G-any verdict is "Mechanism is prior art; no
cited work is shown to give G1 as stated." §3.1 separates "What these four
give" (term postings plus version validity, exact in the non-lossy
configuration) from "What they do not give" (this engine's per-revision counts,
total and entry order), and "What supplies the exact form" (R120's `validity`
table plus FTS5 phrase query, and `formal-contract.md` §3). §2 says what would
be needed to claim more: a result-form match, argument by argument, between a
cited work and `Engine.count_phrase`, which the record does not make.

The old sentence "This is G1–G3" is gone. The four citations are now described
correctly: Lucene's filter is current-state only; Zhang and Suel use
content-dependent fragment sharing; Berberich's coalescing is lossy and only
the non-coalesced index is exact; Anand et al. maintain the time-travel index.
The kill is limited to the mechanism and the generation-only impossibility, and
that is a fair bounded negative.

## 3. The required confirmations

* **148 metadata classes:** `REPORT.md` §3 and `results/gate-check.json` state
  212 classes, 148 with two or more states, 148 separating and 0 identical.
  `REPORT.md` §1 states that the earlier commit message says "forty" and that
  this is wrong; the checked count is 148. The PR body repeats the correction
  and says the message was not amended because history is not rewritten.
* **"About 24 s" is an observation, not a measurement:** `REPORT.md` §4 calls it
  "a single observation of the author's machine", "not a measurement, not a
  protocol result and not a benchmark", supporting no comparison. The committed
  JSON has `"measured": false` and `"timing": null`; there is no protocol.
* **Negative conclusion unchanged:** `REPORT.md` §1 and §7 say no candidate was
  implemented, no protocol was frozen and no measured run was started; §5 says
  nothing under `cdg/` changed. The diff is four files under
  `research/cdg-prune-001/`; PR #178 is still a draft and is not merged. No
  benchmark or implementation artifact exists.
* **The earlier notes are addressed:** generation 0 is now stated as not
  enumerated (§3); "prunes zero frames that the scan reads" replaces "prunes no
  frame" (§2, §3); PostgreSQL is described as visibility per tuple, not purging
  invisible entries (§3.2); the corollary now admits a term-and-position index,
  a suffix array and an FM-index (§5); the header says the first version
  predated the code and the text was tightened after the check, with `REPORT.md`
  §1 recording the change.

## 4. What I could not verify

* The CDG-PRUNE-001 assignment brief is not in the repository. I judged the
  gate against the record's G1–G3 definition and the PR description. If the
  brief's guarantee differs, the fairness of the gate could change.
* I read the Berberich SIGIR abstract and the VLDB 2007 demo, not the full
  SIGIR paper; I read a Zhang and Suel PDF excerpt, not every page. The claims
  used in the record are supported by those sources.
* I could not fetch the ACM DL landing page for Yannakakis (403 to an automated
  client). DBLP and the earlier web record confirm the citation.
* I did not audit the author's machine or shell history. The 24 s is the
  author's observation. I replayed the deterministic check and my own class
  recount; I ran no new experiment, no benchmark and no measurement.

## 5. Verdict

The three blockers are fixed. The record now states 148, corrects the earlier
commit message, presents the 24 s as an observation, keeps
`measured: false` and `timing: null`, and leaves the negative conclusion
unchanged. The gate is fair and the negative result is bounded.

**Verdict: ACCEPT AS BOUNDED NEGATIVE — head `3ec544c1260abb9a564947cf1fa76b1d210fe7f8`.**
