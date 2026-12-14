#!/usr/bin/env python3
"""Run a command against an audited native root."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.runner.cli import main


if __name__ == '__main__':
    sys.exit(main())
