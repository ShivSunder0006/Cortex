# 0014: Read scanned pages with PP-OCRv5 and a second engine, ncnn

**Status:** accepted, 2026-12-28, for experiment J. It ships only if the 60 pages of [0009](0009-reading-pdfs.md) show that it is good enough.

**Decision**
- **PP-OCRv5 mobile is the only reader that goes on.** Qwen3.5-0.8B and PaddleOCR-VL-1.5 are dropped after the first check on a Galaxy S24 FE.
  The numbers are in the [phase 3 plan](../plans/phase-3.md#experiment-j-scanned-pdfs).
- **It runs with ncnn.** This is an exception to [0002](0002-one-inference-engine.md): llama.cpp cannot run this kind of model.
  ncnn is used for scanned pages only. Everything else stays with llama.cpp.
- **The weights stay outside the APK,** as in [0003](0003-models-outside-the-apk.md). They are a pack of their own of about 10 MB.

**Why.** The small reader needs at most 1 second per page and 246 MB. Qwen needs over 2 minutes and 1.55 GB, PaddleOCR-VL had not finished after
4.5 minutes. The S24 FE is our fastest phone. An import of 100 pages would take hours on it, and the memory alone would be
half of a 3 GB phone.

**What this gives up**
- On the one English invoice, Qwen made no mistake at all. A larger reader may be better on hard pages, and we will not know by how much.
- 0009 wanted all three scored on 60 pages. The two are reported as stopped after steps 1 and 2 instead.

**Consequences**
- The APK grows by 2.45 MB, to 12.75 MB. The limit of 20 MB stays.
- The build downloads the official release of ncnn and compares its checksum. Compiling it ourselves would add minutes to each build.
- One more library in C++ that reads untrusted pictures. It has to run in the isolated parser process of [0005](0005-separate-processes.md).
- The reader makes mistakes that look right, such as a rupee sign read as the digit 3. Pages read this way carry a warning.

**Revisit if** a reader that runs in llama.cpp needs less than 10 seconds per page and 500 MB.
