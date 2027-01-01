# Kashida

Widens handwritten Naskh, for example from 40 to 50 inches, without enlarging or stretching a single letter. It uses only what a
calligrapher would: curved Kashidas and wider word spaces.

## Get it

**Mac:** **[Download Kashida v1.2.1.dmg](https://github.com/Malikulashtar/kashida/raw/main/Kashida%20v1.2.1.dmg)** (for Apple silicon and Intel Macs with macOS 14 or later). Open it
and drag Kashida onto Applications.

The first time, your Mac will say it cannot check the app, because it is not registered with Apple. Close that message, open
**System Settings → Privacy & Security**, scroll down to Security, and click **Open Anyway** next to Kashida. You do this once.

From then on it keeps itself up to date: when there is a new version it asks, and **Update** installs it. To look at once, choose
**Check for Updates…** in the Kashida menu. Version 1.1 cannot do this yet, so replace it by hand one last time.

**Windows, or without installing:** **[download Kashida.html](https://github.com/Malikulashtar/kashida/raw/main/Kashida.html)** and double-click it.

Both work without internet, and your artwork stays on your computer. The Mac app only asks GitHub whether there is a newer version; you can switch that off in
the Kashida menu. `Kashida.html` does not update itself: download it again.

## Use it

1. Open a PNG, JPG, TIFF, PDF or SVG. With a full page, drag a box around your text and press **Use this text**.
2. Type the written width and the width you need. The app suggests its Kashidas in three versions: Conservative, Balanced and Extended.
3. **Add your own:** click any stroke of a letter, or a **+**. A Kashida opens right there.
4. Click a gold dot to change a Kashida: drag its white handle, make it deeper or flatter, or remove it. Yours stay as you set them, and the
   app's own ones share out the rest, so the width still comes out right. To stop that, switch off **Keep the needed width**.
5. **Export** as SVG, PDF, PNG, TIFF or JPEG at the exact size. **Save project** keeps everything in one `.kashida` file.

If a Kashida cannot be opened where you click, for example on a dot or in a closed loop, the app tells you why.

Typing what the text says is optional. It helps the app name the letters and is never drawn.

## Many at once

1. Choose **Batch processing** and add files, a whole folder, or a PDF. Every line of a page becomes a text of its own; switch off **Each line its own file**
   to keep pages whole. Remove what you do not need with **×**; **Undo** brings it back.
2. Set the width for all: wider by a **percentage**, **all equal**, or an **exact size**. Tick some texts to give only those other settings.
3. Click a text to see it large, and add or change its Kashidas by hand. Page Up and Page Down go to the next one.
4. **Export all** puts one file for each text in a folder (on the Mac) or in one ZIP file.
5. **Save batch** (⌘S) keeps everything in one `.kashida` file: the originals, settings and your own Kashidas. Open it another day and carry on.

A line takes a few seconds. You can go on working in the texts that are ready while the others are read.

## What to know

* The lengths it allows, and the final word on taste, need a calligrapher's review. To follow your own school, edit
  `backend/app/core/data/naskh_rules.json`.
* Pictures are limited to 160 megapixels per export. SVG and PDF have no such limit.
* What was measured, and what was not, is in [docs/VALIDATION.md](docs/VALIDATION.md). How it works is in
  [docs/TECHNICAL_APPROACH.md](docs/TECHNICAL_APPROACH.md).

## For developers

```
Kashida.html   the finished app in one file
backend/       the engine (Python): ink, outlines, joins, letter recogniser, rules, Kashida curve, export, and its tests
web/           the screens and the bridge that runs the engine inside the page
mac/           the Mac app around Kashida.html
samples/       test artwork and where it comes from
```

Build `Kashida.html` after a change (Node 20+, Python 3.10+):

```bash
cd web && npm install && ./vendor.sh && pip install --target .site svgelements defusedxml && python pack.py .site && npm run build
```

Build the Mac app, on a Mac: `mac/build.sh`. On GitHub this happens by itself: every change to the app builds it, tries it on macOS 15 and 26, and
puts the disk image, `update.json` and pictures of the tests on the branch `mac-build`.

Publish a new version:

1. Raise both version numbers in `mac/Info.plist` and the one in `web/package.json`, and say what is new in `mac/What is new.txt`.
2. Push, wait for the build, and look at the pictures on `mac-build`.
3. Copy the new disk image **and** `update.json` from `mac-build/dmg` to the top of `main`, in one commit, and change the link above.
4. GitHub then tries the real thing: a Mac with version 1.2 finds the new one and installs it (`.github/published-test.sh`).

Every installed Kashida reads `update.json` on `main` and offers that version within the hour. This needs the repository to be public. It installs the
disk image only if its size and SHA-256 are the ones in `update.json`.

Tests: `cd backend && pip install -r requirements.txt pytest httpx && python -m pytest`, and `cd web && npm test && npm run typecheck`.

## Credits

* Rules: Benatia, Elyaakoubi and Lazrek, [TUGboat 27(2), 2006](https://tug.org/TUGboat/tb27-2/tb87benatia.pdf), and Fawzi Salim Afifi, through
  Khaled Hosny's [raqim-kashida](https://github.com/aliftype/raqim-kashida) (MIT).
* The sample line: *Dalāʾil al-Khayrāt*, BnF, Arabe 6859 (gallica.bnf.fr / BnF), through [OpenITI](https://github.com/OpenITI/arabic_ms_data). The BnF
  allows free reuse only for non-commercial purposes: see `samples/SOURCE.md` before selling this app.
* Parts by others inside `Kashida.html`: see `web/NOTICES.txt`.
