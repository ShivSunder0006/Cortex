# Search baselines: nfcorpus

3,633 documents, 323 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.374 [0.339, 0.409] | 0.144 | 0.182 | 0.591 | 0.185 | +0.051 [+0.038, +0.066] | +0.006 [-0.008, +0.019] |
| granite-embedding-small | 0.368 [0.333, 0.405] | 0.142 | 0.178 | 0.562 | 0.183 | +0.046 [+0.025, +0.067] |  |
| cortex-embed + bm25 | 0.345 [0.310, 0.380] | 0.132 | 0.168 | 0.549 | 0.165 | +0.023 [+0.010, +0.036] | +0.030 [+0.017, +0.043] |
| bm25 | 0.322 [0.288, 0.357] | 0.122 | 0.154 | 0.525 | 0.146 |  |  |
| cortex-embed | 0.315 [0.281, 0.349] | 0.118 | 0.150 | 0.506 | 0.142 | -0.007 [-0.027, +0.013] |  |
