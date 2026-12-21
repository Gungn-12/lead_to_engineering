#!/bin/zsh
set -eu
cd "${0:A:h}"
dir=$(ls -dt ../04_原始实验数据/20*/ | head -1)
if [[ $# != 1 ]] || ! pgrep -x M2523Recorder >/dev/null; then
 echo '需要一个工况标签，且采集器正在运行。STOP 会停止采集。'
 exit 1
fi
echo "$1" > "$dir/control.tmp"
mv "$dir/control.tmp" "$dir/control"
