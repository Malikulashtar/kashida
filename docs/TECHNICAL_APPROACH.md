# Technical approach

How the application decides where a Kashida belongs in handwritten Naskh, how it inserts one without touching the
handwriting, what it cannot do yet, and how each limit is handled.

## The principle: a join is a bridge

A Kashida lengthens the stroke that connects two letters. That stroke is a **bridge**: cut it, and the connected word-part falls into
exactly two pieces, each holding a real letter. Everything left of the cut can then slide left as a rigid piece, and a longer
connection is drawn in the opening.

This makes three guarantees possible:

* No letter is scaled, reshaped or replaced. Each piece of outline gets one horizontal shift.
* The composition height, baseline, ascenders, descenders and dots cannot change, because there is no vertical movement at all.
* The software can check the result point by point. The export dialog does this on request.

Only the connection itself is drawn again, from letter to letter. Inserting a straight bar into it would leave the old, short curve on both
sides of a flat middle, which no pen writes.

## Pipeline

| Step | File | What happens |
|---|---|---|
| 1. Page | `core/clean.py` | Page, part and straightening. The sheet is separated from the table around it, and lines next to the chosen one are left out. The upload itself is never changed. |
| 1b. Lines (only in a batch) | `core/lines.py` | The written lines of a page are found from the rows where ink is densest, however the page is turned. Each line gets a box, and a list of strokes in that box that belong to its neighbours. |
| 2. Ink | `core/preprocess.py` | Paper colour is modelled and removed, leaving how dark the ink is at every point. |
| 3. Outline | `core/trace.py` | The ink becomes smooth Bézier outlines (see below). SVG and vector PDF files skip this step. |
| 4. Structure | `core/structure.py` | Nib width (the *nuqta*), written lines, baseline, letter bodies, dots and harakat. All later limits are in nuqtas, so scan resolution does not matter. |
| 5. Joins | `core/candidates.py` | Strokes are followed column by column. Single, near-level, steady strokes near the baseline are tested as bridges. |
| 6. Letters | `core/recogniser.py`, `ml/` | A small neural network gives the probability that the stroke is a join, and of the letter *family* on each side. It looks at the scan; everything measured or cut comes from the outlines. |
| 7. Text (optional) | `core/align.py` | Text typed by the user is aligned to the strokes to name the letters. It is never drawn. |
| 8. Rules | `core/rules.py`, `core/data/naskh_rules.json` | Letter-pair suitability, prohibitions and maximum lengths, each with its source. |
| 9. Score | `core/assemble.py` | probability of a join × rule × (0.3 + 0.7 × stroke geometry), capped by neighbouring ink. The whole connection, from letter to letter, is measured here. |
| 10. Distribution | `core/planner.py` | Space goes where comfort is highest until it is equal everywhere. Limits are hard. |
| 11. Stroke | `core/kashida.py`, `core/vector.py` | Outlines are divided at both ends of a connection, the letters move, and the connection is drawn as one curve. |
| 12. Export | `core/export.py`, `core/pdfwrite.py` | SVG, PDF, PNG, TIFF at exact physical size. |

### From scan to outline

The edge of the ink is located to a fraction of a pixel. Points where the pen left a sharp corner are found first and stay sharp; between them the
edge is fitted with as few smooth curves as will follow it. How rough the edge is gets measured, so a clean scan is followed closely while the
stair-steps of a small or grainy picture are smoothed. Streaks left by a dry pen are filled, parts written with one ink get one colour, and gold or
coloured ornaments are kept as layers of their own.

### Many texts at once

One engine serves the artwork on the screen, and one to three more read the batch. An engine only remembers the last few files; whatever it has forgotten the
page gives it again, which also covers an engine that ran out of memory. What is worth keeping of a finished text, its outlines and its analysis, stays with the
page in packed form (`core/packed.py`, 10 to 25 KB for a line) without rounding. That is also what a saved batch holds, next to the original files, so opening it again reads
nothing anew and exports the same files to the last byte.

### What is rejected before any scoring

* **Closed forms** (ص ط م ه ف و): removing the stroke does not separate the shape.
* **The flat bowl of a final ب ت ث ف ك**: only an upturned tip lies beyond the stroke. Extending it would stretch a letter.
* **Descending bowls** (ن ي س ل ق): a level stroke well below the baseline that leads to no further letter.
* **Tails** (ر و م): nothing follows.
* **Shapes the recogniser reads as one letter**, such as the space between the teeth of س.

Rejections keep their reason. They limit what the app *suggests*, not what the user may do: see the next section.

### A Kashida where the user wants it

A click on any stroke opens it there, also inside a letter: the bowl of ن or ى, the long body of ب, the tail of و. `at_point` in
`core/candidates.py` looks for the nearest place where the stroke can be parted cleanly and continued as one curve. It refuses, with the
reason in plain words, where that is impossible: on dots and harakat, in closed loops, on steep or very short strokes, at a stroke's tip, and
where opening would push one letter into another. Such places are never used by the app's own suggestions, and the letters on both sides
stay unchanged there too.

What the user adds, resizes or removes is kept apart from the suggestion and holds in all three versions. The app's own Kashidas and word
spaces share the width that remains (`web/src/lib/fit.ts`), so the work still comes out at the size that was asked for.

### Naskh rules and their sources

The letter-pair matrix is from Benatia, Elyaakoubi and Lazrek, *Arabic text justification* (TUGboat 27(2), 2006), with the
prohibitions of Fawzi Salim Afifi, *Learning Arabic Calligraphy*. The tool uses Khaled Hosny's machine-readable
transcription of both (raqim-kashida, MIT licence). The printed originals were not consulted.

* Never after ل or ك. Never before ص ع و ح, nor before a final ف ق ي.
* Best before a final ه / ة, and before ط.
* At most one Kashida per word (two in the Extended version, never on consecutive joins).
* A join marked "Avoid" is never opened automatically, and only spaces between words are widened, never the breaks inside a word.

**Maximum lengths (9 / 7 / 4.5 nuqtas) are defaults chosen for this tool.** No published figure could be confirmed. They are
in `naskh_rules.json` and should be set by a calligrapher.

Masters disagree. Afifi forbids extension after ل; Muhammad Muʾnis treats ل like ب. Change `after_lam` to follow Muʾnis.
Where the uploaded work already has a long Kashida, the calligrapher's own practice outweighs a "discouraged" rule.

### The shape of the stroke

In written Naskh a long join is not a level bar. It is one hanging curve from letter to letter. The curve used here was measured on 951 joins in
the reference handwriting supplied for this project:

* **Depth** below the line between its two ends: 1.2 × (1 − e^(−S/4)) nuqta for a join of span S. The deeper curve comes gradually as the join opens.
* **Between two teeth** the curve hangs evenly, like a parabola.
* **Before an upright letter** (alif, dal, lam) the lowest point lies near the upright, and the stroke turns up in a round foot. 78% of the depth is an even
  bowl; the rest is a turn that fades over about 15% of the span. How round it can be is taken from the letter itself, so the stroke does not wave.
* **Direction**: under a tooth there is a corner, and the curve starts freely. Elsewhere it starts in the direction in which the pen leaves the letter.
* **Thickness**: both ends keep the thickness they had; the level middle is continued. Long joins in the uploaded work set the thickness of new ones.

The depth of the uploaded work's own joins is measured too, and new curves follow it. **Curve** in the editor makes a single Kashida deeper or flatter.

## Limits and how they are handled

| Limit | Handling |
|---|---|
| The recogniser learned from synthetic Naskh (open fonts bent to imitate a hand) and from two manuscripts. Other hands vary more. | Doubtful joins are marked "check". Typing the text removes most doubt. Each export stores the user's decisions, and `ml/harvest.py` turns them into training data. |
| Letters that look alike without dots (ب ت ن ي teeth) cannot be told apart by shape. | The rules work on families, which share the same behaviour. |
| Touching letters look like joins; broken strokes hide joins. | Click the stroke to open it, correct a space, or adjust the ink threshold. |
| Joins that rise steeply or stack (لحـ, نجـ, بمـ) have no level stroke to extend. | They are not offered. This matches practice: such joins are not extended in Naskh. |
| Long letter forms (wide ك, extended س or ب bowls) are a different technique from a Kashida. | Never suggested. A user can open such a stroke by clicking it. |
| Gold rosettes and verse markers are not writing. | They are found by shape and colour, kept whole, and moved without being opened. |
| The long lower stroke of ك is often missed. | Click it to add a Kashida. |
| In a batch, writing that runs sideways on a page is not separated properly. | Remove it from the list, or open that page as a single artwork and drag a box around the text. |
| Horizontal lines only; interlaced Thuluth-style compositions are outside its scope. | Reported when no writing line is found. |
| An outline cannot hold more detail than the scan. | A 600 dpi scan is recommended; low resolution triggers a warning. |
| Paper texture and shading inside the ink are not carried into the result. | This is the price of clean vector artwork. The scan is kept, and the paper colour can be used as background. |
| Joins with almost no stroke between the letters (بر, له) cannot be opened safely. | They are left out rather than distorting a letter. |
| Taste. | Every decision is editable, and the tool stops at natural limits and reports the shortfall. |

## What was open comes back

`web/src/lib/keep.ts` keeps the open artwork and the open batch in the browser's own storage on this computer (IndexedDB). A page and a reading never change
once they are there, so after a change only a small list is written: settings, sizes and your own Kashidas. It holds the last artwork and the last batch, and
it goes when the batch is cleared. It is a safety net; saving is still what keeps your work.
