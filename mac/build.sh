#!/bin/bash
# Builds Kashida.app, the disk image and update.json in mac/build. Needs a Mac with Apple's Command Line Tools.
# TRYOUT=1.1.9 mac/build.sh <new folder> builds only an app with that version number, which looks for updates on this Mac (see update-test.sh).
# With REAL=1 as well, it looks on GitHub, as the finished app does.
set -euo pipefail
cd "$(dirname "$0")"
if [ -n "${1:-}" ] && [ -e "$1" ]; then echo "$1 is already there. Name a new folder."; exit 1; fi       # only its own build folder is ever emptied
OUT="${1:-build}" VERSION="${TRYOUT:-$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' Info.plist)}"
APP="$OUT/Kashida.app" STAGE="$OUT/image"
[ -n "${1:-}" ] || rm -rf build
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$STAGE"
FLAG=""; [ -z "${TRYOUT:-}" ] || [ -n "${REAL:-}" ] || FLAG="-D TRYOUT"
P=""
for A in arm64 x86_64; do
  xcrun swiftc -O $FLAG -target "$A-apple-macos14.0" -framework AppKit -framework WebKit -framework CryptoKit -framework UniformTypeIdentifiers src/*.swift -o "$OUT/Kashida-$A" &
  P="$P $!"
done
for p in $P; do wait $p; done
xcrun lipo -create "$OUT"/Kashida-arm64 "$OUT"/Kashida-x86_64 -output "$APP/Contents/MacOS/Kashida"
cp Info.plist "$APP/Contents/Info.plist"; cp Kashida.icns ../Kashida.html "$APP/Contents/Resources/"
printf 'APPL????' > "$APP/Contents/PkgInfo"
if [ -n "${TRYOUT:-}" ]; then
  /usr/libexec/PlistBuddy -c "Set CFBundleShortVersionString $TRYOUT" -c "Add NSAppTransportSecurity dict" -c "Add NSAppTransportSecurity:NSAllowsArbitraryLoads bool true" "$APP/Contents/Info.plist"
fi
xattr -cr "$APP"; codesign --force --sign - "$APP"; codesign --verify --strict "$APP"
[ -z "${TRYOUT:-}" ] || exit 0
cp -R "$APP" "How to open Kashida.txt" "$STAGE/"; ln -s /Applications "$STAGE/Applications"
DMG="$OUT/Kashida-v$VERSION.dmg"
for n in 1 2 3 4 5; do hdiutil create -volname Kashida -srcfolder "$STAGE" -ov -format UDZO "$DMG" && break; [ $n = 5 ] && exit 1; sleep 4; done   # the system sometimes still holds the folder
hdiutil verify "$DMG"; ls -la "$DMG"
# What every installed Kashida reads to find out about this version. It goes into the release together with the disk image.
python3 - "$DMG" "$VERSION" "$(/usr/libexec/PlistBuddy -c 'Print LSMinimumSystemVersion' Info.plist)" "What is new.txt" "$OUT/update.json" <<'PY'
import hashlib, json, os, sys
dmg, version, system, new, out = sys.argv[1:]
data = open(dmg, "rb").read()
notes = [l.strip() for l in open(new, encoding="utf8") if l.strip() and not l.startswith("#")]
json.dump(dict(version=version, file=os.path.basename(dmg), size=len(data), sha256=hashlib.sha256(data).hexdigest(), system=system, notes=notes), open(out, "w", encoding="utf8"), indent=2, ensure_ascii=False)
PY
cat "$OUT/update.json"
