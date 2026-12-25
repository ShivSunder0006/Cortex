# Phase 1: Data, evaluation and baselines

> **Model reminder:** Opus 5.6 at high effort for most of this phase: metrics, statistics, leakage checks, CortexBench,
> vocabulary trimming and the generator choice. Sonnet 5.6 at medium effort for dataset loaders, configs and report
> tables. Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: be able to say, with numbers we trust, how good search and answers are **before** training anything.
Gate G1 comes from the [roadmap](roadmap.md). Metrics and decision rules below were fixed on 2026-12-25, before
the first result.

## Gate G1

| Check | Status | Evidence |
|---|---|---|
| One command reproduces the baseline table | | |
| Metric code matches a reference library on a fixture | | |
| Leakage test passes | | |
| 200 test questions reviewed by hand | Needs the project owner | |
| Trimmed models lose at most 1 point of answer correctness | Needs CortexBench and a GPU | |
| Trimmed models round-trip Hindi, emoji and code exactly | | |
| Lite and Standard generators chosen, in an ADR | Needs phone speeds too | |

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

## CortexBench v0.1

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
