# Search baselines: cortexbench-test

533 documents, 364 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| teacher-wide-chosen + bm25 | 0.769 [0.747, 0.790] | 0.867 | 0.915 | 0.765 | 0.703 | +0.046 [+0.023, +0.069] | +0.025 [+0.008, +0.043] |
| granite-embedding-small + bm25 | 0.760 [0.738, 0.782] | 0.861 | 0.907 | 0.761 | 0.695 | +0.038 [+0.021, +0.056] | +0.038 [+0.021, +0.056] |
| teacher-wide-chosen | 0.743 [0.718, 0.766] | 0.852 | 0.922 | 0.719 | 0.671 | +0.021 [+0.005, +0.037] |  |
| bm25 | 0.739 [0.718, 0.761] | 0.849 | 0.900 | 0.733 | 0.667 | +0.017 [-0.010, +0.044] |  |
| granite-embedding-small | 0.722 [0.695, 0.749] | 0.860 | 0.918 | 0.697 | 0.642 |  |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.994 | 0.479 | 0.853 | 0.800 | 0.657 |
| granite-embedding-small | 0.952 | 0.468 | 0.811 | 0.716 | 0.775 |
| granite-embedding-small + bm25 | 0.989 | 0.509 | 0.876 | 0.766 | 0.730 |
| teacher-wide-chosen | 0.987 | 0.476 | 0.836 | 0.736 | 0.796 |
| teacher-wide-chosen + bm25 | 1.000 | 0.516 | 0.887 | 0.765 | 0.738 |
