# Joint source/index representation: cost model

Every quantity below is measured, not modelled: each cost is `len()` of a byte string the
implementation actually produces. The model exists to say **what is charged**, so that a
saving cannot be claimed by leaving a structure out.

Code: `experiments/round-207/joint.py` (structures), `run.py` (arms),
`boundary.py` (R208), `adaptive.py` (R209). Results: `experiments/round-207/results-*.json`.

---

## 1. Objects

A document history is a sequence of revisions $r_1,\dots,r_k$. A **checkpoint** is stored
outright; every other revision is stored as a delta against an **anchor** $a(r)$, which is
itself a checkpoint. Therefore every reconstruction chain has length one and

$$\text{depth}(r) = 1 \quad\text{for every delta revision,}$$

which is the same bounded-dependency contract as R151's `choose_marginal`.

For a revision $r$ and anchor $a$, the representation costs are:

| symbol | structure | bytes charged |
|---|---|---|
| $S(r,a)$ | source | byte copy/literal script: opcode stream + one zstd-6 literal block |
| $W(r,a)$ | index corrections | signed phrase-count windows, $m = 1\ldots 8$: 8-byte gram digest + zigzag varint per changed gram |
| $T(r)$ | index substrate | token tape: delta-coded token ids, zstd-6 |
| $J(r,a)$ | joint record | one token-aligned opcode stream + zstd literal block; the tape is **derived**, not stored |
| $F(r)$ | full frame | literal-only source script |

Fixed charges, identical in every arm: 16 metadata bytes per revision, 8 bytes per anchor
reference, and one reference per distinct anchor.

## 2. Arm cost

For revision $r$ with admissible anchors $A(r)$ (see §4):

$$
C_{\text{ind}}(r) = \min_{a \in A(r)} S(r,a) + \min_{a \in A(r)} \bigl(W(r,a) + T(r)\bigr) + 8\,[a_S \neq a_I]
$$

$$
C_{\text{forced}}(r) = \min_{a \in A(r)} \bigl(S(r,a) + W(r,a) + T(r)\bigr)
$$

$$
C_{\text{joint}}(r) = \min_{a \in A(r)} \bigl(J(r,a) + W(r,a)\bigr)
$$

$$
C_{\text{select}}(r) = \min\bigl(C_{\text{ind}}, C_{\text{forced}}, C_{\text{joint}}\bigr)
$$

and the archive for an arm is

$$
\text{Archive} = \sum_{r \in \text{checkpoints}} \bigl(F(r) + T(r) + 16\bigr)
+ \sum_{r \notin \text{checkpoints}} \bigl(C(r) + 16\bigr).
$$

The fixed-anchor baseline is $C_{\text{fixed}}(r) = S(r,a_0) + W(r,a_0) + T(r)$ with
$a_0$ the most recent checkpoint — the strongest *existing* architecture in this
programme (R151 source policy plus R165 index policy).

## 3. Where a saving may come from

The joint record removes $T(r)$ from the payload and replaces $S(r,a)$ with $J(r,a)$. So
the per-revision net is exactly

$$
\Delta(r) \;=\; \underbrace{T(r)}_{\text{eliminated}}
\;-\;\underbrace{\bigl(J(r,a) - S(r,a)\bigr)}_{\text{literal inflation}} .
$$

There is no third term. Anything else — a shared anchor identifier, a shared offset table —
is either already counted once or was never stored twice. This is why the report never
claims a saving from "sharing" in the abstract: a positive $\Delta$ requires the tape to be
larger than the inflation the joint record actually causes, and both numbers are printed
(`tape_eliminated`, `joint_source_delta` in the result JSON).

Measured:

| corpus | tape eliminated | literal inflation | net $\Delta$ |
|---|---:|---:|---:|
| AP (685 revisions) | 696,024 B | 130,501 B | **+565,523 B** |
| Flask docs (273 revisions) | 245,371 B | 221,699 B | **+23,672 B** |

On news revisions the tape is roughly five times the inflation. On documentation
histories it is barely larger, which is the whole reason the mechanism does not transfer.

## 4. Admission contract

The archive's guarantee is that a request never decodes more than 2.5× the bytes it asks
for. That converts into an admissibility rule at build time:

$$
a \in A(r) \iff \lvert a \rvert \le 1.5\,\lvert r \rvert
\qquad\Longrightarrow\qquad
\frac{\lvert a \rvert + \lvert r \rvert}{\lvert r \rvert} \le 2.5 .
$$

Anchors outside the window are excluded and counted (`inadmissible_anchors`: 82 on AP,
16 on Flask). Without this rule the first draft of the experiment produced a 109.85×
decode on Flask — a 100× saving in storage bought by a 100× loss in decode, which the
measured maximum now makes impossible.

Measured maxima: **2.46× (AP)** and **2.41× (Flask)**, both inside the contract.

## 5. Query cost

For a query phrase $p$ of length $m \le 8$, the bytes touched are one anchor lookup plus
the delta records for $p$:

$$
Q(r,p) = 9 + 9\cdot\bigl\lvert\{ \text{records for } p \text{ in } W(r,a)\}\bigr\rvert .
$$

$W$ is identical in every arm, so joint selection does **not** change query cost for
phrases up to 8 tokens. What it changes is the cost of *long* phrases and of producing
positions: the tape is no longer stored, so it must be derived by re-tokenizing the joint
record's literals. That cost is charged as `derived_literal_bytes`:

| corpus | revisions with a derived tape | literal bytes re-tokenized |
|---|---:|---:|
| AP (selective) | 441 of 685 | 650,960 B |
| Flask (selective) | 190 of 273 | 614,353 B |

So the joint representation **moves** bytes from storage to decode. On AP it moves
696 KB out of the archive and 651 KB into per-revision tokenization work; on Flask it
moves 245 KB out and 614 KB in, which is why Flask does not justify it.

## 6. What is deliberately *not* charged

* No absolute gram set for full revisions. A positional index already derives every phrase
  count from its positions, so charging both a tape and a gram set would double-count the
  same information. An earlier draft did exactly that and inflated every arm by ~70 KB per
  revision.
* No page slack, no SQLite container overhead, no WAL. These are equal across arms at this
  granularity and are not what the mechanism changes; `PAPER_FINAL_EVIDENCE.md` §2 measures
  them for the full archive.
* No wall-clock, RSS or append cost. Those are R210's metrics and R210 was not run (§7 of
  the R207 report explains why).

Because §6 omits the container, these byte counts are **payload-level component costs**,
not the complete-archive totals of the paper, and the two are never compared.

## 7. Why the objective decomposes

Under a fixed checkpoint schedule, $C(r)$ depends only on $r$ and on $A(r)$, and $A(r)$
is determined by the schedule, not by earlier choices. So

$$
\min_{\text{choice per revision}} \sum_r C(r) \;=\; \sum_r \min C(r),
$$

and per-revision argmin is the exact optimum — not a heuristic. R209 verified this by
brute force on 60 revisions per corpus: **0 mismatches** between the rule and exhaustive
enumeration over the three representations, with pointer costs charged on both sides.

The one quantity that does couple revisions is the checkpoint schedule itself: storing $r$
outright costs $F(r)+T(r)$ now and may save bytes for the next revisions that can anchor
on it. R209 bounds the remaining headroom by enumerating every schedule on 12 short
documents: **26.05% (AP)** and **11.48% (Flask)** below the fixed every-fourth rule. That
is the only place an adaptive or learned selector has anything left to win.
