# Phase 1: Data, evaluation and baselines

> **Model reminder:** Opus 5.6 at high effort for most of this phase: metrics, statistics, leakage checks, CortexBench,
> vocabulary trimming and the generator choice. Sonnet 5.6 at medium effort for dataset loaders, configs and report
> tables. Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: be able to say, with numbers we trust, how good search and answers are **before** training anything.
Gate G1 comes from the [roadmap](roadmap.md). Metrics and decision rules below were fixed on 2026-12-25, before
the first result.

**Closed on 2026-12-25.** Every check has a result. Next: [Phase 2](phase-2.md).

## Gate G1

| Check | Status | Evidence |
|---|---|---|
| One command reproduces the baseline table | Done, three public sets and CortexBench | `python -m cortex_ml.evaluate.retrieval_baselines --config configs/retrieval_baselines.yaml`, tables in `reports/retrieval/` |
| Metric code matches a reference library on a fixture | Done | 5 metrics on 40 questions equal `trec_eval` (`fixtures/trec_eval_golden.json`) |
| Leakage test passes | Done for the current training data | 264,094 pairs, 126 dropped because they were also in a test set, 0 left (`reports/data/pairs.json`, `tests/test_leakage.py`) |
| 200 test questions reviewed by hand | Done | 226 reviewed and good in v0.3 (`reports/bench_review.json`). The first review found 20 problems in 201 questions, see `configs/bench/corrections.yaml` |
| Trimmed models lose at most 1 point of answer correctness | Done: Qwen3 passes. SmolLM2 and Granite fail, Qwen3.5 passes only as a file that is too large | `reports/answers/baselines.md`, 420 questions with [prompt version 2](../../reports/answers/prompt-v2.md) |
| Trimmed models round-trip Hindi, emoji and code exactly | Done | 458 texts per model come back unchanged inside llama.cpp (`reports/trim_vocab_llama_cpp.json`) |
| Lite and Standard generators chosen, in an ADR | Done: SmolLM2-135M and Qwen3-0.6B | [Decision 0008](../adr/0008-generators.md) |

## First results

**Search with existing models** (nDCG@10):

| System | SciFact | NFCorpus | FiQA | CortexBench test |
|---|---:|---:|---:|---:|
| Keywords (BM25) | 0.687 | 0.322 | 0.250 | 0.739 |
| Granite, the planned teacher | 0.743 | 0.368 | 0.405 | 0.722 |
| Granite + keywords | 0.745 | 0.374 | 0.374 | 0.760 |
| BGE-small (comparison only) | 0.710 | 0.343 | 0.401 | 0.748 |
| MiniLM (comparison only) | 0.646 | 0.316 | 0.366 | 0.682 |
| Ettin-17M before training | 0.001 | 0.016 | 0.003 | 0.031 |

- Granite beats keywords on all three public sets, so it is a sound teacher. **On CortexBench it does not** (-0.017
  [-0.044, +0.010]), probably because questions and documents share exact names and codes. We did not test that reason.
- On CortexBench, Granite with keywords beats keywords alone (+0.021 [+0.005, +0.037]) and Granite alone (+0.038
  [+0.021, +0.056]). On the smaller dev split only the second gain is clear.
- The two methods help with different questions. Keywords are better for an earlier time (0.800 against 0.716), vectors for
  the current value after a change (0.775 against 0.657). Questions that need several documents are hardest for both, at most 0.52.
- **Adding keywords does not always help.** On the public sets, with Granite, it changes nothing measurable on two sets and costs 0.031
  on FiQA [0.014, 0.048]. With the weaker MiniLM it helps on two sets. Our shipped model is small, so hybrid search stays,
  but Phase 2 tunes the weight of the keywords on the dev split instead of assuming equal parts.
- Ettin-17M cannot search before training: one or two dimensions dominate every vector. This is expected, and it means
  the shipped model depends completely on Phase 2.

**Smaller generators:** see [decision 0006](../adr/0006-trimmed-vocabulary.md).

## Metrics

**Search.** Definitions follow `trec_eval`.

- Main metric: nDCG@10. Also Recall@5, Recall@10 and MRR@10.
- On public test sets each document is one text, cut at the model's limit, so numbers can be compared with
  published ones. On CortexBench documents are split into chunks as in the app, and a document scores as its best
  chunk.
- Vectors are stored as 8-bit integers, as in the app.

**Answers.**

- *Answer correctness*: the answer contains every required value, in any accepted spelling. An unanswerable question
  is correct only if the model says it was not found.
- *Wrong time*: the answer gives a value that was true at another time, and not the right one.
- *Citation precision and recall*: cited documents compared with the documents that hold the answer.
- *False answers*: the share of unanswerable questions that got an answer anyway.

**Uncertainty.** Every score has a 95% interval from 10,000 bootstrap samples. Comparisons are paired: the same
questions for both systems. CortexBench questions about one topic share documents, so whole topics are resampled,
not single questions.

## Decision rules

- A model or method "beats" another only if the 95% interval of the paired difference is above zero.
- A trimmed model passes if its answer correctness is at most 1 point below the untrimmed model.
- Settings are chosen on the dev split. The test split is only used for final numbers.

## CortexBench v0.3

Two dev libraries and four test libraries: 336 written documents and 630 questions, of which 224 and 420 are test.

**Facts first, text second.** A program invents each library's facts with dates: people, projects, budgets, suppliers,
decisions, and how they change. A language model then only writes the documents that state those facts. The
correct answer, the documents that hold it and the outdated values are therefore known, not guessed.

| Question type | Tests | Share |
|---|---|---:|
| Single document | Finding one fact | 33% |
| Several documents | Combining facts from two documents | 20% |
| Temporal | What was true at a given time | 13% |
| Updated fact | The current value after a change | 13% |
| Contradiction | Two sources disagree, and both are reported | 7% |
| Unanswerable | A plausible question with no answer | 13% |

**Checks on every document.** It must state its facts literally, and must not state any other value of a tracked fact.
Documents that fail are written again.

**Corrections by hand.** Two reviews found questions whose rewording had changed their meaning, and messages that only
asked about a fact. All corrections are listed in `configs/bench/corrections.yaml` and were made before any model answered
a question. The files from Kaggle stay unchanged as v0.1.

**Making search realistic.** A few dozen documents are too easy to search. Each split is mixed with real encyclopedia
articles as distractors, 105 for dev and 309 for test, which stand for saved web pages.

**Known limits.** One model writes all documents, so style varies less than in a real library. English only. Results are
always shown next to public test sets.

## Tasks

1. Metrics, bootstrap and answer scoring, checked against a reference library.
2. Reference search in Python: cleaning, chunking, FTS5 keywords, vectors, rank fusion. Same rules as the app.
3. Loaders for the public test sets, and the first baseline table.
4. Leakage check between every training and test set.
5. CortexBench: fact generator, document writer, checks, review tool.
6. Vocabulary trimming, with exact round-trip tests.
7. Answer baselines for the four stock generators, trimmed and untrimmed (Kaggle).

## Notes for later phases

- **Phase 2:** Natural Questions needs a source with a clear license, see `docs/data_licenses.md`.
- **Phase 2:** topics for synthetic training data come from Qwen3-14B, not from the files in `configs/bench`.
- **Phase 4:** fine-tuning uses the vocabulary saved in `configs/vocab`, and final files are made from 16-bit weights.
