# 0006: Trim the generators' vocabulary, and use a 4-bit word table only where needed

**Status:** accepted, 2026-12-25. The answer test in gate G1 confirmed it for Qwen3 only. SmolLM2 lost 1.4 points and keeps its
original vocabulary, and Granite was dropped, see [0008](0008-generators.md).

**Decision.** Every generator loses the word pieces that English text and code do not need, before any fine-tuning.
The chosen pieces are saved in `configs/vocab/` and never chosen again silently, because training, export and the
app all need the same ones. Granite and Qwen3.5 also store the word table at 4 bits. SmolLM2 and Qwen3 do not.

**Why.** The word table is a large part of each file, and most of it is for other languages.

| Model | Word pieces | Published | Trimmed | With 4-bit table | Limit |
|---|---:|---:|---:|---:|---:|
| SmolLM2-135M | 49,152 → 47,036 | 105 MB | **104 MB** | 91 MB | 185 MB |
| Granite-4.0-350M | 100,352 → 71,075 | 228 MB | 203 MB | **184 MB** | 185 MB |
| Qwen3-0.6B | 151,669 → 71,409 | 382 MB | **311 MB** | 292 MB | 340 MB |
| Qwen3.5-0.8B | 248,070 → 76,433 | 507 MB | 354 MB | **334 MB** | 340 MB |

Bold is the file that would ship.

**What it costs.**

| Check | Result |
|---|---|
| Any text comes back unchanged (Hindi, emoji, Chinese, code) | 458 texts per model, no failure, tested inside llama.cpp |
| Extra pieces for unseen text | Encyclopedia up to 0.3%, project notes up to 1.8%, code up to 2.6% |
| Same answers as the original on 24 prompts, trimmed | 24, 22, 23 and 22 (in table order) |
| Same answers, with the 4-bit table | 1, 2, 7 and 0 |
| Bits per character on unseen text, trimming | -1.0% to +5.1% (higher is worse) |
| Bits per character, the 4-bit table on top | +0.2% to +3.1%, worst for SmolLM2 |

The trimming row has about 2 to 3 points of noise: for Qwen3, moving the start of the text by a few hundred
characters gives anything from +0.3% to +3.5%. The 4-bit row is exact, because both files predict the same pieces.

**Method.** After [The Vocabulary Tax](https://arxiv.org/abs/2611.19913): keep every piece seen in the counting texts, all
single bytes and special tokens, and the parts each kept piece is built from. We also keep plain English-letter
pieces with a low number, since tokenizers number common pieces first. Without that, unseen notes needed 3.5% more
pieces or worse.

**Consequences**
- Other languages still work but need several times more pieces, so they are slower. A multilingual pack needs its own
  selection.
- Granite is 1 MB under its limit, so nothing can be added to that file.
- The 4-bit table here is made from an already compressed file. Phase 4 makes final files from 16-bit weights, which
  should cost less.
- If a trimmed model loses more than 1 point of correct answers on CortexBench, it ships untrimmed or not at all.

Data: `reports/trim_vocab.json`, `reports/trim_vocab_llama_cpp.json`, `reports/bits_per_character.json`.
