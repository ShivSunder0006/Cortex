# Phase 0: Foundations and feasibility

> **Model reminder:** Opus 5.6 at medium effort for most of this phase. Opus 5.6 at high effort for native crashes,
> encoder output that differs from PyTorch, and rewriting the performance targets. Sonnet 5.6 at medium effort for the
> device probe, running benchmarks, CI and the license ledger.
> Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: find out in week 1 whether the approach works on real phones, before training anything.
Gate G0 comes from the [roadmap](roadmap.md). A box is ticked only when the evidence exists.

## Gate G0

| Check | Status | Evidence |
|---|---|---|
| llama.cpp streams text in the app | S24 FE: **pass**. Cheap phone: generation runs, tests not run | `LlamaModelTest` (11 tests). All four stock generators also ran on a phone with 2.7 GB of usable RAM |
| llama.cpp runs the Granite and Ettin encoders in the app | S24 FE: **pass**. Cheap phone: not run | `LlamaModelTest`, `reports/parity/` |
| FTS5 and sqlite-vec work in one query | S24 FE: **pass**. Cheap phone: not run | `ChunkIndexTest` (7 tests) |
| All three run on a phone of each class | Partly | See [phones used](#phones-used). Encoders and search still have to run on the cheap phone |
| Encoder vectors match PyTorch (cosine 0.999 or better, 200 texts) | **Pass** on the S24 FE and the emulator | All three pass, lowest cosine 0.99999 on the S24 FE. A stricter per-token check fails on 1 of 2,867 tokens for Ettin-32M at F16, see [ADR 0002](../adr/0002-one-inference-engine.md) |
| Release APK is 20 MB or less | **Pass** | 8.09 MB unsigned, 2026-12-25: 6.09 MB native libraries, 1.86 MB code, 0.12 MB other (`scripts/check_apk.py`) |
| Every native library supports 16 KB pages | **Pass** | All 15 libraries in the release APK are aligned to 16 KB |
| Speed, load time and memory recorded per model and phone | Cheap and mid-range: **done**. S24 FE: being repeated | [Results](#results), raw data in `reports/bench/` |
| 10-minute two-GPU Kaggle run, and it resumes in a new session | First half **done** | Two T4s, 3,000 steps in 10 minutes, 5.1 steps/s, 2.6 GB per GPU (`reports/kaggle/smoke-1.json`). A second session still has to resume it |
| Performance targets rewritten from these numbers | Draft | [Targets](#performance-targets), final once the S24 FE is done and the generators are chosen |

The arm64 release build was also started on the emulator through ARM translation. Search and text generation work
after code shrinking.

## Phones used

| Phone | Usable RAM | Stands for | How |
|---|---:|---|---|
| moto g play (2021) | 2.7 GB | 3-4 GB class, its lower end | Firebase Test Lab |
| Galaxy A35 5G | 5.4 GB | 6-8 GB class | Firebase Test Lab |
| Galaxy S24 FE | 7.2 GB | 8 GB class | USB |

No phone above 8 GB was tested. The plan no longer has a model that needs one.

## Results

2,048 tokens of context, 1,024 read and 64 written, 4 threads, median of 3 runs. Every model ran in every case on
both Firebase phones, without a memory failure.

| Phone | Model | Reads tok/s | Writes tok/s | Load s | Unreclaimable MB | Same, repacking off | Reads tok/s, repacking off |
|---|---|---:|---:|---:|---:|---:|---:|
| moto g play | SmolLM2-135M | 72 | 24.7 | 0.38 | 129 | 101 | 72 |
| moto g play | Granite-350M | 69 | 13.3 | 0.75 | 260 | 126 | 37 |
| moto g play | Qwen3-0.6B | 39 | 6.7 | 2.77 | 543 | 312 | 21 |
| moto g play | Qwen3.5-0.8B | 33 | 9.2 | 3.64 | 418 | 177 | 19 |
| Galaxy A35 | SmolLM2-135M | 267 | 65.0 | 0.21 | 177 | 130 | 229 |
| Galaxy A35 | Granite-350M | 346 | 37.6 | 0.49 | 374 | 158 | 121 |
| Galaxy A35 | Qwen3-0.6B | 181 | 22.1 | 0.77 | 699 | 345 | 68 |
| Galaxy A35 | Qwen3.5-0.8B | 161 | 21.1 | 1.16 | 669 | 222 | 60 |

These are the stock models, before vocabulary trimming. They say nothing about answer quality.

What they show:

- **Lite works on a very cheap phone.** A 768-token prompt takes about 11 seconds to read there, so showing the
  source passages first stays necessary.
- **Standard runs on 2.7 GB but is not a sensible default there.** The same prompt takes 20 to 23 seconds, and Android
  closed background apps during that run. It stays opt-in from 6 GB.
- **Repacking is a choice per model, not only per phone.** Turning it off frees 28 to 447 MB. Reading then drops to
  between 35% and 57% of its speed for the Q4_0 models, but barely changes for SmolLM2, which is stored as Q4_K_M.
- **An 8-bit cache helps Qwen3 most.** It saves 102 MB on both phones, with no clear loss of speed.
- **Qwen3.5 needs less memory than Qwen3 on both phones**, despite its larger file. On the cheap phone it also writes
  faster (9.2 against 6.7 tok/s) and reads slower (33 against 39).

## Performance targets

Draft. They replace the preliminary speed and memory numbers in section 15 of `PROJECT_CONTEXT.md`. Each is set just
below what a stock model already reached, so a later change that makes things slower is noticed.

| Target | Cheap phone (3 GB), Lite | Mid-range phone (6 GB), Standard |
|---|---:|---:|
| Source passages visible | before the answer starts | before the answer starts |
| First word of the answer, 768-token prompt | 12 s or less | 5 s or less |
| Writing speed | 12 tok/s or more | 20 tok/s or more |
| Model load | 1 s or less | 1.5 s or less |
| Memory Android cannot reclaim, generator only | 270 MB or less | 700 MB or less |

## Still open

- **Why the S24 FE reads prompts slower than the A35**, a cheaper phone. First numbers for Granite-350M at 2,048 tokens
  are about 110 against 346 tok/s. It uses different CPU code (i8mm and SVE) and slows down within a measurement. Neither
  is confirmed as the cause. Its results stay out of the table until this is understood.
- **Thread count.** The first comparison ran on a phone that was already hot, so it is not valid. `--cool` now waits for
  the phone to cool before each case.
- Device tests and encoder check on the cheap phone.
- Second Kaggle session.

## Found while testing

- **An APK without CPU code.** The first successful build left out every `libggml-cpu-*.so`, so no model could
  have run. Gradle packages only named targets and what they link to, and ggml loads these at runtime.
  Fixed, and `scripts/check_apk.py` now fails on it.
- **Split accents.** PDF text often stores "é" as two characters. The encoders expect one, and llama.cpp does not
  join them. The app now does, before splitting text into tokens.
- **One thread per core is slow.** On the 4-core emulator, 4 threads were about 2 to 3 times slower than 2 or 3 (short,
  noisy test). The app now leaves one core free. The best number on real phones, with fast and slow cores, is still open.
- **The larger model can use less memory.** With 2,048 tokens of context, Qwen3-0.6B held 554 MB that Android cannot
  reclaim, and Qwen3.5-0.8B held 429 MB. This matches the roadmap's reasoning about cache size. Emulator values, with
  weight repacking on, so phones still have to confirm them.
- **Gradle can report success with no tests run.** Its device test runner ignored `ANDROID_ADB_SERVER_PORT`, did not
  find the phone, and the build still passed with 0 tests. Run the tests through `adb shell am instrument`
  and check the count.
- **Ettin needs its word-prediction layer removed** before conversion: `cortex_ml/export/encoder_to_gguf.py`.

## Notes

- **Phones without a cable.** `scripts/bench_firebase.py` runs the same benchmark in Firebase Test Lab, with the `:bench`
  test APK. The no-cost plan allows 5 physical-phone runs a day. Google shuts Test Lab down on 2027-09-30.

- **A second adb server.** On the development laptop, an adb server from another account holds port 5037 and is not
  accepted by the Google Play emulator. Set `ANDROID_ADB_SERVER_PORT=5038` to use a separate one,
  also when starting the emulator.
- **Smart App Control is on** on the development laptop. It blocks unsigned programs, including small
  launchers such as `pytest.exe`. Use `python -m pytest` and `python -m ruff`. Desktop builds of llama.cpp
  tools run in Docker.
- Gradle runs on JDK 17, which it finds by itself. JDK 21 from the roadmap turned out not to be needed.
