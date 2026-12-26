# Search baselines: fiqa

57,638 documents, 648 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small | 0.405 [0.378, 0.434] | 0.397 | 0.470 | 0.485 | 0.347 |  |  |
| granite-embedding-small + bm25 | 0.374 [0.347, 0.402] | 0.363 | 0.446 | 0.450 | 0.316 | -0.031 [-0.048, -0.014] | -0.031 [-0.048, -0.014] |
| teacher-notes4 + bm25 | 0.355 [0.328, 0.382] | 0.336 | 0.427 | 0.429 | 0.297 | -0.050 [-0.069, -0.032] | +0.004 [-0.013, +0.022] |
| teacher-notes4 | 0.351 [0.324, 0.378] | 0.343 | 0.418 | 0.428 | 0.293 | -0.055 [-0.069, -0.040] |  |
| bm25 | 0.250 [0.226, 0.275] | 0.248 | 0.312 | 0.304 | 0.205 | -0.155 [-0.180, -0.132] |  |
