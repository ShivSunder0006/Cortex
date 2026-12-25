# 0008: Qwen3-0.6B for Standard, SmolLM2-135M for Lite

**Status:** accepted, 2026-12-25. Lite depends on the training in Phase 4.

**Decision.** Fine-tune and ship Qwen3-0.6B with the trimmed vocabulary as Standard, and SmolLM2-135M with its original
vocabulary as Lite. Qwen3.5-0.8B is the runner-up for Standard. Granite-4.0-350M is dropped.

**Why.** 420 CortexBench test questions, [prompt version 2](../../reports/answers/prompt-v2.md). Correct answers in percent,
and the change from trimming in points. A smaller file may lose at most 1 point.

| Model | Original | Trimmed | With 4-bit table | Files that pass and fit |
|---|---:|---:|---:|---|
| SmolLM2-135M | 45.5 | 44.0 (-1.4) | 44.3 (-1.2) | original, 105 MB |
| Granite-4.0-350M | 40.7 | 34.5 (-6.2) | 36.9 (-3.8) | none, the original is 228 MB and the limit is 185 MB |
| Qwen3-0.6B | 64.3 | 64.0 (-0.2) | 64.0 (-0.2) | trimmed, 311 MB, and 4-bit table, 292 MB |
| Qwen3.5-0.8B | 58.3 | 60.2 (+1.9) | 56.7 (-1.7) | none, the trimmed file is 354 MB and the limit is 340 MB |

**Standard is closer than the table shows.** Only the reply "Not found in your documents." counts as a refusal. Qwen3.5
never uses it, but says the same in other words for 42 of the 56 unanswerable questions. Qwen3 does so, in any words, for 35.
Trimmed Qwen3 against the two smaller Qwen3.5 files, in points, with 95% intervals:

| Qwen3 trimmed minus | As scored | Refusals in any words | Answerable questions only |
|---|---:|---:|---:|
| Qwen3.5, 4-bit table, 334 MB | +7.4 [+2.1, +12.4] | -2.1 [-7.4, +3.1] | -0.5 [-6.6, +5.5] |
| Qwen3.5, trimmed, 354 MB, too large | +3.8 [-0.7, +8.3] | -5.7 [-10.7, -0.7] | -4.7 [-10.7, +1.4] |

"Any words" is a word search added after seeing the results, so it is a check and not the main score. Qwen3 is chosen
because its files pass the rules set beforehand and are smaller, not because it clearly answers better.

**Lite is weak before training.** SmolLM2 made up an answer to all 56 unanswerable questions, and its citations are almost
never right (1%). It beats the original Granite by 4.8 points [+1.2, +8.3] and is less than half the size.

**Consequences**
- Lite does not ship unless Phase 4 teaches it to refuse and to cite. Without it, low-end phones still get the short
  extractive answers of the Core pack.
- If Qwen3 misses gate G4, Qwen3.5 is tried next. Its 4-bit table would then be made from 16-bit weights, which should cost less.
- Phase 4 tests Qwen3 with and without the 4-bit table. It saves 19 MB, and here it cost nothing measurable.
- All models are poor at contradictions and at questions about an earlier time (0 to 36% correct). Training data needs many of both.

Data: `reports/answers/baselines.json`, phone speeds in `reports/bench/`.
