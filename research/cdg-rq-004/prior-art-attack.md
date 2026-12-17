# Prior-art attack — five threats to originality

The assignment names five threats. For each one this file states the exact known result, says
whether it already answers the question of `problem-statement.md`, and gives a verdict.

**Citation caveat.** These are standard results and the references are given from working
knowledge of the literature. Page numbers and some years were **not** re-checked against
publisher pages in this pass. Treat the bibliographic details as unverified and the statements
of the results as the claim under test.

## The question being attacked

Is there already a result that gives, for a bounded instance `(Σ, T, Q, L, 𝓛_pos, D)`, the
minimum number of revealed positions sufficient to answer every obligation exactly, together
with a characterization of equivalence and a lower bound?

## 1. Restricted dictionary compression

**Exact known result.** Given a finite set of words, find a shortest string that contains each
of them as a substring. This is the shortest common superstring problem, and it is NP-hard
(Gallant, Maier, Storer, *On finding minimal length superstrings*, JCSS 20(1):50–58, 1980).
The "restricted dictionary" variants, where the dictionary is fixed and the text must be
covered by dictionary phrases, are also NP-hard, and the approximation ratios are bounded away
from 1 unless P = NP.

**Does it answer the question?** No. The object there is a *string* that must contain the
patterns. The object here is a *set of revealed positions* that must certify exact span sets.
The objective is different (containment versus certification) and the constraint is different
(string versus subset). No reduction in either direction is claimed in this report.

**Verdict: does not answer.** The threat is real only if one confuses "small description of a
text" with "small certificate for answers". They are different objectives, and
`problem-statement.md` section 5 states the difference.

## 2. Minimum grammar problems

**Exact known result.** The smallest grammar problem — find a straight-line program of minimum
size that generates a given string — is NP-hard, and even approximating it within a constant
factor is hard (Charikar, Lehman, Liu, Panigrahy, Prabhakaran, Sahai, Shelat, *The smallest
grammar problem*, IEEE Trans. Inf. Theory 51(7):2554–2576, 2005). LZ-style parsing, by
contrast, is computable in polynomial time.

**Does it answer the question?** No, because a grammar reconstructs the whole document, and
the contract here does not require reconstruction. But the threat is sharper than it looks:
**if the evidence language were grammatical instead of positional, the problem would become
grammar minimisation subject to a query contract**, and the known hardness would apply
immediately. The separation therefore depends on the choice of evidence language, which is a
weakness of the formulation, not a strength of it.

**Verdict: does not answer, and exposes a formulation weakness.**

## 3. Relative compression

**Exact known result.** Relative Lempel-Ziv compresses a target against a reference by a parse
into reference substrings plus literals (Kuruppu, Puglisi, Zobel, *Relative Lempel-Ziv
compression of genomes for large-scale storage and retrieval*, SPIRE 2010,
doi:10.1007/978-3-642-16321-0_20). For the standard formulation the optimal parse is a shortest
path in a DAG and is computable in polynomial time.

**Does it answer the question?** No, because relative compression reconstructs the target
document. The contract here answers queries and never rebuilds the source. But this is the
closest threat on the "shared representation across revisions" axis: **if the contract were
"reconstruct both revisions", the problem would reduce exactly to relative compression.** The
query contract is the only thing that separates the two, and that separation is thin.

**Verdict: does not answer, and is the closest threat on the sharing axis.**

## 4. Constrained materialization

**Exact known result.** Choosing a set of materialized views of bounded total size to answer a
workload is NP-hard, and the greedy algorithm has a guarantee for the benefit-maximisation
variant (Harinarayan, Rajaraman, Ullman, *Implementing data cubes efficiently*, SIGMOD 1996;
the space-constrained variant is the hard one). The general shape is: pick a bounded set of
precomputed objects so that a workload can be answered.

**Does it answer the question?** Not exactly, but the *optimisation shape* is the same. The
differences are that the objects here are source positions rather than views, and that the
requirement is exactness rather than a benefit. Those differences change the mathematics (the
covering structure is positional and one-dimensional), but they do not make the shape new.

**Verdict: does not answer, but the optimisation shape is not new.**

## 5. Weighted graph covering

**Exact known result.** Weighted set cover and hitting set are NP-hard; greedy gives an
`H_n = ln n + O(1)` approximation (Johnson 1974; Lovász 1975; Chvátal 1979), and LP rounding
gives a matching guarantee. The unit-cost case is the same problem.

**Does it answer the question?** This is the reduction that decides the campaign. For a general
obligation family, the exact minimum evidence **is** a covering problem: one set
`K(i)` per position, covering the non-occurrence windows, plus the forced positions of
Theorem 5 (`03-exact-algorithm.md` section 5). So item 3 in its general form is a covering
problem, and item 4 is the standard greedy gap in that problem.

The one place where the covering view does not settle the question is the single-phrase case,
where the sets have bounded reach and a windowed DP is exact (`03-exact-algorithm.md`,
Theorem 7). That DP is a standard technique for bounded-reach covering.

**Verdict: this is the reduction. The general exact optimisation is a covering problem, and
the greedy counterexample is the known greedy gap.**

## Summary table

| threat | exact known result | answers the question? | verdict |
|---|---|---|---|
| restricted dictionary compression | shortest common superstring NP-hard (Gallant–Maier–Storer 1980) | no: string containment, not positional certification | does not answer |
| minimum grammar problems | smallest grammar NP-hard, hard to approximate (Charikar et al. 2005) | no, but a grammatical evidence language would reduce to it | does not answer; exposes language dependence |
| relative compression | RLZ parse, optimal parse polynomial (Kuruppu–Puglisi–Zobel 2010) | no, but a reconstruction contract would reduce to it | does not answer; closest on sharing |
| constrained materialization | view selection under a space budget NP-hard (Harinarayan–Rajaraman–Ullman 1996) | no, but the optimisation shape is identical | does not answer; shape not new |
| weighted graph covering | set cover NP-hard; greedy `H_n` (Johnson 1974; Lovász 1975; Chvátal 1979) | yes for general `Q`: the exact optimum is a cover | **this is the reduction** |

## Consequence for the decision

The formulation does not collapse into any single one of these five. It is a genuine hybrid:
positional certification (not compression) over a one-dimensional covering structure (not a
general graph), with a query contract that is thinner than reconstruction.

But every one of the four requested items lands on a known result:

| item | what it became | known? |
|---|---|---|
| 1 equivalence | certificate characterization | yes, certificate complexity / certifying algorithms |
| 2 lower bound | counting bound plus structural bounds | yes, standard; no tight bound obtained |
| 3 exact algorithm | bounded-window covering DP | yes, standard technique |
| 4 greedy failure | set-cover greedy gap | yes, Chvátal 1979 |

That is the basis of the Stage 0 decision in `stage0-decision.md`.
