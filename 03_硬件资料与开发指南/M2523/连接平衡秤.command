#!/bin/zsh
set -eu
cd "${0:A:h}"
root="$PWD/../M2523_平衡秤研究"
app="$PWD/../../.codex_tmp/m2523/M2523.app"
exe="$app/Contents/MacOS/M2523"
if [[ -x "$exe" ]] && pgrep -x M2523 >/dev/null; then
    open "$app"
    exit 0
fi
if [[ ! -x "$exe" || main.swift -nt "$exe" || Info.plist -nt "$app/Contents/Info.plist" ]]; then
    mkdir -p "$app/Contents/MacOS"
    cp Info.plist "$app/Contents/"
    swiftc main.swift -o "$exe"
    codesign --force -s - "$app"
    "$exe" --test -layoutRoot "$root"
fi
open "$app" --args -layoutRoot "$root"
