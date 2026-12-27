# Cortex

An offline "second brain" for Android. Import documents, search them by meaning, and get short answers with
citations. Every model runs on the phone. Nothing is sent to a server.

> **Status: Phase 2 is finished except for publishing the models.** There is no usable app yet.
> The Core pack is 39.26 MB: IBM's Granite for search, and [CortexAnswer](docs/model_cards/cortex-answer.md), which we trained,
> for short answers. Our own search models did not pass their tests, so they do not ship. [Why](docs/adr/0010-core-pack.md).

## What makes it different

- **Works on low-end phones.** The app installs without any model. People add only the pack their phone can
  run, starting at a 40 MB target for full semantic search with short cited answers.
- **Small models trained for this job**, on permissively licensed data only.
- **Measured, not claimed.** Each design choice has an experiment, and failed ones are published too.

## Where to look

| | |
|---|---|
| [docs/plans/roadmap.md](docs/plans/roadmap.md) | The plan: phases, experiments, and the gate each phase must pass |
| [docs/plans/phase-0.md](docs/plans/phase-0.md), [phase-1.md](docs/plans/phase-1.md), [phase-2.md](docs/plans/phase-2.md) | What is done right now, and what is not |
| [docs/adr/](docs/adr/) | Why things are built this way |
| [docs/model_cards/](docs/model_cards/) | What each model does, how well, and where it fails |
| [docs/data_licenses.md](docs/data_licenses.md) | Every dataset and model, with its license |
| [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) | The original project brief |

## Repository

| Folder | Contents |
|---|---|
| `android/` | The app (`app`), the inference bridge (`llm-native`) and search storage (`data`) |
| `cortex_ml/` | Python: data, training, export and evaluation |
| `scripts/` | Command-line tools: probe a phone, fetch models, run benchmarks, check the APK |
| `configs/` | One file per run, plus pinned model hashes |
| `kaggle/` | Thin notebooks that run `cortex_ml` on Kaggle GPUs |
| `third_party/` | llama.cpp (submodule) and sqlite-vec, both pinned |

## Build

Needs JDK 17 or newer, the Android SDK with platform `37.2`, NDK `28.2.13676358` and CMake `3.31.6`, and
[uv](https://docs.astral.sh/uv/) for Python.

```bash
git clone --recurse-submodules --shallow-submodules <this repository>
cd cortex

# Python tools
uv sync
uv run python -m pytest

# Android app, for an arm64 phone
cd android
./gradlew :app:installDebug -Pcortex.abis=arm64-v8a
```

## Repeat the search baselines

```bash
uv sync --extra train --extra data
uv run python -m cortex_ml.evaluate.retrieval_baselines --config configs/retrieval_baselines.yaml
```

This downloads the test sets and four models. `uv` installs the CPU build of PyTorch, which needs hours for the
largest set. With a CUDA build in the same environment it took about 20 minutes on an RTX 3050 laptop.

## Measure a phone

Connect one phone with USB debugging on and the debug app installed.

```bash
uv run python scripts/device_probe.py
uv run python scripts/fetch_models.py configs/bench_phase0.yaml
uv run python scripts/bench_device.py configs/bench_phase0.yaml
```

Results are saved in `reports/devices/` and `reports/bench/`.

No phone at hand? `scripts/bench_firebase.py` runs the same benchmark on a real phone in Firebase Test Lab.
