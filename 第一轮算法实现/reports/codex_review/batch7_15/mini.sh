set -eu
r="$(cd "$(dirname "$0")" && pwd)"
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$r/tmp"
cd "$r/check/第一轮算法实现"
/opt/anaconda3/bin/python3 -B "$r/$1.py" > "$r/$1.json"
