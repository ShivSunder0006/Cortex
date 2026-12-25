# Phase 0: Foundations and feasibility

Goal: find out in week 1 whether the approach works on real phones, before training anything.
Gate G0 comes from the [roadmap](roadmap.md). A box is ticked only when the evidence exists.

## Gate G0

| Check | Status | Evidence |
|---|---|---|
| llama.cpp streams text in the app | | |
| llama.cpp runs the Granite and Ettin encoders in the app | | |
| FTS5 and sqlite-vec work in one query | | |
| All three run on the 3-4 GB, 6-8 GB and 8 GB+ phones | Needs phones | |
| Encoder vectors match PyTorch (cosine 0.999 or better, 200 texts) | | |
| Release APK is 20 MB or less | | |
| Every native library supports 16 KB pages | | |
| Speed, load time and memory recorded per model and phone | Needs phones | |
| 10-minute two-GPU Kaggle run, and it resumes in a new session | Needs a Kaggle account | |
| Performance targets rewritten from these numbers | Needs phones | |

## Notes

- **Smart App Control is on** on the development laptop. It blocks unsigned programs, including small
  launchers such as `pytest.exe`. Use `python -m pytest` and `python -m ruff`. Desktop builds of llama.cpp
  tools run in Docker.
- Gradle runs on JDK 17, which it finds by itself. JDK 21 from the roadmap turned out not to be needed.
