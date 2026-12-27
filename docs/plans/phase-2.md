# Phase 2: Search and short answers

> **Model reminder:** Opus 5.6 at medium effort for most of this phase. Opus 5.6 at high effort for hard-negative mining,
> the distillation loss, two-GPU or NaN failures, and the ship-or-not decision. Sonnet 5.6 at medium effort for run
> configs, export commands and model cards. Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: a Core pack of at most 40 MB that finds the right passage by meaning and gives a short answer with its source, on a
3 GB phone. Gate G2 comes from the [roadmap](roadmap.md). The rules below were fixed on 2026-12-25, before any training.

## What gets built

| Model | Starts from | Job | Ships |
|---|---|---|---|
| Teacher | Granite-embedding-small-r2, 48M | Learns our kind of search, then teaches the small model | No |
| **CortexEmbed** | Ettin-17M | Turns text into a vector of 256 numbers for search | Yes |
| **CortexAnswer** | Ettin-32M | Marks the answer in a passage, or says there is none | Yes |
| CortexRerank | Ettin-17M | Reads question and passage together and sorts the best 20 again | Only if it earns it, as a separate download |

## Size: it fits only with a 4-bit word table

Measured on the untrained models with `llama-quantize`, 2026-12-25. Training does not change file sizes.

| File | 8-bit | 8-bit, 4-bit word table | 4-bit |
|---|---:|---:|---:|
| Ettin-17M | 19.6 MB | **13.2 MB** | 11.2 MB |
| Ettin-32M | 35.7 MB | **26.0 MB** | 19.7 MB |
| Both | 55.3 MB | **39.2 MB** | 31.0 MB |

- Plain 8-bit files miss the 40 MB limit, so the 4-bit table is the starting choice. If it costs more than 1 point, the
  vocabulary is trimmed as in [decision 0006](../adr/0006-trimmed-vocabulary.md).
- **The reranker cannot be part of Core.** It would add another 13 MB.

## Gate G2

| Check | Passes if |
|---|---|
| Teacher | On CortexBench test, nDCG@10 beats stock Granite (0.722) with the 95% interval above zero, and it loses at most 1 point on SciFact, NFCorpus and FiQA |
| CortexEmbed | Together with keywords it beats keywords alone (0.739) on CortexBench test with the interval above zero, and is at most 1 point worse than keywords alone on each public set |
| CortexAnswer | More correct answers on CortexBench test than untrained SmolLM2-135M (45.5%), same questions and passages, interval above zero. F1 on SQuAD 2.0 validation is reported too |
| Reranker, optional | At least 2 points nDCG@10 over CortexEmbed with keywords, and 20 passages take 2 s or less on the 3 GB phone |
| Smaller files | The shipped file loses at most 1 point against PyTorch |
| Size | Core pack is 40 MB or less |
| Same results on the phone | Vectors from llama.cpp match PyTorch at F16 (cosine 0.999 or better, 200 texts) |
| Published | Weights and model cards on Hugging Face, after a separate approval |

- **Two checks are stricter than in the roadmap.** Untrained Ettin scores 0.031, so "beats its baseline" would prove nothing.
  CortexEmbed has to improve on search without any model, and CortexAnswer has to beat a real small model.
- **If CortexEmbed fails,** Core ships with keyword search and CortexAnswer, and the result is published. Stock Granite is
  reconsidered, but it is about three times as large and needs a new decision on the limit.
- Differences below about 2 points cannot be seen on 364 questions. They count as "no difference".

## Training data

| Source | Pairs | Used for | State |
|---|---:|---|---|
| SQuAD 2.0 train | 86,660 | Search, answers | Ready. Its unanswerable questions still have to be added for CortexAnswer |
| HotpotQA train | 177,434 | Search over two documents | Ready |
| Synthetic personal notes | 15,000 questions, target | Names, codes, dates, changed facts, two documents | To build |

- **Natural Questions is left out.** The license is fine (CC-BY-SA-3.0), but the dataset is 58 GB. It is added only if the
  teacher misses its gate on the public sets.
- **FEVER is left out,** because part of it is under GPL-3.0.

**Synthetic notes** use the CortexBench method: a program invents the facts, Qwen3-14B only writes the text, so the right
passage and the exact answer are known. Topics and names are new. The mix follows the weak spots found in Phase 1: 35%
several documents, 20% changed facts, 15% earlier times, 15% single facts, 15% unanswerable. Half of the questions avoid
the words used in the document, because keyword search already handles the others.

**Leakage.** The existing check runs on every new file. It also gets a new rule: no project, person or code name
from CortexBench may appear in the synthetic notes.

## Recipes

These are starting points. All tuning happens on CortexBench dev. The test split is scored once per finished model.

**1. Hard negatives.** For each question, keywords and stock Granite each return 50 passages. Up to 4 wrong ones are kept.
Every known right passage is excluded first, which matters for HotpotQA with its two right articles. A passage is also
dropped when Granite scores it almost as high as the right one, since it may be a correct answer nobody labelled.

**2. Teacher.** Contrastive training with a cached loss, so 128 questions per GPU fit in memory. Negatives are shared between
both GPUs. FP16, learning rate 2e-5, passages up to 320 tokens, 1 to 2 epochs.

**3. CortexEmbed.** Granite's vectors have 384 numbers and Ettin-17M's have 256, so they cannot simply be copied. They are
shortened to 256 first, see [below](#cortexembed-training).

- *Stage A:* the model learns to give every text the teacher's vector, and to rank passages like the teacher.
- *Stage B:* the model learns to rank passages like the teacher, together with the contrastive loss from step 2.
- *Comparison:* stage B without stage A, to see whether A is worth its time.

**4. CortexAnswer.** Two small outputs mark the start and end of the answer, and a third says "no answer". It reads question
plus passage in 384 tokens. The "no answer" limit is chosen on dev. It gives one span per passage, so questions that need two
facts show two passages. Results are reported per question type because of this.

**5. Reranker.** Trained last, on the same negatives, and only if hours are left.

**6. Keyword weight.** Equal parts are not always best (Phase 1, FiQA). The weight is chosen on dev and stored in the pack.

## GPU hours

| Work | Limit |
|---|---:|
| Synthetic notes | 10 |
| Hard negatives and teacher | 4 |
| CortexEmbed, stages A and B, and the comparison | 3 |
| CortexAnswer | 2 |
| Reranker | 2 |
| Repeats | 2 |
| **Total** | **23** |

These are limits, not forecasts. The Phase 0 test trained Ettin-17M on about 1,300 pairs of short texts per second, so an
epoch should take minutes for the small models and under an hour for the teacher [estimate]. Every notebook first runs 10
minutes, prints the expected total, and stops if it is over the limit. Export and scoring run on the laptop.

## Tasks

| # | Task | Where | Done when |
|---|---|---|---|
| 1 | Pin `sentence-transformers` and check that it works with our versions, FP16, two GPUs and our resume code | Laptop | **Done on the laptop,** see [below](#training-setup). Two real GPUs are first used in task 4 |
| 2 | Synthetic notes: topics, new question mix, name check | Laptop, then Kaggle | **Done for search training,** see [below](#what-came-out). Not good enough yet for training answers |
| 3 | Hard negatives | Laptop, fast enough | **Done,** see [below](#hard-negatives). Of 100 read by hand, 2 were really correct answers. The limit was 5 |
| 4 | Teacher | Kaggle | **Failed gate row 1 three times, last on FiQA only,** see [below](#teacher-result-of-the-second-training). By the roadmap's rule, stock Granite is the teacher for task 5 |
| 5 | CortexEmbed | Kaggle | Gate row 2. First training: no version was good enough to be tested, see [below](#cortexembed-first-result). Second training: much better, but still too weak on science, see [below](#cortexembed-from-a-part-of-granite-result). Third training: passes on all public sets, but **fails gate row 2** on CortexBench test, see [below](#cortexembed-with-texts-from-many-fields-result) |
| 6 | CortexAnswer | Kaggle | **Done.** Gate row 3. First training: Ettin-32M passes, Ettin-17M does not, and only Ettin-17M fits into 40 MB. Both rarely say "not found", see [below](#cortexanswer-first-result). **Second training: Ettin-17M passes,** see [below](#cortexanswer-result-of-the-second-training) |
| 7 | Export, smaller files, phone check | Laptop, S24 FE | **Done.** Gate rows 5 to 7 pass. Core is 39.26 MB, see [below](#core-files) |
| 8 | Reranker, if hours are left | Kaggle | **Skipped** (user's decision, 2026-12-27). It does not fit into Core |
| 9 | Model cards, results, ship-or-not decision | Laptop | **Done:** [decision 0010](../adr/0010-core-pack.md), [model cards](../model_cards/). Publishing the weights needs a separate approval |

### Training setup

- `cortex_ml/train/embedder.py` trains the teacher now, and CortexEmbed later. Its packages are in
  `kaggle/requirements-train.txt`, in an environment of their own: `datasets` needs an older `huggingface-hub` than the rest
  of the project.
- A 50-step run on the laptop GPU was killed after step 20 and continued. Its weights differ from an uninterrupted
  run by at most 0.00015.
- The run stops by itself if the loss is not a number, if the first 100 steps show that the time limit is too short, or if
  a checkpoint belongs to other settings.
- Two processes together are tested on the CPU. Until 2026-12-26 that test did not share negatives between the processes,
  because each one believed it was alone. This affected only runs without a GPU, and is fixed.

### How the notes are made

- **Qwen writes everything that ends up in the data:** topics, names, titles, notes and questions. Our program only picks the
  values and dates and checks the text. Fixed sentences written by us would teach the models our wording.
- **Each question is answered again** by Qwen from the notes alone. It is kept only if the planned answer comes out, or, for an
  unanswerable question, if none does.
- The questions are planned in exactly the mix above. The mix changes a little when questions fail a check, and the real
  numbers go into `reports/data/notes.json`.

### What came out

4,957 notes and 7,773 questions (52% of those planned) passed the checks. None was found in a test set. 41 of 51 questions
read by hand were good (80%). The ten problems are in `reports/notes_review.json`.

- **Search training uses them.** In all eight answerable problem questions, the planned note is still the one to find. The
  question or its short answer was wrong or vague, for example "54" without "hours".
- **Answer training does not use them yet.** One wrong answer in five is too many. Two of the eleven unanswerable questions
  were partly answerable. A stricter check comes first, in Phase 4.
- About 660 notes tell a future date as if it were past, because the program chose dates without looking at the day of the
  note. 93 notes contain the day itself as in our request. Both are left out of answer training.
- Questions about earlier times are 9% of the data instead of 15%.

### Hard negatives

`cortex_ml/data/hard_negatives.py` finds up to 4 wrong passages for each of 182,885 questions, and all 4 for more than 99%.
It took about half an hour on the laptop. Counts are in `reports/data/hard_negatives.json`.

- A passage that holds the answer text is never used as wrong. Notes with an older value of the same fact are left out too.
- In the public sets, a passage that Granite scores as high as the best right one is dropped. HotpotQA has two right articles,
  and the weaker one often looks unrelated, so the stronger one sets the limit.
- Of 100 read by hand, 2 were really correct answers and 12 belonged to questions too vague to judge
  (`reports/negatives_review.json`). After that, 237 questions about our notes that ask for advice, such as "what is best
  for", were removed.
- Our notes are only 3% of all pairs, less than planned. The teacher is trained twice, with the notes shown once and four
  times per epoch, and CortexBench dev decides. HotpotQA is cut to 90,000 pairs, because a laptop trial was slower than
  estimated.

### Teacher, first result

`teacher-notes4` (notes shown four times) was chosen on CortexBench dev: 0.729 against 0.722 for `teacher-notes1`, a
difference too small to be sure of. Only the chosen one was scored on the test sets, once. **It fails gate row 1:** better on
our questions, too much worse on all three public sets.

| nDCG@10, vectors alone | Stock Granite | Teacher | Difference | 95% interval | Gate |
|---|---:|---:|---:|---|---|
| CortexBench test | 0.722 | 0.752 | +0.030 | +0.005 to +0.055 | Pass |
| SciFact | 0.743 | 0.725 | -0.019 | -0.040 to +0.002 | Fail |
| NFCorpus | 0.368 | 0.342 | -0.026 | -0.039 to -0.013 | Fail |
| FiQA | 0.405 | 0.351 | -0.055 | -0.069 to -0.040 | Fail |

- Together with keywords it reaches 0.784 on CortexBench test, against 0.760 for stock Granite with keywords. On FiQA it stays
  behind with keywords too (0.355 against 0.374).
- Likely reason, not tested: the training data is only Wikipedia questions and personal notes, so knowledge of other topics
  is lost.
- Tables: `reports/retrieval/teacher/`, made with `configs/retrieval_teacher.yaml`.

### Teacher, blended with stock Granite

The weights of `teacher-notes4` and stock Granite were averaged, with 25%, 50% or 75% teacher. The rule for choosing was
written down first (`configs/teacher_blend.yaml`) and used no test questions. It chose 75%. Only that mix was scored on the
test sets. **This was the second use of the test sets for the teacher.** It passes three of the four checks and **fails on
FiQA**, so gate row 1 is still not met.

| nDCG@10, vectors alone | Stock Granite | Blend | Difference | 95% interval | Gate |
|---|---:|---:|---:|---|---|
| CortexBench test | 0.722 | 0.748 | +0.026 | +0.006 to +0.044 | Pass |
| SciFact | 0.743 | 0.741 | -0.002 | -0.014 to +0.011 | Pass |
| NFCorpus | 0.368 | 0.364 | -0.004 | -0.012 to +0.004 | Pass |
| FiQA | 0.405 | 0.382 | -0.023 | -0.034 to -0.013 | **Fail** |

- **The choice was too kind to blends.** To save time it searched only the right documents and those found first by the stock
  and the trained model. Wrong documents that only a blend ranks high were missing. On FiQA it showed +0.016, the full test
  set -0.023. Next time the choosing sets need all documents, or a large random part of them.
- No other mix is tried on the test sets. Repeating until one passes would make the pass meaningless.
- Tables: `reports/retrieval/teacher-blend/` and `reports/retrieval/teacher/blend-choice.json`.

### Teacher, second training

- **New data:** 43,984 questions with their best answers from 56 Stack Exchange sites (CC-BY-SA-4.0), so that the model does
  not only see Wikipedia and notes. 8 pairs were found in a test set and removed. The personal finance site is left out,
  because FiQA's documents come from there.
- **Some posts carry the answers of another question.** A pair is used only if stock Granite or keywords find its answer among
  the first 50 of about 60,000. This dropped 17,573 of 61,406 questions, vague ones included.
- The source has no titles. The question is the sentence of the post that is easiest to understand alone, and some are still
  fragments.
- **Mix per epoch:** 40,000 forum, 30,000 HotpotQA, 25,000 SQuAD, and our notes three times, 119,765 rows in all. Two
  versions: learning rate 2e-5 as before, and 1e-5.
- **Choosing:** the rule is in `configs/teacher_wide_choice.yaml`, written before training. It uses all documents this time,
  and all dev or train questions of the public sets. Only the chosen version is scored on the test sets, as their third use
  for the teacher.

### Teacher, result of the second training

Both versions trained to the end, 39 minutes each. The rule chose `teacher-wide` (learning rate 2e-5) mixed with 25% stock
Granite. On the choosing sets it lost at most 0.9 points and scored 0.721 on CortexBench dev, against 0.685 for stock. Only
this version was scored on the test sets, their third use for the teacher. **It fails on FiQA, so gate row 1 is not met.**

| nDCG@10, vectors alone | Stock Granite | Chosen version | Difference | 95% interval | Gate |
|---|---:|---:|---:|---|---|
| CortexBench test | 0.722 | 0.743 | +0.021 | +0.005 to +0.037 | Pass |
| SciFact | 0.743 | 0.737 | -0.006 | -0.021 to +0.008 | Pass |
| NFCorpus | 0.368 | 0.362 | -0.006 | -0.014 to +0.002 | Pass |
| FiQA | 0.405 | 0.386 | -0.019 | -0.031 to -0.008 | **Fail** |

- On FiQA's dev questions the loss was only 0.003 (interval -0.016 to +0.009). All documents were searched this time, so that
  earlier mistake is not the reason. The rule looked at the average loss and not at its uncertainty, which already allowed
  more than 1 point.
- Unmixed, both versions lose 3 to 4 points on FiQA dev and about 2 on NFCorpus dev. The forum questions did not prevent
  the loss.
- With keywords, as the app searches, it reaches 0.769 on CortexBench test against 0.760 for stock Granite. Whether that
  difference is real was not tested.
- **No fourth attempt.** The test sets were used three times, and another try would make a pass worth little. The roadmap's
  rule applies: the stock model is used and the negative result is reported. The teacher is never shipped, so this does not
  block CortexEmbed, which has its own check (gate row 2).
- Tables, choice and training reports: `reports/retrieval/teacher-wide/`.

### CortexEmbed training

- **Shorter teacher vectors.** The first plan was a temporary layer from 256 to 384 numbers. Instead, Granite's vectors are
  turned so that the first 256 numbers hold most of the information, and the rest is cut off. Measured on questions that are
  not test questions, nDCG@10 with 384 and 256 numbers: CortexBench dev 0.685 and 0.686, SciFact 0.763 and 0.748, NFCorpus
  0.335 and 0.334, FiQA 0.411 and 0.412. Stage A now gives a model that can be scored by itself.
- **Copying alone does not work.** Granite gives even unrelated texts a similarity of about 0.69, so a model that learns only
  the direction all texts share already looks like a good copy. In a laptop trial with 4,200 rows, one pass and shorter
  texts, plain copying got stuck there. Vectors alone reached 0.041 on CortexBench dev, against 0.560 when the model also had
  to rank passages like Granite. Stage A therefore does both. The trial says nothing about the final quality.
- **Data:** the same files as for the second teacher training. Stage A uses all 316,333 rows. Stage B uses at most 40,000 each
  from forum, HotpotQA and SQuAD, and the notes three times.
- **Choosing:** three models with three keyword weights each, by the rule in `configs/embed_choice.yaml`, written before
  training. It uses keywords and vectors together, like the app. Only the chosen one is scored on the test sets, as their
  first use for CortexEmbed.
- **Time:** the notebook has a limit of 180 minutes.

### CortexEmbed, first result

All three trainings ran to the end in 52 minutes together. **None passed the choosing rule, so nothing was scored on the test
sets.** Every version lost more than 1 point against keywords alone on NFCorpus and SciFact. nDCG@10 on the choosing sets:

| System | CortexBench dev | FiQA | NFCorpus | SciFact |
|---|---:|---:|---:|---:|
| Keywords alone | 0.728 | 0.268 | 0.291 | 0.701 |
| Stock Granite, vectors alone | 0.685 | 0.411 | 0.335 | 0.763 |
| Stage A, vectors alone | 0.584 | 0.089 | 0.054 | 0.323 |
| Stages A and B, vectors alone | 0.668 | 0.124 | 0.128 | 0.472 |
| Stage B only, vectors alone | 0.686 | 0.159 | 0.130 | 0.479 |
| Stage B only, with keywords, equal weight | 0.723 | 0.263 | 0.242 | 0.619 |

- **Stage A was not worth its time.** Stage B alone was as good or better on every set, without a test of the difference.
- **Not a scoring error.** Our scoring code and the training library give the same vectors.
- **The model falls behind on its own training texts too.** Among 2,330 passages it puts the right one first for 76% of the
  SQuAD and 60% of the forum questions (Granite: 91% and 90%). It is ahead only on our notes (52% against 37%). So more
  varied text alone would not be enough. Whether it needs more training or is too small is not known.
- **The gate can be reached.** Stock Granite with keywords beats keywords alone on CortexBench test by 0.021 (interval 0.005 to
  0.037) and on all three public sets.
- Reports: `reports/retrieval/embed/`.

### CortexEmbed from a part of Granite

Ettin-17M was never trained for search. Granite was, so the second attempt keeps some of its 12 layers and trains them to
behave like the whole model.

**Sizes,** measured with `llama-quantize` on 2026-12-27. The last column adds Ettin-32M for answers, all in 4 bits (19.7 MB):

| Search model | 8-bit, 4-bit word table | All 4-bit | Core, all 4-bit |
|---|---:|---:|---:|
| Ettin-17M | 13.2 MB | 11.2 MB | 30.9 MB |
| Granite, 4 layers | 22.7 MB | 18.0 MB | **37.7 MB** |
| Granite, 6 layers | 27.7 MB | 20.6 MB | **40.4 MB** |

- **Both models have to be stored in 4 bits.** For the whole Granite this cost nothing on CortexBench dev (+0.002, interval
  -0.021 to +0.024) and 0.006 on NFCorpus (-0.012 to 0.000), measured in llama.cpp. For the answer model it is not measured.
- **With 6 layers Core is 0.4 MB too large.** The word table would have to be trimmed too. The limit stays at 40 MB.
- **Which layers:** every third layer of Granite reads the whole text, the others only nearby words, and llama.cpp expects
  that rhythm. Of the combinations that keep it, those closest to whole Granite on 300 training questions were taken: 0, 1, 2,
  9 and 0, 1, 2, 3, 10, 11. Without any training they put the right passage first for 76% and 81% (whole Granite: 92%).
- **Training:** copy Granite's vectors, now with all 384 numbers, and sort passages like Granite. There is no contrastive
  part, because training on our questions made the teacher lose general topics. Same data as before.
- **Laptop trial,** 1,920 rows, 60 small steps and shorter texts, vectors alone. NFCorpus: 6 layers from 0.206 to 0.235, 4
  layers from 0.196 to 0.208. CortexBench dev: 6 layers from 0.605 to 0.626, 4 layers from 0.587 down to 0.562. On NFCorpus
  both are already ahead of the fully trained Ettin-17M (0.130 at best), on CortexBench dev still behind it (0.686).
- **Choosing:** `configs/embed_short_choice.yaml`, written before training. The 4-layer model wins if it is within 2 points.

### CortexEmbed from a part of Granite, result

Both trainings finished. **Again no version passed the choosing rule, so nothing was scored on the test sets.** The 6-layer model
fails on SciFact only. nDCG@10 on the choosing sets, "with" means with keywords at equal weight:

| System | CortexBench dev | FiQA | NFCorpus | SciFact |
|---|---:|---:|---:|---:|
| Keywords alone | 0.728 | 0.268 | 0.291 | 0.701 |
| Best Ettin-17M, with | 0.723 | 0.263 | 0.242 | 0.619 |
| Granite 4 layers, with | 0.693 | 0.296 | 0.298 | 0.665 |
| **Granite 6 layers, with** | 0.721 | 0.309 | 0.317 | 0.685 (-0.016, interval -0.034 to +0.001) |
| Whole Granite, with | 0.723 | not measured | 0.343 | 0.761 |

- **The 6-layer model is good where it was trained.** Closeness of its vectors to Granite's (1 is the same, after removing
  what all texts share, 150 texts per group): 0.80 to 0.87 on trained passages, 0.70 on SciFact, 0.69 on NFCorpus, 0.75 on
  FiQA. The training data has little science or medicine.
- **More weight for the keywords is not the answer.** With weight 2 the loss on SciFact would be 0.009, just inside the limit.
  This was tried after the result was known, so it is not used. It would only hide the model's weakness behind keywords.
- The notebook was interrupted and continued. Both reports were written again after that, so the loss curves and the real
  training times are missing. The models themselves are complete (1,235 of 1,235 steps).
- Reports: `reports/retrieval/embed-short/`.

### CortexEmbed with texts from many fields

- **New texts:** 187,195 examples with 334,390 passages from openly licensed PubMed papers, Wikipedia articles and arXiv abstracts. Learning to copy
  Granite needs no questions. Each example is a title or a sentence, and two passages of 40 to 200 words.
- **Leakage:** everything that shares many word runs with a test set was removed. SciFact and NFCorpus consist of scientific
  abstracts, so this matters here. Counts are in `reports/data/open_texts.json`.
- **Not independent of the choosing sets.** Science and medicine were added because the last model was weak on SciFact and
  NFCorpus. That is what choosing sets are for, but it makes the test sets of the same name a little less strict too. FiQA got
  nothing of its own.
- **Joined** with a part of the earlier data: 299,414 rows in all, 112,219 of them from before (`reports/data/wide.json`).
- **Training** goes on from the 6-layer model of the second attempt, with the same loss. One pass, limit 180 minutes for the
  whole notebook. The 3 planned GPU hours for CortexEmbed are used up, so this comes from the 2 hours for repeats.
- **Choosing:** the same rule and the same keyword weights as before (`configs/embed_wide_choice.yaml`). If the model fails
  again, there is no fourth training without a new decision.

### CortexEmbed with texts from many fields, result

The training finished in 35 minutes. The model passed the choosing rule, with keywords at equal weight, and was scored on the
test sets, their first use for CortexEmbed. **It fails gate row 2:** it passes on all three public sets, but on CortexBench it
is no better than keywords alone.

| nDCG@10, with keywords | Keywords alone | CortexEmbed | Difference | 95% interval | Gate | Whole Granite |
|---|---:|---:|---:|---|---|---:|
| CortexBench test | 0.739 | 0.736 | -0.004 | -0.017 to +0.011 | **Fail** | 0.760 |
| SciFact | 0.687 | 0.722 | +0.034 | +0.009 to +0.059 | Pass | 0.745 |
| NFCorpus | 0.322 | 0.345 | +0.023 | +0.010 to +0.036 | Pass | 0.374 |
| FiQA | 0.250 | 0.297 | +0.047 | +0.031 to +0.063 | Pass | 0.374 |

- **The wider texts came with the gain they were meant to bring.** On the choosing sets, SciFact went from 0.685 to 0.705 with
  keywords. CortexBench dev did not move (0.721 and 0.723).
- **Where it loses on CortexBench test:** questions about a single fact (0.825 against 0.853 for keywords alone) and about
  earlier times (0.764 against 0.800). It gains on changed facts (0.717 against 0.657) and on several documents (0.495
  against 0.479). These differences by type were not tested.
- **The choosing rule let it through** because it only asks that a model is not clearly worse than keywords on the public
  sets. CortexBench dev already showed no gain (-0.005, interval -0.030 to +0.021), but whole Granite showed none there either
  and still passed the test. With 182 questions, dev cannot decide this.
- **No fourth training** without a new decision, as written above.
- Reports: `reports/retrieval/embed-wide/`.

### Whole Granite with fewer word pieces

Whole Granite passes gate row 2, but in 4 bits it makes Core 48.4 MB together with Ettin-32M. Both models use the same 50,280
word pieces, so one list of the 33,000 most common ones was kept for both. That gives **39.6 MB**. The rule in
`configs/trim_search.yaml` was written before any score: at most 1 point lost on every choosing set, vectors alone. **It
fails on three of the four sets.** nDCG@10, difference to PyTorch with the 95% interval:

| Choosing set | PyTorch | 4-bit, all pieces | 4-bit, 33,000 pieces | The same, with keywords |
|---|---:|---:|---:|---:|
| CortexBench dev | 0.685 | +0.008 (-0.015 to +0.029) | +0.003 (-0.020 to +0.026) | +0.009 (-0.011 to +0.032) |
| SciFact | 0.763 | -0.005 (-0.011 to +0.001) | **-0.013** (-0.021 to -0.004) | -0.006 (-0.011 to -0.000) |
| NFCorpus | 0.335 | -0.006 (-0.013 to -0.000) | **-0.014** (-0.021 to -0.007) | -0.007 (-0.013 to -0.000) |
| FiQA, 8,000 other documents | 0.586 | -0.004 (-0.012 to +0.004) | **-0.034** (-0.047 to -0.021) | **-0.012** (-0.021 to -0.003) |

- **4 bits are not the problem, the missing pieces are.** With all pieces, 4 bits stay within 1 point on every set.
- With keywords, as the app searches, the loss is smaller, but FiQA is still outside the limit.
- Text needs 1.9% more pieces, and code 6.0%. llama.cpp splits all 309 checked texts like the tokenizer file.
- No test question was used. Report: `reports/trim_search.json`.

### CortexAnswer training

- **Two sizes.** Whole Granite in 4 bits (28.6 MB) and Ettin-17M in 4 bits (11.2 MB) make a Core pack of **39.86 MB**, with all
  word pieces. With Ettin-32M it is 48.4 MB. So both are trained, and Ettin-17M ships if it passes the gate.
- **Data:** 205,468 rows, all from SQuAD 2.0 (`reports/data/answer.json`). 82,749 passages hold the answer, 40,857 only look as
  if they did, and 81,862 are passages about something else that search found for the question. In the app most passages are of
  that last kind. 22 of 442 articles are held out. 114 rows were found in a test set and removed. Our notes are not used.
- **"No answer"** is a mark on the first piece of the text instead of a third output. This is the usual way for SQuAD 2.0, and
  the app then needs only two numbers per piece.
- **The app's answer:** each of 4 passages gives its best span. The best one is shown, and a second, different one if it is
  almost as good, with the newer passage first. Both limits are chosen on CortexBench dev.
- **Gate row 3 is stricter than planned.** Showing an old and a new value together would count as correct. So the gain over
  SmolLM2 also has to hold when such answers count as wrong. Added before any training.
- **Same passages as SmolLM2:** they were built again on the laptop. The hash of all prompts is the one from the
  baseline run (`c61ce5a45918`).
- The rules are in `configs/train_answer.yaml`. The 4-bit loss is measured afterwards, in task 7.

### CortexAnswer, first result

All four trainings finished, 10 to 11 minutes each for Ettin-17M and 21 to 22 for Ettin-32M. Each size was scored once on
CortexBench test, 420 questions, against untrained SmolLM2-135M:

| | SmolLM2-135M | Ettin-17M | Ettin-32M |
|---|---:|---:|---:|
| Correct | 45.5% | 58.1% | 65.5% |
| Gain | | +12.6 (+7.4 to +18.1) | +20.0 (+13.8 to +26.0) |
| Strictly correct | 45.0% | 46.9% | 53.3% |
| Strict gain | | **+1.9 (-3.6 to +7.6)** | +8.3 (+2.4 to +14.3) |
| Answers although there is none | 100% | 91.1% | 58.9% |
| F1 on SQuAD 2.0 validation | | 69.4 | 77.1 |
| **Gate row 3** | | **Fail** | **Pass** |

- **Ettin-17M would have passed the first version of the gate.** It fails the stricter part added before training: it often
  shows the old value next to the new one. Ettin-32M is better by 7.4 points (3.1 to 11.4), strictly by 6.4 (2.6 to 10.0).
- **Neither is ready for the app.** The limits chosen on dev are at the loose end of the allowed values: nearly always answer,
  nearly always show two. Refusing pays off for only 13% of the questions, so the rule gave it up. The gate did not notice,
  because SmolLM2 never refuses either. A limit on false answers was missing.
- **Likely reason, from the dev questions:** the models learned from Wikipedia only. On notes, right answers often score as "no
  answer". With limits that keep false answers at 4% (Ettin-17M, dev), 33% of the answerable questions are refused.
- **Two documents** are the weakest type (32% and 27%). Each passage is read alone, so "the town of the builder in charge" is
  not visible in the passage about the town.
- By rule 4 the size limit is now a decision for the user. Reports: `reports/answers/cortex-answer/`.

### CortexAnswer, second training

- **Filtered notes are added** (`cortex_ml/data/answer_notes.py`). Left out are questions about a single fact with a loose word as
  answer, questions that ask for advice, and all notes with odd dates. Of the 51 questions read by hand, the filter keeps 31 good
  and 4 bad ones (before: 41 and 10). The rule was made from the same 51, so the real share may be lower than 89%.
- **22,545 rows from notes,** 5,682 with the answer and 16,863 without, 12 of 125 collections held out. The planned value gives
  the place of the answer. A question about today also accepts a note with an older value, because one passage alone cannot
  show that it is outdated. Notes are shown three times per epoch.
- **The large model teaches the small one.** Ettin-32M is trained first. For Ettin-17M, half of the loss is then the distance to
  its marks. A small model without a teacher is trained for comparison. The small ones get 4 epochs instead of 2.
- **Showing only the newer of two answers** is a new option. Dev decides whether it is used.
- **Gate row 3 now limits false answers:** at most 35% on the test questions, and at most 25% on dev when the limits are chosen.
- **The test questions stay closed** unless the best small model is at least 5 points ahead of SmolLM2-135M on dev (42.9% correct,
  42.4% strictly). It would be their second use for the small size. The large one is scored only if the small one does not pass.
- The rules are in `configs/train_answer_notes.yaml`. Together with the first run this may go over the 2 GPU hours planned for
  CortexAnswer. The rest comes from the hours for repeats.

### CortexAnswer, result of the second training

Training took 29 minutes each for Ettin-32M and Ettin-17M alone, and 43 for Ettin-17M with the teacher. All three were good
enough on dev. The one with the teacher was chosen (68.1% strictly correct on dev, 67.1% without) and scored on CortexBench test:

| | SmolLM2-135M | Ettin-17M, first | Ettin-17M, with notes and teacher |
|---|---:|---:|---:|
| Correct | 45.5% | 58.1% | **71.4%** |
| Strictly correct | 45.0% | 46.9% | **71.4%** |
| Strict gain | | +1.9 (-3.6 to +7.6) | **+26.4 (+20.5 to +32.1)** |
| Answers although there is none | 100% | 91.1% | **7.1%** (4 of 56) |
| Refuses although there is an answer | 0% | 0.5% | 7.4% |
| F1 on SQuAD 2.0 validation | | 69.4 | 71.4 |
| **Gate row 3** | | Fail | **Pass** |

- **CortexAnswer is Ettin-17M, trained with notes and the teacher.** The laptop computed the same scores from the saved answers.
  By rule 5 the large model was not scored on test.
- **The gain cannot be split into its parts.** Notes, more epochs, the teacher and the new limits came together. The teacher's own
  part is not proven: on dev +1.0 strictly (-5.2 to +7.6). The interval includes zero.
- **It never shows both sides of a contradiction** (0 of 28 on test). The chosen setting shows only the newer answer. On dev, showing
  up to two is equally good strictly (68.1%), has more correct answers (74.8% against 68.1%) and finds 57% of the contradictions.
  The rule prefers the smaller margin when two settings are equal, so it took the other one. Two answers were not tested on the
  test questions with this model.
- **Weak spots on test:** questions about an earlier time, 52%. Showing only the newer value costs some of these too.
- **Not measured on real notes.** CortexBench is synthetic and made with the same method as the training notes, though with other
  topics and names. The test questions have now been used twice for this size.
- The files here are full PyTorch weights. The 4-bit loss and the speed on the phone come in task 7.
- Reports: `reports/answers/cortex-answer-notes/`.

### Core files

The app shows up to two answers (user's decision, 2026-12-27). This setting was compared on dev only. The rules were written
before each comparison: `configs/answer_file.yaml` and `configs/answer_file_shared.yaml`. Everything below is from dev (210
questions) and 2,000 questions of SQuAD 2.0 validation. No test question was used.

| CortexAnswer | Correct | Strictly correct | SQuAD F1 | False answers | Core with search | Result |
|---|---:|---:|---:|---:|---:|---|
| PyTorch | 74.8% | 68.1% | 72.2 | 10.7% | | |
| F16 in llama.cpp | 75.2% | 68.1% | 72.2 | 10.7% | 64.00 MB | Same as PyTorch, cosine at least 0.9999 |
| 8-bit, 4-bit word table | 74.3% | 67.1% | 71.8 | 10.7% | 41.81 MB | Passes, too big |
| 4-bit | 71.0% | 63.8% | 69.4 | 17.9% | 39.86 MB | **Fails,** up to 4.3 points lost |
| **6-bit, 4-bit word table, shared word list** | 77.1% | 69.0% | 72.1 | 10.7% | **39.26 MB** | **Pass, ships** |

- **The 6-bit file is not better than the full model.** Its higher numbers on dev are five questions. On SQuAD it is equal
  (-0.1 points, -0.9 to +0.8).
- **One word list for both models.** Both files held the same list, 1.77 MB. `cortex_ml/export/share_words.py` removes it from the
  answer model and stops if the lists differ. The app must turn text into tokens with the search model. On the emulator the
  file gives exactly the same vectors with and without its list, and asking it for tokens gives an error instead of a crash.
- **Consequence:** the two files belong together. A new search model with other word pieces needs a new answer model.
- `llama-server` cannot run the file without a list, so its twin with the list was scored. The weights are the same.
- **Speed on the 3 GB phone** (Moto G Play 2021, Firebase, 4 threads, untrained weights of the same size): the search model needs
  50 ms for a question and 586 ms for a passage of 320 tokens. The 6-bit answer model reads 300 tokens in 208 ms, the
  4-bit one in 114 ms. A question with 4 passages takes about 0.9 s in both models, without loading and database search.
- **The final files on a real phone** (Galaxy S24 FE, `configs/phone_core.yaml`, rule written before): in the app, 608 texts gave the
  same tokens as the original tokenizer. Search by vectors alone scores 0.687 against 0.685 in PyTorch (+0.002, -0.020 to
  +0.022). CortexAnswer has 77.1% correct and 68.6% strictly correct answers against 74.8% and 68.1%. All 12 engine tests pass.
  A question takes 10 ms, a passage of 300 tokens 33 ms, so about 0.14 s for a question with 4 passages.
- **Not checked yet:** the app does not build the answer model's input itself. Kotlin gets that code in Phase 3, with files that
  compare it with `cortex_ml/generation/spans.py`.
- **The 4-bit search model** passed on 2026-12-27, see [above](#whole-granite-with-fewer-word-pieces).

### Gate G2, final state

| Check | Result |
|---|---|
| Teacher | **Fail** in three trainings. Stock Granite was used as teacher |
| CortexEmbed | **Fail** in three trainings. Stock Granite with keywords passes the same check and ships |
| CortexAnswer | **Pass** in the second training, with only the newer answer shown |
| Reranker | Skipped |
| Smaller files | **Pass** on the choosing sets, on the laptop and on the S24 FE |
| Size | **Pass,** 39.26 MB |
| Same results on the phone | **Pass** at F16 for the stock models on the S24 FE (Phase 0). CortexAnswer at F16 matches in llama.cpp on the laptop. Its shipped 6-bit file was checked on the phone by its answers |
| Published | Open, needs an approval and a license for the weights |

**You run** the notebooks for tasks 2 to 6 and bring back the results. **You also read** the samples in tasks 2 and 3.

## Risks

| Risk | Response |
|---|---|
| Ettin-17M stays far behind the teacher | Try Ettin-32M as one shared model for search and answers. That is Experiment C, moved forward |
| Better on our notes, worse on public sets | Lower the share of synthetic data |
| Synthetic notes look too much like CortexBench, since the method is the same | New topics, names and layouts, and public sets always shown next to it |
| FP16 gives NaN | The run stops at once. Lower the learning rate, then try FP32 |
