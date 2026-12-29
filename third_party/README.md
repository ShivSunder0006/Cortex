# Third-party sources

| Folder | Version | License | Why it is here |
|---|---|---|---|
| `llama.cpp` | tag `b13709` (git submodule) | MIT | Inference engine for every model |
| `sqlite-vec` | `v0.1.9` amalgamation, unmodified | MIT or Apache-2.0 | Vector search inside SQLite. Compiled by us, because there is no AAR and we need 16 KB page alignment |
| `sqlite-headers` | `sqlite3.h` and `sqlite3ext.h` from 3.55.0 | Public domain | Needed only to compile sqlite-vec. The SQLite that runs on the phone comes from `androidx.sqlite:sqlite-bundled` |
| ncnn, not in this folder | `20261020`, official Android build | BSD 3-Clause | Runs the models for scanned pages. The build downloads it and compares its SHA-256, see `android/parser/src/main/cpp/CMakeLists.txt` |

The sqlite-vec and SQLite downloads were checked against the hashes their projects publish.
Upgrading any of these is a deliberate change: rerun the on-device tests and the benchmarks.
