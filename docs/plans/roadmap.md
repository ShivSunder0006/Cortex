# Cortex: implementation roadmap (12 weeks, P0 + P1)

## Context

Cortex is an offline Android "second brain": import documents, search them, and get cited answers from models running on the phone. It is a portfolio project, so measured results and clear engineering decisions matter more than feature count. `c:\Cortex` is empty; nothing has been built or trained yet.

This plan turns the master document into ordered phases with exit gates. It is shaped by what you asked for:

- **Several downloadable models**, so the app is useful even on low-end phones.
- **All training on Kaggle T4 x2.**
- **Test phones in all three classes**: 3-4 GB, 6-8 GB and 8 GB+.
- **English first**, with a pack format that can take a multilingual pack later.
- **Permissive training data only**, so released weights are clean.
- **Full P0 + P1 scope in 10-12 weeks**, with a public P0 release around week 7.

Labels used below: **[checked]** = confirmed today from a primary source. **[target]** = a goal, not a result. **[estimate]** = calculated, not measured.

---

## 1. Where this plan changes your document, and why

| Your document | This plan | Reason |
|---|---|---|
| MiniLM-L6 as embedding backbone | Granite-embedding-small-r2 (47.7M, Apache-2.0), distilled to a 17M student | `all-MiniLM-L6-v2` was trained on MS MARCO, which is non-commercial. Granite's card says it deliberately avoids MS MARCO. [checked] |
| MiniLM / DistilBERT encoder | Ettin-32M (MIT, open training data) | Clean provenance, modern architecture, and supported by llama.cpp's converter. [checked] |
| MS MARCO, ANLI, DialogSum, TACRED, CoNLL-2003, AG News | Replaced (section 5) | Non-commercial, paid, restricted or unknown licenses. [checked] |
| Advanced tier with a ~2B model (900-1200 MB) | **Removed from v1** | Too heavy: about 1.3 GB of RAM before overhead and a 1.1-1.2 GB download, for a flagship-only feature. |
| Models used at their published size | **Unused vocabulary trimmed before fine-tuning** | 33-41% of each multilingual generator file (Granite, Qwen3, Qwen3.5) is its word table, and most of those words are for languages v1 does not support. [table size checked] |
| ONNX Runtime for encoders, llama.cpp for generation | **llama.cpp for both** | ONNX Runtime adds 14 MB compressed (36 MB installed). llama.cpp already supports this encoder family. One engine also means one tokenizer and one model format. [checked] |
| Qwen3-0.6B is the Standard model | Still the default, but it must beat Qwen3.5-0.8B in a bake-off | Qwen3-0.6B's context cache is about 9x larger, so the "bigger" model can use less total RAM (section 3). |
| Answers need the generative model | Low-end phones also get answers from the 32M encoder | A small "find the answer span" head gives cited answers with no LLM loaded. |
| Distillation is optional (P2) | Embedding distillation moves to P1 | It is cheap and directly produces the low-end pack. Generator distillation stays P2. |
| 5 weeks | 12 weeks | Your choice. |

---

## 2. Architecture

```text
App process (Kotlin, Compose)
  UI -> Query planner (rules) -> Retrieval: BM25 + vector + graph -> RRF -> rerank
  Bundled SQLite: documents, chunks, FTS5, sqlite-vec, entities, relations
  Encoder engine: llama.cpp (embedding + encoder), small task heads in Kotlin
  Pack manager: signed catalog, downloads, device profiler
        | AIDL
:llm process        same llama.cpp library, generator only
:parser process     isolated, no permissions: parses untrusted PDFs/files
```

| Decision | Choice | Why |
|---|---|---|
| Inference engine | llama.cpp for every model, pinned tag, own thin JNI wrapper, `GGML_BACKEND_DL=ON` + `GGML_CPU_ALL_VARIANTS=ON` | About 6 MB compressed in total. Ships CPU variants from ARMv8.0 up to SME (about 0.45 MB each) and picks one at runtime, so old phones work. [checked] |
| Encoder tasks | Per-token vectors from llama.cpp (`LLAMA_POOLING_TYPE_NONE`), then small linear heads | The heads are only a few KB to a few hundred KB each. Fallback if results do not match PyTorch: ONNX Runtime, at +14 MB. |
| LLM in its own process | `:llm` bound service | Killing it returns all its memory at once, and a native crash cannot take down the UI. |
| Database | `androidx.sqlite` with `BundledSQLiteDriver`, without Room ([0012](../adr/0012-sqlite-without-room.md)) | FTS5 is compiled in, and `addExtension()` loads sqlite-vec. [checked] |
| Vector search | sqlite-vec v0.1.9 (last stable), compiled from source in our build | Newer versions are alphas and there is no AAR. Building it ourselves controls 16 KB page alignment. Fallback: a brute-force INT8 scan in our JNI library. |
| Tokenizer | llama.cpp's own, read from each GGUF file | No second implementation to write or keep in sync. |
| PDF text | PdfBox-Android, inside `:parser` | Pure Java, 3.3 MB before shrinking. Last release was January 2023, so it stays behind an interface. |
| Encryption | v1: app-private storage + Android's file encryption + optional biometric lock. No cloud backup of the database. | SQLCipher would replace the SQLite driver and complicate sqlite-vec. Recorded as an ADR and revisited in Phase 7. |
| Min Android | API 28, `arm64-v8a` (plus `x86_64` for the emulator) | Confirm on your low-end phone: some 3 GB phones run 32-bit Android, which would get keyword and encoder tiers only. |

### Repository layout

```text
cortex/
├── android/   app, data, retrieval, inference, llm-native, packs, bench
├── cortex_ml/ data, retrieval, train, export, evaluate   (one Python package)
├── configs/   one YAML per training or evaluation run
├── kaggle/    thin notebooks that clone a commit and run cortex_ml
├── packs/     catalog schema, signing and publishing scripts
├── fixtures/  golden files shared by Python and Kotlin tests
├── reports/   generated result tables (JSON + Markdown)
├── docs/      adr/, plans/, model_cards/, data_licenses.md
└── .github/workflows/
```

This is flatter than the document's tree, because retrieval, graph and memory each exist once in Python and once in Kotlin.

---

## 3. Downloadable model packs

### 3.1 Tiers and size budget

**Models are never inside the APK.** The app installs small, works with no model at all, and each user downloads only what suits their phone.

| Tier | Contents | Size limit [target] | User gets | Intended phone |
|---|---|---:|---|---|
| App | no models | 20 MB APK | Import, BM25 search, library | Any |
| Core | 17M embedder + 32M encoder | +40 MB | Semantic search, tags, entities, short extractive answers with citations | 3 GB+ |
| Lite | Core + small generator | +185 MB | Written answers, short context | 4 GB+, opt-in on 3 GB |
| Standard | Core + larger generator | +340 MB | Better answers and summaries | 6 GB+, opt-in |

Totals: about **60 MB** for the full search experience, **245 MB** with Lite, and **400 MB** with Standard. The document's own Standard target was 500 MB.

These are hard limits checked in CI. A pack over its limit cannot be published without an ADR.

### 3.2 How the size comes down

1. **Trim unused vocabulary.** Keep only tokens needed for English, code, punctuation and symbols, plus all byte tokens so any other text still works, just less efficiently. Do this *before* fine-tuning. A November 2026 paper, [The Vocabulary Tax](https://arxiv.org/abs/2611.19913), shows how to do this without breaking the tokenizer. Done in Phase 1 with our own implementation of its method: [decision 0006](../adr/0006-trimmed-vocabulary.md).
2. **Store the word table at 4 bits** instead of 6-8, but only for models that miss their limit without it. It costs quality.
3. **One engine.** Dropping ONNX Runtime saves about 14 MB of download and 36 MB installed.
4. **Small models only.** The 48M Granite embedder is used as a teacher on Kaggle and never shipped. The reranker (~13 MB) ships only if it clearly improves results.
5. **App shrinking:** arm64 only, R8 with resource shrinking, no bundled fonts or icon packs beyond what is used.

### 3.3 Generator candidates

File sizes are measured. The first plan assumed about 48,000 word pieces would be enough. In practice it takes about 71,000 to 76,000 for the multilingual models, because below 65,000 unseen notes need noticeably more pieces. RAM is an [estimate]: the file that would ship (bold) + context cache at 2048 tokens, **excluding** compute buffers and Qwen3.5's extra recurrent state.

| Model (all Apache-2.0) | Tier | Limit | Published | Trimmed | And 4-bit table | Cache | RAM |
|---|---|---:|---:|---:|---:|---:|---:|
| SmolLM2-135M | Lite | 185 MB | 105 MB | **104 MB** | 91 MB | 47 MB | ~151 MB |
| Granite-4.0-350M | Lite | 185 MB | 228 MB | 203 MB | **184 MB** | 59 MB | ~243 MB |
| Qwen3-0.6B | Standard | 340 MB | 382 MB | **311 MB** | 292 MB | 235 MB (~125 at Q8) | ~546 MB (~436) |
| Qwen3.5-0.8B | Standard | 340 MB | 507 MB | 354 MB | **334 MB** | 25 MB | ~359 MB |

Not considered: ~2B models (too heavy), SmolLM2-360M (larger than trimmed Granite), and LFM2.5-350M (its license blocks commercial use above $10M revenue). EdgeLM-100M may enter the Lite bake-off if it has a GGUF export.

**Bake-off rule (Phase 0 speed and memory, Phase 1 quality):** choose the best-quality model that fits the tier's size and RAM limits on the target phone. **If two are within 2 points, ship the smaller one.** Qwen3-0.6B stays the fallback, because Qwen3.5 training is reported to be slower on T4 and its guide prefers BF16, which T4 lacks.

### 3.4 Pack catalog

One signed JSON catalog hosted on Hugging Face. Fields per pack:

- `packId`, `version`, `tier`, `languages`, `license`
- `files[]` with `url`, `bytes`, `sha256`
- `engineVersion`, `quantization`, `vocabSize`, `minRamMb`, `minFreeStorageMb`, `abis`
- `embeddingSpaceId`, `chunkerVersion`, `promptTemplateId`
- `benchmarks[]`: device, metric, value, link to the raw report

Behaviour to implement:

- **Download:** JobScheduler and Android's own HTTP client with range resume ([0013](../adr/0013-model-packs.md)), Wi-Fi only by default, free-space check first.
- **Verify, then activate:** ECDSA P-256 catalog signature, SHA-256 per file, atomic rename. The previous version is kept until the new one loads successfully.
- **Import from file**, so packs can be installed with no network at all.
- **Changing the embedder requires re-indexing.** Build the new vector table in the background and swap when finished. Keyword search keeps working meanwhile.
- **Device profiler:** total and available RAM, `isLowRamDevice`, ABI, CPU features, free storage and a short benchmark. It recommends the **smallest** tier that covers what the user wants, says why, and lets them override with a warning.
- **Storage screen:** shows app, models, documents and index separately, with one-tap removal of unused packs.

### 3.5 Low-end rules

- Show the extractive answer and source passages **first**, then stream the generated answer. Reading the prompt is likely to be the slow part on weak CPUs.
- Lite context budget: 3 chunks, about 768 prompt tokens to start. Tune from measurements.
- Save the fixed prompt prefix with `llama_state_seq_save_file` and reuse it.
- Weight repacking is faster but copies weights into memory Android cannot reclaim. Benchmark `use_extra_bufts` on and off on the 3-4 GB phone and store the winner per device class.
- Never hold the embedder batch job and the generator in RAM together below 6 GB.
- Index in small resumable batches, and pause on low memory, heat or low battery.

---

## 4. Kaggle workflow

- **Notebooks stay thin.** They clone a pinned commit and run `python -m cortex_ml.train.<task> --config ...`. Logic never lives only in a notebook.
- **Smoke test locally first**: 50 steps on the RTX 3050, then 10 minutes on Kaggle to measure throughput. The full run starts only if projected time fits its cap.
- **Resume by design:** checkpoints go to a private Hugging Face repo, so a session timeout loses little work.
- **Using two GPUs:** DDP through Accelerate for embedder and encoder training. For generators, run Lite on one GPU and Standard on the other.
- **T4 precision:** FP16 autocast with trainable weights kept in FP32. Loading trainable weights in FP16 breaks gradient scaling. Stop on the first NaN loss.
- **Every run saves** config, git commit, dataset hash, seed, metrics, GPU hours and peak VRAM to `reports/`. MLflow logs to local files inside the run.
- **Quota:** third-party sources report about 30 GPU hours a week and 12-hour sessions, but they disagree. Read the real numbers from your Kaggle account in Phase 0.

| Work | GPU cap (session hours) |
|---|---:|
| Smoke tests, baselines | 5 |
| Synthetic data generation | 10 |
| Embedder, student, reranker, answer head | 13 |
| Generators (two in parallel), evaluation, quantization | 15 |
| Shared vs independent encoder study | 12 |
| Relation and temporal extras | 4 |
| Reruns | 12 |
| **Total cap** | **71** |

These are spending limits, not predictions. Your document estimated 26-50 hours; the encoder study and data generation explain most of the difference.

---

## 5. Data

| Task | Training data | License |
|---|---|---|
| Embedding, reranking | Natural Questions (Google's original), SQuAD, HotpotQA train, FEVER, synthetic personal queries | CC-BY-SA |
| Extractive answers | SQuAD 2.0 (includes unanswerable) | CC-BY-SA-4.0 |
| Entities | Few-NERD, mapped to about 8 useful types | CC-BY-SA-4.0 |
| Relations | DocRED, REBEL or SREDFM | MIT, CC-BY-SA-4.0 |
| Entailment / contradiction | MultiNLI, WANLI, VitaminC | mixed permissive, CC-BY-4.0, CC-BY-SA-3.0 |
| Document type and tags | DBpedia-14, synthetic notes | CC-BY-SA-3.0 |
| Grounded answers | SQuAD 2.0, HotpotQA, MuSiQue, 2WikiMultihop, synthetic cited answers | CC-BY(-SA), Apache-2.0 |
| Summaries | BillSum, synthetic notes and meetings | CC0 |

**Evaluation only, never trained on:** BEIR SciFact, NFCorpus, FiQA and HotpotQA test; LongMemEval (MIT). LoCoMo is non-commercial, so it is optional and report-only.

**Synthetic data:** Qwen3-14B-AWQ (Apache-2.0), one copy per T4 through vLLM, which still supports T4. [checked]

**CortexBench**, our own test set, is a headline deliverable:

- About 300 realistic personal documents with capture dates: notes, articles, papers, code, meeting notes.
- About 600 questions: single-document, multi-document, temporal, updated fact, contradiction, unanswerable.
- The test split uses different topics and seeds from the training data. **You review at least 200 test questions by hand.**

**Leakage controls:** hash and near-duplicate checks between every train and evaluation set, enforced by a CI test. `docs/data_licenses.md` lists source, license, version and use for each dataset. ShareAlike's effect on trained weights is legally unsettled, so model cards list every source with attribution. This is not legal advice.

---

## 6. Phases

Each phase starts with a short plan in `docs/plans/phase-N.md`, with the model reminder from section 9 at the top, and ends with a report in `reports/`. A failed gate stops the phases that depend on it.

### Phase 0: Foundations and feasibility (week 1)

**Build**
- Install NDK, CMake, JDK 21, `gh` and the Kaggle CLI. You already have the Android SDK, `adb`, Docker, `uv` and JDK 27. Use Python 3.12 through `uv`; the installed 3.10.0 is old for current ML libraries.
- Repository, CI (Python lint and tests, Android build and unit tests), first ADRs, license ledger.
- Skeleton app with three spikes: llama.cpp streaming text, llama.cpp running Ettin and Granite encoders, SQLite running FTS5 and sqlite-vec in one query.
- `scripts/device_probe` records RAM, SoC, ABI, CPU features and Android version for each phone.
- Benchmark the four stock generators in section 3.3 on your phones, each at 512 and 2048 context.

**Gate G0**
- All three spikes run on all three phones, or the exception is written down with its fallback.
- Encoder vectors from llama.cpp match PyTorch (cosine similarity at least 0.999 at F16 on 200 texts). If not, fall back to ONNX Runtime and record the size cost.
- The skeleton release APK is within the 20 MB limit.
- Prompt speed, generation speed, load time and peak memory recorded for every model and phone that can run it.
- Every native library passes the 16 KB alignment check.
- A 10-minute Kaggle DDP run completes, and a checkpoint resumes in a new session.
- **The document's performance targets are rewritten from these numbers.**

### Phase 1: Data, evaluation and baselines (weeks 2-3)

**Build**
- `cortex_ml/data`: loaders, normalizer, deduplication, leakage check, versioned splits.
- `cortex_ml/retrieval`: reference parser, chunker, BM25, dense, RRF.
- `cortex_ml/evaluate`: retrieval metrics with bootstrap confidence intervals, answer and citation metrics, abstention.
- CortexBench v0.1 and the synthetic training set.
- Baselines: BM25, Granite, BGE-small and MiniLM (comparison only), stock generators.
- `cortex_ml/export/trim_vocab`: trim the four generators (CPU only, no GPU quota) and re-run the baselines on the trimmed versions.

**Gate G1**
- Each trimmed model loses no more than 1 point on answer correctness against its untrimmed version, and still round-trips Hindi, emoji and code exactly.
- One command reproduces the baseline table.
- Metric code matches a reference library on a fixture.
- Leakage test passes, and 200 questions are reviewed.
- Generators chosen for Lite and Standard, recorded in an ADR.

### Phase 2: Retrieval models (weeks 3-4)

| Model | Starting recipe |
|---|---|
| **CortexEmbed-Teacher** (not shipped) | Granite-small-r2; cached multiple-negatives loss; mined hard negatives; LR 2e-5; 128 per GPU; 256-512 tokens; 1-2 epochs |
| **CortexEmbed** (shipped) | Ettin-17M trained to reproduce the teacher's vectors, then fine-tuned on the same data |
| **CortexRerank** (ships only if it earns ~13 MB) | Ettin-17M cross-encoder on the same positives and mined negatives |
| **CortexAnswer** (shipped) | Ettin-32M with span and no-answer heads on SQuAD 2.0 |

Export to GGUF and compare PyTorch, F16, Q8_0, and Q8_0 with a 4-bit word table on the same test set.

**Gate G2**
- Each fine-tuned model beats its baseline on CortexBench nDCG@10 (or F1), with a 95% interval that excludes zero, and loses no more than 1 point on the held-out BEIR sets. **Otherwise the stock model ships and the negative result is reported.**
- The shipped quantization loses no more than 1 point against PyTorch.
- The Core pack is 40 MB or less.
- The reranker ships only if it adds at least 2 points nDCG@10 within an acceptable delay on the 3-4 GB phone.
- Models published with model cards.

### Phase 3: Android core (weeks 3-6, overlaps training)

Uses stock models first, so it does not wait for training.

**Build**
- **Import:** share sheet, file picker (PDF, TXT, MD), quick notes, saved web text. Size limits, duplicate detection, resumable indexing.
- **PDF reading:** use embedded text when usable. For scans and photos, compare PP-OCRv5 mobile, Qwen3.5-0.8B with
  vision and PaddleOCR-VL-1.5 on 3, 4 and 6 GB Android phones. [Decision 0009](../adr/0009-reading-pdfs.md)
  defines the 60 pages, use cases and selection rule for experiment J.
- **Schema:** `document`, `chunk` (with page and character offsets), `chunk_fts`, `chunk_vec`, `pack`, `index_job`. Later: `entity`, `mention`, `relation`, `claim_pair`.
- **Retrieval in Kotlin:** query planner, BM25, vector, RRF, reranker, date and type filters.
- **Pack manager** as in section 3.4.
- **Screens:** Home, Library, Search, Answer with citations, Document viewer, Models, Settings.
- **Design system** first: type scale, spacing, colour roles, light and dark, empty/loading/error/offline states.

**Gate G3**
- Kotlin and Python agree on golden files: 100% of token IDs over 10,000 strings, identical chunk boundaries, and identical top-10 results on the fixture corpus.
- Import, search and open-at-source work in airplane mode on all three phones.
- Publish experiment J in `reports/pdf/` with results by reader, phone and use case, including failed runs.
  Record which reader qualifies on each phone, or why the evidence is insufficient to ship one.
- A pack download survives process death, network loss and a corrupted file.
- Deleting a document leaves no chunks, vectors, search rows or files behind.

### Phase 4: Grounded generation (weeks 5-7)

**Train CortexSynth** (Lite and Standard)
- LoRA rank 16, alpha 32; about 1536 tokens; LR 2e-4; micro-batch 4 with 8 accumulation steps; 2 epochs.
- 15-25k examples, with 20-25% unanswerable. Fixed format: numbered sources in; short answer with `[n]` citations, or "not found", out. Thinking mode off for Qwen models.

**Ship**
- Start from the vocabulary-trimmed models chosen in Phase 1.
- Merge, convert to GGUF, and compare F16, Q8_0, Q4_K_M, Q4_0 and Q3_K_M with an importance matrix (Experiment E). Q3 is included purely to see whether more size can be saved.
- A grammar allows citations only to sources that were actually supplied.
- Abstain when retrieval evidence is weak, using a threshold tuned on the dev split.
- Streaming answers with stop, retry and tap-to-source.

**Gate G4**
- Fine-tuned beats stock on citation correctness and abstention without lowering answer correctness.
- The chosen quantization loses less than 5% on answer correctness, measured on CortexBench test.
- Lite is 185 MB or less, and Standard is 340 MB or less.
- No out-of-memory kills in 50 consecutive questions on each tier's target phone.
- 100 answers scored by hand. The automatic judge comes from a different model family than the teacher. If its agreement with you is below 0.6 (Cohen's kappa), only human scores are reported.

**-> Release v0.5: signed APK, packs, README, first benchmark tables. All P0 work is public at this point.**

### Phase 5: Shared encoder study (weeks 7-8)

**Train CortexEncoder** on Ettin-32M with heads for entities, relations, document type, NLI and answer spans. Compare (Experiment C):

1. Separate model per task.
2. One shared encoder with task heads.
3. Shared encoder with small task adapters.
4. **One backbone for everything**, including search embeddings. If this holds up, Core drops from about 40 MB to about 26 MB [estimate].

Report quality per task, total size, latency and peak memory. Use three seeds for the final comparison.

**Gate G5:** ship the shared encoder if each task is within 2 points of its separate model. Tasks that fail get an adapter or are dropped. The study is published whichever way it goes.

### Phase 6: Knowledge graph, time and contradictions (weeks 8-10)

- **Graph:** entity merging by normalized name plus embedding similarity; relations with confidence and a source chunk; retrieval by 1-2 hop expansion as a third RRF list; interactive view capped at about 150 nodes.
- **Time:** capture date and event date stored separately; rule-based parsing of phrases such as "last month"; recency weighting only when the question implies time.
- **Contradictions:** compare claims only between chunks that share an entity and are similar, classify with the NLI head, and show both sources. Worded as "possible conflict", never as fact.
- **Resurfacing:** related older notes on import and on Home.
- **Screens:** Graph, Timeline / Memory.

**Gate G6:** Experiments G and H complete. Graph or temporal retrieval is **on by default only if** it improves its question category with a 95% interval above zero and does not hurt the others. Otherwise it stays a labelled option.

### Phase 7: Orchestration, Model Lab and full benchmarks (weeks 10-11)

- **Orchestrator:** load on demand, unload when idle, react to memory and thermal signals. Compare with keeping everything loaded (Experiment F).
- **Model Lab:** active models, size, quantization, load time, first-token time, tokens per second, peak RAM and offline status, all measured live. Published results are labelled with device and date, and unmeasured values show "not measured". A user can run the benchmark and export JSON.
- **Security pass:** hostile files, prompt injection inside documents, signature bypass, encryption ADR.
- Energy and 10-minute sustained-load tests.

**Gate G7:** 100% of on-screen metrics come from a measurement; P50/P95 tables exist for three phones; zero bytes of app traffic during the offline workflow; no crashes in a 30-minute scripted run on each phone.

### Phase 8: Portfolio release (weeks 11-12)

- v1.0 APK, Hugging Face models with cards, Kaggle notebooks, technical article including failures, 60-90 second video, portfolio page.
- **Recommended extra:** a small Hugging Face Space running the retrieval and answer models on a sample library. Many recruiters will not install an APK.
- **APK distribution:** Google's developer verification started in four countries in September 2026 and expands from 2027. The free limited account covers only 20 devices, so plan on a fully verified developer account.

**Gate G8:** a fresh clone reproduces one headline table, and someone who has never seen the project installs and uses the app from the README alone.

**If time runs short, cut in this order:** resurfacing, graph visualization, reranker, relation extraction. Never cut evaluation or the low-end tier.

---

## 7. Experiments

| | Question | Phase | Main metric |
|---|---|---|---|
| A | Does hybrid + reranking beat BM25 or dense alone? | 2 | nDCG@10, latency |
| B | Does fine-tuning beat stock models? | 2, 4 | nDCG@10, answer correctness |
| C | Shared or separate encoders? | 5 | F1 per task, MB, latency |
| D | How much does the 17M student lose? | 2 | nDCG@10, MB, latency |
| E | F16 vs Q8 vs Q4 vs Q3 | 4 | correctness, MB, RAM, tokens/s |
| F | Dynamic loading vs everything loaded | 7 | peak RAM, switch delay |
| G | Does time-aware retrieval help? | 6 | accuracy on temporal questions, LongMemEval |
| H | Does the graph help multi-hop questions? | 6 | Recall@5 on multi-document questions |
| I (new) | How much size does vocabulary trimming save, and what does it cost? | 1, 4 | MB, RAM, tokens/s, correctness |
| [J](../adr/0009-reading-pdfs.md) | Which reader finds the right PDF page for each use case and phone? | 3 | Hit@5, character errors, p95 seconds/page, peak RAM, failures, MB |

The metric, test split and decision rule are committed **before** each run. Negative results are published.

---

## 8. Main risks

| Risk | Response |
|---|---|
| Generation too slow on the 3-4 GB phone | Known by the end of week 1. Core still gives cited extractive answers. |
| Vocabulary trimming hurts quality or breaks text | Gate G1 compares against the untrimmed model. Fallback: keep more tokens, or only store the table at 4 bits. |
| llama.cpp encoder output differs from PyTorch | Checked in week 1. Fallback: ONNX Runtime at +14 MB. |
| Qwen3.5 unstable in FP16 on T4 | Smoke test before committing; Qwen3-0.6B is the default. |
| sqlite-vec fails on a device | JNI brute-force scan behind the same interface. |
| Kotlin and Python results drift apart | Golden files in CI from Phase 3. |
| Synthetic data makes scores look better than reality | Human-reviewed test split, separate topics, public BEIR results alongside. |
| Kaggle quota changes | Resumable runs, 71-hour cap, Colab as backup. |
| Scope grows | v0.5 ships before any P1 work starts. |

---

## 9. How we work through it

**Per phase:** plan -> implement -> verify -> review -> document -> commit. Use a stronger model for planning, evaluation design and reviews, and a cheaper one for routine implementation. The guide below says which one, per phase.

### Model guide per phase

This is about the coding assistant. It does not change the models inside Cortex (section 3) or the one that writes synthetic data (section 5). The choices follow Anthropic's published guidance and where a mistake would cost this project most. They are not measured on Cortex. Names and prices are from 2026-12-25, so check them again when a new model comes out.

**Default: Opus 5.6 at medium effort.** Change it only where the tables say so.

| Model | API price against Opus | Use it for |
|---|---|---|
| Fable 5.2 | 2x | A problem Opus at high effort could not solve, or a design that is expensive to redo. On a subscription it may be billed as extra usage credits. |
| Opus 5.6 | 1x ($4 in, $20 out per million tokens) | Planning, evaluation, training code, native code, reviews |
| Sonnet 5.6 | 1/2 | Well-described tasks that tests can check: screens, loaders, configs, scripts |
| Haiku 5.5 | 1/40 (1/8 for prompts over 100k tokens) | Small mechanical jobs: summarizing logs, renaming, finding files |

| Phase | Most of the work | Opus at high effort for | Sonnet at medium effort for |
|---|---|---|---|
| 0 Foundations | Opus, medium | Native crashes, encoder output that differs from PyTorch, rewriting the performance targets | Device probe, running benchmarks, CI, license ledger |
| 1 Data and evaluation | **Opus, high** | Metrics, statistics, leakage checks, CortexBench, vocabulary trimming, generator choice. A wrong number here misleads every later phase. | Dataset loaders, configs, report tables |
| 2 Retrieval models | Opus, medium | Hard-negative mining, distillation loss, two-GPU or NaN failures, the ship-or-not decision | Run configs, export commands, model cards |
| 3 Android core | **Sonnet, medium** | Database schema, pack signing and activation, complete deletion, resumable indexing | Screens, design system, Kotlin ports covered by golden files |
| 4 Grounded generation | Opus, medium | Prompt and citation format, abstention threshold, judge setup, a check before each full training run | Quantization runs, streaming screen, README |
| 5 Shared encoder study | Opus, medium | Study design, multi-task loss, reading the results. Consider Fable for the design: a flaw costs up to 12 GPU hours. | Run configs, seeds, result tables |
| 6 Graph, time, contradictions | Opus, medium | Entity merging, contradiction logic, the on-by-default decision | Date phrase rules with tests, Graph and Timeline screens |
| 7 Orchestration and Model Lab | Opus, medium | Load and unload races, memory pressure, the security pass | Model Lab screens, JSON export, P50/P95 tables |
| 8 Release | **Sonnet, medium** | Checking every published number against `reports/`, reviewing the article's claims | Model cards, README, notebooks, portfolio page, demo Space |

**Rules for every phase**
- **Plan and review with Opus at high effort**, also in phases where Sonnet does most of the work. Review in a new session, not the one that wrote the code.
- **Step up after two failed attempts** at the same problem: Sonnet -> Opus -> Opus at high effort -> Fable.
- **Switch between tasks, not in the middle of one.** A switch loses the prompt cache, so the next reply is slower and costs more. A new session per task is cleaner.
- **The gate does not change with the model.** Same tests, same evidence.

**How to switch in Claude Code:** `/model opus` and `/effort high` also change your default for new sessions. To change only the current session, open `/model` or `/effort` without a name and press `s` on your choice. `/model opusplan` plans with Opus and implements with Sonnet, which suits phases 3 and 8.

**In Codex** the names differ but the roles are the same: its strongest model at high reasoning where the table says Opus at high effort, and its cheaper coding model where it says Sonnet.

**Reminder for each phase plan.** Every `docs/plans/phase-N.md` starts with this, directly under the title, filled in from the phase's row:

```text
> **Model reminder:** <model and effort> for most of this phase. Opus 5.6 at high effort for <tasks>.
> Sonnet 5.6 at medium effort for <tasks>. Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).
```

### Kickoff and first steps

**Reusable kickoff prompt** (works in Claude Code or Codex):

```text
Read PROJECT_CONTEXT.md, docs/adr/, docs/plans/phase-N.md and the latest reports/.
Inspect the code before assuming anything exists. Implement only task <N.x>.
Files: <list>. Acceptance checks: <copied from the gate>.
Write tests first where behaviour is defined. Do not invent benchmark numbers.
Run the checks, show the real output, and update the phase report.
```

**First steps after you approve:**
1. Save your document as `PROJECT_CONTEXT.md` with the section 1 changes noted, then create the repository structure and ADRs.
2. Install the missing Android and Kaggle tools.
3. Build the skeleton app and its three spikes.
4. Probe and benchmark your phones.

**What I need from you:**
- Phones connected with USB debugging on, starting with the low-end one.
- A phone-verified Kaggle account, a Hugging Face token and an empty GitHub repository.
- Time to review 200 test questions (Phase 1) and score 100 answers (Phase 4).

---

## 10. Verification

| Level | How |
|---|---|
| Python | `uv run pytest`: metrics, chunker, leakage, dataset schemas |
| Android logic | `./gradlew test`: chunker and RRF golden files, catalog parsing |
| On device | `./gradlew connectedAndroidTest`: tokenizer golden files, SQLite, FTS5, vectors, encoder output, LLM load and unload |
| Size | CI fails if the APK or any pack exceeds its limit in section 3.1 |
| Performance | `bench` module on three phones, JSON pulled by `adb` into `reports/` |
| Models | `python -m cortex_ml.evaluate --config ...` rebuilds each table |
| Offline | Full workflow in airplane mode, plus a zero-traffic check with the network on |

**End-to-end acceptance on the 3-4 GB phone:** install the APK -> import 20 documents -> keyword search works with no models -> download Core, interrupt it and resume -> airplane mode -> ask a question -> cited answer opens the correct page -> ask something unanswerable -> the app says it was not found -> delete a document -> it is gone from search.

---

## Sources

- Models: [Granite embedding small r2](https://huggingface.co/ibm-granite/granite-embedding-small-english-r2), [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), [Ettin-32M](https://huggingface.co/jhu-clsp/ettin-encoder-32m), [Granite-4.0-350M](https://huggingface.co/ibm-granite/granite-4.0-350m-GGUF), [SmolLM2-135M](https://huggingface.co/unsloth/SmolLM2-135M-Instruct-GGUF), [Qwen3-0.6B](https://huggingface.co/unsloth/Qwen3-0.6B-GGUF), [Qwen3.5-0.8B](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF), [LFM2.5-350M license](https://huggingface.co/LiquidAI/LFM2.5-350M/blob/main/LICENSE)
- Size: [The Vocabulary Tax](https://arxiv.org/abs/2611.19913), [ONNX Runtime Android package](https://repo1.maven.org/maven2/com/microsoft/onnxruntime/onnxruntime-android/1.32.0/)
- Runtime: [llama.cpp Android](https://github.com/ggml-org/llama.cpp/blob/master/docs/android.md), [llama.cpp encoder conversion](https://github.com/ggml-org/llama.cpp/blob/master/conversion/bert.py), [BundledSQLiteDriver](https://developer.android.com/reference/androidx/sqlite/driver/bundled/BundledSQLiteDriver), [sqlite-vec](https://alexgarcia.xyz/sqlite-vec/features/vec0.html)
- Platform: [16 KB pages](https://developer.android.com/guide/practices/page-sizes), [developer verification](https://developer.android.com/developer-verification), [Unsloth Qwen3.5 guide](https://unsloth.ai/docs/de/modelle/qwen3.5/fine-tune), [Kaggle quota, third party](https://gpuperhour.com/blog/free-cloud-gpus-and-credits)
