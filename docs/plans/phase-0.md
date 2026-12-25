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
| llama.cpp streams text in the app | Emulator only | `LlamaModelTest` (11 tests), and by hand on the app screen. All four stock generators load and answer with 3 GB of RAM |
| llama.cpp runs the Granite and Ettin encoders in the app | Emulator only | `LlamaModelTest`, `reports/parity/` |
| FTS5 and sqlite-vec work in one query | Emulator only | `ChunkIndexTest` (7 tests) |
| All three run on the 3-4 GB, 6-8 GB and 8 GB+ phones | Needs phones | |
| Encoder vectors match PyTorch (cosine 0.999 or better, 200 texts) | Emulator only | All three pass. A stricter per-token check fails on 1 of 2,867 tokens for Ettin-32M at F16, see [ADR 0002](../adr/0002-one-inference-engine.md) |
| Release APK is 20 MB or less | **Pass** | 8.09 MB unsigned, 2026-12-25: 6.09 MB native libraries, 1.86 MB code, 0.12 MB other (`scripts/check_apk.py`) |
| Every native library supports 16 KB pages | **Pass** | All 15 libraries in the release APK are aligned to 16 KB |
| Speed, load time and memory recorded per model and phone | Needs phones | |
| 10-minute two-GPU Kaggle run, and it resumes in a new session | Needs a Kaggle account | Resuming works on the laptop's CPU (`tests/test_smoke_ddp.py`) |
| Performance targets rewritten from these numbers | Needs phones | |

"Emulator only" means it works on Android 15, x86, with 3 GB of RAM. It says nothing about ARM or about speed.
The arm64 release build was also started on the emulator through ARM translation. Search and text generation work
after code shrinking.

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
- **Ettin needs its word-prediction layer removed** before conversion: `cortex_ml/export/encoder_to_gguf.py`.

## Notes

- **A second adb server.** On the development laptop, an adb server from another account holds port 5037 and is not
  accepted by the Google Play emulator. Set `ANDROID_ADB_SERVER_PORT=5038` to use a separate one,
  also when starting the emulator.
- **Smart App Control is on** on the development laptop. It blocks unsigned programs, including small
  launchers such as `pytest.exe`. Use `python -m pytest` and `python -m ruff`. Desktop builds of llama.cpp
  tools run in Docker.
- Gradle runs on JDK 17, which it finds by itself. JDK 21 from the roadmap turned out not to be needed.
