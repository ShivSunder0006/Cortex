# Search baselines: scifact

5,183 documents, 300 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `granite-embedding-small`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against granite-embedding-small | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.745 [0.705, 0.784] | 0.801 | 0.883 | 0.711 | 0.701 | +0.002 [-0.020, +0.025] | +0.002 [-0.020, +0.025] |
| teacher-blend-75 + bm25 | 0.743 [0.703, 0.782] | 0.807 | 0.882 | 0.707 | 0.698 | +0.000 [-0.023, +0.024] | +0.002 [-0.021, +0.025] |
| granite-embedding-small | 0.743 [0.701, 0.783] | 0.810 | 0.870 | 0.708 | 0.703 |  |  |
| teacher-blend-75 | 0.741 [0.699, 0.781] | 0.809 | 0.873 | 0.704 | 0.701 | -0.002 [-0.014, +0.011] |  |
| bm25 | 0.687 [0.644, 0.730] | 0.744 | 0.825 | 0.651 | 0.644 | -0.056 [-0.088, -0.024] |  |
