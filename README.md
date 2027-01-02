# Kashida

Widens handwritten Naskh, for example from 40 to 50 inches, without enlarging or stretching a single letter. It uses only what a
calligrapher would: curved Kashidas and wider word spaces.

## Download

**[Download Kashida](https://github.com/Malikulashtar/kashida/releases/latest)**

**Mac:** choose the file that ends in `.dmg` (Apple silicon and Intel Macs, macOS 14 or later).

1. Open the DMG and drag Kashida to Applications.
2. Open Kashida. The first time, your Mac will say it cannot check the app, because it is not registered with Apple. Close that message.
3. Open System Settings, choose Privacy & Security, scroll down to Security, and click **Open Anyway** next to the line about Kashida.

You do this once. After that, Kashida updates itself.

**Windows, or without installing:** choose **Kashida.html** and double-click it. It is the same app. It does not update itself: download it again.

Both work without internet, and your artwork stays on your computer.

## Use it

1. Drop your files: PNG, JPG, TIFF, PDF or SVG, or a whole folder. Say how much wider, and press **Add the Kashidas**.
   * **A text I choose:** with a full page, drag a box around your text and press **Use this text**.
   * **Every line:** each line of each page becomes a text of its own. With several files it always works this way.
2. Type the written width and the width you need, for example 40 and 50 inches. Choose **Conservative**, **Balanced** or **Extended**: click, or keys 1 to 3.
3. **Add your own:** click any stroke of a letter, or a **+**. A Kashida opens right there.
4. Click a gold dot to change a Kashida: drag its white handle, make it deeper or flatter, or remove it. Yours stay as you set them, and the
   app's own ones share out the rest, so the width still comes out right. To stop that, switch off **Keep the needed width** under **Settings**.
5. **Export** (⌘E) as SVG, PDF, PNG, TIFF or JPEG at the exact size.

If a Kashida cannot be opened where you click, for example on a dot or in a closed loop, the app tells you why. Typing what the text says is
optional. It helps the app name the letters and is never drawn.

## Batches

* The list shows every text. **Not wide enough** shows only those that did not reach the width you asked for.
* On the right you set the width for all: a **percentage**, **all equal**, or an **exact size**. Tick some texts to give only those other settings.
* Click a text to change it by hand. The others stand at its side. **Previous** and **Next**, or Page Up and Page Down, go through them.
* **Export all** puts one file for each text in a folder (on the Mac) or in one ZIP file.
* **Save batch** (⌘S) puts everything in one `.kashida` file: the originals, settings and your own Kashidas. Double-click it to carry on, on any computer.

What you had open also comes back by itself: choose **Continue** on the start screen. It is kept only on your computer, and only the last one, so save
what you want to keep.

A line takes a few seconds. You can go on working in the texts that are ready while the others are read.

## Updates

The Mac app looks at the releases of this repository when it opens and once an hour while it is open. When there is a newer version it asks: **Update** or
**Later**. Update downloads it, checks that it arrived complete, puts it in place of the old one and restarts Kashida. If anything goes wrong, the version
you have stays as it is.

Kashida has to be in Applications for this. **Kashida › Check for Updates…** looks right away, and **Look for Updates Automatically** in the same menu turns it
off. It only reads a small file, `update.json`. Nothing about you or your artwork is sent. This works only while this repository is public. Version 1.1 cannot
do this yet, so replace it by hand one last time.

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

Build the Mac app, on a Mac: `mac/build.sh`. On GitHub this happens by itself, on `main` and on every branch whose name begins with `release-`. It tries the
app on macOS 15 and 26, and puts the disk image and pictures of the tests on the branch `mac-build`.

To publish an update, raise both version numbers in `mac/Info.plist` and the one in `web/package.json`, and write what changed in `mac/What is new.txt`. Once
that is on `main`, GitHub builds the disk image, tries the app and a real update, and puts it under **Releases** if all of it works. Everyone who has Kashida is
asked from then on. A version that is out is never replaced.

`update.json` and the disk image on `main` are only for versions 1.2 and 1.2.1, which still look for updates there.

Tests: `cd backend && pip install -r requirements.txt pytest httpx && python -m pytest`, and `cd web && npm test && npm run typecheck`.

## Credits

* Rules: Benatia, Elyaakoubi and Lazrek, [TUGboat 27(2), 2006](https://tug.org/TUGboat/tb27-2/tb87benatia.pdf), and Fawzi Salim Afifi, through
  Khaled Hosny's [raqim-kashida](https://github.com/aliftype/raqim-kashida) (MIT).
* The sample line: *Dalāʾil al-Khayrāt*, BnF, Arabe 6859 (gallica.bnf.fr / BnF), through [OpenITI](https://github.com/OpenITI/arabic_ms_data). The BnF
  allows free reuse only for non-commercial purposes: see `samples/SOURCE.md` before selling this app.
* Parts by others inside `Kashida.html`: see `web/NOTICES.txt`.
