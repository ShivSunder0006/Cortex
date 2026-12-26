# Search baselines: nfcorpus

3,633 documents, 323 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.374 [0.339, 0.409] | 0.144 | 0.182 | 0.591 | 0.185 | +0.006 [-0.008, +0.019] | +0.006 [-0.008, +0.019] |
| granite-embedding-small | 0.368 [0.333, 0.405] | 0.142 | 0.178 | 0.562 | 0.183 |  |  |
| teacher-notes4 + bm25 | 0.365 [0.331, 0.401] | 0.139 | 0.177 | 0.578 | 0.177 | -0.003 [-0.018, +0.013] | +0.023 [+0.009, +0.037] |
| teacher-notes4 | 0.342 [0.309, 0.377] | 0.133 | 0.163 | 0.538 | 0.160 | -0.026 [-0.039, -0.013] |  |
| bm25 | 0.322 [0.288, 0.357] | 0.122 | 0.154 | 0.525 | 0.146 | -0.046 [-0.067, -0.025] |  |
