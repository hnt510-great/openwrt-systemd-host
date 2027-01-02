"""Build the live installer root, initramfs and offline ISO."""

import hashlib
import json
import os
from pathlib import Path
import sys

from native_build.hashing import sha256_file
from native_build.image.common import run
from native_build.image.disk import grub_boot_settings, kernel_media_identity
from native_build.image.rootfs import check_amd64_modules, copy_installer_overlay, prepare_rootfs


def selected_firmware(repo_manifest, install_specs):
    """Select requested firmware from the verified repo, including userspace builds for imported kernels."""
    requested = {spec.split('=', 1)[0] for spec in install_specs}
    return sorted(entry['name'] for entry in repo_manifest['packages']
                  if entry['name'] in requested
                  and entry['source'].startswith(('kernel:firmware/', 'package/firmware/')))


def build_iso(*, repo_root, work, config, host_tools, native_host_bin, tools_path, source_date_epoch,
              km, installer_root, components_dir, sqfs_options, esp, staged_iso):
    kernel_release = km['kernel_release']
    metadata_dir = 'usr/lib/linux' if km.get('schema_version') == 3 else 'usr/lib/openwrt-kernel'
    kernel_identity = kernel_media_identity(km)
    grub_image_dir = Path(km['grub_image_dir'])
    bzimage_path = Path(km['bzimage_path'])
    version = config.get('CONFIG_VERSION_NUMBER') or 'SNAPSHOT'
    kernel_dir = installer_root / metadata_dir / kernel_release
    if sha256_file(kernel_dir / 'vmlinuz') != km['bzimage_sha256']:
        raise RuntimeError('Installer rootfs kernel does not match the Track 1 bzImage')
    copy_installer_overlay(repo_root, installer_root, work, native_host_bin)
    prepare_rootfs(
        repo_root=repo_root, rootfs=installer_root, native_host_bin=native_host_bin,
        source_date_epoch=source_date_epoch, systemd_enabled=config.get('CONFIG_OPENWRT_SYSTEMD') == 'y',
    )
    if km.get('schema_version') == 3:
        check_amd64_modules(installer_root)
    installer_sqfs = work / 'installer.squashfs'
    installer_initrd = work / 'installer-initramfs.gz'
    run([host_tools['mksquashfs4'], installer_root, installer_sqfs, *sqfs_options], capture=True)
    run([
        sys.executable, repo_root / 'scripts/build-installer-initramfs.py',
        '--root', installer_root,
        '--init', repo_root / 'package/custom/openwrt-installer/files/live-init',
        '--kernel-config', kernel_dir / 'config', '--output', installer_initrd,
    ], capture=True)
    installer_signature = hashlib.md5(
        f'installer{source_date_epoch}{kernel_identity}\n'.encode('ascii')
    ).hexdigest()[:8]
    boot = grub_boot_settings(config)
    run([
        sys.executable, repo_root / 'scripts/build-installer-iso.py',
        '--output', staged_iso, '--squashfs', installer_sqfs, '--esp-tree', esp.directory,
        '--initramfs', installer_initrd, '--components-dir', components_dir,
        '--grub-dir', grub_image_dir, '--kernel', bzimage_path,
        '--template', repo_root / 'target/linux/x86/image/grub-installer.cfg',
        '--epoch', str(source_date_epoch), '--signature', installer_signature,
        '--root-partuuid', esp.rootpart, '--release', kernel_release, '--version', version,
        '--serial', boot['SERIAL_CONFIG'], '--terminal', boot['TERMINAL_CONFIG'],
        '--cmdline', boot['CMDLINE'], '--title', boot['TITLE'], '--timeout', boot['TIMEOUT'],
    ], env=dict(os.environ, PATH=tools_path), capture=True)
    return json.loads((components_dir / 'components.json').read_text())
