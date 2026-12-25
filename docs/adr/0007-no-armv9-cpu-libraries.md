# 0007: Leave llama.cpp's armv9 CPU libraries out of the app

**Status:** accepted, 2026-12-25.

**Decision.** The app ships four CPU libraries, from `armv8.0` to `armv8.6`. The three `armv9` ones are left out of the
APK, so newer phones use `armv8.6`. `scripts/check_apk.py` fails if one comes back.

**Why.** ggml picks the library with the most CPU features, not the fastest one. A Galaxy S24 FE therefore got
`armv9.0` and read prompts slower than a cheaper Galaxy A35. Same phone, same files, only the library changed
(1,024 tokens read, 4 threads):

| Model | Reads tok/s, armv9.0 | Reads tok/s, armv8.6 | Writes tok/s, armv9.0 | Writes tok/s, armv8.6 |
|---|---:|---:|---:|---:|
| SmolLM2-135M | 147-158 | 294-327 | 70-72 | 77 |
| Granite-350M | 95-117 | 345-573 | 35-41 | 38-52 |
| Qwen3-0.6B | 46-48 | 250-315 | 22 | 29-32 |
| Qwen3.5-0.8B | 119-144 | 197-274 | 30-31 | 35-36 |
| Granite embedding, F16 | 536 ms per text | 289 ms per text | | |

Ranges are single runs. Granite-350M ran twice, the second time in reverse order, with the same outcome.

**Likely cause, not proven.** `ggml-cpu/simd-gemm.h`, a fast matrix routine, is switched off in builds that use SVE
instructions. Only the `armv9` libraries do.

**Consequences**
- The release APK is 1.24 MB smaller: 6.85 MB instead of 8.09 MB.
- Vectors still match PyTorch as before.
- Only one armv9 phone was tested. Phones with SME (`armv9.2`) might gain from their own library, and we give that up.
- **Look again** whenever the llama.cpp version changes: run the harness with `cpu` set to `android_armv8.6_1` and to
  an `armv9` library, from a build that includes both.
