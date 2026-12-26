# Search baselines: nfcorpus

3,633 documents, 323 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.374 [0.339, 0.409] | 0.144 | 0.182 | 0.591 | 0.185 | +0.006 [-0.008, +0.019] | +0.006 [-0.008, +0.019] |
| teacher-blend-75 + bm25 | 0.370 [0.336, 0.406] | 0.143 | 0.181 | 0.576 | 0.184 | +0.002 [-0.011, +0.016] | +0.007 [-0.008, +0.020] |
| granite-embedding-small | 0.368 [0.333, 0.405] | 0.142 | 0.178 | 0.562 | 0.183 |  |  |
| teacher-blend-75 | 0.364 [0.330, 0.399] | 0.137 | 0.179 | 0.555 | 0.179 | -0.004 [-0.012, +0.004] |  |
| bm25 | 0.322 [0.288, 0.357] | 0.122 | 0.154 | 0.525 | 0.146 | -0.046 [-0.067, -0.025] |  |
