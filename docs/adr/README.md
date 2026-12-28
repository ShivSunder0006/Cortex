# Architecture decisions

One short file per decision: what we chose, why, what it costs, and what would make us change it.
A decision changes by adding a new file that replaces the old one, never by editing history.

| # | Decision | Status |
|---|---|---|
| [0001](0001-permissive-licenses-only.md) | Train only on permissively licensed data and models | Accepted |
| [0002](0002-one-inference-engine.md) | llama.cpp runs every model, including encoders | Accepted, vectors match on a phone |
| [0003](0003-models-outside-the-apk.md) | Models are downloads with hard size limits | Accepted |
| [0004](0004-sqlite-for-everything.md) | One SQLite file for text, keywords, vectors and graph | Accepted |
| [0005](0005-separate-processes.md) | Text generation and file parsing run in their own processes | Accepted |
| [0006](0006-trimmed-vocabulary.md) | Trim the generators' vocabulary | Accepted for Qwen3, replaced for the others by 0008 |
| [0007](0007-no-armv9-cpu-libraries.md) | Leave llama.cpp's armv9 CPU libraries out of the app | Accepted |
| [0008](0008-generators.md) | Qwen3-0.6B for Standard, SmolLM2-135M for Lite | Accepted, Lite depends on Phase 4 |
| [0009](0009-reading-pdfs.md) | Compare three offline PDF readers by use case and phone in Phase 3 | Accepted, only PP-OCRv5 goes on, see 0014 |
| [0010](0010-core-pack.md) | Core uses the stock Granite search model and our own CortexAnswer | Accepted |
| [0011](0011-word-list-in-the-apk.md) | The app contains the word list, but no model weights | Accepted |
| [0012](0012-sqlite-without-room.md) | SQLite directly, without Room | Accepted |
| [0013](0013-model-packs.md) | Signed model packs, the project owner holds the key | Accepted |
| [0014](0014-ncnn-for-scanned-pages.md) | Read scanned pages with PP-OCRv5 and a second engine, ncnn | Accepted for experiment J, ships only if it passes |
