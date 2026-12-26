# Search baselines: fiqa

57,638 documents, 648 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small | 0.405 [0.378, 0.434] | 0.397 | 0.470 | 0.485 | 0.347 |  |  |
| teacher-wide-chosen | 0.386 [0.359, 0.414] | 0.372 | 0.454 | 0.464 | 0.328 | -0.019 [-0.031, -0.008] |  |
| teacher-wide-chosen + bm25 | 0.375 [0.349, 0.403] | 0.362 | 0.451 | 0.447 | 0.315 | -0.030 [-0.048, -0.012] | -0.011 [-0.029, +0.007] |
| granite-embedding-small + bm25 | 0.374 [0.347, 0.402] | 0.363 | 0.446 | 0.450 | 0.316 | -0.031 [-0.048, -0.014] | -0.031 [-0.048, -0.014] |
| bm25 | 0.250 [0.226, 0.275] | 0.248 | 0.312 | 0.304 | 0.205 | -0.155 [-0.180, -0.132] |  |
