#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
id="${1:-$(defaults read local.smartmuscle.m2523 verifiedScale)}"
limit="${2:-1200}"
app="$PWD/../../../.codex_tmp/m2523/M2523Recorder.app"
exe="$app/Contents/MacOS/M2523Recorder"
if pgrep -x M2523Recorder >/dev/null; then echo "已有采集任务"; exit 1; fi
if [[ ! -x "$exe" || Recorder.swift -nt "$exe" || Info.plist -nt "$app/Contents/Info.plist" ]]; then
 mkdir -p "$app/Contents/MacOS"
 cp Info.plist "$app/Contents/"
 swiftc Recorder.swift -o "$exe"
 codesign --force -s - "$app"
fi
dir="$PWD/../04_原始实验数据/$(date +%Y%m%d_%H%M%S)"
mkdir "$dir"
echo PRE > "$dir/control"
echo "$dir"
open -n --stdout "$dir/events.jsonl" --stderr "$dir/errors.log" "$app" --args "$id" "$dir/control" "$limit"
