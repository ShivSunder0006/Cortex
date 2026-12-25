# Answer baselines on CortexBench, prompt version 1

Replaced: some models copied the prompt's example as their answer, see [prompt-v2.md](prompt-v2.md).

420 questions, 4 sources each. The sources always include the answer if there is one, so this measures the generator and not the search. Brackets are 95% intervals. All values are percentages. Lower is better for the columns marked with *.

| Model | File | Correct | False answer* | False refusal* | Citation precision | Citation recall | Wrong time* |
|---|---:|---:|---:|---:|---:|---:|---:|
| smollm2-135m | 105 MB | 46.2 [41.7, 50.5] | 100.0 | 0.0 | 0.5 | 0.8 | 26.2 |
| smollm2-135m, trimmed | 104 MB | 46.0 [41.4, 50.5] | 100.0 | 0.0 | 0.5 | 0.8 | 26.2 |
| smollm2-135m, 4-bit table | 91 MB | 45.2 [41.2, 49.3] | 100.0 | 0.0 | 2.0 | 2.6 | 22.6 |
| granite-350m | 228 MB | 41.0 [36.9, 45.0] | 100.0 | 0.0 | 0.8 | 0.7 | 36.9 |
| granite-350m, trimmed | 203 MB | 37.4 [33.6, 41.2] | 100.0 | 0.5 | 2.2 | 1.5 | 38.1 |
| granite-350m, 4-bit table | 184 MB | 37.1 [33.3, 41.0] | 100.0 | 2.2 | 0.5 | 0.4 | 26.2 |
| qwen3-0.6b | 382 MB | 63.6 [60.2, 66.9] | 51.8 | 0.8 | 38.0 | 33.9 | 38.1 |
| qwen3-0.6b, trimmed | 311 MB | 62.9 [59.0, 66.4] | 51.8 | 1.1 | 35.5 | 31.5 | 41.7 |
| qwen3-0.6b, 4-bit table | 292 MB | 62.9 [59.5, 66.2] | 60.7 | 0.8 | 32.1 | 26.2 | 42.9 |
| qwen3.5-0.8b | 507 MB | 47.6 [43.6, 51.7] | 92.9 | 0.0 | 69.0 | 56.5 | 34.5 |
| qwen3.5-0.8b, trimmed | 354 MB | 45.7 [41.7, 49.8] | 92.9 | 0.0 | 70.2 | 57.4 | 40.5 |
| qwen3.5-0.8b, 4-bit table | 334 MB | 48.8 [45.5, 52.4] | 87.5 | 0.0 | 67.3 | 54.0 | 38.1 |

Correct answers by type of question:

| Model | contradiction | multi | single | temporal | unanswerable | updated |
|---|---:|---:|---:|---:|---:|---:|
| smollm2-135m | 14.3 | 85.7 | 64.3 | 16.1 | 0.0 | 33.9 |
| smollm2-135m, trimmed | 14.3 | 85.7 | 65.0 | 14.3 | 0.0 | 32.1 |
| smollm2-135m, 4-bit table | 10.7 | 78.6 | 61.4 | 25.0 | 0.0 | 37.5 |
| granite-350m | 0.0 | 59.5 | 65.7 | 16.1 | 0.0 | 37.5 |
| granite-350m, trimmed | 0.0 | 53.6 | 64.3 | 10.7 | 0.0 | 28.6 |
| granite-350m, 4-bit table | 0.0 | 51.2 | 61.4 | 12.5 | 0.0 | 35.7 |
| qwen3-0.6b | 3.6 | 86.9 | 85.7 | 26.8 | 48.2 | 55.4 |
| qwen3-0.6b, trimmed | 7.1 | 88.1 | 83.6 | 25.0 | 48.2 | 53.6 |
| qwen3-0.6b, 4-bit table | 7.1 | 86.9 | 87.1 | 28.6 | 39.3 | 51.8 |
| qwen3.5-0.8b | 10.7 | 70.2 | 75.0 | 14.3 | 7.1 | 37.5 |
| qwen3.5-0.8b, trimmed | 3.6 | 64.3 | 75.0 | 14.3 | 7.1 | 35.7 |
| qwen3.5-0.8b, 4-bit table | 0.0 | 77.4 | 72.9 | 14.3 | 12.5 | 41.1 |

Effect of the smaller files, in points of correct answers against the original:

| Model | Change | Same answer text | Within 1 point |
|---|---:|---:|---|
| smollm2-135m, trimmed | -0.2 [-1.0, +0.5] | 87% | yes |
| smollm2-135m, 4-bit table | -1.0 [-4.3, +2.4] | 16% | yes |
| granite-350m, trimmed | -3.6 [-6.2, -1.2] | 62% | no |
| granite-350m, 4-bit table | -3.8 [-7.4, -0.2] | 45% | no |
| qwen3-0.6b, trimmed | -0.7 [-2.9, +1.4] | 60% | yes |
| qwen3-0.6b, 4-bit table | -0.7 [-2.4, +1.2] | 44% | yes |
| qwen3.5-0.8b, trimmed | -1.9 [-4.5, +0.7] | 65% | no |
| qwen3.5-0.8b, 4-bit table | +1.2 [-2.9, +5.5] | 41% | yes |
