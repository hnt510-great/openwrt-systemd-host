#!/usr/bin/env python3
"""Develop an isolated amd64 kernel group."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.kernel.amd64 import main


if __name__ == '__main__':
    sys.exit(main())
