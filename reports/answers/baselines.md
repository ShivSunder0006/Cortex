# Answer baselines on CortexBench

420 questions, 4 sources each. The sources always include the answer if there is one, so this measures the generator and not the search. Brackets are 95% intervals. All values are percentages. Lower is better for the columns marked with *.

| Model | File | Correct | False answer* | False refusal* | Citation precision | Citation recall | Wrong time* |
|---|---:|---:|---:|---:|---:|---:|---:|
| smollm2-135m | 105 MB | 45.5 [41.4, 49.8] | 100.0 | 0.0 | 1.0 | 1.9 | 23.8 |
| smollm2-135m, trimmed | 104 MB | 44.0 [39.8, 48.3] | 100.0 | 0.0 | 0.9 | 1.6 | 25.0 |
| smollm2-135m, 4-bit table | 91 MB | 44.3 [40.0, 48.6] | 100.0 | 0.0 | 2.3 | 3.7 | 21.4 |
| granite-350m | 228 MB | 40.7 [37.6, 44.0] | 96.4 | 1.9 | 1.9 | 1.6 | 38.1 |
| granite-350m, trimmed | 203 MB | 34.5 [30.0, 38.8] | 94.6 | 4.1 | 3.1 | 3.0 | 35.7 |
| granite-350m, 4-bit table | 184 MB | 36.9 [32.6, 41.2] | 92.9 | 8.2 | 7.3 | 7.7 | 23.8 |
| qwen3-0.6b | 382 MB | 64.3 [61.2, 67.4] | 42.9 | 1.6 | 76.4 | 62.6 | 33.3 |
| qwen3-0.6b, trimmed | 311 MB | 64.0 [61.2, 66.9] | 41.1 | 2.7 | 76.1 | 62.5 | 36.9 |
| qwen3-0.6b, 4-bit table | 292 MB | 64.0 [61.0, 67.1] | 46.4 | 0.8 | 77.9 | 64.4 | 36.9 |
| qwen3.5-0.8b | 507 MB | 58.3 [55.0, 61.4] | 100.0 | 0.0 | 74.0 | 64.6 | 31.0 |
| qwen3.5-0.8b, trimmed | 354 MB | 60.2 [56.4, 64.0] | 100.0 | 0.0 | 73.0 | 64.6 | 32.1 |
| qwen3.5-0.8b, 4-bit table | 334 MB | 56.7 [52.6, 60.5] | 100.0 | 0.0 | 77.0 | 67.4 | 29.8 |

Correct answers by type of question:

| Model | contradiction | multi | single | temporal | unanswerable | updated |
|---|---:|---:|---:|---:|---:|---:|
| smollm2-135m | 14.3 | 89.3 | 60.7 | 16.1 | 0.0 | 32.1 |
| smollm2-135m, trimmed | 14.3 | 88.1 | 58.6 | 14.3 | 0.0 | 30.4 |
| smollm2-135m, 4-bit table | 21.4 | 75.0 | 58.6 | 17.9 | 0.0 | 44.6 |
| granite-350m | 0.0 | 52.4 | 66.4 | 17.9 | 3.6 | 39.3 |
| granite-350m, trimmed | 0.0 | 41.7 | 59.3 | 12.5 | 5.4 | 30.4 |
| granite-350m, 4-bit table | 0.0 | 46.4 | 60.7 | 16.1 | 7.1 | 32.1 |
| qwen3-0.6b | 0.0 | 83.3 | 83.6 | 30.4 | 57.1 | 60.7 |
| qwen3-0.6b, trimmed | 0.0 | 85.7 | 85.0 | 23.2 | 58.9 | 57.1 |
| qwen3-0.6b, 4-bit table | 0.0 | 83.3 | 85.7 | 30.4 | 53.6 | 57.1 |
| qwen3.5-0.8b | 17.9 | 85.7 | 87.1 | 30.4 | 0.0 | 51.8 |
| qwen3.5-0.8b, trimmed | 35.7 | 84.5 | 84.3 | 35.7 | 0.0 | 60.7 |
| qwen3.5-0.8b, 4-bit table | 17.9 | 83.3 | 80.7 | 32.1 | 0.0 | 57.1 |

Effect of the smaller files, in points of correct answers against the original:

| Model | Change | Same answer text | Within 1 point |
|---|---:|---:|---|
| smollm2-135m, trimmed | -1.4 [-2.4, -0.5] | 85% | no |
| smollm2-135m, 4-bit table | -1.2 [-5.0, +2.4] | 17% | no |
| granite-350m, trimmed | -6.2 [-9.5, -3.3] | 55% | no |
| granite-350m, 4-bit table | -3.8 [-6.7, -1.0] | 32% | no |
| qwen3-0.6b, trimmed | -0.2 [-1.7, +1.2] | 77% | yes |
| qwen3-0.6b, 4-bit table | -0.2 [-2.1, +1.7] | 58% | yes |
| qwen3.5-0.8b, trimmed | +1.9 [-0.2, +4.3] | 60% | yes |
| qwen3.5-0.8b, 4-bit table | -1.7 [-4.5, +1.2] | 30% | no |
