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
"$CLICK" 434 546; sleep 3; shot 3-clicked
keys 'keystroke "s" using command down' 3; shot 4-save; goto "$D"; keys 'key code 36' 4; shot 5-saved
[ -s "$D/line.kashida" ]; ok "opened with the Open window, saved with the Save window" $?
has "$D/line.kashida" 'any(v > 0 for v in p["mine"]["sites"].values())'; ok "a Kashida added with the mouse" $?
# one step longer and saved, then four steps in a row and saved: the file must have all four
len() { python3 -c 'import json,sys; print(sum(json.load(open(sys.argv[1]))["mine"]["sites"].values()))' "$D/line.kashida"; }
A="$(len)"; keys 'key code 123' 1; keys 'keystroke "s" using command down' 3; B="$(len)"; for i in 1 2 3 4; do keys 'key code 123' 0.5; done; keys 'keystroke "s" using command down' 3; C="$(len)"
python3 -c "import sys; a, b, c = $A, $B, $C; sys.exit(not (b > a and abs((c - b) - 4 * (b - a)) <= 3))"; ok "several changes in a row, then ⌘S: all of them are in the file" $? "$A, $B, $C"
keys 'keystroke "z" using command down' 2; keys 'keystroke "e" using command down' 3; shot 6-export
"$CLICK" 709 493; sleep 5; shot 7-export-save
keys 'key code 36' 4; F="$(find "$HOME" -maxdepth 3 -name 'line *in.svg' -not -path '*/Library/*' 2>/dev/null | head -1)"; grep -q '<svg' "$F" 2>/dev/null; ok "exported an SVG with the Save window" $? "$F"
keys 'key code 53' 2; "$CLICK" 598 646; sleep 2
keys 'keystroke "q" using command down' 3; shot 8-quit; alive; ok "asks before quitting with unsaved work" $?
keys 'key code 53' 2; alive; ok "Cancel keeps it open" $?
keys 'keystroke "q" using command down' 3; keys 'key code 36' 6; shot 9-quit-save
! alive; ok "saves and quits" $?
has "$D/line.kashida" 'p["key"] == "extended"'; ok "with the last change, in the file it came from" $?
# a batch: two pictures chosen together, and exported into a new place in one ZIP file
cp "$HERE/../samples/naskh-manuscript-line-2.png" "$D/line 2.png"; open -a /Applications/Kashida.app "$D/line.png" "$D/line 2.png"; sleep 60; shot 10-batch
keys 'keystroke "s" using command down' 3; goto "$D"; keys 'key code 36' 4; shot 11-batch-saved; F="$(find "$D" -name '*.kashida' -not -name 'line.kashida' | head -1)"; unzip -tq "$F" >/dev/null 2>&1; ok "a batch of two files, saved with the Save window" $? "$F"
keys 'keystroke "e" using command down' 3; shot 12-batch-export; keys 'key code 53' 1
keys 'keystroke "q" using command down' 4; ! alive; ok "nothing to ask when everything is saved" $?
shot 13-end; alive && pkill -x Kashida; exit 0
