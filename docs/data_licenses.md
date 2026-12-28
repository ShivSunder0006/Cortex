# Data and model license ledger

Checked against each source on 2026-12-25. A dataset is added here **before** any code downloads it.
"Declared" is what the publisher states. It is not legal advice.

## Training data

| Dataset | Used for | Declared license | Source |
|---|---|---|---|
| Natural Questions | Search | CC-BY-SA-3.0 | `google-research-datasets/natural_questions` |
| SQuAD 2.0 | Answers, search | CC-BY-SA-4.0 | `rajpurkar/squad_v2` |
| HotpotQA (train split) | Search, answers | CC-BY-SA-4.0 | `hotpotqa/hotpot_qa` |
| Stack Exchange answers, 56 sites | Search, broad topics | CC-BY-SA-4.0 | `HuggingFaceH4/stack-exchange-preferences` |
| PubMed Central papers, open part | Search, plain texts | CC-BY-4.0, CC-BY-SA-4.0 or CC0, per paper | `common-pile/pubmed_filtered` |
| Wikipedia (English) | Search, plain texts | CC-BY-SA-4.0 | `common-pile/wikimedia_filtered` |
| arXiv abstracts | Search, plain texts | CC0-1.0 | `common-pile/arxiv_abstracts_filtered` |
| MuSiQue | Multi-step answers | CC-BY-4.0 | `StonyBrookNLP/musique` on GitHub |
| 2WikiMultihopQA | Multi-step answers | Apache-2.0 | `xanhho/2WikiMultihopQA` |
| FEVER | Search, contradiction | CC-BY-SA-3.0 and GPL-3.0 | `fever/fever` |
| Few-NERD | Entities | CC-BY-SA-4.0 | `DFKI-SLT/few-nerd` |
| DocRED | Relations | MIT | `thunlp/docred` |
| REBEL, SREDFM | Relations | CC-BY-SA-4.0 | `Babelscape/rebel-dataset`, `Babelscape/SREDFM` |
| MultiNLI | Contradiction | Mixed: CC-BY-3.0, CC-BY-SA-3.0, MIT, other | `nyu-mll/multi_nli` |
| WANLI | Contradiction | CC-BY-4.0 | `alisawuffles/WANLI` |
| VitaminC | Contradiction, changed facts | CC-BY-SA-3.0 | `tals/vitaminc` |
| DBpedia-14 | Document type | CC-BY-SA-3.0 | `fancyzhx/dbpedia_14` |
| BillSum | Summaries | CC0-1.0 | `FiscalNote/billsum` |

**Open question:** MultiNLI's "other" part and FEVER's GPL-3.0 part need a closer look before any phase uses
them. If either is unclear, that part is left out.

**Natural Questions:** the ready-made question and passage pairs on Hugging Face
(`sentence-transformers/natural-questions`) do not state a license, so they are not used. Google's original
release is 58 GB, so [Phase 2](plans/phase-2.md) starts without it.

**Stack Exchange:** the license asks for a link and the author's name. Both are kept for every text in
`data/forum/pairs.jsonl`, and a published model names the source. The sites `money` and `quant` are not used, because the
documents of the FiQA test set come from the personal finance site. Another copy, by `flax-sentence-embeddings`, declares a
non-commercial license and is not used.

**Common Pile:** PubMed, Wikipedia and arXiv texts come from this collection of openly licensed text. It names the license and
the address of every document. `configs/open_texts.yaml` accepts only the licenses above, and license and address of every
passage are kept in `data/open/credits.jsonl`. The collection warns that single documents can carry a wrong license.

**In use now** (`configs/training_pairs.yaml`, `configs/forum_pairs.yaml`, `configs/open_texts.yaml`): SQuAD 2.0 and HotpotQA,
train splits only, Stack Exchange, and the open part of PubMed Central, Wikipedia and arXiv abstracts. What was removed because it
also appears in a test set is counted in [reports/data/pairs.json](../reports/data/pairs.json)
and [forum_pairs.json](../reports/data/forum_pairs.json).

**In CortexAnswer** (`configs/answer_data.yaml`, `configs/answer_data_notes.yaml`): SQuAD 2.0 and HotpotQA, train splits only, and our
synthetic notes. The other sets above were used for search models that are not shipped, or are not used yet.

## Evaluation only, never trained on

| Dataset | Declared license |
|---|---|
| [MDPBench](https://huggingface.co/datasets/Delores-Lin/MDPBench), 24 pages for scanned PDFs, and 168 more photos to check page direction and speed | Apache-2.0 for the set. The pages come from books and magazines of others, so only file names and results are published |
| BEIR SciFact, NFCorpus, FiQA, HotpotQA (test) | CC-BY-SA-4.0 |
| SQuAD 2.0 validation: answer tests, and as "saved web pages" that make CortexBench harder to search | CC-BY-SA-4.0 |
| XQuAD (`google/xquad`), Hindi and English: how to search with Hindi questions | CC-BY-SA-4.0 |
| CortexBench, our own. Written by `Qwen/Qwen3-14B-AWQ` from facts a program invents, plus the SQuAD articles above | CC-BY-SA-4.0 |
| LongMemEval | MIT |
| LoCoMo (optional) | CC-BY-NC-4.0 |

## Only used to count word pieces

Vocabulary trimming counts which pieces occur in these texts. No text or model weight is taken from them.

| Source | License |
|---|---|
| SQuAD 2.0 train | CC-BY-SA-4.0 |
| llama.cpp source code and docs | MIT |
| Python standard library source code | PSF-2.0 |

## Rejected for training

| Dataset | Reason |
|---|---|
| MS MARCO, ANLI, DialogSum | Non-commercial |
| MultiNERD, WikiNEuRal | Non-commercial |
| TACRED, CoNLL-2003 | Restricted or paid access |
| AG News | License not stated |

## Models

| Model | Role | License |
|---|---|---|
| `ibm-granite/granite-embedding-small-english-r2` | Search model of the Core pack, not changed except for its size | Apache-2.0 |
| `jhu-clsp/ettin-encoder-17m`, `-32m` | 17m: base of CortexAnswer. 32m: its teacher, not shipped | MIT |
| `HuggingFaceTB/SmolLM2-135M-Instruct` | Lite candidate | Apache-2.0 |
| `ibm-granite/granite-4.0-350m` | Lite candidate | Apache-2.0 |
| `Qwen/Qwen3-0.6B`, `Qwen/Qwen3.5-0.8B` | Standard candidates | Apache-2.0 |
| `Qwen/Qwen3-14B-AWQ` | Writes CortexBench documents and synthetic training data | Apache-2.0 |
| `BAAI/bge-small-en-v1.5` | Comparison in the search baselines only | MIT |
| `sentence-transformers/all-MiniLM-L6-v2` | Comparison only. Trained on MS MARCO, which is non-commercial | Apache-2.0 |
