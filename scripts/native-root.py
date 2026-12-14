#!/usr/bin/env python3
"""Make entry point and compatibility exports for the pinned kernel scripts."""
from pathlib import Path
import sys

# Some callers load this script by filename from outside the checkout.
scripts = str(Path(__file__).resolve().parent)
if scripts not in sys.path:
    sys.path.insert(0, scripts)

from native_build.apk import adbdump_json as _adbdump_json, verify_signed_apk_repo
from native_build.compat import checkout_lock
from native_build.filesystem import write_text_atomic as _write_text_atomic
from native_build.paths import DEFAULT_UNIFIED_REPO_REL, find_host_apk, native_host_root
from native_build.root.bootstrap.initial import verify_bootstrap_root
from native_build.root.bootstrap.m3 import verify_m3_root
from native_build.root.bootstrap.wave1 import verify_wave1_root
from native_build.root.cli import main
from native_build.root.overlay import overlay_install_unified, write_overlay_tool_inputs
from native_build.root.repository.imports import (
    import_track_apks, lookup_packageinfo_sources as _lookup_packageinfo_sources,
)
from native_build.root.verification import verify_native_root
from native_build.root.workspace import prepare_workspace


if __name__ == '__main__':
    sys.exit(main())
