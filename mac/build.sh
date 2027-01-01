#!/bin/bash
# Builds Kashida.app and the disk image in mac/build. Needs a Mac with Apple's Command Line Tools.
set -euo pipefail
cd "$(dirname "$0")"
VERSION="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' Info.plist)"
OUT=build APP="build/Kashida.app" STAGE="build/image"
rm -rf "$OUT"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$STAGE"
for A in arm64 x86_64; do
  xcrun swiftc -O -target "$A-apple-macos14.0" -framework AppKit -framework WebKit main.swift -o "$OUT/Kashida-$A"
done
xcrun lipo -create "$OUT"/Kashida-arm64 "$OUT"/Kashida-x86_64 -output "$APP/Contents/MacOS/Kashida"
cp Info.plist "$APP/Contents/Info.plist"; cp Kashida.icns ../Kashida.html "$APP/Contents/Resources/"
printf 'APPL????' > "$APP/Contents/PkgInfo"
xattr -cr "$APP"; codesign --force --sign - "$APP"; codesign --verify --strict "$APP"
cp -R "$APP" "How to open Kashida.txt" "$STAGE/"; ln -s /Applications "$STAGE/Applications"
DMG="$OUT/Kashida v$VERSION.dmg"
for n in 1 2 3 4 5; do hdiutil create -volname Kashida -srcfolder "$STAGE" -ov -format UDZO "$DMG" && break; [ $n = 5 ] && exit 1; sleep 4; done   # the system sometimes still holds the folder
hdiutil verify "$DMG"; ls -la "$DMG"
