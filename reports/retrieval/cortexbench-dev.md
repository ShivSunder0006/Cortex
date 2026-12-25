# Search baselines: cortexbench-dev

217 documents, 182 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| bge-small + bm25 | 0.733 [0.696, 0.770] | 0.852 | 0.920 | 0.727 | 0.653 | +0.005 [-0.035, +0.043] | +0.020 [-0.009, +0.053] |
| minilm-l6 + bm25 | 0.733 [0.700, 0.766] | 0.841 | 0.920 | 0.725 | 0.654 | +0.005 [-0.037, +0.043] | +0.061 [+0.027, +0.094] |
| bm25 | 0.728 [0.692, 0.766] | 0.841 | 0.907 | 0.725 | 0.649 |  |  |
| granite-embedding-small + bm25 | 0.723 [0.684, 0.761] | 0.857 | 0.909 | 0.724 | 0.643 | -0.005 [-0.035, +0.025] | +0.038 [+0.003, +0.075] |
| bge-small | 0.713 [0.672, 0.755] | 0.860 | 0.929 | 0.687 | 0.626 | -0.015 [-0.080, +0.041] |  |
| granite-embedding-small | 0.685 [0.648, 0.722] | 0.835 | 0.909 | 0.662 | 0.594 | -0.043 [-0.101, +0.006] |  |
| minilm-l6 | 0.672 [0.638, 0.704] | 0.821 | 0.898 | 0.645 | 0.583 | -0.056 [-0.116, -0.001] |  |
| ettin-encoder-17m + bm25 | 0.279 [0.223, 0.327] | 0.349 | 0.514 | 0.228 | 0.219 | -0.449 [-0.496, -0.405] | +0.252 [+0.201, +0.297] |
| ettin-encoder-17m | 0.027 [0.012, 0.043] | 0.019 | 0.058 | 0.022 | 0.032 | -0.701 [-0.739, -0.662] |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.988 | 0.542 | 0.796 | 0.865 | 0.570 |
| granite-embedding-small | 0.943 | 0.522 | 0.742 | 0.668 | 0.678 |
| granite-embedding-small + bm25 | 0.984 | 0.569 | 0.793 | 0.765 | 0.606 |
| bge-small | 0.975 | 0.535 | 0.770 | 0.763 | 0.658 |
| bge-small + bm25 | 0.991 | 0.567 | 0.807 | 0.835 | 0.566 |
| minilm-l6 | 0.923 | 0.497 | 0.739 | 0.707 | 0.606 |
| minilm-l6 + bm25 | 0.955 | 0.555 | 0.818 | 0.836 | 0.573 |
| ettin-encoder-17m | 0.103 | 0.005 | 0.033 | 0.012 | 0.022 |
| ettin-encoder-17m + bm25 | 0.508 | 0.180 | 0.273 | 0.317 | 0.287 |
