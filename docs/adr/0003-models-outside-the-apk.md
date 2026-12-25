# 0003: Models are downloads with hard size limits

**Status:** accepted, 2026-12-25

**Decision.** The APK contains no model. The app is useful without one (import and keyword search), and
each person downloads the smallest pack that does what they want.

| Item | Limit |
|---|---:|
| APK | 20 MB |
| Core pack (search, tags, short answers) | 40 MB |
| Lite generator | 185 MB |
| Standard generator | 340 MB |

CI fails when a limit is exceeded. Raising one needs a new decision record.

**Why.** Small size and low-end phones are the main product requirement. Models of about 2B parameters
were dropped: they need about 1.3 GB of RAM before overhead.

**How the limits are met.** Unused vocabulary is trimmed before fine-tuning. In the stock files, the
word table is 33% (Qwen3-0.6B), 37% (Granite-350M) and 41% (Qwen3.5-0.8B) of the download, and it covers
many languages that version 1 does not support.

**Risk.** Trimming can hurt quality or change how text is split. Gate G1 compares every trimmed model
with its original.
