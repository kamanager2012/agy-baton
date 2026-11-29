"""python -m agy_switch 入口。"""
from __future__ import annotations

import sys

from .cli_main import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
