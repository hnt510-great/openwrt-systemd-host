"""Assemble a native x86/64 image from the signed repository."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from native_build.image.common import DEFAULT_IMAGES_DIR_REL, DEFAULT_REPO_DIR_REL, DEFAULT_WORK_DIR_REL
from native_build.image.media import build_image
from native_build.kernel.profile import default_kernel_dir
from native_build.kernel.verification import REPO_ROOT


def main() -> int:
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_build = sub.add_parser('build', help='Assemble offline-verified rootfs and x86/64 UEFI/GPT image')
    p_build.add_argument('--repo', type=Path, default=REPO_ROOT)
    p_build.add_argument('--config', type=Path, default=None, help='Normalized root .config path')
    p_build.add_argument('--repo-dir', type=Path, default=None, help='Unified signed APK repo directory')
    p_build.add_argument('--work-dir', type=Path, default=None, help='Native userspace work directory')
    p_build.add_argument('--kernel-manifest', type=Path, default=None, help='Track 1 kernel-manifest.json path')
    p_build.add_argument('--host-dir', type=Path, default=None, help='native-host staging_dir/host directory')
    p_build.add_argument('--keys-dir', type=Path, default=None, help='native-host keys directory')
    p_build.add_argument('--output-dir', type=Path, default=None, help='Output images directory')
    p_build.add_argument('--output', type=Path, default=None, help='Optional explicit output image path')
    p_build.add_argument('--m2-manifest', type=Path)
    p_build.add_argument('--root-manifest', type=Path)
    p_build.add_argument('--manifest', type=Path, default=None, help='Optional manifest JSON output path')
    p_build.add_argument('--epoch', type=int, default=None, help='Optional SOURCE_DATE_EPOCH override')

    args = parser.parse_args()
    repo_root = args.repo.resolve()

    if args.cmd == 'build':
        def path(value, key, default):
            return (repo_root / (value or os.environ.get(key, default))).resolve()

        work_dir = path(args.work_dir, 'NATIVE_WORK_DIR', DEFAULT_WORK_DIR_REL)
        host = path(None, 'NATIVE_HOST_ROOT', 'build_dir/native-host')
        config_path = path(args.config, 'NATIVE_CONFIG', work_dir / 'tmp/.effective.config')
        kernel = path(None, 'NATIVE_KERNEL_DIR', default_kernel_dir(work_dir, config_path))
        repo_dir = path(args.repo_dir, 'NATIVE_REPO_DIR', DEFAULT_REPO_DIR_REL)
        kernel_manifest = path(args.kernel_manifest, 'NATIVE_KERNEL_MANIFEST', kernel / 'kernel-manifest.json')
        host_dir = path(args.host_dir, 'NATIVE_HOST_DIR', host / 'staging_dir/host')
        keys_dir = path(args.keys_dir, 'NATIVE_KEYS_DIR', host / 'keys')
        output_dir = path(args.output_dir, 'NATIVE_IMAGES_DIR', DEFAULT_IMAGES_DIR_REL)

        try:
            manifest = build_image(
                repo_root=repo_root,
                config_path=config_path,
                repo_dir=repo_dir,
                work_dir=work_dir,
                kernel_manifest_path=kernel_manifest,
                host_dir=host_dir,
                keys_dir=keys_dir,
                output_dir=output_dir,
                output_path=args.output,
                epoch_override=args.epoch,
                manifest_output=args.manifest,
                m2_manifest=args.m2_manifest,
                root_manifest=args.root_manifest,
            )
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            print(f'native-image ERROR: {exc}', file=sys.stderr)
            return 1

        print(
            f"Built {manifest['image_path']} (sha256={manifest['image_sha256'][:12]}, "
            f"installed={manifest['installed_package_count']}, kernel={manifest['kernel_release']}, "
            f"index={manifest['repo_index_sha256'][:12]}, tracks={manifest['track_counts']})"
        )
        if installer := manifest.get('installer_iso'):
            print(f"Built {installer['path']} (sha256={installer['sha256'][:12]})")
        return 0

    return 1
