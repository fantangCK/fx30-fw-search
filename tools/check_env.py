#!/usr/bin/env python3
"""One-shot environment check wrapper."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdt_lossless_raw import check_environment


if __name__ == "__main__":
    sys.exit(0 if check_environment() else 1)
