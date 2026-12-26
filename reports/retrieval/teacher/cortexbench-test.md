# Search baselines: cortexbench-test

533 documents, 364 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| teacher-notes4 + bm25 | 0.784 [0.759, 0.807] | 0.867 | 0.911 | 0.786 | 0.726 | +0.062 [+0.035, +0.087] | +0.032 [+0.012, +0.051] |
| granite-embedding-small + bm25 | 0.760 [0.738, 0.782] | 0.861 | 0.907 | 0.761 | 0.695 | +0.038 [+0.021, +0.056] | +0.038 [+0.021, +0.056] |
| teacher-notes4 | 0.752 [0.725, 0.777] | 0.853 | 0.915 | 0.729 | 0.687 | +0.030 [+0.005, +0.055] |  |
| bm25 | 0.739 [0.718, 0.761] | 0.849 | 0.900 | 0.733 | 0.667 | +0.017 [-0.010, +0.044] |  |
| granite-embedding-small | 0.722 [0.695, 0.749] | 0.860 | 0.918 | 0.697 | 0.642 |  |  |

nDCG@10 by type of question:

| System | contradiction | multi | single | temporal | updated |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.994 | 0.479 | 0.853 | 0.800 | 0.657 |
| granite-embedding-small | 0.952 | 0.468 | 0.811 | 0.716 | 0.775 |
| granite-embedding-small + bm25 | 0.989 | 0.509 | 0.876 | 0.766 | 0.730 |
| teacher-notes4 | 0.991 | 0.470 | 0.837 | 0.796 | 0.800 |
| teacher-notes4 + bm25 | 1.000 | 0.508 | 0.905 | 0.828 | 0.744 |
