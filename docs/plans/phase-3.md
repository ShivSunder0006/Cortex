# Phase 3: The Android app

> **Model reminder:** Sonnet 5.6 at medium effort for most of this phase. Opus 5.6 at high effort for the database schema,
> pack signing and activation, complete deletion, and resumable indexing. Sonnet 5.6 at medium effort for screens, the design
> system, and Kotlin ports covered by golden files. Why, and how to switch: [model guide](roadmap.md#model-guide-per-phase).

Goal: an app that a person can use. Import documents, search them, get short answers with a source, all without a network and
also on a 3 GB phone. No generated text yet, that is Phase 4. Gate G3 comes from the [roadmap](roadmap.md). Plan written on
2026-12-27. Tasks 1 to 8 are done, except for some checks on real phones.

## Where we start

| Exists | Missing |
|---|---|
| Engine bridge for llama.cpp, tested on phones | Everything a person sees: the current screen is a test bench |
| Keyword and vector search in one query, as a trial with one table | Documents, pages, offsets, migrations, filters |
| Core pack, 39.26 MB, [checked on the S24 FE](phase-2.md#core-files) | Pack download, checks and activation |
| Reference code in Python: cleaning, chunking, search, answer spans | The same in Kotlin |
| APK of 6.85 MB, limit 20 MB | PDF reading, import, background work |

## Differences found between the app and the reference

Read in the code on 2026-12-27. Each would make search results differ from the ones we measured. All are fixed since tasks 1 and 2.

| Topic | Python, measured | App today | Task |
|---|---|---|---|
| What keyword search reads | Title, heading and chunk text | Chunk text only | 2 |
| Equal keyword scores | Lower number first | No fixed order | 2 |
| Offsets | Count Unicode code points | Kotlin counts UTF-16 units | 1 |
| Spaces, letters, lowercase | Python's Unicode rules | Java's and Android's rules, not the same by default | 1 |
| Hindi keywords | Vowel signs are dropped: `दिल्ली` is stored as the pieces `द`, `ल`, `ल` | Same rule, so also imprecise | 2 |

## Gate G3

| Check | Passes if |
|---|---|
| Same tokens | 100% equal over 10,000 texts |
| Same chunks | Identical borders and headings on all golden documents |
| Same search | Identical top 10 on the fixture library, given the same vectors |
| Same answers | Identical spans, scores within 0.001 and identical answer text, given the same model output |
| Works offline | Import, search and open-at-source on a phone of each class, with a test build that has no `INTERNET` permission. On the S24 FE also in airplane mode |
| Scanned PDFs | [Experiment J](../adr/0009-reading-pdfs.md) published in `reports/pdf/`, failed runs included. A reader per phone, or the reason why none qualifies |
| Pack download | Survives a killed process, a lost network and a damaged file. The old pack keeps working until the new one has loaded |
| Deletion | No chunks, vectors, search rows, page text or files left, also after a kill in the middle |
| Size | Release APK at most 20 MB, Core at most 40 MB |

- "Same answers" and "Size" are additions to the roadmap's gate.
- **"Same search" uses fixed vectors on purpose.** Vectors from a 4-bit file on a phone differ slightly from PyTorch, so
  identical results cannot be expected end to end. That difference was measured in Phase 2 (+0.002 nDCG@10, -0.020 to +0.022).
- **Speed is reported, not gated,** except for the search limit in [decision 0004](../adr/0004-sqlite-for-everything.md): 100 ms
  at a realistic library size on the 3 GB phone. Measured at 1,000, 10,000 and 50,000 chunks.

## Decisions

All four are decided as recommended: 1 and 2 on 2026-12-27, [0011](../adr/0011-word-list-in-the-apk.md) and [0012](../adr/0012-sqlite-without-room.md),
3 and 4 on 2026-12-28, [0013](../adr/0013-model-packs.md).

| # | Question | Recommended | Why |
|---|---|---|---|
| 1 | Without a pack there is no tokenizer, but chunk sizes are counted in tokens. How does keyword-only mode split documents? | Put the word list into the APK, without any weights: 1.77 MB, 0.52 MB compressed | Chunks are the same with and without Core. Installing Core only adds vectors, and citations stay valid. Otherwise every document has to be split again |
| 2 | Room, as in the roadmap, or SQLite directly? | SQLite directly, with a small migration runner | The vector table and the hybrid query are written by hand in both cases. One less code generator. Cost: no compile-time check of queries, so each query needs a test |
| 3 | Where are packs downloaded from? | A local test server until publishing is approved | Publishing the weights needs a separate approval and a license. **The phase can be built and pass its gate without it, but nobody else can download Core** |
| 4 | Who holds the signing key? | You, outside the repository, with a backup | Whoever has it can ship models to every phone. The app holds only the public key |

## How it fits together

```text
App process                                     :parser process (isolated, no permissions)
  screens                                         PDF, TXT, MD -> text per page
  import -> copy file -> index job  -- file -->   page -> picture, for scans
  clean -> chunk -> save, keywords work now  <-- text --
  embed in the background -> vectors
  question -> keywords + vectors -> 4 passages -> CortexAnswer -> answer with source
```

**Import is done in two steps.** Keyword search works as soon as the text is saved. Vectors follow in the background, because a
passage takes 0.59 s on the 3 GB phone. A library of 1,000 passages would need about 10 minutes there [estimate].

**Tables:** `document`, `page` (text and how it was read), `chunk` (offsets, page, heading), `chunk_fts`, `chunk_vec`, `pack`,
`index_job`. Each vector table belongs to one `embeddingSpaceId`, and each document stores its `chunkerVersion`, so the app
knows what has to be indexed again.

## Tasks

The order gives a usable app early: after task 5 it can import text and search by keyword.

| # | Task | Done when |
|---|---|---|
| 1 | **Golden files and Kotlin ports:** cleaning, chunking, answer input and spans, keyword queries. One script writes the files from the Python reference | All golden files agree in unit tests, tokens on a device. Texts include Hindi, emoji, code, joined and split accents. **Done on the emulator,** see [below](#golden-files) |
| 2 | **Database:** tables above, migrations, filters by date and type, the fixes from the list of differences | Top 10 equals the reference, including rank fusion, which is part of the SQL query. Each migration has a test. Hindi search compared with and without vowel signs, and English results must not change. **Done, also on the 3 GB phone,** see [below](#database) |
| 3 | **Deletion** | A search of the raw database files and the app's folder finds nothing of a deleted document, also after a kill at each step. **Done, also on the 3 GB phone,** see [below](#deletion) |
| 4 | **Parser process:** TXT, MD, and PDF through PdfBox-Android. Limits on size, pages, time and memory | A set of damaged and hostile files ends in a clear message, and the app keeps running. Page numbers are right. **Done, also on the 3 GB phone,** see [below](#reading-files) |
| 5 | **Import and indexing:** file picker, share sheet, quick notes, saved web text, duplicates by hash, background job | Killed at 20 random moments, it continues without lost or double chunks. Pauses on low memory, heat and low battery. **Done, also on the 3 GB phone,** see [below](#import) |
| 6 | **Design system,** then Library, Search, Document viewer, Home, Settings | Light and dark, large text, TalkBack labels. Every screen has its empty, loading, error and offline state. **Done, also on the 3 GB phone,** see [below](#screens) |
| 7 | **Pack manager:** signed catalog, download that continues, checks, activation, import from a file, device profiler, Models screen | Gate row "Pack download". A changed byte, a wrong signature and an older catalog are refused. **Done on the emulator and the S24 FE.** The Moto G Play is open, see [below](#packs) |
| 8 | **Core in the app:** vectors, hybrid search, short answers with sources, Answer screen | On CortexBench dev the full Kotlin path loses at most 1 point of correct answers against Python with the same model files. **Passed on the emulator and the S24 FE.** The 3 GB phone is open, see [below](#answers) |
| 9 | **Experiment J,** see below | `reports/pdf/` published, reader per phone recorded |
| 10 | **Gate run** on three phones, review in a new session, report | All rows of Gate G3 have evidence |

Notes on single tasks:

- **Task 3:** SQLite can leave deleted text in free pages, in the write-ahead log and in the keyword index. Setting the
  secure-delete options is part of the task, and the raw file search shows whether it worked.
- **Task 5:** Android 15 stops data and media background services after 6 hours a day, and from Android 16 long jobs can use
  up the app's quota. So the job works in small batches that can stop at any time, and does not depend on one long run.
- **Task 7:** the Core pack has three files, not two: the search model, CortexAnswer and its 2 KB answer layer
  (`span_head.safetensors`). They are activated together or not at all, because CortexAnswer has no word list of its own.
- **Task 8:** the limits (-7 and 4, up to two answers) were chosen with 4 passages per question. How the app picks its 4
  passages must match that, for example one per document. Only dev questions are used. The test questions are not touched.
- **Permissions:** `INTERNET` arrives with task 7 and is used only for packs. Saved web text is what another app shares. The app does
  not load web pages itself.

### Golden files

`cortex_ml/export/golden.py` writes them from the Python reference. The Kotlin code is in `android/retrieval`.

| Check | Computer | Emulator, Android 15 |
|---|---|---|
| Character rules, over 250,000 characters | Equal | Equal |
| Cleaning (406 texts), chunks (84 documents), answer words, spans and choices | Equal | Equal |
| Keyword queries (154) | Equal | Not run |
| Tokens and their places, 10,000 texts, with the word list without weights | | Equal |
| Chunks with real token counts, 317 documents, 217 of them from CortexBench dev | | Equal |

- 8,000 of the 10,000 texts are from SQuAD 2.0 validation, 2,000 are random mixes of difficult characters.
- **Two rules in the reference changed,** because Android and Python disagree about rare characters: what counts as a lowercase letter
  and as a digit after "No." or "Fig.". The sentence borders in 17,580 texts, CortexBench among them, stayed the same. So
  `CHUNKER_VERSION` stays 1 and the measured results stay valid.
- **Open:** the same run on the oldest supported Android (9) and on a real phone. Their character tables are different again.
- A Python test fails if the reference changes and the golden files do not.

### Database

The code is in `android/data`: `Migrations.kt`, `Library.kt` and `Search.kt`. It replaces the trial table of Phase 0.

| Check on the emulator, Android 15 | Result |
|---|---|
| Top 10 against Python: 120 searches in 60 documents, with and without vectors and filters, after deleting 4 others | Equal |
| Migrations: only missing steps run, a failed step changes nothing, a newer database is refused | Passed |
| Failed import, deletion, late vectors, search during an import, hostile input | Passed |

**Hindi:** vowel signs now stay inside words, in the app and in Python. Measured on XQuAD, 240 paragraphs:

| | Before | Now |
|---|---|---|
| Hits for 2,000 single Hindi words that do not contain the word | 77% | 0% |
| Single words whose first hit does not contain the word | 30% | 0% |
| 1,190 full Hindi questions, right paragraph first | 90.4% | 89.8%, not a clear difference (43 better, 50 worse) |
| English lists that changed: XQuAD, SQuAD, CortexBench dev, 3,400 questions | | 0 |

**Equally close vectors:** sqlite-vec prefers the last chunk, the reference the first. The query now decides this itself. More than 30
equal vectors at the border of the top 30 could still differ. The Python reference also mixed up some equal vectors through rounding. That is
fixed, and the passages for all 210 CortexBench dev questions stayed the same.

**Speed on the 3 GB phone** (Moto G Play 2021, Android 11, Firebase, 2026-12-28), median in milliseconds. In brackets: 19 of 20
searches were at most this slow. The limit is 100 ms.

| Chunks | Keywords | Vectors | Both | Both, filtered to half |
|---|---|---|---|---|
| 1,000 | 9 | 4 | 11 (12) | 11 |
| 10,000 | 61 | 19 | 78 (95) | 72 |
| 50,000 | 296 | 85 | **380 (464)** | 350 |

- **10,000 chunks fit the limit, 50,000 do not.** 10,000 chunks of 150 words are about 5,000 book pages [estimate]. So the design
  stays, and the limit of [decision 0004](../adr/0004-sqlite-for-everything.md) lies a little above 10,000 chunks on this phone.
- **Keyword search is the slow part,** because very common words match almost every chunk. Leaving them out would be faster, but changes
  the results, so it would need its own measurement on dev questions first.
- Texts and vectors are random, so real ones may differ. Turning the question into a vector is not included.
- All other database tests of task 2, the search and query golden files among them, passed on this phone too.
- **Moved:** the tables `pack` and `index_job` come with tasks 7 and 5, as the next migrations, when it is known what they must hold.
- **Open:** Android 9.
- Firebase Test Lab closes on 2027-09-30. Its replacement is Google's Developer Device Platform.

### Deletion

| Step | If the app is stopped here |
|---|---|
| 1. Remove all rows, search entries and vectors in one transaction. Freed space is overwritten with zeros | The document is still complete |
| 2. Empty the write-ahead log, which holds old copies of the pages | The document is gone. The next start repeats this step |
| 3. Delete the imported file, `cortex.db-files/<hash of the content>` | The next start removes files without a document |

- **Test:** 40 documents with rare words in the title, heading, text, hash and file. After deleting 20 of them, the raw bytes of all
  files hold none of their words, word endings or vectors, and the other 20 are still complete.
- **Counter-check:** with either of the two secure-delete options switched off, the same search does find leftovers.
- **Kills are simulated:** the files are copied after each step and opened again, which is what a stopped app leaves behind.
- **Real phone:** all 16 database tests of that day passed on the Moto G Play (Android 11, 2026-12-28).
- **Open:** Android 9.
- **Limit:** this covers the app's files. The flash memory of a phone can keep old copies that no app can reach or erase. They are
  protected only by Android's own file encryption.

### Reading files

The code is in `android/parser`. Each document gets a new process without permissions or access to the app's files. The app hands
it the open file and gets back text through a pipe. It checks what arrives, because a hostile file may have taken the process over.

| Limit | Value |
|---|---|
| File size | PDF 300 MB, text 20 MB |
| Pages, text | 5,000 pages, 20 million characters |
| Time | 30 s per page, 2 minutes to open, 2 hours in total. Time in which Android freezes the app does not count |
| Overflow file | 1 GB. PdfBox copies all streams of a PDF, which would otherwise fill the memory |

| State of a page | Meaning |
|---|---|
| `TEXT` | Fine |
| `INCOMPLETE` | Text is kept, but over 10% of the words lack letters, because the PDF does not say what they are |
| `SCAN`, `UNREADABLE` | A picture, or an old Hindi font that pretends to be Latin. For the readers of experiment J |
| `EMPTY`, `DAMAGED` | Nothing on it, or only this page is broken |

| Check on the emulator, Android 15 | Result |
|---|---|
| 11 hostile files: 300 MB packed into 0.3 MB, endless loops, 400,000 nested lists, wrong lengths | Clear end each time, and the next file is read |
| 40 randomly cut or changed files | 22 read, 18 "damaged", none crashed or hung |
| Parser killed while reading, import cancelled, password, certificate, 250 MB scan | Passed |
| 5 real PDFs against pypdf: 2 papers, a tax form, a NIST report, the Indian constitution in Hindi | Right page number on all 473 pages with enough words. 94 to 100% of the words shared |
| Shrunken release build opens a PDF | Passed |

- **Hindi PDFs are a real problem, also without scans.** On 402 of the 403 pages of the constitution, vowel signs are missing in the
  file itself, and pypdf loses them too. Search will miss many words there. Experiment J should include such pages, not only pictures.
- **Words split at the end of a line are joined,** or `representa-tion` would never be found. The hyphen stays where the document
  writes one elsewhere.
- **Size:** the APK grows from 6.86 to 8.95 MB. Bouncy Castle is left out, so PDFs locked with a certificate are refused.
- **Speed on the emulator:** 0.8 s for a tiny PDF, most of it for starting. 64 s for the 403 pages in Hindi. On the Moto G Play: about 1 s for a tiny
  PDF, 6 to 12 s for four of the real ones, and 4 minutes for the Hindi one. Reading can go on at any page after a stop.
- **Not done here:** turning a page into a picture, which comes with experiment J. Text in rotated figures comes out in pieces.
- **Real phone:** all 11 tests passed on the Moto G Play (Android 11, 2026-12-28), with the same 22 and 18 of 40 damaged files. Going on
  at any page was added afterwards and has only run on the emulator.
- **Open:** Android 9. The messages are only in English.

### Import

The code is in `android/indexing`, the queue in `Jobs.kt` of `android/data`.

| Step | If the app is stopped here |
|---|---|
| 1. Copy the file into the app and take its hash. A known hash is not imported again | Nothing was accepted yet. The next start removes the partial copy |
| 2. Read the pages, saved about once per second | Goes on after the last saved page |
| 3. Clean, split, and turn the job into a document in one transaction | Step 3 starts again. 200,000 words take 6 s on the emulator |

| Check on the emulator, Android 15 | Result |
|---|---|
| Process really killed 20 times at random moments, with 8 PDFs and 8 texts waiting | Texts, passages, places and row counts equal a run without kills. All 20 kills hit unfinished work, 9 or 10 of them after reading was done |
| Pause and go on: battery at 15% without charger, heat level "severe", both set through Android itself | Passed |
| Files of another app: duplicate, picture, empty, too large, missing, an app that throws an error | Passed, and refused files leave nothing behind |
| Android's scheduler does the work without the app asking | Passed, started by a test command |
| Text shared into the app, also in the shrunken release build | Passed |

- **It also pauses** when Android reports low memory or less than 100 MB of storage is free. These two were not forced in a test.
- **JobScheduler instead of WorkManager,** because WorkManager brings Room along and our queue is already in the database. After a restart
  of the phone, work goes on when the app is opened, not before.
- **A document is given up after 5 stops in a row without a saved page or a finished step,** because it may be what crashes the app. Stops for
  other reasons, such as closing the app by force, count too. The document stays in the list with a message, and importing it again retries it.
- **A page that hangs or needs too much memory is marked as damaged,** and reading goes on after it, up to 5 times.
- **Real phone:** all 12 import tests passed on the Moto G Play (Android 11, 2026-12-28). 20 kills, 6 of them after reading was done, with the same
  result as without kills. 200,000 words take 19 s there. In the first run the contents were right too, but no kill came after reading, because
  the test did not wait longer on a slow phone. The run also showed that a cancelled import was read to its end. Both are fixed.
- **File picker:** tried by hand on the emulator with the five public PDFs.
- **Open:** Android 9.
- **Size:** the APK grows from 8.95 to 9.52 MB, 0.52 MB of it the word list.

### Screens

The design was approved on 2026-12-28. The code is in `android/app`: colors and type in `Theme.kt`, shared parts in `Parts.kt`, one file per screen.
The old test bench is now `BenchActivity`, in debug builds only.

- **Look:** slate blue from the icon. Amber marks where something was found, and nothing else. The phone's own font.
- **Navigation:** Home, Library, Settings. Search opens from the field on the first two, and the document from a result.
- **Offline is the normal state,** so no screen needs another one for it. Settings says when the app goes online: only to load models.

| Check on the emulator, Android 15 | Result |
|---|---|
| 25 states of 6 screens, each light and dark, with normal and double text size | No text cut off, every button has a name and is at least 48 dp large |
| Contrast of all text colors on their grounds | At least 4.5 to 1, edges of fields 3 to 1 |
| Whole app: write a note, turn the phone, search, open at the marked sentence, go back, delete | Passed |
| By hand with real PDFs, light and dark | Four problems found and fixed, see below |

- **Real PDFs showed what made-up texts did not:** the mark ended at a line break, lines were torn, a passage that begins on page 4 was listed there
  although the marked sentence is on page 5, and a long question gave 30 matches in one paper. Now the page is the one of the sentence, and a
  document shows its 10 best places.
- **The marked sentence is a guess until task 8:** the one with the most matching words. Then CortexAnswer says which words are the answer.
- **Changed in the database before anything was released:** `page.start_at`, and an index that counts pages without text.
- **Later:** the Answer screen comes with task 8, the Models screen with task 7. The original PDF cannot be opened from the app, only its text.
- **Real phone:** all 6 tests passed on the Moto G Play (Android 11, 2026-12-28), before the Models screen was added.
- **Open:** Android 9, and listening to the app with TalkBack. The test only checks that every button has a name.
- **Licenses (2026-12-28):** Settings, Licenses lists the libraries, fonts and tables in the app, with the full texts from
  `android/app/src/main/assets/licenses`. The release build stops if a library has no entry (`checkLicenses`). It cannot see parts that are
  not libraries, such as our own C++ code or a font: they are entered by hand. The APK grows from 10.26 to 10.29 MB.
- **Size:** the APK grows from 9.52 to 10.14 MB.

### Packs

The pack manager is in `android/packs`, its table is `pack` in `android/data`. `cortex_ml/packs` makes and signs the packs and has the test server.
Why it is built this way: [decision 0013](../adr/0013-model-packs.md).

| Step | If the app is stopped here |
|---|---|
| 1. Load each file into a `.part` file | Goes on at the same byte, by itself or through Android's scheduler |
| 2. Compare its SHA-256 with the signed list. A wrong file is loaded once more, then refused | The check starts again |
| 3. Load both models and use each once | One more try. After a second stop the pack counts as not working on this phone |
| 4. Switch to the new version in one transaction, then delete old files | The next start deletes them |

| Check on the emulator, Android 15 | Result |
|---|---|
| Process really killed 20 times during one download | Nothing loaded was lost, the old version stayed active, the files are right |
| Connection cut again and again, server without continuing, server error, no network, only mobile data | It waits or goes on. Without permission nothing is loaded over mobile data |
| Changed byte, longer, shorter and missing files, a damaged half file, full storage, models that do not work | Refused with a message, and the old version stays |
| List with any single byte changed, another key, an older number | Refused. A list signed with openssl is accepted |
| Import from a file, and seven bad files | Only the good one is installed |
| The real Core pack (39.26 MB) from the test server at 3 MB/s, cut every 9 MB, app stopped at 16 MB | Installed and checked. Later also with Android's scheduler alone, and from a file |

- **The app goes online only after a tap** on "Look for models" or on a download that was asked for. It sends no data besides the request itself.
- **Recommended or not:** RAM, Android's low-memory mark, free storage and 64 bit decide. With little RAM the person may still try it.
- **There is no pause button.** Cancel deletes what was loaded, and closing the app or losing Wi-Fi does not.
- **Not covered:** a file that changes on the phone after it was installed. At the start only its size is checked, because reading 39 MB each time
  would slow the start down.
- **Real phone:** 10 of 11 tests passed on the Moto G Play (Android 11, 2026-12-28). The one with 20 kills stopped before its first kill, because the
  test itself used a list function that only Android 15 has. The app does not use it. It is fixed, but has only run on the emulator since.
- **Galaxy S24 FE (Android 17, 2026-12-28):** all 11 tests passed, also the one that ends the app 20 times during a download.
- **Open:** the same test on the Moto G Play, the Models screen by hand on a real phone, and Android 9.
- **Size:** the APK grows from 10.14 to 10.23 MB.

To try it: `python -m cortex_ml.packs.catalog build --key runs/packs/debug-key.pem --sequence 1 --out runs/packs/server`, then
`python -m cortex_ml.packs.server` and `adb reverse tcp:8000 tcp:8000`, and a debug build of the app. The debug key is not in the repository,
because it belongs to one computer. A new one also has to go into `android/app/build.gradle.kts`.

### Answers

The models of Core are used in `android/core`. `android/indexing` makes the vectors, after all imports, so words are found first.
The comparison is `cortex_ml/evaluate/app_answers.py`, with rules written before the first run in `configs/app_answers.yaml`.

210 questions of CortexBench dev, 217 documents, the same model files on both sides, up to two answers:

| | Python | App, emulator | Difference | App, S24 FE | Difference |
|---|---:|---:|---|---:|---|
| **Correct** | 57.1% | 56.7% | **-0.5 points** (-1.9 to +1.0), allowed is -1. **Passed** | 57.6% | **+0.5** (-1.0 to +1.9). **Passed** |
| Strictly correct | 50.0% | 50.5% | +0.5 (-1.0 to +1.9) | 50.5% | +0.5 (-1.0 to +1.9) |
| Answers although there is none | 10.7% | 10.7% | | 10.7% | |
| "Not found" although there is an answer | 26.9% | 25.8% | | 25.8% | |
| All needed documents among the 4 passages | 67.6% | 67.6% | | 68.1% | |

- **57% is the honest number for the whole app, not the 77% of phase 2.** There, the passage with the answer was always among the four. Here
  the search has to find it, and for a third of the questions it does not find all needed documents. **The search now limits the answers more than CortexAnswer does.**
- **More than 4 passages: compared on 2026-12-28, and 4 stays.** The rules were written before the run (`configs/more_passages.yaml`,
  report `reports/app_answers/more_passages.json`). Each number got its own limits, chosen on other topics than those it was scored on.
  The gain is against today's app (4 passages, limits -7 and 4), with its 95% interval:

  | Passages | Correct | Gain | Strictly correct | Gain | False answers | All documents found | Time on the 3 GB phone (estimate) |
  |---|---|---|---|---|---|---|---|
  | Today, 4 | 57.1% | | 50.0% | | 10.7% | 67.6% | 0.8 s |
  | 4 | 52.4% | -4.8 (-7.1 to -2.4) | 48.1% | -1.9 (-3.8 to 0.0) | 10.7% | 67.6% | 0.8 s |
  | 6 | 57.6% | +0.5 (-3.8 to +5.2) | 53.3% | +3.3 (0.0 to +7.1) | 17.9% | 75.3% | 1.2 s |
  | 8 | 58.6% | +1.4 (-2.9 to +6.2) | 54.3% | +4.3 (+0.5 to +8.1) | 10.7% | 77.5% | 1.7 s |
  | 12 | 60.0% | +2.9 (-1.4 to +7.6) | 55.7% | +5.7 (+1.9 to +9.5) | 10.7% | 80.8% | 2.5 s |

  The rule asked for a gain in correct answers that is clearly above zero, and none has it. Strictly correct answers do rise clearly
  with 8 and 12. Two things work against the larger numbers: today's limits were chosen on all these questions, and the new limits
  were chosen for strictly correct answers. The rule is not changed after seeing the result. A new try needs new questions.
- **80% of the questions got the same 4 passages in the same order.** In 10% only the order differs, and in 10% one passage. Passages that both read
  got almost the same score (median difference 0.000), so this looks like rounding in the 4-bit search model.
- **A first Python run gave 2% and was thrown away:** the config named the word list of the rejected shorter model.

| Check on the emulator, Android 15 | Result |
|---|---|
| Core arrives after the documents, and is removed again | Old documents get vectors. Afterwards search by words works as before |
| A damaged model file | Search by words goes on, and a newer version gets its chance |
| Making vectors is stopped, and a new note arrives meanwhile | It goes on where it was, and the note is found first |
| Place of each answer in its document, over all 210 questions | Right |
| By hand: pack from the test server, a 15-page paper, 8 questions | 6 right, 2 of them next to a second, wrong answer. 1 rightly not answered. 1 wrong |

- **Answers are only looked for when the text looks like a question** in English. For "glaze recipe" the model would mark something anyway.
- **The answer screen is the top of the search screen.** Passages appear first, the answer about half a second later. A tap opens the document at the answer.
- **If one answer contains the other** ("Adam", "Adam optimizer"), only the surer one is shown. This never happened on the dev questions.
- **Memory on the emulator:** 283 MB at the peak for the whole app. The models leave the memory after a minute without use.
- **A weak spot:** text inside figures is read as single letters, and such a passage came first for one of the questions by hand.
- **Galaxy S24 FE (Android 17, 2026-12-28, battery at 18%, charging by USB):** search takes 16 ms and the answer 160 ms on average. All 217 documents were
  imported in 80 s and got their vectors in 39 s. Peak memory 287 MB. The 28 data, 15 indexing, 11 pack and 7 app tests passed.
- **Open:** speed of the whole way on the 3 GB phone, and the app tests with answers on the Moto G Play (the daily limit of Firebase was reached).
- **Size:** the APK grows from 10.23 to 10.26 MB.

## Experiment J: scanned PDFs

[Decision 0009](../adr/0009-reading-pdfs.md) holds the pages, measures and selection rule. It can run beside tasks 5 to 8, because
it needs only the database, the parser and search. **It starts with a check that can end it early for a reader:**

1. **Does it run at all?** Our pinned llama.cpp can convert Qwen3.5 with vision and PaddleOCR-VL. Whether that covers version 1.5,
   and how large its vision part makes the app, is open. PP-OCRv5 needs another engine: ONNX Runtime does not fit, so ncnn is tried first.
2. **Does it fit?** One page on the 3 GB phone, with time and memory. A reader that cannot finish is reported and not tuned further.
3. **Commit** the page list, settings, time limit and memory limit per phone. Then run.

**First check, 2026-12-28 (steps 1 and 2).** Two made-up pages as clean scans, one English invoice and one Hindi letter. This is far too
little to compare quality. It only shows what can run. Wrong letters are counted without spaces.

| | PP-OCRv5 mobile, ncnn | Qwen3.5-0.8B, 4-bit | PaddleOCR-VL-1.5, 8-bit, picture part 16-bit |
|---|---|---|---|
| Files | 10 MB (half precision, English and Hindi) | 679 MB | 1,380 MB |
| One page on the S24 FE | **0.6 to 1.0 s** | 131 and 153 s, 88 s of it for the picture | **Stopped after 270 s,** the picture was not done |
| Peak memory on the S24 FE | 246 MB | 1,552 MB | 1,656 MB |
| Invoice on the laptop, wrong letters | 8.7%, nearly all from the order of two columns | 0.0% | 1.0%, the subtotal is missing |
| Hindi letter on the laptop | 2.6% | 7.1% | 5.0% |
| Invoice and Hindi letter on the S24 FE | 9.2% and 3.9% | no transcript, and 5.6% | none |

- **On the S24 FE Qwen also wrote down its thoughts,** which cost time, and for the invoice no transcript came out. The test program could not switch that off. The 88 s for the picture stay.
- **The small reader makes mistakes that look right:** on the phone, `₹8,750` became `३8,750`, which reads as 38,750. A page that was read this way needs the warning of decision 0009.
- **It read two columns across,** so it needed a step that finds columns. That step is built, see below.
- **The test program is a little worse than the laptop** with the same models (3.9% against 2.6%). It cuts out lines in a simpler way and uses half precision.
- **Engine:** the test program with ncnn has 2.6 MB packed, so it fits into the app.
- **Not measured:** the 3 GB and 6 GB phones.
- **Decision:** only PP-OCRv5 goes on, see [0014](../adr/0014-ncnn-for-scanned-pages.md).

**The 60 pages.** 20 are written by us in `fixtures/pages`, with exact texts and two questions each. `cortex_ml/data/scanned_pages.py` draws them.
24 are real pages from [MDPBench](https://huggingface.co/datasets/Delores-Lin/MDPBench) (Apache-2.0), which has pages that were printed and
photographed, with checked texts. `cortex_ml/data/public_pages.py` chose them by a fixed rule before any reader saw them.

| Group | Pages | State |
|---|---|---|
| Digital, English | 16, four from each of four PDFs of the parser check | Chosen, listed in `fixtures/pages/digital_en.yaml` |
| Digital, Hindi | 4 | Written |
| Clean scans | 16 written by us, 4 real pages from MDPBench (2 English, 2 Hindi) | Written and chosen |
| Phone photos | 20 real photos from MDPBench (10 English, 10 Hindi) | Chosen, with two questions each in `fixtures/pages/public_queries.yaml` |

- **Our pages are easier than real ones:** clean type, about half a page of text, formulas on one line without stacked fractions, no handwriting.
- **The photos are harder than daily use:** crumpled paper, hard shadows, blur, pages on their side. None mixes scripts by plan, unlike 0009.
- **They also come in other kinds than 0009 names:** mostly books, magazines and newspapers, no invoices.
- **The MDPBench pages are not in the repository,** only their file names. They come from books and magazines of others.
- **Nothing is tuned on these pages.** Finding columns is built with the 20 pages that were written for our own photos and are not needed now.
- **The Hindi texts and the questions on Hindi pages still need a check** by a person who reads Hindi.
- **The checked texts of MDPBench have small errors** and lack many spaces. Letters are therefore counted without spaces, and a few
  "wrong" letters will be errors of the labels.
- **The questions were written from the checked texts,** before any reader saw the pages. `public_pages.py --check` checks
  that each answer is on its page.

**Finding columns, 2026-12-28.** `android/parser/src/main/cpp/layout.h` puts the lines into reading order, and `read_pages.cpp` is the program
for the phone. A gap counts as a gap between columns only if both sides look like running text: lines at least 6 line heights long, close below
each other. Cells of a table are shorter or further apart, so tables are still read across.

Wrong letters on the 20 development pages, read on the S24 FE. Five articles were also drawn in three columns, and each page
was used as drawn, tilted with shadow and blur, and turned by 90, 180 or 270 degrees. That makes 75 pictures:

| Pages | Pictures | Straight across | With columns |
|---|---:|---:|---:|
| Articles, two columns | 15 | 65.9% | 1.6% |
| Articles, three columns | 15 | 71.6% | 1.9% |
| Notes | 15 | 2.7% | 2.7% |
| Tables | 15 | 1.4% | 1.4% |
| Worksheets | 15 | 5.6% | 5.6% |
| **All** | 75 | 39.5% | **2.4%** |

- **Two more faults were fixed on the way.** The English reader skips Hindi letters and was then too sure of the few digits left, so
  whole Hindi lines were lost. And a page on its side or upside down is now turned first, which was right for all 75 pictures.
- **Before these fixes** the columns alone gave 5.5%.
- **One picture takes 1.4 s on average and 2.4 s at most,** with 288 MB. That is slower than in the first check, because of the check for upside-down
  pages and a phone at 43 °C.
- **Expect worse results on the test pages.** These pictures are drawn, the shadows and tilts too. Real paper is curved, and magazines have pictures
  between their columns.
- **Weak point:** a table whose cells hold several lines of long text looks like columns.

**Limits for the run, accepted 2026-12-28,** before the first test page was read. Only one reader is left, so the
comparison of 0009 cannot decide, and the rule needs fixed numbers. All questions are also asked on the checked text:

| | S24 FE | 4 GB phone | 3 GB phone |
|---|---:|---:|---:|
| Seconds per page, 95% of the pages | 5 | 15 | 20 |
| Stopped after | 30 s | 30 s | 30 s |
| Peak memory of the reader | 400 MB | 400 MB | 400 MB |

- **Clean scans (40 questions):** at most 2 fewer questions with the right page among the first five than on the checked text. Otherwise no scan is read.
- **Phone photos (40 questions):** at most 8 fewer. Otherwise only clean scans are supported, and photos are imported as pictures.
- **All pages must finish** without the program dying.

**Result on the S24 FE, 2026-12-28: not passed,** see [the report](../../reports/pdf/README.md). Clean scans lost no question, photos 4 of 40, and 95% of the pages took at
most 4.7 s. **Memory reached 455 MB, above the limit of 400 MB.** Of the answers on Hindi photos only half are readable. The three fixes below were made
the same day. **The second run needs 218 MB, but 95% of the pages take up to 8.1 s, above the limit of 5 s,** because the phone gets hot.
**The third run holds all limits: 223 MB, and 95% of the pages within 3.3 s.**

1. **Memory, done:** a pool of our own instead of the engine's.
2. **Pages upside down, done:** 56 of 56 new photos right, and all 112 of the earlier tests. The app also lets people turn a page by hand, see item 6.
3. **Hindi questions, done:** keywords first, in the app too.
4. **Speed, done:** a line for each core, and one reader per page where its script is clear. The text on 56 unseen photos stayed the same within 0.1 points.
5. **The 3 GB and 4 GB phones, passed in the third run, 2026-12-30:** 95% of the pages take up to 12.7 s (20 allowed) and 10.3 s (15 allowed), with 196 and 220 MB. In the
   first run it was 28.6 s and 20.9 s, because finding out which way up a page is took more than half of the time.
6. **Building the reader into the app, built 2026-12-29, tested on an emulator only:**
   - **Where it runs:** in the isolated parser process, with the code of the test program (`reader.h`). Android draws the page 2246 pixels long, like the test pages. The text on 13
     pictures is the same as before the code was moved.
   - **Which pages:** pictures without text, and pages whose font does not say which letters it shows, as in old Hindi PDFs, if the file contains that font. That second kind is
     tested with a normal font under the name of an old Hindi one: read as a picture if the font is in the file, left unread if not. A real old Hindi PDF is not tested yet.
   - **If a page goes wrong:** after 24 seconds the reader gives up, after 30 the process is stopped. If it crashes, the page is shown as an unread picture and the document
     is still imported. Tested with a model that crashes on every page.
   - **The pack:** 10.3 MB, separate from Core. Before it is used it reads two pages on the phone. Phones with less than 2.5 GB of usable memory get a warning, as for Core. Before item 5 was passed it was 5 GB.
   - **The warning:** each page read this way says that words and numbers can be wrong.
   - **Tried in the app:** pack downloaded from a local server, then a PDF of three practice pictures added: a photographed receipt, a page upside down with two columns, and a Hindi notice.
     All three were turned right and read.
   - **Size:** the APK grows from 10.29 to 12.75 MB.
   - **Open:** time and memory in the app on real phones, including drawing the page. A test with a real old Hindi PDF.
   - **Documents from before the pack, done:** installing the reader puts every PDF with unread pages into the queue again. The old version stays in use until the new one is
     complete, and if reading fails it simply stays. Tried in the app with a shared scan: three unread pages, all found by search after the pack was installed.
   - **Turning a page by hand, done 2026-12-30, tested on an emulator only:** a page that is a picture has a button that asks where its top is in the original file. Only that page
     is read again. If that fails, the old text stays. The choice is kept when a new reader reads the document again, and it can be given back to Cortex.
     The app cannot show the page itself, because only the parser process may open files, so the person has to look at the original in another app.
     The passages of the whole document are made again, so search by meaning needs a moment to know them.
   - **Search results and answers** say "read from a picture" next to the page number, done.

- **A second engine conflicts with [decision 0002](../adr/0002-one-inference-engine.md)** and needs its own record, even if it is small.
- **Hindi is a limit of search, not only of reading.** The search model and CortexAnswer are English only, so Hindi pages are found
  mostly by keywords. The run on verified text shows how much is lost there. Otherwise the readers would be blamed for it.
- **If no reader qualifies,** scanned pages are imported as pictures with a clear "text not readable" note. The phase can still pass.

## Gate run

**Galaxy S24 FE (Android 17), 2026-12-31: all device tests passed.** The 3 GB and 6 GB phones are partly done, see below.

| Suite | Result |
|---|---|
| Database and deletion | 32 of 32 |
| Character rules and tokens | 9 of 9, after a fix |
| Packs | 11 of 11, after a fix of the test |
| Import, answers, scan reader | 20 of 20, after a fix of the test. All 20 kills hit unfinished work |
| Parser | 16 of 16. One more was skipped, because it needs sample PDFs on the phone |
| Whole app | 8 of 8 |
| Search by words and meaning, median | 5 ms with 1,000 passages, 37 ms with 10,000, 154 ms with 50,000 |
| Offline | A build without `INTERNET`, in airplane mode: note saved, found and opened at the sentence. Scan and answer tests also passed in airplane mode |
| Scan reader in the app | 1.4 s for a page of the pack check, about 255 MB in its process (sampled twice a second, so the peak can be higher) |

- **Android 17 no longer counts `ʕ` (U+0295) as lowercase,** the Python reference does. The app now has its own rule for it.
- **The answer tests had been wired wrongly since the scan reader was added:** their Core pack went to the reader, and one test waited forever.
  The measuring screen of debug builds had the same mistake. The app that people use did not.
- **The 210 questions, measured again with today's code: passed.** All answers, passages and scores equal those of 2026-12-28: 57.6% correct,
  +0.5 points against Python (-1.0 to +1.9). Search takes 16 ms and the answer 147 ms on average. The import time of this run does not count,
  because another app was in front for its first 40 seconds. The peak was 309 MB, against 287 MB before the scan reader. One run each, so the
  cause is open.
- **Not tested:** real scans in the app on this phone, and the Models screen by hand.

**3 GB and 6 GB phones in Firebase, 2026-12-31: all 194 tests that ran passed.** One was skipped, because it needs sample PDFs on the phone.

| Suite | Moto G Play 2021, Android 11 | Galaxy A35, Android 14 |
|---|---|---|
| Import, answers, scan reader | 20 of 20 | 20 of 20 |
| Whole app | 8 of 8 | 8 of 8 |
| Packs | 11 of 11, also the 20 kills that failed on 2026-12-28 | 11 of 11 |
| Character rules and tokens | 9 of 9 | 9 of 9 |
| Database, deletion and search speed | 33 of 33 | 33 of 33 |
| Parser, with today's code | Open | 16 of 16 |
| Whole app in a build without `INTERNET` | 8 of 8 | 8 of 8 |
| Search by words and meaning, median with 1,000, 10,000 and 50,000 passages | 12, 80 and 383 ms | 6, 39 and 175 ms |
| A page of the reader's pack check | 5.7 s | 1.4 s |
| Import of 200,000 words | 18.8 s | 7.9 s |

- **Not measured:** the 210 questions and the memory of the reader inside the app on these two phones.

## Phones

| Class | Phone | How | Open |
|---|---|---|---|
| 3 GB | Moto G Play 2021 | Firebase Test Lab | |
| 4 GB | Moto G Play (2024), only for experiment J | Firebase Test Lab | Speed |
| 6 GB | Galaxy A35 | Firebase Test Lab | |
| 8 GB | Galaxy S24 FE | USB | |

Firebase phones run scripted tests only. **Nobody has used the app by hand on a cheap phone.** Borrowing one for a day would show
what tests do not: whether scrolling, typing and waiting feel right.

## What I need from you

- Before packs are published: creating and keeping the signing key, the license of CortexAnswer, and approval to publish.
- For experiment J: please check the Hindi texts in `fixtures/pages`.
- The S24 FE by USB for tasks 8 and 10.

## Risks

| Risk | Response |
|---|---|
| Kotlin and Python differ in rare characters | Golden files with such texts first. If a rule cannot be copied, both sides switch to an explicit list of characters and `CHUNKER_VERSION` goes up |
| PdfBox-Android is old (last release January 2023) or needs too much memory | It stays behind an interface. Limits per page, and the parser process may die without harm |
| The vector table gets too slow for large libraries | Measured in task 2, before the screens depend on it |
| Experiment J takes over the phase | It is separate from the app tasks, and step 1 and 2 can remove a reader early |
| The app grows past 20 MB | CI checks every build. Order of cuts: extra OCR engine, then PdfBox features |

**If time runs short, cut in this order:** Home beyond a simple start page, saved web text, date and type filters. Never cut deletion, pack
checks or the golden files.
