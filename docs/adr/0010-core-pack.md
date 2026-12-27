# 0010: Core uses the stock Granite search model and our own CortexAnswer

**Status:** accepted, 2026-12-27

**Decision.** The Core pack holds two files, 39.26 MB together. The limit of 40 MB from [0003](0003-models-outside-the-apk.md) stays.

| Job | Model | Trained by us | File |
|---|---|---|---:|
| Search | Granite-embedding-small-r2, 4 bits | No | 28.62 MB |
| Short answers | [CortexAnswer](../model_cards/cortex-answer.md), Ettin-17M, 6 bits with a 4-bit word table | Yes | 10.64 MB |

Search always combines vectors and keywords. There is no reranker in Core.

**Why not our own search model.** Three trainings, and none passed the gate set before them. The last one, half of Granite trained on
texts from many fields, came closest. nDCG@10 together with keywords, on test sets:

| | Keywords alone | Our best model | Stock Granite |
|---|---:|---:|---:|
| CortexBench | 0.739 | 0.736 (-0.004 [-0.017, +0.011]) | **0.760** (+0.021 [+0.005, +0.037]) |
| SciFact | 0.687 | 0.722 | **0.745** |
| NFCorpus | 0.322 | 0.345 | **0.374** |
| FiQA | 0.250 | 0.297 | **0.374** |

Brackets are 95% intervals of the difference to keywords alone. In 4 bits Granite loses less than 1 point on all four choosing sets.
A shorter word list would have made room for a larger answer model, but it cost up to 3.4 points in search.

**Why our own answer model.** 420 CortexBench test questions, same passages for all. "Strictly" means that no outdated value stands
beside the answer.

| | SmolLM2-135M, untrained | CortexAnswer |
|---|---:|---:|
| Correct | 45.5% | **71.4%** (+26.0 [+20.0, +31.7]) |
| Strictly correct | 45.0% | **71.4%** (+26.4 [+20.5, +32.1]) |
| Answers although there is none | 100% | **7.1%** |

These are the full weights with only the newer answer shown. On dev, the 6-bit file is as good as the full weights. Both were also
compared on a phone, see [phase 2](../plans/phase-2.md#core-files).

**The app shows up to two answers.** This was the user's decision. On dev it finds 8 of the 14 contradictions instead of none, with as many
strictly correct answers. It was not scored on the test questions, because they had already been used twice for this model size.

**Reranker skipped.** It would add about 13 MB, and only 0.74 MB is left. No reranker was trained, so nothing is known about its use.

**Consequences**
- **The two files belong together.** Both models use the same word list, and only the search file holds it. The app must turn
  text into tokens with the search model. A search model with another word list needs a new answer model.
- Core has 0.74 MB left. More tasks, such as entities, need a shared model (Phase 5) or a new limit.
- A question with 4 passages takes about 0.9 s in both models on a 3 GB Moto G Play and 0.14 s on a Galaxy S24 FE.
  A passage takes 0.59 s to index on the Moto, so import has to run in the background and be able to continue.
- CortexBench is synthetic and made with the same method as the training notes. Scores on real notes are not known.

**Revisit if** a search model trained by us beats stock Granite with keywords on CortexBench test, answers on real notes are clearly
worse, or a reranker shows at least 2 points as a separate download.
