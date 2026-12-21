#!/bin/zsh
set -eu
cd "${0:A:h}"
dir=../04_原始实验数据/20261220_132440
for script in analysis inventory steps corners diagnostics links view verify; do
    python3 -B "$script.py" "$dir"
done
