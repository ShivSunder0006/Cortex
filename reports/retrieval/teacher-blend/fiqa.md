# Search baselines: fiqa

57,638 documents, 648 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small | 0.405 [0.378, 0.434] | 0.397 | 0.470 | 0.485 | 0.347 |  |  |
| teacher-blend-75 | 0.382 [0.355, 0.410] | 0.362 | 0.455 | 0.455 | 0.322 | -0.023 [-0.034, -0.013] |  |
| granite-embedding-small + bm25 | 0.374 [0.347, 0.402] | 0.363 | 0.446 | 0.450 | 0.316 | -0.031 [-0.048, -0.014] | -0.031 [-0.048, -0.014] |
| teacher-blend-75 + bm25 | 0.367 [0.340, 0.394] | 0.357 | 0.444 | 0.436 | 0.306 | -0.039 [-0.056, -0.021] | -0.015 [-0.033, +0.003] |
| bm25 | 0.250 [0.226, 0.275] | 0.248 | 0.312 | 0.304 | 0.205 | -0.155 [-0.180, -0.132] |  |
