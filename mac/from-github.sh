#!/bin/bash
# The real thing: installs an older Kashida and lets it find the newest version on GitHub: from-github.sh <older Kashida.app>
# Only for a test machine: it puts that Kashida into Applications.
set -u
[ "${CI:-}" = true ] || { echo "This replaces the Kashida in Applications, so it only runs on a test machine (CI=true)."; exit 1; }
OLD="$1" A=/Applications/Kashida.app BAD=0
ok() { if [ "$2" = 0 ]; then echo "ok   $1 ${3:-}"; else echo "FAIL $1 ${3:-}"; BAD=1; fi; }
key() { osascript -e "tell application \"System Events\" to $1" >/dev/null; sleep "${2:-1}"; }
says() { osascript -e 'tell application "System Events" to tell process "Kashida" to tell sheet 1 of window 1 to get (value of static texts) & (name of buttons)' 2>/dev/null; }
see() { for i in $(seq "$2"); do says | grep -q "$1" && return 0; sleep 1; done; return 1; }
version() { /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' $A/Contents/Info.plist; }
pid() { pgrep -x Kashida | head -1; }
WANT="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$(dirname "$0")/Info.plist")"
[ ! -e $A ] || { echo "There is a Kashida in Applications already."; exit 1; }
ditto "$OLD" $A; WAS="$(version)"; echo "installed $WAS"
open -a $A; see "Kashida $WANT is here" 60; ok "finds $WANT on GitHub" $?; says; P="$(pid)"; key 'key code 36' 1; see "is ready" 180; ok "downloads and prepares it" $?; key 'key code 36' 1
for i in $(seq 40); do [ "$(version)" = "$WANT" ] && [ -n "$(pid)" ] && [ "$(pid)" != "$P" ] && break; sleep 1; done
[ "$(version)" = "$WANT" ]; ok "the new version is installed" $? "$(version)"; [ -n "$(pid)" ] && [ "$(pid)" != "$P" ]; ok "and running" $?; codesign --verify --strict $A; ok "whole and signed" $?
pkill -x Kashida; exit $BAD
