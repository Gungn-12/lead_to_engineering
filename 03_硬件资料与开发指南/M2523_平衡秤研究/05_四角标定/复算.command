#!/bin/zsh
set -eu
cd "${0:A:h}"
session=../04_原始实验数据/20261220_141741
python3 -B ../03_数据采集程序/verify.py "$session"
python3 -B relative.py
python3 -B field.py check1 2600 --save
python3 -B fixed.py --validate
python3 -B audit.py
