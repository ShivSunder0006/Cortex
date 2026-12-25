# Phase 0: Foundations and feasibility

> **Model reminder:** Opus 5.6 at medium effort for most of this phase. Opus 5.6 at high effort for native crashes,
> encoder output that differs from PyTorch, and rewriting the performance targets. Sonnet 5.6 at medium effort for the
> device probe, running benchmarks, CI and the license ledger.
> Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: find out in week 1 whether the approach works on real phones, before training anything.
Gate G0 comes from the [roadmap](roadmap.md). A box is ticked only when the evidence exists.

**Closed on 2026-12-25.** Every check passes, with one gap noted in the table.

## Gate G0

| Check | Status | Evidence |
|---|---|---|
| llama.cpp streams text in the app | **Pass** on the cheap phone and the S24 FE | `LlamaModelTest` (11 tests). All four stock generators also ran on a phone with 2.7 GB of usable RAM |
| llama.cpp runs the Granite and Ettin encoders in the app | **Pass** on the cheap phone and the S24 FE | `LlamaModelTest`, `reports/parity/` |
| FTS5 and sqlite-vec work in one query | **Pass** on the cheap phone and the S24 FE | `ChunkIndexTest` (7 tests) |
| All three run on a phone of each class | **Pass**, with one gap | See [phones used](#phones-used). The mid-range phone ran text generation only, not the encoder and search tests. It lies between two phones that pass |
| Encoder vectors match PyTorch (cosine 0.999 or better, 200 texts) | **Pass** on the S24 FE and the emulator | All three pass, lowest cosine 0.99999 on the S24 FE. A stricter per-token check fails on 1 of 2,867 tokens for Ettin-32M at F16, see [ADR 0002](../adr/0002-one-inference-engine.md) |
| Release APK is 20 MB or less | **Pass** | 6.85 MB unsigned, 2026-12-25: 4.85 MB native libraries, 1.86 MB code, 0.12 MB other (`scripts/check_apk.py`) |
| Every native library supports 16 KB pages | **Pass** | All 12 libraries in the release APK are aligned to 16 KB |
| Speed, load time and memory recorded per model and phone | **Pass** | [Results](#results), raw data in `reports/bench/` |
| 10-minute two-GPU Kaggle run, and it resumes in a new session | **Pass** | Two T4s, 10 minutes per session, about 5 steps/s, 2.6 GB per GPU. The second session resumed at step 3,000 with a loss of 0.0005, against 6.19 for a fresh start, and ended at step 5,875 (`reports/kaggle/`) |
| Performance targets rewritten from these numbers | **Pass** | [Targets](#performance-targets). Checked again when the generators are chosen in Phase 1 |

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
all three phones, without a memory failure. The S24 FE cooled down before each case.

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
| Galaxy S24 FE | SmolLM2-135M | 332 | 80.1 | 0.11 | 169 | 122 | 266 |
| Galaxy S24 FE | Granite-350M | 395 | 40.0 | 0.31 | 365 | 151 | 221 |
| Galaxy S24 FE | Qwen3-0.6B | 230 | 26.4 | 0.51 | 692 | 339 | 107 |
| Galaxy S24 FE | Qwen3.5-0.8B | 242 | 35.4 | 0.76 | 673 | 208 | 78 |

These are the stock models, before vocabulary trimming. They say nothing about answer quality.

What they show:

- **Lite works on a very cheap phone.** A 768-token prompt takes about 11 seconds to read there, so showing the
  source passages first stays necessary.
- **Standard runs on 2.7 GB but is not a sensible default there.** The same prompt takes 20 to 23 seconds, and Android
  closed background apps during that run. It stays opt-in from 6 GB.
- **Repacking is a choice per model, not only per phone.** Turning it off frees 28 to 465 MB. Reading then drops to
  between 32% and 57% of its speed for the Q4_0 models. SmolLM2, stored as Q4_K_M, keeps 80% or more.
- **An 8-bit cache helps Qwen3 most.** It saves about 102 MB on every phone, with no clear loss of speed.
- **Qwen3.5 needs less memory than Qwen3 on every phone**, despite its larger file. On the cheap phone it also writes
  faster (9.2 against 6.7 tok/s) and reads slower (33 against 39).

### Threads

Galaxy S24 FE, 448 tokens read and 32 written, reads / writes in tokens per second:

| Model | 2 | 3 | 4 | 6 | 8 |
|---|---:|---:|---:|---:|---:|
| SmolLM2-135M | 214 / 64 | 331 / 102 | 427 / 108 | 432 / 104 | 397 / 34 |
| Granite-350M | 384 / 54 | 601 / 69 | 595 / 70 | 820 / 88 | 599 / 34 |
| Qwen3-0.6B | 199 / 31 | 281 / 30 | 398 / 50 | 464 / 53 | 322 / 26 |
| Qwen3.5-0.8B | 119 / 24 | 213 / 37 | 198 / 29 | 288 / 38 | 204 / 24 |

This phone has 6 fast and 4 slow cores. Six threads are best, and eight reach the slow cores, which every other thread
then waits for. The rule to try is one thread per fast core. The app keeps its limit of 4 for now: these are short
bursts on one cool phone, and the 10-minute load test in Phase 7 has to show that 6 does not overheat it. The other
two phones have 4 fast cores each, if their clock speeds are read correctly, so 4 already fits them.

## Performance targets

They replace the preliminary speed and memory numbers in section 15 of `PROJECT_CONTEXT.md`. Each is set just
below what a stock model already reached, so a later change that makes things slower is noticed.

| Target | Cheap phone (3 GB), Lite | Mid-range phone (6 GB), Standard |
|---|---:|---:|
| Source passages visible | before the answer starts | before the answer starts |
| First word of the answer, 768-token prompt | 12 s or less | 5 s or less |
| Writing speed | 12 tok/s or more | 20 tok/s or more |
| Model load | 1 s or less | 1.5 s or less |
| Memory Android cannot reclaim, generator only | 270 MB or less | 700 MB or less |

## Still open

- Six threads against four under a long load (Phase 7).
- Whether other armv9 phones also prefer the `armv8.6` library, see [ADR 0007](../adr/0007-no-armv9-cpu-libraries.md).

## Found while testing

- **An APK without CPU code.** The first successful build left out every `libggml-cpu-*.so`, so no model could
  have run. Gradle packages only named targets and what they link to, and ggml loads these at runtime.
  Fixed, and `scripts/check_apk.py` now fails on it.
- **Split accents.** PDF text often stores "é" as two characters. The encoders expect one, and llama.cpp does not
  join them. The app now does, before splitting text into tokens.
- **One thread per core is slow.** On the 4-core emulator, 4 threads were about 2 to 3 times slower than 2 or 3 (short,
  noisy test). The app now leaves one core free. The best number on real phones is under [Threads](#threads).
- **The larger model can use less memory.** With 2,048 tokens of context, Qwen3-0.6B held 554 MB that Android cannot
  reclaim, and Qwen3.5-0.8B held 429 MB. This matches the roadmap's reasoning about cache size. Emulator values, with
  weight repacking on. Phones confirmed the order, see [Results](#results).
- **The newest CPU library was the slowest.** llama.cpp chose its `armv9.0` library on the S24 FE, which made reading 2
  to 6 times slower than the `armv8.6` one. Found because a cheaper phone was faster. See
  [ADR 0007](../adr/0007-no-armv9-cpu-libraries.md).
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
