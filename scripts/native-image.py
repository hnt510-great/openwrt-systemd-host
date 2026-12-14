#!/usr/bin/env python3
"""Assemble offline EFI and ISO media from signed native APKs."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.image.cli import main


if __name__ == '__main__':
    sys.exit(main())
