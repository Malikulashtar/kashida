#!/bin/bash
# Works the installed app with mouse and keyboard: hands.sh <folder for pictures and result.txt>. Meant for a test machine with a 1024 x 768 screen.
set -u
OUT="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$OUT"; : > "$OUT/result.txt"
D="$HOME/Kashida test"; mkdir -p "$D"; cp "$HERE/../samples/naskh-manuscript-line.png" "$D/line.png"
CLICK="$(mktemp -d)/click"; xcrun swiftc "$HERE/click.swift" -o "$CLICK"
ok() { if [ "$2" = 0 ]; then echo "ok   $1 ${3:-}"; else echo "FAIL $1 ${3:-}"; fi | tee -a "$OUT/result.txt"; }
keys() { osascript -e "tell application \"System Events\" to $1" >/dev/null; sleep "${2:-1}"; }
shot() { screencapture -x "$OUT/$1.png"; }
goto() { keys 'keystroke "g" using {command down, shift down}' 2; keys "keystroke \"$1\"" 1; keys 'key code 36' 2; }        # Go to Folder, in an Open or Save window
has() { python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); sys.exit(not eval(sys.argv[2]))' "$1" "$2" 2>/dev/null; }
alive() { pgrep -x Kashida >/dev/null; }

open -a /Applications/Kashida.app; sleep 7; alive; ok "starts" $?
keys 'keystroke "o" using command down' 3; shot 1-open; goto "$D/line.png"; keys 'key code 36' 16; shot 2-opened
"$CLICK" 381 460; sleep 3; shot 3-clicked
keys 'keystroke "s" using command down' 3; shot 4-save; goto "$D"; keys 'key code 36' 4; shot 5-saved
[ -s "$D/line.kashida" ]; ok "opened with the Open window, saved with the Save window" $?
has "$D/line.kashida" 'any(v > 0 for v in p["mine"]["sites"].values())'; ok "a Kashida added with the mouse" $?
keys 'keystroke "z" using command down' 2; keys 'keystroke "e" using command down' 3; shot 6-export
osascript -e 'tell application "System Events" to tell process "Kashida" to click (first UI element of (entire contents of window 1) whose role is "AXButton" and name is "Save SVG")' >/dev/null 2>"$OUT/ax.txt"; sleep 5; shot 7-export-save
keys 'key code 36' 4; F="$(find "$HOME" -maxdepth 3 -name 'line *in.svg' -not -path '*/Library/*' 2>/dev/null | head -1)"; grep -q '<svg' "$F" 2>/dev/null; ok "exported an SVG with the Save window" $? "$F"
keys 'key code 53' 2; "$CLICK" 674 604; sleep 2
keys 'keystroke "q" using command down' 3; shot 8-quit; alive; ok "asks before quitting with unsaved work" $?
keys 'key code 53' 2; alive; ok "Cancel keeps it open" $?
keys 'keystroke "q" using command down' 3; keys 'key code 36' 5; shot 9-quit-save; keys 'keystroke "second"' 1; keys 'key code 36' 6
! alive; ok "saves and quits" $?
F="$(find "$HOME" -maxdepth 3 -name 'second.kashida' 2>/dev/null | head -1)"; has "$F" 'p["key"] == "extended"'; ok "with the last change in it" $? "$F"
shot 10-end; alive && pkill -x Kashida; exit 0
