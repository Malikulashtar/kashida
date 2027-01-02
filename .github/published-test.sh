#!/bin/bash
# Versions 1.2 and 1.2.1 look for updates in update.json on main: installs 1.2.1 and lets it find what is offered there.
# Only for a test machine: it replaces /Applications/Kashida.app.
set -u
[ "${CI:-}" = true ] || { echo "This replaces the Kashida in Applications, so it only runs on a test machine (CI=true)."; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"; T="$(mktemp -d)"; A=/Applications/Kashida.app; BAD=0
RAW=https://raw.githubusercontent.com/Malikulashtar/kashida; FIRST=https://github.com/Malikulashtar/kashida/releases/download/v1.2.1/Kashida-v1.2.1.dmg; SUM=35ef5407853ab0d3449b5a996fd10a3b38def34881588b684b58907f15829804
ok() { if [ "$2" = 0 ]; then echo "ok   $1 ${3:-}"; else echo "FAIL $1 ${3:-}"; BAD=1; fi; }
key() { osascript -e "tell application \"System Events\" to $1" >/dev/null; sleep "${2:-1}"; }
says() { osascript -e 'tell application "System Events" to tell process "Kashida" to tell sheet 1 of window 1 to get (value of static texts) & (name of buttons)' 2>/dev/null; }
see() { for i in $(seq "$2"); do says | grep -q "$1" && return 0; sleep 1; done; return 1; }
version() { /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' $A/Contents/Info.plist; }
pid() { pgrep -x Kashida | head -1; }
number() { python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])' 2>/dev/null; }
WANT="$(number < "$HERE/../update.json")"
for i in $(seq 60); do [ "$(curl -s "$RAW/main/update.json" | number)" = "$WANT" ] && break; sleep 10; done; [ "$(curl -s "$RAW/main/update.json" | number)" = "$WANT" ]; ok "GitHub announces" $? "$WANT"
curl -sSfL -o "$T/first.dmg" "$FIRST" && [ "$(shasum -a 256 "$T/first.dmg" | cut -d' ' -f1)" = $SUM ] || { echo "FAIL could not get version 1.2.1"; exit 1; }
hdiutil attach "$T/first.dmg" -nobrowse -readonly -mountpoint "$T/image" >/dev/null; rm -rf $A; cp -R "$T/image/Kashida.app" /Applications/; hdiutil detach "$T/image" >/dev/null; echo "installed $(version)"
open -a $A; see "Update now" 60; ok "asks" $?; says; P="$(pid)"; key 'key code 36' 1; see "is ready" 180; ok "downloads and prepares it" $?; key 'key code 36' 1
for i in $(seq 40); do [ "$(version)" = "$WANT" ] && [ -n "$(pid)" ] && [ "$(pid)" != "$P" ] && break; sleep 1; done
[ "$(version)" = "$WANT" ]; ok "the new version is installed" $? "$(version)"; [ -n "$(pid)" ] && [ "$(pid)" != "$P" ]; ok "and running" $?; codesign --verify --strict $A; ok "whole and signed" $?
pkill -x Kashida; exit $BAD
