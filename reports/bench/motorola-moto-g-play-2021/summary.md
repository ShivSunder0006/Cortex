# Benchmark: motorola-moto-g-play-2021

Median of 10 runs per case. Raw data is in this folder.
Peak RSS includes model pages mapped from disk. Unreclaimable is private memory that Android
cannot take back.

| Model | Case | Threads | File MB | Load s | Prompt tok/s | Answer tok/s | Peak RSS MB | Unreclaimable MB | Heat |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| granite-350m | ctx2048-kvq8 | 4 | 228 | 0.83 | 68.0 | 13.4 | 554 | 235 | 0→0 |
| granite-350m | ctx2048-norepack | 4 | 228 | 0.46 | 36.6 | 12.3 | 449 | 126 | 0→0 |
| granite-350m | ctx2048 | 4 | 228 | 0.75 | 69.1 | 13.3 | 581 | 260 | 0→0 |
| granite-350m | ctx512 | 4 | 228 | 1.70 | 79.9 | 20.4 | 537 | 217 | 0→0 |
| qwen3-0.6b | ctx2048-kvq8 | 4 | 382 | 1.80 | 37.8 | 7.3 | 899 | 441 | 0→0 |
| qwen3-0.6b | ctx2048-norepack | 4 | 382 | 2.21 | 21.0 | 6.2 | 773 | 312 | 0→0 |
| qwen3-0.6b | ctx2048 | 4 | 382 | 2.77 | 38.8 | 6.7 | 962 | 543 | 0→0 |
| qwen3-0.6b | ctx512 | 4 | 382 | 2.68 | 44.3 | 10.7 | 842 | 376 | 0→0 |
| qwen3.5-0.8b | ctx2048-kvq8 | 4 | 507 | 2.72 | 32.4 | 9.5 | 954 | 410 | 0→0 |
| qwen3.5-0.8b | ctx2048-norepack | 4 | 507 | 1.30 | 18.8 | 8.3 | 758 | 177 | 0→0 |
| qwen3.5-0.8b | ctx2048 | 4 | 507 | 3.64 | 32.9 | 9.2 | 987 | 418 | 0→0 |
| qwen3.5-0.8b | ctx512 | 4 | 507 | 3.63 | 33.5 | 10.2 | 976 | 400 | 0→0 |
| smollm2-135m | ctx2048-kvq8 | 4 | 105 | 0.37 | 71.1 | 22.8 | 320 | 112 | 0→0 |
| smollm2-135m | ctx2048-norepack | 4 | 105 | 0.27 | 71.8 | 24.7 | 310 | 101 | 0→0 |
| smollm2-135m | ctx2048 | 4 | 105 | 0.38 | 72.1 | 24.7 | 341 | 129 | 0→0 |
| smollm2-135m | ctx512 | 4 | 105 | 0.86 | 78.3 | 35.2 | 318 | 99 | 0→0 |

| Model | Tokens | Threads | File MB | Load ms | First ms | Then ms | Slowest ms | Peak RSS MB | Unreclaimable MB | Heat |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| answer-q4 | 384 | 2 | 11.2 | 210 | 271 | 266 | 269 | 178 | 55 | 0→0 |
| answer-q4 | 384 | 4 | 11.2 | 211 | 149 | 145 | 185 | 179 | 55 | 0→0 |
| answer-q4 | 300 | 2 | 11.2 | 355 | 216 | 210 | 213 | 177 | 54 | 0→0 |
| answer-q4 | 300 | 4 | 11.2 | 210 | 116 | 114 | 168 | 178 | 53 | 0→0 |
| answer-q6 | 384 | 2 | 12.4 | 207 | 487 | 481 | 488 | 179 | 54 | 0→0 |
| answer-q6 | 384 | 4 | 12.4 | 207 | 263 | 259 | 287 | 179 | 54 | 0→0 |
| answer-q6 | 300 | 2 | 12.4 | 261 | 386 | 381 | 383 | 187 | 54 | 0→0 |
| answer-q6 | 300 | 4 | 12.4 | 213 | 213 | 208 | 255 | 178 | 52 | 0→0 |
| search-q4 | 320 | 2 | 28.6 | 252 | 1156 | 1142 | 1157 | 222 | 73 | 0→0 |
| search-q4 | 320 | 4 | 28.6 | 238 | 596 | 586 | 588 | 211 | 71 | 0→0 |
| search-q4 | 24 | 2 | 28.6 | 352 | 82 | 81 | 84 | 213 | 65 | 0→0 |
| search-q4 | 24 | 4 | 28.6 | 261 | 61 | 50 | 76 | 215 | 66 | 0→0 |
