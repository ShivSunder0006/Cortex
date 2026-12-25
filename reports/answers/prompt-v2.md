# Prompt version 2

Version 1 showed an example, "The meeting is on Friday [2]". Some models gave it as their answer. "Friday" appears in this many
of the 420 test answers: Granite-350M 41, Qwen3-0.6B 31, Qwen3.5-0.8B 13, SmolLM2-135M 5 (original files).

Three prompts on 60 questions of the **dev** split, 10 of each type, original files, 2026-12-25. Percent correct:

| Model | Version 1 | A: "such as [2]" | B: "[1] for the first source, ..." |
|---|---:|---:|---:|
| Granite-350M | 31.7 | 31.7 | 30.0 |
| SmolLM2-135M | 36.7 | 31.7 | 30.0 |
| Qwen3-0.6B | 45.0 | 48.3 | 38.3 |
| Qwen3.5-0.8B | 26.7 | 41.7 | 50.0 |
| Correct of 240 | 84 | **92** | 89 |
| Answers with "Friday" | 6 | 0 | 0 |

The rule was fixed before the results: the copying must stop, then the most correct answers over all models, and the
shorter text if tied. **A is version 2.** Its lead over B is within chance (+1.2 points [-3.3, +4.2]). Equal numbers per type make these
scores lower than on the full set, so only compare within this table.
