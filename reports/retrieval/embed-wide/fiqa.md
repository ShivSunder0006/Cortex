# Search baselines: fiqa

57,638 documents, 648 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small | 0.405 [0.378, 0.434] | 0.397 | 0.470 | 0.485 | 0.347 | +0.155 [+0.132, +0.180] |  |
| granite-embedding-small + bm25 | 0.374 [0.347, 0.402] | 0.363 | 0.446 | 0.450 | 0.316 | +0.124 [+0.109, +0.140] | -0.031 [-0.048, -0.014] |
| cortex-embed + bm25 | 0.297 [0.272, 0.323] | 0.297 | 0.371 | 0.361 | 0.244 | +0.047 [+0.031, +0.063] | +0.043 [+0.028, +0.059] |
| cortex-embed | 0.254 [0.229, 0.279] | 0.249 | 0.322 | 0.308 | 0.206 | +0.004 [-0.019, +0.027] |  |
| bm25 | 0.250 [0.226, 0.275] | 0.248 | 0.312 | 0.304 | 0.205 |  |  |
