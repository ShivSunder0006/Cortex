# Granite search file

The search model of the Core pack. **We did not train it.** It is IBM's
[`granite-embedding-small-english-r2`](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2), only converted to
llama.cpp's format and stored in 4 bits.

**Not published yet.**

| | |
|---|---|
| Source | commit `2ab6fa8e`, Apache-2.0, 47M parameters |
| Change | Converted to GGUF, all large tables in Q4_0 |
| Phone file | 28.62 MB, with the word list for both Core models |
| SHA-256 | `a1f478f9272c5fc64c9b67da5107963ef83e35c1f514e7b6f41d42b080d1334b` |
| Output | 384 numbers per text, from the first token, scaled to unit length. At most 512 tokens in the app |
| Runs on | llama.cpp `b13709` |

## Results

**With keywords, full weights, on test sets** (nDCG@10):

| | Keywords alone | With this model |
|---|---:|---:|
| CortexBench test, our own | 0.739 | 0.760 (+0.021 [+0.005, +0.037]) |
| SciFact | 0.687 | 0.745 |
| NFCorpus | 0.322 | 0.374 |
| FiQA | 0.250 | 0.374 |

**Loss from 4 bits, vectors alone.** Measured on choosing sets, not on the test sets above:

| | Full weights | 4 bits | Difference |
|---|---:|---:|---:|
| CortexBench dev | 0.685 | 0.693 | +0.008 [-0.015, +0.029] |
| SciFact, train questions | 0.763 | 0.758 | -0.005 [-0.011, +0.001] |
| NFCorpus, dev questions | 0.335 | 0.329 | -0.006 [-0.013, -0.000] |
| FiQA, dev questions, 9,238 documents | 0.586 | 0.582 | -0.004 [-0.012, +0.004] |

**On a Galaxy S24 FE** the app gave the same tokens as the original tokenizer for all 608 texts, and 0.687 on CortexBench dev against
0.685 for the full weights.

**Speed,** 4 threads: a question takes 50 ms and a passage of 320 tokens 586 ms on a Moto G Play 2021 (3 GB). On the S24 FE it is
10 ms and 92 ms.

## Limits

- English only. Use it together with keyword search: names and codes are found better that way.
- Training data: IBM's card names openly licensed sets and data of its own, and says that MS MARCO was left out because of its
  non-commercial license. We cannot check the part that is not public.
- [CortexAnswer](cortex-answer.md) depends on the word list in this file.

Why we use it instead of our own model: [decision 0010](../adr/0010-core-pack.md).
