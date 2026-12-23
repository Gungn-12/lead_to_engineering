"""Test-session hygiene: never write Python bytecode for this local project."""

import sys

sys.dont_write_bytecode = True

