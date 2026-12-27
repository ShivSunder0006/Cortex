# Search baselines: scifact

5,183 documents, 300 questions. Brackets are 95% intervals. The last two columns are paired differences in nDCG@10: to `bm25`, and for hybrid search to the same model without keywords.

| System | ndcg@10 | recall@5 | recall@10 | mrr@10 | map@100 | Against bm25 | Against vectors alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| granite-embedding-small + bm25 | 0.745 [0.705, 0.784] | 0.801 | 0.883 | 0.711 | 0.701 | +0.058 [+0.037, +0.078] | +0.002 [-0.020, +0.025] |
| granite-embedding-small | 0.743 [0.701, 0.783] | 0.810 | 0.870 | 0.708 | 0.703 | +0.056 [+0.024, +0.088] |  |
| cortex-embed + bm25 | 0.722 [0.681, 0.761] | 0.801 | 0.868 | 0.682 | 0.674 | +0.034 [+0.009, +0.059] | +0.061 [+0.037, +0.087] |
| bm25 | 0.687 [0.644, 0.730] | 0.744 | 0.825 | 0.651 | 0.644 |  |  |
| cortex-embed | 0.660 [0.615, 0.705] | 0.730 | 0.800 | 0.622 | 0.619 | -0.027 [-0.065, +0.011] |  |
