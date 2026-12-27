# CortexAnswer

Finds a short answer in a passage, or says that there is none. It does not write text: every answer is copied from the
passage. Made for the offline Android app [Cortex](../../README.md).

**Not published yet.** The weights are on no public server.

| | |
|---|---|
| Base model | [`jhu-clsp/ettin-encoder-17m`](https://huggingface.co/jhu-clsp/ettin-encoder-17m), commit `98760745`, MIT |
| Language | English |
| Phone file | 10.64 MB GGUF: 6-bit layers (Q6_K), 4-bit word table (Q4_K), no word list |
| SHA-256 | `8977ed43766bf1b782075f408831da45e4364f268c3aed42ea08d2368181ec3c` |
| Runs on | llama.cpp `b13709` |
| License of the weights | To be decided before publishing, see [Data](#data) |

## How to use it

1. Input: `[CLS] question [SEP] passage [SEP]`, at most 384 tokens, of them 64 for the question. The passage starts with
   `title (YYYY-MM-DD)` on a line of its own. Longer passages are read in parts that overlap by 128 tokens.
2. The model gives one vector per token. A separate layer (`span_head.safetensors`, 2 KB) turns each into two numbers: "the answer
   starts here" and "it ends here". The vectors must not be scaled to unit length.
3. The score of a span is its start plus its end number, minus those of `[CLS]`, which stands for "no answer". A span has at most
   30 tokens.
4. The app reads 4 passages. It shows the best span if it scores at least -7, and a second, different one if it is at most 4 worse,
   the newer passage first. Otherwise it says "Not found in your documents."

`cortex_ml/generation/spans.py` is the reference code.

**The phone file has no word list.** Use the one of [the search model](granite-search.md), which is identical. `llama-server` cannot run
such a file. The app can.

## Results

**CortexBench test,** 420 questions about synthetic personal notes. Full weights, only the newer answer shown. Brackets are 95%
intervals.

| | SmolLM2-135M, untrained | CortexAnswer |
|---|---:|---:|
| Correct | 45.5% [41.4, 49.8] | 71.4% [66.9, 76.0] |
| Strictly correct, no outdated value beside it | 45.0% [41.0, 49.0] | 71.4% [66.9, 76.0] |
| Answers although there is none | 100% | 7.1% (4 of 56) |
| Refuses although there is an answer | 0% | 7.4% |

| Correct by type | Single fact | Several documents | Changed fact | Earlier time | Contradiction | Unanswerable |
|---|---:|---:|---:|---:|---:|---:|
| CortexAnswer | 80.7% | 76.2% | 75.0% | 51.8% | 0.0% | 92.9% |

SmolLM2 is the only comparison on these questions, and it is not trained for this task. This was the second use of the test questions
for this model size. F1 on the whole SQuAD 2.0 validation set is 71.4.

**The phone file, up to two answers, as in the app.** CortexBench dev, 210 questions. The two limits were chosen on these same
questions, so the scores are a little too good.

| | Correct | Strictly correct | Answers although there is none |
|---|---:|---:|---:|
| Full weights, PyTorch | 74.8% | 68.1% | 10.7% |
| Phone file, Galaxy S24 FE | 77.1% | 68.6% | 10.7% |

**Speed,** 300 tokens on 4 threads: 208 ms on a Moto G Play 2021 (3 GB), 33 ms on a Galaxy S24 FE. The Moto ran untrained weights
of the same size.

## Limits

- **It can be wrong.** Always show the source next to the answer.
- **Only synthetic notes were tested.** CortexBench is made with the same method as the training notes, with other topics and
  names. Scores on real notes are not known.
- It reads each passage alone. It cannot connect facts from two passages, count or calculate.
- Questions about an earlier time are weak. With one answer shown, contradictions are never found. With two, the full
  weights found 8 of 14 on dev.
- English only. Not made for medical, legal or financial decisions.

## Data

| Source | Rows | License |
|---|---:|---|
| SQuAD 2.0 train, with other passages from SQuAD and HotpotQA train | 205,468 | CC-BY-SA-4.0 |
| Synthetic notes: a program invents the facts, `Qwen/Qwen3-14B-AWQ` writes the text | 20,563, shown three times per pass | Made for this project, writer is Apache-2.0 |

- SQuAD and HotpotQA consist of Wikipedia text. Credit goes to their authors and to the authors of Wikipedia.
- **License of the weights:** whether the ShareAlike condition reaches trained weights is legally unsettled. This is not legal advice.
- Texts that also occur in a test set were removed. Counts: `reports/data/answer.json`, `reports/data/answer_notes.json`.
- **Quality of the notes:** of the 35 filtered questions a person had read, 31 were good. The filter was made from the same
  questions, so the real share may be lower.

## Training

- 4 passes, learning rate 1e-4, batch 48, seed 13, 43 minutes on one Tesla T4. Half of the loss is the distance to the marks of an
  Ettin-32M trained on the same data. On dev this was not clearly better than training without it (+1.0 points strictly [-5.2, +7.6]).
- Rules, written before training: `configs/train_answer_notes.yaml`. Notebook: `kaggle/10_train_answer_notes.ipynb`, commit `a191392`.
- Failed before: the same model trained on SQuAD only. It answered 91% of the unanswerable questions.

Reports: `reports/answers/cortex-answer-notes/`, `reports/answers/answer_file_shared.json`, `reports/phone_core/`.
