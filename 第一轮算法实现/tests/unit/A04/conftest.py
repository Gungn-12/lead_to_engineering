"""A04 测试共享设置：只读本地契约 / 样例；合成输入由 builders.py 构造。"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[2]
sys.path.insert(0, str(HERE))
