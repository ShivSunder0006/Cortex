# 0002: llama.cpp runs every model, including encoders

**Status:** accepted, waiting for the Phase 0 parity check

**Decision.** llama.cpp runs the generator, the embedder and the encoder. ONNX Runtime is not included.
Task heads (answer span, entities, NLI) are small linear layers applied in Kotlin to the per-token
vectors that llama.cpp returns.

**Why.** Measured on 2026-12-25, for arm64:

| | Packed | Installed |
|---|---:|---:|
| `libonnxruntime.so` 1.32.0 | 13.7 MB | 36.3 MB |
| llama.cpp `b13709`, base plus all seven CPU variants | 5.7 MB | 14.4 MB |

One engine also means one tokenizer, one file format and one set of memory rules.

**Consequences**
- We depend on llama.cpp's ModernBERT support, which is newer and less used than its text generation.
- Heads must be exported and tested separately from the backbone.
- The llama.cpp C API changes often. The version is pinned, and all calls sit in one JNI file.

**Gate.** Vectors must match PyTorch with cosine similarity of at least 0.999 at F16 on 200 texts, with
identical token IDs. If not, ONNX Runtime comes back for encoders, at the cost above.
