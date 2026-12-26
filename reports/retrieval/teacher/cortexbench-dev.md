# Search baselines: cortexbench-dev

217 documents, 182 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| teacher-notes4 + bm25 | 0.753 [0.718, 0.787] | 0.885 | 0.931 | 0.747 | 0.675 | +0.068 [+0.027, +0.118] | +0.024 [-0.012, +0.066] |
| teacher-notes1 + bm25 | 0.751 [0.714, 0.787] | 0.879 | 0.926 | 0.742 | 0.676 | +0.066 [+0.026, +0.115] | +0.029 [-0.007, +0.067] |
| teacher-notes4 | 0.729 [0.703, 0.756] | 0.874 | 0.951 | 0.682 | 0.645 | +0.043 [+0.013, +0.071] |  |
| bm25 | 0.728 [0.692, 0.766] | 0.841 | 0.907 | 0.725 | 0.649 | +0.043 [-0.006, +0.101] |  |
| granite-embedding-small + bm25 | 0.723 [0.684, 0.761] | 0.857 | 0.909 | 0.724 | 0.643 | +0.038 [+0.003, +0.075] | +0.038 [+0.003, +0.075] |
| teacher-notes1 | 0.722 [0.690, 0.756] | 0.863 | 0.942 | 0.675 | 0.639 | +0.037 [+0.007, +0.064] |  |
| granite-embedding-small | 0.685 [0.648, 0.722] | 0.835 | 0.909 | 0.662 | 0.594 |  |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.988 | 0.542 | 0.796 | 0.865 | 0.570 |
| granite-embedding-small | 0.943 | 0.522 | 0.742 | 0.668 | 0.678 |
| granite-embedding-small + bm25 | 0.984 | 0.569 | 0.793 | 0.765 | 0.606 |
| teacher-notes1 | 0.980 | 0.530 | 0.762 | 0.737 | 0.767 |
| teacher-notes1 + bm25 | 0.991 | 0.567 | 0.811 | 0.821 | 0.684 |
| teacher-notes4 | 0.994 | 0.569 | 0.751 | 0.742 | 0.767 |
| teacher-notes4 + bm25 | 1.000 | 0.614 | 0.789 | 0.828 | 0.674 |
