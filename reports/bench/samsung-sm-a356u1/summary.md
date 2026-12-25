# Benchmark: samsung-sm-a356u1

Median of 3 runs per case. Raw data is in this folder.
Peak RSS includes model pages mapped from disk. Unreclaimable is private memory that Android
cannot take back.

| Model | Case | Threads | File MB | Load s | Prompt tok/s | Answer tok/s | Peak RSS MB | Unreclaimable MB | Heat |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| granite-350m | ctx2048-kvq8 | 4 | 228 | 0.49 | 309.8 | 37.0 | 660 | 349 | 1→1 |
| granite-350m | ctx2048-norepack | 4 | 228 | 0.24 | 120.7 | 34.6 | 471 | 158 | 0→0 |
| granite-350m | ctx2048 | 4 | 228 | 0.49 | 346.4 | 37.6 | 684 | 374 | 0→0 |
| granite-350m | ctx512 | 4 | 228 | 1.05 | 416.4 | 46.0 | 636 | 320 | 0→0 |
| qwen3-0.6b | ctx2048-kvq8 | 4 | 382 | 0.76 | 171.2 | 24.2 | 1051 | 597 | 1→1 |
| qwen3-0.6b | ctx2048-norepack | 4 | 382 | 0.40 | 68.1 | 21.1 | 802 | 345 | 0→1 |
| qwen3-0.6b | ctx2048 | 4 | 382 | 0.77 | 180.7 | 22.1 | 1153 | 699 | 0→0 |
| qwen3-0.6b | ctx512 | 4 | 382 | 1.46 | 224.9 | 26.2 | 978 | 521 | 0→0 |
| qwen3.5-0.8b | ctx2048-kvq8 | 4 | 507 | 1.18 | 147.4 | 21.8 | 1231 | 660 | 1→1 |
| qwen3.5-0.8b | ctx2048-norepack | 4 | 507 | 0.56 | 60.3 | 20.6 | 793 | 222 | 1→1 |
| qwen3.5-0.8b | ctx2048 | 4 | 507 | 1.16 | 160.5 | 21.1 | 1239 | 669 | 0→0 |
| qwen3.5-0.8b | ctx512 | 4 | 507 | 2.11 | 163.8 | 20.8 | 1220 | 651 | 0→0 |
| smollm2-135m | ctx2048-kvq8 | 4 | 105 | 0.22 | 255.3 | 59.7 | 353 | 156 | 1→1 |
| smollm2-135m | ctx2048-norepack | 4 | 105 | 0.18 | 228.7 | 64.7 | 325 | 130 | 0→0 |
| smollm2-135m | ctx2048 | 4 | 105 | 0.21 | 266.6 | 65.0 | 373 | 177 | 0→0 |
| smollm2-135m | ctx512 | 4 | 105 | 0.57 | 233.2 | 34.4 | 357 | 133 | 0→0 |
