# Validation

What was measured, on what, and what the numbers do not show.

## The letters are preserved

The checker looks for every outline point of every letter in the finished artwork, at its new place. All 116 manuscript lines were widened by 25% with the
Extended version: **all of about 155,000 letter points were found unchanged**. The automated tests repeat the check with every join opened by several lengths.

This compares the result with the *vector outline*. How well the outline follows the ink is a separate figure:

| Artwork | Average distance, outline to ink edge | 99 of 100 points within |
|---|---|---|
| Reference pages 1, 11, 12, 33 (clean scans) | 1.0 to 1.3% of a pen width | 3.7 to 4.7% |
| 116 manuscript lines, median (small, grainy pictures) | 2.5% | 9% |

## Recognising joins

Eight lines of BnF Arabe 6859 were labelled by hand: 184 candidate strokes, of which 65 are joins, 98 are not, and 21 are unsure
and left out. The recogniser was not trained on this manuscript.

| | From shape alone | With the text typed in |
|---|---|---|
| Joins offered | 51 of 65 (78%) | 48 of 65 (74%) |
| Strokes wrongly taken for joins | 0 of 98 | 0 of 98 |
| Correct rule for the letter pair | 90% | 98% |
| Suggestions made / wrong | 26 / 0 | 23 / 0 |

The first version of this tool offered 58 of the 65. The new one draws the whole connection again and therefore leaves out joins with almost no
stroke between the letters. Four of the misses are the long lower stroke of ك, which can be opened with a click on the stroke.

Read these figures with care:

* The labels were made by the software's author (an AI system), not by a calligrapher. They were checked a second time without
  sight of the recogniser's answers, and 13 of 184 were changed. With the first labels, 57 of 74 joins were found (77%) and
  1 of 89 other strokes was wrongly accepted.
* It is one manuscript and one hand. The sample was also used to choose between two trained models, and its pages were among those
  used to set the ornament test.

**Matching typed text.** Of 116 manuscript lines, the text was matched with confidence on 38 of 40 (BnF Arabe 6859), 33 of 35
(BnF Arabe 6675) and 39 of 41 (University of Pennsylvania, set `upenn44`). This is the program's own confidence, not a check of each letter.

## Kashidas added by a click

About 200 random clicks on the ink of three texts: 141 opened a Kashida, and the rest were refused with a reason (dots, harakat, loops, steep or very
short strokes). In every opened case all letter points were unchanged and no letter ran into another. Whether a Kashida at a chosen place
looks right is the user's judgement; the app does not rate it.

## Do the rules agree with the scribes?

698 named joins on those lines were compared with the rules (measured with the first version; the rules have not changed since). "Extended" means the scribe had already drawn the join 3.5 nuqtas or longer.

| Rule | Extended by the scribe |
|---|---|
| Recommended | 22 of 54 (41%) |
| Acceptable | 29 of 157 (18%) |
| Less suited | 24 of 146 (16%) |
| Not listed | 15 of 86 (17%) |
| Avoid | 18 of 255 (7%) |

The two ends of the scale hold up. The three middle levels do not differ, so their order deserves a calligrapher's review. Two pairs
stand out: the scribes extended **س → ب ت ن ي** 8 times out of 8, and **ح → م** 6 out of 6, although the published matrix discourages ح → م.

## The shape of a Kashida

The curve was measured on 951 joins in the reference handwriting supplied for this project. New strokes were then compared with it, by opening 80 of its longer
joins further:

| Total span | Depth drawn, against the measured depth (median) |
|---|---|
| 4.5 nuqta | 87% |
| 5.7 nuqta | 93% |
| 7 nuqta | 99% |
| 9 nuqta | 107% |

Ninety-six opened joins on four reference pages were also looked at one by one. Joins that start at a flat-footed letter
(ف, ط) show a slight shoulder where the curve begins.

## Ornaments

Measured with the first version: on all 116 lines, 29 shapes were treated as ornaments: 27 are real rosettes or gold dots, and 2 are letters on a stained manuscript.
A letter mistaken for an ornament is kept intact but cannot be extended. Some faint medallions are missed.

## Batches

* **Finding lines.** Checked on 36 pages of one calligrapher's own work: clean scans, photographs on a table, framed and turned pages, 257 lines written across
  the page. Every one was found once. Two limits remain: writing that runs sideways (one page) is not separated properly, and a single letter alone between two lines
  is not offered as a line. Those pages are not part of this repository.
* **No stroke is lost.** On the same pages, every stroke larger than half a nuqta was followed from the page into the finished outlines of its line: none was missing, and none came
  from a neighbouring line. Version 1.2 failed this. On 63 lines the edge of the box ran through a stroke, mostly the highest harakat, and thin words next to a neighbouring line could be dropped.
  `backend/tests/test_batch.py` repeats the check with lines packed closely together.
* **All of it at once.** Those 36 pages were read as one batch: all of them were read and none failed (measured with version 1.2). In Chromium on 4 processors
  it took 12 minutes, and the whole browser used at most 2.8 GB of memory. Saving the batch took 1 second (18 MB), opening it again 2 seconds, and exporting 259 PDF
  files into one ZIP 34 seconds.
* **How far the lines can go.** With 25 % more width asked for, the Extended version reached all of it on 183 of the 259 lines. The other 76 do not have enough places for
  it under the rules; the list shows how much each one reached.
* **The size is exact.** Up to version 1.2.1 a work could come out up to half a pixel of the reading too wide: 50.01 inches instead of 50. Since 1.3 the space for the
  Kashidas is rounded down and the canvas has exactly the needed width, also when it falls between two pixels (`backend/tests/test_api.py`, `web/tests/fit.test.ts`).
* **Work comes back by itself.** A window that was closed without saving, also in the middle of reading, offers its work again, and the batch then gives
  the same files. A batch of 259 lines was kept within a second and came back in 0.6 seconds (Chromium). `mac/test6.js` does it in the Mac app.
* **Nothing changes by saving.** A batch that is saved, opened again and exported gives the same SVG files to the last byte (`mac/test5.js`, `backend/tests/test_batch.py`).
* **Something goes wrong.** Damaged and unknown files are named in the list and do not stop the others. If an engine crashes or runs out of memory it starts again and
  carries on with the next text.

## The Mac app

Run on macOS 15 and 26 after every change, with the sample line: it opens pictures, projects, and PDF files by double-click, turns the pages of a scanned PDF and
reads the line inside a dragged box, opens Kashidas, and saves all five formats at the exact size. A second test works it with real mouse and keyboard:
the Open and Save windows, a click that adds a Kashida, exporting, and the question about unsaved work when quitting. On macOS 15 a folder and a PDF are also opened together as a batch,
exported into a folder and into a ZIP file, saved, opened again and exported once more. See `mac/test*.js` and `mac/hands.sh`.

**Updating** is tried on macOS 15 and 26, from start to finish, with an older version in Applications and the new one on a small web server on the same Mac (`mac/update-test.sh`): it asks,
downloads, installs, starts again as the new version, and leaves nothing behind. A disk image that is not the announced one is refused. Only the address differs from the
real thing. After every release the real thing is tried as well: the same version with a lower number, on macOS 15, finds the release on GitHub and installs it
(`mac/from-github.sh`). It did so with 1.3. Version 1.2.1, which still looks on `main`, found and installed 1.3 too.

## Not tested

* A calligrapher's judgement of the results. This is the most important missing test.
* Large-nib panels, and photographs taken at a steep angle.
* A batch of hundreds of lines in the Mac app. That was done in Chromium; the Mac app was tried with nine.
* The Mac app on macOS 14. It is built for it, but was run on macOS 15 and 26, on Apple silicon, with the Intel half under Rosetta on macOS 15.
* Firefox, and Safari outside the Mac app. `Kashida.html` was tested in Chromium.
