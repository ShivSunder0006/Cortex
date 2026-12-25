# 0002: llama.cpp runs every model, including encoders

**Status:** accepted. The parity check passes on an x86 emulator and still has to pass on an ARM phone.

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

**Result on the emulator, 2026-12-25** (`reports/parity/`). Token IDs were identical in every run.

| Encoder | Output | Texts | Lowest cosine | Gate |
|---|---|---:|---:|---|
| Granite small r2, F16 | one vector per text | 200 | 0.9999998 | pass |
| Ettin-17M, F16 | one vector per text | 200 | 0.9999998 | pass |
| Ettin-32M, F16 | one vector per text | 200 | 0.9999986 | pass |

A stricter check compares every token vector (40 texts, 2,867 tokens), because the task heads read those:

| Encoder | Tokens below 0.999 | Lowest cosine |
|---|---:|---:|
| Ettin-17M, F16 | 0 | 0.9999982 |
| Ettin-32M, F16 | **1** | **0.9963** |
| Ettin-32M, F32 | 0 | 0.9994 |

So Ettin-32M at F16 fails the stricter check on one newline token. The cause is rounding the weights to
16 bits, not llama.cpp: PyTorch with the same rounding has 2 tokens below 0.999 and a lowest value of 0.985.
What this costs in practice is measured as task F1 after quantization, in gates G2 and G5.
