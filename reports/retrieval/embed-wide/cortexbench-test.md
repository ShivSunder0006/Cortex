# Search baselines: cortexbench-test

533 documents, 364 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.760 [0.738, 0.782] | 0.861 | 0.907 | 0.761 | 0.695 | +0.021 [+0.005, +0.037] | +0.038 [+0.021, +0.056] |
| bm25 | 0.739 [0.718, 0.761] | 0.849 | 0.900 | 0.733 | 0.667 |  |  |
| cortex-embed + bm25 | 0.736 [0.711, 0.760] | 0.853 | 0.901 | 0.730 | 0.663 | -0.004 [-0.017, +0.011] | +0.043 [+0.025, +0.060] |
| granite-embedding-small | 0.722 [0.695, 0.749] | 0.860 | 0.918 | 0.697 | 0.642 | -0.017 [-0.044, +0.010] |  |
| cortex-embed | 0.693 [0.669, 0.716] | 0.820 | 0.897 | 0.661 | 0.612 | -0.046 [-0.069, -0.023] |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.994 | 0.479 | 0.853 | 0.800 | 0.657 |
| cortex-embed | 0.938 | 0.423 | 0.757 | 0.728 | 0.780 |
| cortex-embed + bm25 | 0.991 | 0.495 | 0.825 | 0.764 | 0.717 |
| granite-embedding-small | 0.952 | 0.468 | 0.811 | 0.716 | 0.775 |
| granite-embedding-small + bm25 | 0.989 | 0.509 | 0.876 | 0.766 | 0.730 |
