# CDG Round 85: Train-Calibrated Grounding Checks and Evidence-Context Routing on SciFact

**Date:** 18 November 2026. **Status:** frozen cohort and 9 regression tests verified; the **NLI and LettuceDetect model jobs passed** in the source-locked four-model matrix CI 44265764572. FactCG and MiniCheck jobs have separate status checks; any unverified scores remain pending. This is a continuation of Round 83/84; it is not a novel model or independent hidden benchmark.

## Question

Round 83 achieved real SciFact evidence Recall@1 .7234 with conventional FTS5/BM25 and reported only **fixed 0.50** support judgments for three pretrained checkers on 60 annotated gold claim-document pairs. Round 84 showed title weight/term-budget tuning on SciFact train selects the incumbent. What happens to *support versus contradiction* decisions when:
1. A verifier receives the **full original scientific abstract**, **a source-only lexical best-two-sentence excerpt**, or the **gold rationale sentences selected by the expert SciFact annotations**?
2. We select a support decision threshold **using only official SciFact train labels**, under 10% or 25% observed training false-acceptance allowance, then evaluate on separate dev source groups?

This is a frozen prospective comparison of pretrained **generic NLI, MiniCheck-DeBERTa, FactCG-DeBERTa and LettuceDetect**. Models, embeddings, weights, tokenizer caps, archive release and operating-point strategies were not fitted to the development cohort in this round.

## Cohort identity and upstream provenance

Official SciFact original AI2 archive URL and SHA256 locked at
\`11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be\`.
Original SciFact GitHub source code ref:
\`68b98a56d93e0f9da0d2aab4e6c3294699a0f72e\`.
SciFact expert annotated claims under CC BY 4.0, underlying S2ORC abstracts under ODC-By 1.0. The corpus contains 5,183 scientific abstracts. Original content remains upstream.

**Frozen selected pair-key SHA:** \`735fd797de6258eb0b667d5d789e76f341eb1abefdca284647d638974a5184df\`, with sampling salt \`CDG-R83-HUMAN-SCIFACT-SOURCE-DISJOINT-v1\` retained unchanged from preflight instead of resampling. Exactly **64 train/calibration claim-doc pairs** (32 SUPPORT/32 CONTRADICT) from 61 distinct source abstracts and 64 claim IDs, and **64 dev/evaluation pairs** (32/32) from 62 different source abstracts and 58 different claim IDs. The selected train/dev source and claim ID sets do not overlap.

This source-level split prevents shared source passage tuning within this analysis, but the same public SciFact benchmark and its development split have been used by prior methods and our Round 83, so it is **not a never-observed independent external test**. Expert SciFact labels are support-vs-contradiction, not proof of a generic no-evidence negative class. Model providers may have trained on SciFact or related publications.

## Evidence source routes and oracle boundary

Each fixed claim-document case is evaluated with 3 inputs:

| Route | Evidence model sees | Whether can be selected without human gold |
| --- | --- | --- |
| \`full\` | Original title and entire abstract | Yes, **after a correct source document is retrieved** |
| \`lexical2\` | Original title and two sentences with highest deterministic claim-token overlap | Yes, but only after downloading/scanning the correct source |
| \`oracle_rationale\` | Original title and human expert-annotated rationale sentences | **No**. This is a nondeployable human-oracle upper bound |

The gold source document ID is supplied by SciFact; model support scores cannot measure document retrieval recall or wrong-source hallucinations. A separate full-corpus standard TF-IDF retrieval baseline measures gold source recall@1/3/5/10 without using gold IDs in ranking.

## Prior-art model and fixed scoring

- \`cross-encoder/nli-deberta-v3-xsmall\` at SHA \`a150876415327c80daeff35ca6f68f5ed8cf5c24\`, support = published entailment probability, 384-token cap.
- \`lytang/MiniCheck-DeBERTa-v3-Large\` at SHA \`05782341a53df45bf7bee868863563907e083ee0\`, direct official short-document-chunk forward \`doc + EOS + claim\`, 2,048 cap.
- \`yaxili96/FactCG-DeBERTa-v3-Large\` at SHA \`7582b255f0b45a1be2db6fff5076d0e8ea7aa072\`, official documented \`Choose your answer...\` input format, 2,048 cap.
- \`KRLabsOrg/lettucedect-base-modernbert-en-v1\` at SHA \`0ff0f0dd23052cf751dae374f57a539aa092e772\`, unsupported span warning collapsed to binary support. This claim-as-answer adaptation is different from official RAGTruth training tasks.

Each model is now executed in **its own isolated GitHub Actions CPU job** rather than serializing all model inference inside one long-running runner, keeping complete per-model actual token and scorer CPU costs.

## Predeclared calibration and evaluation

For each model and evidence route, report three policies:
1. **Fixed original 0.50** score acceptance, or native LettuceDetect binary warning.
2. Train-only smallest support probability threshold satisfying **at most 10% observed false acceptances on 32 train CONTRADICT inputs**.
3. Same, allowing **at most 25% observed false acceptances on train CONTRADICT**.

The selected thresholds are then applied *unchanged* to the 64 dev annotated claim-document pairs. Compare TP/FP/FN/TN, dev balanced accuracy, support recall, contradiction rejection, F1, train FPR, dev FPR and evidence route impact. A 10%-train threshold is **not a distribution-free specificity guarantee** on dev. Report grouped claim bootstrap intervals for source-route changes, and no significance without uncertainty.

## Key falsifiers

- **Quality:** Does the lexical two-sentence route worsen contradiction false acceptance by removing key negation or scientific qualifiers? A high support recall alone is not a gain.
- **Oracle:** How often does human-selected rationale improve over full abstract? The oracle cannot be promoted as retrieval because it uses the labels in its input.
- **Calibration:** Does train-only threshold tuning keep dev false acceptance bounded, especially for FactCG's prior R80 synthetic scoring shift?
- **Latency:** Charge scoring tokens and CPU time for all three evidence routes, source-selection scan and TF-IDF retrieval index; avoid treating context selection as free.
- **Correctness:** No source ID was retrieved for the model; no generator or end-to-end wrong-answer reduction was evaluated.
- **Deployment:** Candidate selection and source support verification should eventually be tested together with real BM25/FTS5 top-k retrieval from Round 83 and a withheld source family.

## Reproduce

    python -W error::ResourceWarning -m unittest discover -s experiments/round-85 -p 'test_*.py' -v
    python experiments/round-85/real_grounding.py --model nli --out experiments/round-85/ci-nli.json
    python experiments/round-85/real_grounding.py --model minicheck --out experiments/round-85/ci-minicheck.json
    python experiments/round-85/real_grounding.py --model factcg --out experiments/round-85/ci-factcg.json
    python experiments/round-85/real_grounding.py --model lettuce --out experiments/round-85/ci-lettuce.json

Workflow: \`.github/workflows/cdg-r85-scifact-calibration.yml\`. Only aggregate metrics, source/checkpoint SHA, tokenizer/inference costs and uncertainty summaries should be committed. No original claim or abstract text is redistributed.


## Executed partial real-data controls: NLI and LettuceDetect

**[FACT] Same independent SciFact evaluation cohort:** 64 claim-document pairs with equal expert SUPPORT/CONTRADICT labels, fixed selected SHA \`735fd797de6258eb0b667d5d789e76f341eb1abefdca284647d638974a5184df\`. The correct evidence document was supplied from annotations to the semantic model, not obtained through a retriever. All reported class scores therefore measure annotated-source support/contradiction only, not retrieval.

### Original fixed-threshold human-label results

| Verifier and source text | TP | FP | FN | TN | Dev balanced accuracy | Dev support recall | Dev contradiction rejection |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| General NLI xsmall: full abstract | 2 | 1 | 30 | 31 | **.51562** | .06250 | .96875 |
| General NLI xsmall: lexical2 sentences | 7 | 1 | 25 | 31 | **.59375** | .21875 | .96875 |
| General NLI xsmall: *oracle expert rationale* | 11 | 4 | 21 | 28 | **.60938** | .34375 | .87500 |
| LettuceDetect: full abstract | 19 | 9 | 13 | 23 | **.65625** | .59375 | .71875 |
| LettuceDetect: lexical2 sentences | 12 | 4 | 20 | 28 | **.62500** | .37500 | .87500 |
| LettuceDetect: *oracle expert rationale* | 12 | 5 | 20 | 27 | **.60938** | .37500 | .84375 |

**[FACT] NLI train-FPR-10% threshold transfer**, train-only selected and applied without test tuning: dev full TP9/FP3/FN23/TN29, BA **.59375**; lexical2 TP10/FP5/FN22/TN27, BA **.57812**; gold rationale TP12/FP4/FN20/TN28, BA **.62500**. A 10%-train false-positive allowance did not imply a uniform 10%-dev FPR across routes, as expected.

**[FACT] Model cost:** 384 NLI model input pairs, 70,891 actual unpadded tokens, **54.648 s** shared model/tokenizer run wall. **45/384** original untruncated inputs exceeded the 384-token cap, so long-abstract truncation is a confound. LettuceDetect ran 384 claim-as-answer span checks in **92.866 s** measured detector forward time. Both jobs pinned the same exact released model SHA as earlier rounds.

**[INFERENCE]** NLI improved support recognition with shorter source texts but lost contradiction specificity for the *expert-gold oracle*. LettuceDetect instead performed better when it saw the full source; its lexically shortened context removed unsupported source cues along with valid support. These are different architectures and training domains, so no generic claim about one context route being superior follows.

### Critical inapplicable binary-calibration result

LettuceDetect's implemented decision route returns a binary 0/1 support warning, **not a continuous support probability**. Reapplying the support-score threshold optimizer to those two discrete outputs drives it to the degenerate threshold 1.0, which rejects all 64 development pairs (nominal BA .50). **Do not interpret that computation as a meaningful calibrated detector comparison.** For LettuceDetect, only the native fixed-warning row is scientifically admissible in this study; a future calibration would need *real-valued* span/confidence outputs and separate train labels.

No per-model final selection, efficacy or cross-domain superiority claim is promoted until all other model jobs finish.

Provenance: https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/44265764572 .


## Historical four-model completion audit (2 December 2026)

All four jobs of run 44265764572 completed successfully at source commit `6561dc67b46613ad02c64f0c0adbda506031bcc0`. Subsequent changes through `29ecdcc29c7f3b5478382cf5c0a1b500f0522542` affected only this report. All four original ZIP SHA-256 digests and archive integrity were verified; their source archive and selected cohort hashes agree with the frozen identities above. The earlier partial-status paragraphs are retained as historical context.

| Model | Full fixed 0.50 BA | Lexical2 fixed BA | Oracle fixed BA | Full train-FPR-10% BA | Full train-FPR-10% TP/FP/FN/TN |
| --- | ---: | ---: | ---: | ---: | --- |
| NLI | .51562 | .59375 | .60938 | .59375 | 9/3/23/29 |
| MiniCheck | .76562 | .67188 | .68750 | .75000 | 19/3/13/29 |
| FactCG | .79688 | .70312 | .71875 | .87500 | 24/0/8/32 |
| LettuceDetect | .65625 | .62500 | .60938 | Inapplicable | Inapplicable |

FactCG's full-context train-calibrated result is 56/64 correct, with zero false accepts among 32 contradiction examples. Zero observed errors does not establish a zero population error rate (one-sided exact 95% upper bound about 8.94%). The full-corpus TF-IDF gold-document recall@1/3/5/10 was .39062/.64062/.71875/.78125. All models used the annotated document for their support decisions. The human-rationale route uses gold annotations and is nondeployable. These are exposed development results; neither a prospective independent confirmation nor end-to-end answer correctness is established. No post-hoc winning-model selection should be treated as confirmation. LettuceDetect binary threshold calibration remains inapplicable. The native full-context model results do not show a universal benefit for truncating evidence.

Original artifacts (all at the same code revision):
- MiniCheck 14412165656: `3b674bf33be960edcdb9fdbdee13968bbb3ac280c5bd7ceb944026b04113bd79`
- FactCG 14410659190: `92c2a2bd6e0c6885e4795af2097f569f1266a450f5d7f47c6f76b5e13f6edc04`
- LettuceDetect 14409599607: `516089f5fad1b70b1a071d8192fb974a0b765ed3452bbb15a7e3d9fa71b1cfce`
- NLI 14409239565: `cf69c0db921b4a15c673ff1daf243ab606d6bbbd8a3384044377b87f38f79ba3`

Run: https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/44265764572 .
