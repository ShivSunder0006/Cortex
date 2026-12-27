# CortexAnswer on CortexBench test

420 questions, the same passages for every model. Percentages, brackets are 95% intervals.

| Model | Correct | Strictly correct | Gain | Strict gain | False answers | False refusals | Words |
|---|---:|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 45.5 [41.4, 49.8] | 45.0 [41.0, 49.0] |  |  | 100.0 | 0.0 | 24.2 |
| answer-17m | 58.1 [55.5, 61.0] | 46.9 [43.8, 50.0] | 12.6 [7.4, 18.1] | 1.9 [-3.6, 7.6] | 91.1 | 0.5 | 4.2 |
| answer-32m | 65.5 [61.4, 69.5] | 53.3 [49.8, 57.1] | 20.0 [13.8, 26.0] | 8.3 [2.4, 14.3] | 58.9 | 2.2 | 3.8 |

| Correct by type | contradiction | multi | single | temporal | unanswerable | updated |
|---|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 14.3 | 89.3 | 60.7 | 16.1 | 0.0 | 32.1 |
| answer-17m | 92.9 | 32.1 | 85.0 | 32.1 | 8.9 | 87.5 |
| answer-32m | 89.3 | 27.4 | 87.9 | 55.4 | 41.1 | 89.3 |
