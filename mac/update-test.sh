#!/bin/bash
# An installed older Kashida finds the new one, asks, installs it and starts again: update-test.sh <folder with the disk image and update.json> <folder for pictures>
# Only for a test machine: it replaces /Applications/Kashida.app.
set -u
[ "${CI:-}" = true ] || { echo "This replaces the Kashida in Applications, so it only runs on a test machine (CI=true)."; exit 1; }
NEW="$(cd "$1" && pwd)"; OUT="$2"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; : > "$OUT/result.txt"
T="$(mktemp -d)"; A=/Applications/Kashida.app
ok() { if [ "$2" = 0 ]; then echo "ok   $1 ${3:-}"; else echo "FAIL $1 ${3:-}"; fi | tee -a "$OUT/result.txt"; }
key() { osascript -e "tell application \"System Events\" to $1" >/dev/null; sleep "${2:-1}"; }
shot() { screencapture -x "$OUT/$1.png"; }
version() { /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' $A/Contents/Info.plist; }
pid() { pgrep -x Kashida | head -1; }
# What the question on the screen says, and waiting until it says something
says() { osascript -e 'tell application "System Events" to tell process "Kashida" to tell sheet 1 of window 1 to get (value of static texts) & (name of buttons)' 2>/dev/null; }
see() { for i in $(seq "$2"); do says | grep -q "$1" && return 0; sleep 1; done; return 1; }
WANT="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$NEW/update.json")"
pkill -x Kashida; TRYOUT=1.1.9 "$HERE/build.sh" "$T/old" || exit 1
rm -rf $A; cp -R "$T/old/Kashida.app" /Applications/
L="$T/site/latest/download"; mkdir -p "$L" "$T/site/download/v$WANT"; cp "$NEW"/*.dmg "$T/site/download/v$WANT/"     # laid out like the releases on GitHub
 (cd "$T/site" && exec python3 -m http.server 8765 --bind 127.0.0.1 >"$OUT/server.txt" 2>&1) & SERVER=$!
# first a description that does not fit the disk image: nothing may change
python3 -c 'import json,sys; u=json.load(open(sys.argv[1])); u["sha256"]="0"*64; json.dump(u,open(sys.argv[2],"w"))' "$NEW/update.json" "$L/update.json"
for i in $(seq 60); do curl -s -o /dev/null http://127.0.0.1:8765/latest/download/update.json && break; sleep 1; done       # the server needs a moment
open -a $A; see "Update now" 40; ok "asks" $?; shot 1-asks; key 'key code 36' 1; see "could not be downloaded" 40; ok "a disk image that is not the announced one is refused" $?; shot 2-refused; key 'key code 36' 2
[ "$(version)" = 1.1.9 ] && [ -n "$(pid)" ] && grep -q 'dmg.* 200' "$OUT/server.txt" && [ ! -e /Applications/.Kashida.app.update ]; ok "and changes nothing" $? "still $(version)"
key 'keystroke "q" using command down' 3; [ -z "$(pid)" ]; ok "quits" $?
# now the real one
cp "$NEW/update.json" "$L/update.json"; open -a $A; see "Update now" 40; P="$(pid)"; shot 3-asks; key 'key code 36' 1; shot 4-downloads
see "is ready" 90; ok "downloads and prepares the new version" $?; shot 5-ready; [ "$(version)" = 1.1.9 ]; ok "waits until it may restart" $?
key 'key code 36' 1; for i in $(seq 30); do [ "$(version)" = "$WANT" ] && [ -n "$(pid)" ] && [ "$(pid)" != "$P" ] && break; sleep 1; done; sleep 7; shot 6-new
[ "$(version)" = "$WANT" ]; ok "the new version is installed" $? "$(version)"
[ -n "$(pid)" ] && [ "$(pid)" != "$P" ]; ok "and running" $?
codesign --verify --strict $A; ok "whole and signed" $?
[ -z "$(ls -A /Applications | grep '^\.Kashida')" ]; ok "nothing left behind" $?
key 'keystroke "q" using command down' 3; pkill -x Kashida; kill $SERVER; exit 0
