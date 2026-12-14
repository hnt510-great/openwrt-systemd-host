#!/usr/bin/env python3
"""Command-line adapter for native-bootstrap."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.bootstrap import pipeline as implementation


def __getattr__(name):
    return getattr(implementation, name)


if __name__ == '__main__':
    sys.exit(implementation.main())
