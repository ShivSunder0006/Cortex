# Search baselines: nfcorpus

3,633 documents, 323 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| teacher-wide-chosen + bm25 | 0.375 [0.340, 0.411] | 0.143 | 0.186 | 0.582 | 0.185 | +0.007 [-0.007, +0.020] | +0.013 [-0.001, +0.027] |
| granite-embedding-small + bm25 | 0.374 [0.339, 0.409] | 0.144 | 0.182 | 0.591 | 0.185 | +0.006 [-0.008, +0.019] | +0.006 [-0.008, +0.019] |
| granite-embedding-small | 0.368 [0.333, 0.405] | 0.142 | 0.178 | 0.562 | 0.183 |  |  |
| teacher-wide-chosen | 0.362 [0.328, 0.398] | 0.140 | 0.179 | 0.553 | 0.178 | -0.006 [-0.014, +0.002] |  |
| bm25 | 0.322 [0.288, 0.357] | 0.122 | 0.154 | 0.525 | 0.146 | -0.046 [-0.067, -0.025] |  |
