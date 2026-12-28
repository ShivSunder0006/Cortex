# 0009: Compare three offline readers for scanned PDFs

**Status:** accepted, 2026-12-25. Phase 3 [experiment J](../plans/roadmap.md#7-experiments) decides which reader to ship per phone.

**Decision.** Each PDF page takes the cheapest path that works:

1. **The page has usable text:** PdfBox-Android extracts it without a model. This also keeps the page number, so a citation can
   open the right page.
2. **The page is a scan, or its text is unreadable:** Android renders the page for the selected reader.
3. **The reading is uncertain:** show the original page with a "may contain reading errors" warning.

A page counts as a scan if it has almost no text but a large picture. Its text counts as unreadable if most of it is not
words, which happens with old non-Unicode fonts, common in older Hindi PDFs. All of this runs in the isolated parser
process of [decision 0005](0005-separate-processes.md).

## Experiment J: which reader works on each phone?

Test all three readers in airplane mode on **3 GB, 4 GB and 6 GB** Android phones. Run one reader at a time.
Record the exact phone, Android version, runtime, model revision, quantization, prompt and image settings.
Count all files needed from a clean install. [Decision 0008](0008-generators.md) chose Qwen3-0.6B for Standard,
so Qwen3.5 needs its own download.

| Reader | What the timed import includes | Use case to check |
|---|---|---|
| PP-OCRv5 mobile | Text detector and both English and Devanagari readers (about 20.3 MB of weights) | Clean print, mixed scripts and reading order |
| [Qwen3.5-0.8B](https://huggingface.co/ggml-org/Qwen3.5-0.8B-GGUF/tree/main) | Language model and vision encoder, prompted to transcribe the page verbatim | Dense pages, skipped or invented lines |
| [PaddleOCR-VL-1.5](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.5) | Layout detection, vision encoder, decoder and page assembly | Columns, tables and formulas |

### Pages and queries

Freeze the fixtures, verified transcripts, reading order, table cells, queries and expected document/page IDs before scoring.
Use 60 distinct pages. The 20 digital pages with usable text are controls. Verify that they bypass all three readers and
citations open the right page. Score the other 40 separately.

| Use case | Clean scans | Phone photos | Check |
|---|---:|---:|---|
| Notes and letters | 5 | 5 | Names, dates and amounts |
| Articles with multiple columns | 5 | 5 | Reading order, missing and invented lines |
| Invoices and tables | 5 | 5 | Values attached to the right row and column |
| Worksheets | 5 | 5 | Formulas, symbols and units |

Within each group of five, use two English, two Hindi and one mixed-script page. Include skew, shadows and blur
among the photos. Write two answerable queries per image page, each with one correct page. Keep the same corpus,
chunker, search model and queries for every reader. Index verified text first to measure search quality with perfect input.

### Results and selection

Publish the raw runs and a summary in `reports/pdf/`. For each reader and phone, show totals and separate results by
use case, capture method and language. Include sample counts and the change from verified text.

- **Search:** Hit@1 and Hit@5 over the 80 queries. A hit requires the correct document and page among the first
  one or five distinct pages. Count queries for failed pages as misses. Check that each citation opens its source.
- **Reading:** character error rate after Unicode NFC and whitespace normalization, omitted and invented lines,
  correctly ordered blocks, exact table cells at their row and column, and exact formulas. Report missing pages as
  empty text. Review invented lines against the image.
- **Phone performance:** time from rendering through text extraction, including layout and decoding. Report cold start
  separately, then median and p95 seconds per page over three warm passes, peak total app PSS across processes,
  failed pages, timeouts, process deaths and total download MB. Rotate reader order across passes.

Before running, commit the fixture manifest, model settings, timeout and per-phone latency and memory limits.
Record incompatible builds or out-of-memory failures in the comparison. A reader must finish all pages offline
within the phone's limits and meet the [engine](0002-one-inference-engine.md) and [pack](0003-models-outside-the-apk.md)
rules to ship. Report any required exception separately.

On each phone, shortlist eligible readers within **2 percentage points** of the best overall Hit@5. Compare paired
results by resampling pages with both queries together. If the 95% interval crosses the two-point loss limit or
a use case shows a clear regression, expand that slice with fresh pages before choosing. Prefer the smallest
download among qualifying readers, then lower p95 latency. If none qualifies, record the blocker for that phone.

## Earlier candidates and costs

Sizes are for 8-bit files, or as published where noted.

| Model | Size | License | Problem for Cortex |
|---|---:|---|---|
| Sarvam Vision, 3B, 22 Indian languages and English | not published | No weights on Sarvam's Hugging Face page | Offered as an online service, so it cannot run offline |
| Chitrapathak-2 (Krutrim), 10 Indian languages and English | 8.1 GB as published, about 2 GB at 4 bits [estimate] | Research use only | License and size |
| Patram-1.5 (BharatGen), 7.8B | 15.5 GB as published | Apache-2.0 | English only, and far too large |
| Granite-Docling, 258M | 282 MB | Apache-2.0 | English only |

- Vision models may help with tables, formulas and messy pages. They generate text, so they can
  invent words. A [test on over 100 scripts](https://arxiv.org/abs/2604.12978) found this for scripts they know badly. In
  a tool that cites sources, a made-up line is worse than a visible reading error.

**What it costs**
- OCR needs an engine. ONNX Runtime adds about 14 MB, and the app is 6.85 MB with a 20 MB limit, so it does not fit.
  Phase 3 first has to test a smaller one, such as ncnn.
- **Fallback: Google ML Kit,** about 4 MB per script, with Devanagari available. The pictures stay on the phone, but
  it sends usage data to Google. That breaks our rule of no app traffic, so it would need its own decision.

Sources: [Sarvam Vision](https://www.sarvam.ai/blogs/sarvam-vision),
[Chitrapathak-2](https://huggingface.co/krutrim-ai-labs/Chitrapathak-2),
[Patram-1.5](https://huggingface.co/bharatgenai/Patram1.5-7B),
[Granite-Docling files](https://huggingface.co/ggml-org/granite-docling-258M-GGUF),
[PP-OCRv5 English](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec) and
[Devanagari](https://huggingface.co/PaddlePaddle/devanagari_PP-OCRv5_mobile_rec),
[ML Kit size](https://developers.google.com/ml-kit/vision/text-recognition/v2/android) and
[data it sends](https://developers.google.com/ml-kit/android-data-disclosure).
