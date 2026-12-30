# Experiment J: reading scanned pages on a Galaxy S24 FE

**State: all limits hold on this phone since the third run, and pages are turned the right way since the fourth.** **They also hold on phones with 3 and 4 GB, since the third run there.** The reader is in the app since 2026-12-29, where its speed on a real phone is not measured yet.

Run on 2026-12-28 with PP-OCRv5 mobile and ncnn (20261020, half precision). Rules: [0009](../../docs/adr/0009-reading-pdfs.md). Limits, accepted
and pushed before the first page was read: [phase 3 plan](../../docs/plans/phase-3.md#experiment-j-scanned-pdfs). Raw numbers: [samsung-sm-s721b.json](samsung-sm-s721b.json).

**Result of the first run: not passed.** Search stays within the limits, but the reader took 455 MB and the limit is 400 MB. So it does not go into the app yet.

| Limit | Allowed | Measured | |
|---|---:|---:|---|
| Clean scans: questions lost by reading, page among the first five | 2 of 40 | none (31 with the checked text, 34 with the text read) | passed |
| Phone photos: questions lost | 8 of 40 | 4 (38, then 34) | passed |
| Seconds per page, 95% of the pages | 5 | 4.7 | passed |
| Slowest page | 30 s | 9.8 s | passed |
| Pages finished, three passes | 40 | 40 | passed |
| **Peak memory** | 400 MB | **455 MB** | **failed** |

## Phones with 3 and 4 GB

**Passed in the [third run](#third-run-on-these-phones-with-the-new-stop-rule).** The first run was too slow on both. Quality and memory hold. Run on 2026-12-29 in Firebase Test Lab with the program of the fourth run, three passes, started by
[read_firebase.py](../../scripts/read_firebase.py). Raw numbers: [3 GB](motorola-moto-g-play-2021.json), [4 GB](motorola-moto-g-play-2024.json).

| | Allowed | Moto G Play (2021), 2.7 GB usable | Allowed | Moto G Play (2024), 3.6 GB usable |
|---|---:|---:|---:|---:|
| Clean scans: questions lost by reading | 2 of 40 | none | 2 of 40 | none |
| Phone photos: questions lost | 8 of 40 | 1 | 8 of 40 | 1 |
| Peak memory | 400 MB | 350 MB | 400 MB | 360 MB |
| Seconds per page, middle | | 12.4 | | 10.0 |
| **Seconds per page, 95% of the pages** | 20 | **28.6** | 15 | **20.9** |
| **Slowest page** | 30 s | **37.8 s** | 30 s | **30.1 s** |
| Pages finished, three passes | 40 | 40 | 40 | 40 |

- **Finding out which way up the page is takes the most time:** 8.2 of 14.2 s per page on the 3 GB phone and 6.8 of 11.3 s on the 4 GB phone. At least twelve lines are read four times:
  both ways, with both readers.
- **The slowest page is a full newspaper page.** On it, reading the many lines takes the time.
- **Heat is not the reason.** The battery stayed below 30 °C, and all passes took the same time.

### Second run on these phones, after the first speed changes

**Still not passed: too slow on both.** The compact number format bf16 works well, but the shorter direction check of commit 75c0595 did harm.
Raw numbers: [3 GB](motorola-moto-g-play-2021-second.json), [4 GB](motorola-moto-g-play-2024-second.json).

| | Allowed | 3 GB phone | Allowed | 4 GB phone |
|---|---:|---:|---:|---:|
| Clean scans and photos: questions lost | 2 and 8 of 40 | none and 1 | 2 and 8 of 40 | none and 1 |
| Peak memory | 400 MB | 195 MB | 400 MB | 209 MB |
| Seconds per page, middle | | 8.4 | | 5.9 |
| **Seconds per page, 95% of the pages** | 20 | **29.2** | 15 | **20.5** |
| Slowest page | 30 s | **33.3 s** | 30 s | 23.4 s |

- **What went wrong:** the check stopped only when one way up scored three times the other. English upside down often reads as letters too, so on some pages
  it never stopped, read all 48 lines and tried the page on its side as well.
- **Changed since:** it now stops at a lead of 25 points. That rule was chosen on the 168 photos of the earlier tests, where it turns every page
  the right way.
- **A shortcut that was dropped:** asking only one reader on pages without a clear script lost the Hindi words inside English lines on a practice page.

### Third run on these phones, with the new stop rule

**Passed.** Run on 2026-12-30, three passes. Raw numbers: [3 GB](motorola-moto-g-play-2021-third.json), [4 GB](motorola-moto-g-play-2024-third.json).

| | Allowed | 3 GB phone | Allowed | 4 GB phone |
|---|---:|---:|---:|---:|
| Clean scans and photos: questions lost | 2 and 8 of 40 | none and 1 | 2 and 8 of 40 | none and 1 |
| Peak memory | 400 MB | 196 MB | 400 MB | 220 MB |
| Seconds per page, middle | | 4.6 | | 3.7 |
| Seconds per page, 95% of the pages | 20 | 12.7 | 15 | 10.3 |
| Slowest page | 30 s | 20.3 s | 30 s | 17.0 s |

- **Where the time goes now:** on the 3 GB phone 1.8 of 5.9 s per page go into finding out which way up it is, before the first change 8.2 of 14.2 s.
- **Not included:** drawing the PDF page, and the rest of the app.

## Fourth run, after the fix for pages turned the wrong way

**Passed.** All 56 new photos were turned the right way, the program before turned one wrongly. All limits still hold.
Rules, written before the photos were downloaded: [upright.yaml](../../fixtures/pages/upright.yaml). Raw numbers: [upright.json](upright.json),
[samsung-sm-s721b-fourth.json](samsung-sm-s721b-fourth.json).

| | Allowed | Before | After |
|---|---:|---:|---:|
| 56 new photos: turned wrongly | 1 | 1 | 0 |
| 56 new photos: share of the text found | at most 0.5 points less | 50.46% | 50.68% |
| 40 test pages: questions lost, clean scans | 2 of 40 | none | none |
| 40 test pages: questions lost, phone photos | 8 of 40 | 1 | 1 |
| 40 test pages: seconds per page, 95% of the pages | 5 | 3.3 | 3.0 |
| 40 test pages: peak memory | 400 MB | 223 MB | 221 MB |

- **The cause:** the direction was decided on the twelve widest boxes. On crowded pages these are often several lines in one box, which nobody can read, so
  chance decided.
- **The fix:** the most line-like boxes come first, and the program reads on, up to 48 lines, until one way is clearly better.
- **The new photos alone are weak evidence,** because the program before made only one mistake on them. The four photos that it turned wrongly in the third run are
  all right now, and so are the other 108 photos of the two earlier tests. But those photos were known when the fix was made.
- **The pages were not new,** only the photos. Each page was in both earlier tests, in another photo.
- **Still open:** when small text runs together and no separate lines are found, the direction is a guess. That happened on drawn practice pages, not on these photos.
- On a phone that was already warm, 95% of the 56 photos took up to 5.9 s, and 5.8 s with the program before. The limit of 5 s is set for the 40 test pages.

## Third run, after the speed fix

**All limits hold on the S24 FE.** These are still the same 40 pages, so quality was also checked on 56 new photos, see below.
Raw numbers: [samsung-sm-s721b-third.json](samsung-sm-s721b-third.json).

| Limit | Allowed | First run | Second run | Third run |
|---|---:|---:|---:|---:|
| Clean scans: questions lost by reading | 2 of 40 | none | none | none |
| Phone photos: questions lost | 8 of 40 | 4 | 1 | 1 |
| Peak memory | 400 MB | **455 MB** | 218 MB | 223 MB |
| Seconds per page, 95% of the pages, three passes | 5 | 4.7 | **8.1** | 3.3 |
| Slowest page | 30 s | 9.8 s | 14.9 s | 4.5 s |

- **What changed:** each core reads a line of its own instead of four cores sharing one. And where the script of a page is clear, only the reader for
  that script is asked, and the other one only for doubtful lines.
- **56 new photos, read once** ([rules](../../fixtures/pages/faster.yaml), [faster.json](faster.json)): the share of the text that is found went from 42.56% to 42.45%, allowed was a loss of
  0.5 points. All pages were turned the same way as before, and a page took 2.2 s instead of 3.0 s on average.
- **An earlier version failed and was corrected before the new photos were read.** It asked only one reader during the direction check too, and turned two of the
  40 known pages upside down.
- **The new photos also show that the direction check is not perfect:** 4 of the 56 were turned the wrong way, in both versions, and gave no usable text. Three are English
  pages that came out upside down, the fourth is a Hindi page that lies on its side. Together with the first 56 photos that is 4 of 112.
- **Most photos of this set are read badly.** Less than half of the five-letter pieces are found. Many photos are dark, crumpled or taken from far away.

## Second run, after three fixes

**Not passed: memory was fine, but the time was not.** The same 40 pages, so this run shows whether the fixes work, but it is no new proof of quality.
Raw numbers: [samsung-sm-s721b-second.json](samsung-sm-s721b-second.json).

| Limit | Allowed | First run | Second run |
|---|---:|---:|---:|
| Clean scans: questions lost by reading | 2 of 40 | none | none |
| Phone photos: questions lost | 8 of 40 | 4 | 1 |
| Peak memory | 400 MB | **455 MB** | 218 MB |
| Seconds per page, 95% of the pages, three passes | 5 | 4.7 | **8.1** |
| Slowest page | 30 s | 9.8 s | 14.9 s |

1. **Memory:** the engine's own pool kept the memory of every size of picture. A pool of our own is emptied after each page. In a direct comparison this alone cost no time.
2. **Pages upside down or on their side:** built with 150 harder development pictures, then tested once on [56 photos nobody had used](../../fixtures/pages/direction.yaml).
   The old program turned 4 of them wrongly, the new one none ([direction.json](direction.json)). Both pages that failed in the first run are now the right way up.
3. **Hindi questions:** keywords come first and vectors only fill up. On 1,190 questions of XQuAD the right paragraph came first for 85.8% instead of 37.5%, and was among
   the first five for 96.0% instead of 91.4% ([hindi_search.json](../retrieval/hindi_search.json)). The app does this now, and matches the reference on the phone.

- **Why it is slower:** the phone gets hot. Three passes began at 37.9 °C and ended at 44.9 °C, and 95% of the pages took 5.2, 5.4 and then 9.5 s. Android had
  reported severe heat in an attempt before. The new check also reads up to 12 lines in both directions instead of 5. So even the first, cool pass is slightly over the limit.
- **Hindi photos stay weak:** the answer is still readable for only 10 of 20 questions. Turning the two pages helped to find them, not to read these answers.

The rest of this page describes the first run.

## Finding a page is easier than reading it

| 40 pages, 80 questions | Questions | Page among the first five: checked text, read text | The answer itself is readable | Wrong or misplaced letters |
|---|---:|---:|---:|---:|
| Clean scans, English | 16 | 16, 16 | 16 | 37.7% |
| Clean scans, Hindi | 16 | 10, 11 | 13 | 9.0% |
| Clean scans, both scripts | 8 | 5, 7 | 7 | 1.6% |
| Photos, English | 20 | 20, 20 | 18 | 40.2% |
| **Photos, Hindi** | 20 | 18, 14 | **10** | **62.0%** |

- **The search measure is mild.** There are only 60 pages, and a few readable words are enough to find one. "The answer is readable" was added after the first look at the
  results, so it was no rule. It shows that Hindi photos are not good enough: half of the answers are lost.
- **Wrong letters look worse than the text is.** They also count another reading order, formulas (the checked texts write them in LaTeX), text inside charts,
  and errors of the checked texts. The two real English scans are a page of tables and a newspaper page. On our own 16 clean pages 0.0% to 6.9% are wrong.
- **Exact parts of our own clean pages:** 43 of 49 table rows, 4 of 11 formulas.
- **More hits with the text read than with the checked text** does not mean a better text and may be chance. The 95% interval of the change is -2.5 to +20 points for scans, -25 to +2.5 for photos.

## What went wrong

- **Two of the 40 pages were read upside down,** `hi_textbook_35` and `hi_book_33`, and gave no usable text. Five photo questions dropped out of the
  first five and one came in. Three of the five are from these two pages, the other two from `hi_textbook_34`, a folded page in hard sunlight. The check compares how sure the reader is, and it is also sure of nonsense. On the development pages it was right 75 times out of 75.
- **Memory grows over many pages** and then stays at about 415 MB. One page alone needs at most 277 MB. The engine keeps its working memory for each size of picture. Giving free memory
  back to Android after each page did not help.
- **Search with keywords alone finds all 40 clean pages,** also in Hindi, and the combined search only 31 to 34. The search model knows English only, and for Hindi questions its
  results push the right page down.

## The 20 digital pages

All 20 were recognized as text by the parser of the app and need no reader. In the four Hindi ones 11% to 18% of the letters are wrong, because the PDF itself
loses joined letters. That was known from the parser check.

## Not measured

- The phones with 3 and 4 GB.
- Time to turn a PDF page into a picture. The pictures were ready before, with at most 2,246 pixels on the longer side.
- Memory of the app around the reader. The program ran alone.
- Lines left out or made up, checked by eye against the picture. The report has shares of five-letter pieces instead.
