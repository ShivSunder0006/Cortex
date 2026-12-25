# Search baselines: cortexbench-test

533 documents, 364 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| bge-small + bm25 | 0.764 [0.744, 0.785] | 0.872 | 0.909 | 0.765 | 0.695 | +0.024 [+0.006, +0.045] | +0.015 [-0.003, +0.033] |
| granite-embedding-small + bm25 | 0.760 [0.738, 0.782] | 0.861 | 0.907 | 0.761 | 0.695 | +0.021 [+0.005, +0.037] | +0.038 [+0.021, +0.056] |
| minilm-l6 + bm25 | 0.752 [0.734, 0.769] | 0.861 | 0.900 | 0.747 | 0.686 | +0.013 [-0.004, +0.030] | +0.070 [+0.045, +0.096] |
| bge-small | 0.748 [0.728, 0.771] | 0.875 | 0.909 | 0.737 | 0.678 | +0.009 [-0.017, +0.037] |  |
| bm25 | 0.739 [0.718, 0.761] | 0.849 | 0.900 | 0.733 | 0.667 |  |  |
| granite-embedding-small | 0.722 [0.695, 0.749] | 0.860 | 0.918 | 0.697 | 0.642 | -0.017 [-0.044, +0.010] |  |
| minilm-l6 | 0.682 [0.656, 0.709] | 0.857 | 0.893 | 0.645 | 0.599 | -0.057 [-0.089, -0.024] |  |
| ettin-encoder-17m + bm25 | 0.303 [0.272, 0.336] | 0.301 | 0.570 | 0.250 | 0.234 | -0.436 [-0.477, -0.396] | +0.271 [+0.242, +0.303] |
| ettin-encoder-17m | 0.031 [0.016, 0.049] | 0.030 | 0.070 | 0.023 | 0.027 | -0.708 [-0.737, -0.677] |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.994 | 0.479 | 0.853 | 0.800 | 0.657 |
| granite-embedding-small | 0.952 | 0.468 | 0.811 | 0.716 | 0.775 |
| granite-embedding-small + bm25 | 0.989 | 0.509 | 0.876 | 0.766 | 0.730 |
| bge-small | 0.968 | 0.475 | 0.846 | 0.750 | 0.802 |
| bge-small + bm25 | 0.994 | 0.517 | 0.881 | 0.783 | 0.704 |
| minilm-l6 | 0.943 | 0.391 | 0.768 | 0.706 | 0.749 |
| minilm-l6 + bm25 | 0.994 | 0.464 | 0.875 | 0.778 | 0.732 |
| ettin-encoder-17m | 0.055 | 0.035 | 0.037 | 0.010 | 0.023 |
| ettin-encoder-17m + bm25 | 0.456 | 0.251 | 0.308 | 0.337 | 0.257 |
