#!/usr/bin/env python3
"""Manage native kernel batches."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.kernel.cli import run_cli


if __name__ == '__main__':
    sys.exit(run_cli())
