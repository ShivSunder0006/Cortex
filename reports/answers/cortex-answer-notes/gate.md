# CortexAnswer, second training

Percentages, brackets are 95% intervals. Every model reads the same passages. Limits were chosen on the dev questions.

## CortexBench dev, 210 questions

| Model | Correct | Strictly correct | Gain | Strict gain | False answers | False refusals | Words |
|---|---:|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 42.9 [37.6, 47.6] | 42.4 [37.1, 47.6] |  |  | 100.0 | 0.0 | 23.7 |
| 17m-notes | 72.9 [68.6, 77.1] | 67.1 [62.9, 71.9] | 30.0 [22.4, 38.1] | 24.8 [17.1, 32.9] | 10.7 | 13.7 | 2.0 |
| 17m-taught | 68.1 [62.9, 73.8] | 68.1 [62.9, 73.8] | 25.2 [18.6, 32.9] | 25.7 [19.5, 33.3] | 10.7 | 11.0 | 1.6 |
| 32m-notes | 72.9 [68.1, 78.1] | 72.9 [68.1, 78.1] | 30.0 [23.8, 37.1] | 30.5 [24.8, 37.1] | 10.7 | 13.2 | 1.7 |

| Correct by type | contradiction | multi | single | temporal | unanswerable | updated |
|---|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 0.0 | 92.9 | 45.7 | 28.6 | 0.0 | 39.3 |
| 17m-notes | 85.7 | 61.9 | 74.3 | 82.1 | 89.3 | 53.6 |
| 17m-taught | 0.0 | 73.8 | 75.7 | 60.7 | 89.3 | 60.7 |
| 32m-notes | 0.0 | 83.3 | 84.3 | 53.6 | 89.3 | 67.9 |

## CortexBench test, 420 questions

| Model | Correct | Strictly correct | Gain | Strict gain | False answers | False refusals | Words |
|---|---:|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 45.5 [41.4, 49.8] | 45.0 [41.0, 49.0] |  |  | 100.0 | 0.0 | 24.2 |
| 17m-taught | 71.4 [66.9, 76.0] | 71.4 [66.9, 76.0] | 26.0 [20.0, 31.7] | 26.4 [20.5, 32.1] | 7.1 | 7.4 | 1.6 |

| Correct by type | contradiction | multi | single | temporal | unanswerable | updated |
|---|---:|---:|---:|---:|---:|---:|
| smollm2-135m, untrained | 14.3 | 89.3 | 60.7 | 16.1 | 0.0 | 32.1 |
| 17m-taught | 0.0 | 76.2 | 80.7 | 51.8 | 92.9 | 75.0 |

## Showing one answer or two, dev questions only

Computed on the laptop after the gate, with the trained `17m-taught` and the best limits for each case.

| Setting | Least, margin | Correct | Strictly correct | False answers | Contradiction | Temporal | Updated |
|---|---|---:|---:|---:|---:|---:|---:|
| Only the newer answer (tested, passed) | -7, 3 | 68.1 | 68.1 | 10.7 | 0.0 | 60.7 | 60.7 |
| Up to two answers (not tested) | -7, 4 | 74.8 | 68.1 | 10.7 | 57.1 | 75.0 | 60.7 |
