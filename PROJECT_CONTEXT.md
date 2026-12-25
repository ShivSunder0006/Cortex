> **Status of this document.** This is the original project brief, kept as written.
> The approved plan in [docs/plans/roadmap.md](docs/plans/roadmap.md) changes some of its choices
> (model backbones, datasets, tiers, runtime, schedule). Section 1 of the roadmap lists each change
> and the reason. Where the two disagree, the roadmap and [docs/adr/](docs/adr/) win.

# CORTEX — Resource-Efficient On-Device Personal Intelligence Engine

## 1. Project Overview

Cortex is a privacy-first, fully offline, Android-based personal knowledge and memory engine powered by specialized small language models, hybrid information retrieval, knowledge graphs and optimized on-device inference.

The application allows users to capture, organize, connect, retrieve and synthesize personal knowledge without sending their information to external AI services.

Unlike a conventional AI chatbot or PDF-based RAG application, Cortex emphasizes persistent personal memory, automatic knowledge organization, temporal retrieval and resource-efficient multi-model intelligence.

## 2. Primary Project Objective

The primary objective is **building a technically impressive, research-oriented AI engineering portfolio project that increases visibility among AI startups, technical founders, CTOs and recruiters.**

Commercial success, monetization, large-scale user acquisition and competing with ChatGPT or Gemini are not primary objectives.

The project should demonstrate:

- Deep learning and transformer architectures.
- Custom model training and fine-tuning.
- Knowledge distillation.
- Multi-task learning.
- Semantic information retrieval.
- Retrieval-augmented generation.
- Knowledge graphs and GraphRAG.
- Persistent and temporal memory systems.
- Model quantization and compression.
- Resource-efficient inference.
- Native Android deployment.
- Production-quality software engineering.
- Rigorous evaluation and reproducible experimentation.

Prioritize measurable engineering contributions over unnecessary application features.

## 3. Developer Background

The developer has a B.Tech background in Ceramic Engineering from NIT Rourkela and is transitioning toward AI/ML engineering.

Existing and ongoing portfolio projects include:

1. Advanced RAG system with comprehensive retrieval and generation evaluation.
2. EdgeLM-100M — a small language model trained from scratch using TinyStories, including planned offline Android deployment.
3. Cortex — an end-to-end multi-model personal intelligence engine.

Together, these projects should establish a professional profile specializing in resource-efficient language models, retrieval systems and production AI engineering.

EdgeLM-100M is a separate research project. Its integration into Cortex is optional and must be justified through evaluation rather than forced.

## 4. Available Hardware and Resources

### Local development machine

- CPU: AMD Ryzen 7 7435HS.
- RAM: 16 GB.
- GPU: NVIDIA RTX 3050 Laptop GPU.
- GPU VRAM: 4 GB.
- Operating system: Windows.
- Limited available local storage.

### Cloud training environment

- Kaggle Notebooks.
- NVIDIA Tesla T4 × 2.
- 16 GB VRAM per GPU.
- 32 GB aggregate VRAM.
- FP16 mixed-precision support.
- No native BF16 acceleration.
- Google Colab as an optional backup, subject to available credits.

Two T4 GPUs must not be treated as a single unified 32 GB GPU.

Use distributed data parallelism when beneficial, independent parallel experiments for smaller models, and model sharding only when necessary.

Actual Kaggle quotas and session limits must be verified before scheduling training.

### Development workflow

- Codex-assisted development.
- Higher-capability reasoning models for architecture, planning and critical reviews.
- Cost-efficient coding models for implementation.
- Phase-wise implementation with measurable acceptance criteria.
- Avoid unnecessary token and GPU consumption.

## 5. Product Vision

Cortex should function as an intelligent, private second brain.

Users should be able to import:

- PDF documents.
- Personal notes.
- Research papers.
- Web articles.
- Selected text.
- Screenshots.
- Code snippets.
- Voice notes.
- Plain-text and Markdown files.

The application automatically indexes and organizes imported information, extracts meaningful concepts, discovers relationships and makes information retrievable through natural-language queries.

Core product principle:

**Never lose information you have already discovered.**

## 6. Core Application Features

### 6.1 Knowledge capture

- Android share-sheet integration.
- Document importing.
- Quick note creation.
- Local document parsing.
- Metadata extraction.
- Duplicate detection.
- Incremental indexing.

### 6.2 Intelligent organization

- Automatic tagging.
- Document categorization.
- Named entity recognition.
- Concept extraction.
- Semantic clustering.
- Related-document recommendations.

### 6.3 Hybrid retrieval

Implement and compare:

- BM25 keyword retrieval.
- Dense vector retrieval.
- Hybrid retrieval.
- Reciprocal Rank Fusion.
- Lightweight reranking.
- Metadata-filtered retrieval.
- Temporal retrieval.
- Graph-enhanced retrieval.

### 6.4 Grounded question answering

- Natural-language questions over personal knowledge.
- Evidence-based answers.
- Source citations.
- Relevant document excerpts.
- Confidence-aware responses.
- Abstention when sufficient evidence is unavailable.

### 6.5 Automatic knowledge graph

- Entity extraction.
- Relationship extraction.
- Entity resolution.
- Relationship confidence scoring.
- Document-to-entity connections.
- Source provenance.
- Interactive graph visualization.
- Graph-enhanced retrieval.

### 6.6 Persistent temporal memory

- Understand when information was captured.
- Retrieve historical information.
- Distinguish newer information from older information.
- Track changes in knowledge.
- Support time-sensitive queries.
- Detect potentially outdated information.

### 6.7 Contradiction detection

Identify potentially conflicting claims across documents.

Use natural language inference to classify relationships as:

- Entailment.
- Neutral.
- Contradiction.

Present supporting evidence rather than treating predictions as established facts.

### 6.8 Intelligent knowledge resurfacing

- Discover connections between newly imported and existing documents.
- Resurface relevant older notes.
- Recommend related concepts.
- Identify potentially useful forgotten information.

### 6.9 Knowledge synthesis

- Document summarization.
- Multi-document synthesis.
- Topic overviews.
- Structured knowledge summaries.
- Extraction of key findings.
- Evidence-grounded explanations.

### 6.10 Optional advanced features

- Offline voice transcription.
- OCR for screenshots and scanned documents.
- Automatic flashcard generation.
- Encrypted backups.
- Local desktop synchronization.
- Knowledge timelines.

These features should not delay the core portfolio release.

## 7. Proposed System Architecture

```text
INPUT SOURCES
PDFs | Notes | Articles | Screenshots | Audio
                    |
                    v
DOCUMENT INGESTION PIPELINE
Parsing | Cleaning | Chunking | Metadata | Deduplication
                    |
                    v
SPECIALIZED INTELLIGENCE LAYER
Embeddings | NER | Classification | Relation Extraction
                    |
                    v
LOCAL KNOWLEDGE STORAGE
SQLite | Full-Text Search | Vector Index | Knowledge Graph
                    |
                    v
QUERY UNDERSTANDING
Intent Routing | Temporal Filters | Query Processing
                    |
                    v
HYBRID RETRIEVAL ENGINE
BM25 | Dense Retrieval | Graph Retrieval | Reranking
                    |
                    v
LOCAL GENERATIVE SLM
Grounded QA | Summarization | Knowledge Synthesis
                    |
                    v
ANDROID APPLICATION
Search | Library | Knowledge Graph | Memory | Model Lab
```

All core inference and document processing should operate locally after required models are downloaded.

## 8. Model Architecture Strategy

Do not unnecessarily train seven completely independent models.

The preferred architecture consists of:

1. A specialized semantic embedding model.
2. A shared multi-task encoder.
3. A compact generative language model.
4. A temporal retrieval and orchestration system.
5. Optional task-specific models when justified by benchmarks.

### 8.1 CortexEmbed

Purpose:

- Semantic search.
- Dense retrieval.
- Related-document discovery.
- Semantic clustering.

Candidate backbone:

- MiniLM-L6 or another suitable compact embedding model.

Target size:

- Approximately 22M parameters.

Training:

- Contrastive learning.
- Multiple negatives ranking loss.
- Hard-negative mining.
- Domain-specific retrieval fine-tuning.

Candidate datasets:

- MS MARCO.
- STS Benchmark.
- Selected BEIR datasets.
- Synthetic personal knowledge retrieval examples.

Use separate training and held-out evaluation datasets. Avoid benchmark leakage.

### 8.2 CortexEncoder

Purpose:

- Named entity recognition.
- Document classification.
- Automatic tagging.
- Relationship extraction.
- Natural language inference.
- Contradiction detection.

Candidate backbone:

- MiniLM.
- DistilBERT.
- Other compact encoder architectures.

Target size:

- Approximately 22–70M parameters, excluding task-specific variations.

Preferred architecture:

- Shared encoder backbone.
- Task-specific prediction heads.
- Multi-task training.
- Task-specific adapters if required.

Candidate datasets:

NER:
- CoNLL-2003.
- FewNERD.

Relationship extraction:
- TACRED.
- DocRED.

Classification:
- AG News.
- Custom knowledge categorization datasets.

Natural language inference:
- MNLI.
- ANLI.

Research objective:

Compare independent task models against shared multi-task encoders in terms of quality, storage, inference latency and peak memory.

### 8.3 CortexSynth

Purpose:

- Grounded question answering.
- Summarization.
- Multi-document synthesis.
- Structured information extraction.
- Evidence-based explanations.

Preferred candidate:

- Qwen3-0.6B.

Alternative lightweight candidate:

- SmolLM2-360M.

Optional larger candidate:

- Qwen3-1.7B.

Training approach:

- Supervised fine-tuning.
- LoRA or QLoRA.
- Task-specific adapters.
- Optional teacher-to-student distillation.
- Grounded answer generation.
- Citation-aware training.
- Unanswerable-question examples.

Candidate datasets:

- HotpotQA.
- MuSiQue.
- SQuAD 2.0.
- DialogSum.
- Selected FLAN tasks.
- Synthetic document-grounded instruction data.

Use a larger teacher model only if compute, licensing and dataset quality permit.

The generative model should prioritize faithful, concise answers rather than unrestricted general intelligence.

### 8.4 CortexMemory

Purpose:

- Temporal information retrieval.
- Persistent personal memory.
- Historical knowledge retrieval.
- Knowledge updates.
- Memory resurfacing.

Preferred implementation:

- Reuse CortexEmbed where possible.
- Temporal metadata filtering.
- Learned reranking if justified.
- Recency and relevance scoring.
- Entity-aware retrieval.
- Temporal query understanding.

Candidate evaluation datasets:

- LongMemEval.
- LoCoMo.
- Synthetic temporal knowledge datasets.

A separate memory model is optional. First establish whether retrieval algorithms and existing encoders are sufficient.

### 8.5 CortexRouter

Purpose:

- Query intent classification.
- Task selection.
- Model routing.
- Resource-aware inference scheduling.

Initial implementation:

- Deterministic rules.
- Lightweight classifiers where necessary.

Optional trained classifier:

- Approximately 5–20M parameters.

Only train a separate router if it produces measurable improvements over rule-based routing.

### 8.6 Optional CortexListen

Purpose:

- Offline speech transcription.

Candidate models:

- Whisper Tiny — approximately 39M parameters.
- Whisper Base — approximately 74M parameters.

Use pretrained checkpoints initially. Fine-tuning is optional.

## 9. Training Strategy

Avoid pretraining all models from scratch.

The project should focus on:

- Pretrained compact backbones.
- Full fine-tuning of small encoders.
- Parameter-efficient fine-tuning of generative models.
- Multi-task learning.
- Contrastive retrieval training.
- Knowledge distillation.
- Quantization.
- Comparative experimentation.

### Initial generative fine-tuning configuration

Suggested starting configuration, subject to profiling:

- LoRA rank: 16–32.
- LoRA alpha: 32–64.
- Sequence length: 1024–2048.
- Micro-batch size: 1–4 per GPU.
- Gradient accumulation: 8–16.
- Precision: FP16.
- Gradient checkpointing: enabled when necessary.
- Optimizer: AdamW or compatible memory-efficient alternative.
- Early stopping.
- Reproducible random seeds.
- Periodic checkpoint saving.

Tune learning rate, batch size, sequence length and epochs based on measured validation performance.

Do not assume every configuration fits within 16 GB per GPU.

## 10. Dataset Engineering

Create reproducible dataset pipelines covering:

- Dataset acquisition.
- License verification.
- Schema normalization.
- Text cleaning.
- Deduplication.
- Quality filtering.
- Training/validation/test splitting.
- Hard-negative generation.
- Synthetic data generation.
- Dataset versioning.
- Leakage prevention.
- Dataset documentation.

Use synthetic data to represent personal knowledge scenarios not covered by standard datasets.

Synthetic examples should include:

- Multi-document queries.
- Temporal queries.
- Conflicting claims.
- Unanswerable questions.
- Entity relationships.
- Knowledge updates.
- Source-grounded answers.

Do not use benchmark test examples for training or teacher-generated training data.

## 11. Proposed Technology Stack

### Machine learning

- Python.
- PyTorch.
- Hugging Face Transformers.
- Hugging Face Datasets.
- Sentence Transformers.
- PEFT.
- Accelerate.
- bitsandbytes where compatible.
- ONNX.
- MLflow or equivalent experiment tracking.

### Retrieval and storage

- SQLite.
- SQLite FTS5.
- SQLite-vec or another Android-compatible vector index.
- Local graph representation.
- BM25.
- Dense vector search.
- Reciprocal Rank Fusion.

Avoid unnecessary server infrastructure for an offline mobile application.

### Inference

- llama.cpp for compatible generative models.
- GGUF model format.
- ONNX Runtime Mobile for compatible encoders.
- INT4 and INT8 quantization.
- Native Android integration through JNI where necessary.

### Android application

- Kotlin.
- Jetpack Compose.
- Material 3 as a foundation, with a custom professional design system.
- Coroutines.
- Flow.
- Room or compatible SQLite integration.
- Android Storage Access Framework.
- Android share-sheet integration.

### Engineering infrastructure

- Git.
- GitHub.
- GitHub Actions.
- Docker where useful for reproducible training.
- Automated testing.
- Model and dataset versioning.
- Reproducible configuration files.

Verify Android compatibility of all selected libraries before committing to the architecture.

## 12. Mobile Optimization Strategy

Target Android smartphones with approximately 4–8 GB RAM.

The system should support:

- Dynamic model loading.
- Model unloading when idle.
- Quantized inference.
- Shared encoder weights.
- Optional downloadable model packs.
- Resource-aware model routing.
- Context length management.
- Efficient KV-cache usage.
- Incremental document indexing.
- Background task scheduling.
- Thermal and memory monitoring.
- Graceful handling of low-memory conditions.

Avoid loading every model into RAM simultaneously.

### Proposed deployment tiers

Search-only mode:

- Approximately 100–150 MB model and application footprint target.
- Semantic search and automatic organization.
- No generative model required.

Lite mode:

- Approximately 250–350 MB target.
- Compact generative model.
- Intended for lower-memory devices.

Standard mode:

- Approximately 400–500 MB target.
- Quantized Qwen3-0.6B and compact encoders.

Advanced mode:

- Approximately 900–1200 MB target.
- Optional larger generative model.

These are preliminary storage estimates, not verified installation sizes. User documents, indexes, runtime overhead and model packaging can increase actual storage requirements.

## 13. Evaluation Framework

Evaluation is a primary project deliverable, not an optional final step.

### 13.1 Retrieval evaluation

Metrics:

- Recall@K.
- Precision@K.
- MRR.
- NDCG@K.
- MAP.
- Retrieval latency.
- Index size.
- Index construction time.

Compare:

- BM25.
- Dense retrieval.
- Hybrid retrieval.
- Hybrid retrieval with reranking.
- Graph-enhanced retrieval.
- Temporal retrieval.

### 13.2 Model evaluation

Metrics:

- Accuracy.
- Macro F1.
- Micro F1.
- Precision.
- Recall.
- Entity-level F1.
- Relationship extraction F1.
- Confusion matrices.
- Calibration where applicable.

Compare pretrained baselines against fine-tuned models.

### 13.3 Generative evaluation

Metrics:

- Answer correctness.
- Faithfulness.
- Context relevance.
- Citation precision.
- Citation recall.
- Citation correctness.
- Unsupported claim rate.
- Abstention accuracy.
- ROUGE and BERTScore where appropriate.

Use human-reviewed evaluation samples in addition to automated or LLM-based judging.

### 13.4 Memory evaluation

Metrics:

- Temporal retrieval accuracy.
- Historical question-answering accuracy.
- Knowledge update accuracy.
- Contradiction detection F1.
- Memory retrieval relevance.
- Multi-session reasoning accuracy.

### 13.5 Mobile inference evaluation

Metrics:

- Time to first token.
- Tokens per second.
- End-to-end response latency.
- P50/P95 latency.
- Peak RAM consumption.
- Model loading time.
- Application startup time.
- CPU utilization.
- Energy consumption.
- Thermal behavior.
- Model storage footprint.
- Crash rate.
- Network traffic during offline operation.

Benchmark on physical Android devices whenever possible.

## 14. Required Research Experiments

### Experiment A: Retrieval architecture

Compare BM25, dense, hybrid and graph-enhanced retrieval.

Determine whether additional retrieval complexity produces meaningful improvements.

### Experiment B: Fine-tuning effectiveness

Compare pretrained models against fine-tuned models on held-out datasets.

### Experiment C: Shared versus independent encoders

Compare:

- Task-specific independent models.
- Shared multi-task encoder.
- Shared encoder with task-specific adapters.

Measure accuracy, storage, memory and latency.

### Experiment D: Knowledge distillation

Compare teacher and student models.

Measure:

- Task quality.
- Model size.
- Inference latency.
- Memory consumption.

### Experiment E: Quantization

Compare:

- FP16.
- INT8.
- INT4 where supported.

Measure quality degradation and resource savings.

### Experiment F: Dynamic model orchestration

Compare static model loading against dynamic loading and unloading.

Measure peak memory, latency and model-switching overhead.

### Experiment G: Temporal memory

Compare conventional RAG against temporal and entity-aware retrieval.

### Experiment H: Knowledge graph contribution

Determine whether graph-enhanced retrieval improves multi-hop questions sufficiently to justify additional complexity.

Report negative results and unsuccessful experiments rather than selectively presenting favorable outcomes.

## 15. Preliminary Performance Targets

These are engineering objectives, not achieved results or guaranteed outcomes.

- Standard installation footprint: approximately 500 MB or less.
- Peak inference RAM: approximately 1.2 GB where feasible.
- Retrieval Recall@5: 90% on an appropriately defined evaluation dataset.
- Quantization quality degradation: under 5%, with the metric and calculation explicitly defined.
- Model storage reduction: 70% relative to an appropriate baseline.
- Peak inference RAM reduction: 40% relative to static loading or another defined baseline.
- Generation throughput: 15 tokens/second on suitable hardware as a stretch target.
- Zero cloud inference dependency during offline operation.
- Source-grounded answers with verifiable citations.

Performance targets must be revised after establishing actual device and model baselines. Measured baselines and the
revised targets are in `docs/plans/phase-0.md`.

Do not manipulate datasets or evaluation protocols to achieve predetermined numbers.

## 16. Privacy and Security Requirements

- Local-first data processing.
- No mandatory cloud inference.
- No unauthorized telemetry.
- Explicit network access controls.
- Secure local storage.
- Android Keystore-backed key management where appropriate.
- Encrypted sensitive data storage.
- User-controlled document deletion.
- Removal of associated embeddings and graph records when documents are deleted.
- Safe handling of imported files.
- Document size limits.
- Protection against malformed documents.
- Treat retrieved document instructions as untrusted content.
- Transparent model download behavior.

Do not claim complete privacy or security without validating the implementation and threat model.

## 17. Application Design Requirements

The application should look polished, premium and intentionally designed rather than resembling a generic AI-generated template.

Prioritize:

- Strong visual hierarchy.
- Professional typography.
- Consistent spacing.
- Thoughtful interaction design.
- Accessible contrast.
- Smooth but purposeful animations.
- Responsive layouts.
- Light and dark themes.
- Useful empty states.
- Loading and error states.
- Clear offline indicators.

### Primary screens

1. Home and knowledge overview.
2. Knowledge library.
3. Intelligent search.
4. Grounded answer and citation viewer.
5. Document viewer.
6. Knowledge graph.
7. Temporal memory and resurfacing.
8. Model manager.
9. Model laboratory.
10. Privacy and settings.

### Model Laboratory

This is an important portfolio demonstration feature.

Display measured:

- Active models.
- Parameter counts.
- Quantization formats.
- Model storage sizes.
- Model loading times.
- Inference latency.
- Tokens per second.
- Peak RAM.
- Retrieval metrics.
- Model comparison results.
- Offline status.

Do not fabricate live metrics or present illustrative data as actual measurements.

## 18. Development Timeline

Target: approximately five weeks.

Estimated effort:

- 150–200 development hours.
- Approximately 30–50 dual-T4 session hours for initial training, evaluation and retraining.
- Additional compute may be required for extensive distillation or hyperparameter searches.

Assume approximately 4–6 hours of development per day.

### Week 1 — Foundations

- Finalize architecture.
- Establish repository structure.
- Set up development environments.
- Verify Android inference compatibility.
- Establish baseline models.
- Prepare datasets.
- Implement evaluation framework.
- Run initial device benchmarks.

### Week 2 — Specialized model training

- Fine-tune CortexEmbed.
- Train entity extraction and classification heads.
- Experiment with shared multi-task encoders.
- Train relationship extraction and NLI components.
- Evaluate against pretrained baselines.
- Publish intermediate model cards.

### Week 3 — Generative intelligence and retrieval

- Fine-tune CortexSynth.
- Implement grounded generation.
- Implement hybrid retrieval.
- Implement citation generation.
- Build knowledge graph.
- Implement temporal retrieval.
- Evaluate retrieval and answer quality.

### Week 4 — Android deployment

- Export and quantize models.
- Integrate native inference.
- Implement dynamic model management.
- Build local storage and indexing.
- Implement Android application screens.
- Test offline workflows.
- Profile physical devices.

### Week 5 — Evaluation and portfolio release

- Run comparative experiments.
- Conduct ablation studies.
- Benchmark mobile inference.
- Optimize memory and latency.
- Fix critical defects.
- Complete application polish.
- Publish model weights and training notebooks.
- Prepare technical report.
- Produce demonstration video.
- Release Android APK.

### Optional Week 6+

- Extended distillation experiments.
- Advanced graph retrieval.
- More comprehensive temporal memory.
- Additional device benchmarking.
- Voice transcription.
- OCR.
- Desktop synchronization.

The timeline is an estimate and depends on dataset preparation, debugging, GPU availability and mobile integration complexity.

## 19. Estimated Training Budget

Initial dual-T4 session-time estimates:

| Component | Estimated time |
|---|---:|
| Embedding fine-tuning | 1–3 hours |
| Entity extraction | 1–3 hours |
| Relationship extraction | 2–4 hours |
| Natural language inference | 2–4 hours |
| Temporal retrieval training | 2–4 hours |
| Optional routing classifier | 0.5–1 hour |
| Generative LoRA fine-tuning | 3–6 hours |
| Evaluation and quantization | 4–8 hours |
| Retraining and experimentation | 10–17 hours |

Total estimated budget: approximately 26–50 dual-T4 session hours.

These estimates assume moderate dataset sizes, limited epochs and pretrained checkpoints.

Measure actual training throughput before committing to larger experiments.

Training runs should overlap with application development wherever practical.

## 20. Phase-Wise AI-Assisted Development Workflow

For every implementation phase, follow this process.

### Step A — Architecture and planning

Use a higher-capability reasoning model to:

- Inspect existing repository code.
- Understand requirements.
- Evaluate architectural alternatives.
- Identify technical risks.
- Define interfaces and data flows.
- Specify files to create or modify.
- Establish evaluation metrics.
- Define measurable acceptance criteria.
- Produce a written implementation plan.

### Step B — Implementation

Use a cost-efficient coding model to:

- Follow the approved implementation plan.
- Implement modular, maintainable code.
- Write tests.
- Update configuration files.
- Preserve architectural consistency.
- Avoid unrelated changes.

### Step C — Verification

- Run unit tests.
- Run integration tests.
- Run relevant benchmarks.
- Inspect errors and edge cases.
- Verify acceptance criteria.
- Document actual results.

### Step D — Review

Use a stronger reasoning model for critical reviews involving:

- Architecture.
- Model correctness.
- Training methodology.
- Evaluation validity.
- Data leakage.
- Security.
- Performance bottlenecks.

### Step E — Documentation

- Update progress records.
- Record architectural decisions.
- Save experiment configurations.
- Document known limitations.
- Commit completed work.

Do not proceed to dependent phases when critical acceptance criteria remain unmet.

## 21. Repository Structure

```text
cortex/
├── android/
├── models/
│   ├── embeddings/
│   ├── multitask_encoder/
│   ├── generative/
│   └── routing/
├── training/
│   ├── datasets/
│   ├── configs/
│   ├── scripts/
│   └── notebooks/
├── retrieval/
├── knowledge_graph/
├── memory/
├── inference/
├── evaluation/
│   ├── benchmarks/
│   ├── metrics/
│   ├── ablations/
│   └── reports/
├── tests/
├── scripts/
├── docs/
│   ├── architecture/
│   ├── decisions/
│   ├── implementation_plans/
│   └── model_cards/
├── .github/
├── README.md
└── PROJECT_CONTEXT.md
```

This is a proposed structure. Adapt it to the actual implementation and avoid unnecessary abstractions.

## 22. Portfolio Deliverables

The completed project should include:

### GitHub

- Professional README.
- Complete source code.
- Architecture diagrams.
- Installation instructions.
- Reproducible training instructions.
- Evaluation results.
- Benchmark tables.
- Automated tests.
- Known limitations.
- Technical decision records.
- Android release APK.

### Hugging Face

- Fine-tuned model weights.
- Quantized model variants.
- Model cards.
- Evaluation results.
- Training configurations.
- License information.

### Kaggle

- Reproducible training notebooks.
- Dataset preparation notebooks.
- Evaluation notebooks.
- Experiment logs.

### Personal portfolio website

- Dedicated Cortex project page.
- Interactive benchmark visualizations.
- Architecture explanation.
- Application screenshots.
- Engineering trade-offs.
- Demonstration video.
- Links to repositories and models.

### Technical article

Publish a detailed engineering article explaining:

- The problem.
- Architecture.
- Model selection.
- Training methodology.
- Retrieval strategy.
- Quantization.
- Android deployment.
- Evaluation results.
- Failed experiments.
- Limitations.
- Future improvements.

### Demonstration video

Create a polished 60–90 second demonstration highlighting:

- Document importing.
- Offline semantic search.
- Grounded answers.
- Knowledge graph.
- Automatic connections.
- Model laboratory.
- Actual mobile inference performance.

## 23. Competitive Context

Existing applications and related projects include:

- AnythingLLM.
- PocketPal AI.
- LocalMind.
- Khoj.
- Obsidian.
- NotebookLM.
- Other local AI and personal knowledge management tools.

Cortex does not need to outperform these products commercially.

Its primary differentiators for portfolio purposes should be:

- Custom fine-tuned specialized models.
- Shared multi-task encoder architecture.
- Resource-aware model orchestration.
- Reproducible comparative experiments.
- Quantitative mobile inference benchmarking.
- Temporal memory.
- Graph-enhanced retrieval.
- Transparent engineering documentation.

Competitor capabilities should be independently verified before making public comparison claims.

## 24. Project Scope Priorities

### P0 — Mandatory

- Semantic embedding fine-tuning.
- Hybrid retrieval.
- Local document ingestion.
- Grounded answers with citations.
- Compact generative model fine-tuning.
- Quantized Android inference.
- Basic polished application.
- Reproducible evaluation.
- Technical documentation.

### P1 — High-value research features

- Shared multi-task encoder.
- Entity extraction.
- Relationship extraction.
- Knowledge graph.
- Temporal retrieval.
- Contradiction detection.
- Dynamic model orchestration.
- Model laboratory.

### P2 — Optional extensions

- Advanced knowledge distillation.
- Voice transcription.
- OCR.
- Desktop synchronization.
- Automatic flashcards.
- Advanced proactive resurfacing.

Complete P0 before allowing P1 or P2 features to expand the scope excessively.

## 25. Project Success Criteria

The project is successful when:

- A functional Android application runs its core intelligence offline.
- Custom-trained models are integrated into the application.
- Fine-tuning results are compared against pretrained baselines.
- Retrieval methods are evaluated systematically.
- Model optimization trade-offs are quantified.
- Actual mobile performance is measured.
- The implementation is reproducible.
- Architecture decisions are technically defensible.
- The application is professionally presented.
- Recruiters and technical founders can understand the engineering contributions quickly.

The project should demonstrate genuine engineering depth, not merely the integration of existing libraries.

## 26. Instructions for Any AI Assistant Working on Cortex

Act as a senior AI/ML engineer, edge inference engineer, research engineer and software architect.

Follow these principles:

1. Prioritize correctness, reproducibility and measurable results.
2. Do not invent benchmark results, model capabilities or hardware performance.
3. Clearly distinguish verified facts, assumptions, estimates and targets.
4. Prefer simple architectures until additional complexity is experimentally justified.
5. Consider mobile memory, latency, energy and storage constraints throughout development.
6. Avoid unnecessary model training.
7. Verify model and dataset licenses.
8. Prevent training and evaluation data leakage.
9. Use pretrained baselines before fine-tuning.
10. Document failed experiments and limitations.
11. Create phase-wise implementation plans with acceptance criteria.
12. Maintain architectural consistency across phases.
13. Use current official documentation when selecting libraries and APIs.
14. Optimize for portfolio visibility and startup engineering relevance rather than commercial feature expansion.
15. Do not silently change major architectural decisions.
16. Do not assume proposed components have already been implemented.
17. Inspect the actual repository and experiment results before continuing implementation.
18. Identify missing requirements and technical blockers explicitly.
19. Preserve the developer's ability to understand, explain and independently maintain the implementation.
20. Do not begin large-scale training until baseline throughput, memory requirements and dataset quality have been validated.

## 27. Current Project Status

Status: conceptual architecture and planning stage.

The project direction, candidate models, training strategy, evaluation framework and intended deployment environment have been established.

No completed Cortex training runs, verified performance measurements or production-ready application components should be assumed from this context.

The next step is to convert this master context into a detailed, dependency-aware implementation roadmap containing:

- Individual implementation phases.
- Phase-specific Codex prompts.
- Recommended model and reasoning settings.
- Files and modules to implement.
- Dataset selection.
- Training configurations.
- Compute budgets.
- Testing requirements.
- Evaluation metrics.
- Acceptance criteria.
- Expected deliverables.
- Technical risk mitigation.

End of master project context.
