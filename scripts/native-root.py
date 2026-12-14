#!/usr/bin/env python3
"""Manage native build roots and package repositories."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.root.cli import main


if __name__ == '__main__':
    sys.exit(main())
