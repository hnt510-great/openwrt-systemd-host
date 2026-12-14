#!/usr/bin/env python3
"""Project a normalized native userspace profile onto the common amd64 kernel."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_build.kernel.profile import project


if __name__ == '__main__':
    config, manifest = map(Path, sys.argv[1:])
    text = config.read_text()
    output = project(text, json.loads(manifest.read_text()) if manifest.is_file() else {})
    if output != text:
        config.write_text(output)
