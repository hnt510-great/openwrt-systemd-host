"""Select the requested kernel layout and project the normalized package graph."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from native_build.kernel.decision import manifest_series
from native_build.kernel.legacy import extract_kernel_config_signature


def amd64_enabled(config: Path) -> bool:
    return config.is_file() and 'CONFIG_NATIVE_AMD64_KERNEL=y' in config.read_text().splitlines()


def default_kernel_dir(work: Path, config: Path) -> Path:
    return work / ('kernel-amd64' if amd64_enabled(config) else 'kernel')


def project(text, manifest):
    lines = text.splitlines()
    enabled = 'CONFIG_NATIVE_AMD64_KERNEL=y' in lines
    if not enabled:
        if manifest.get('schema_version') != 3:
            return text
        # Only M12 development groups may explicitly project a legacy snapshot.
        if manifest.get('kernel_inputs_sha256') or manifest.get('asset_dir'):
            raise ValueError('Formal amd64 assets require CONFIG_NATIVE_AMD64_KERNEL=y in the input')
    values = [line.split('=', 1)[1] for line in lines
              if line.startswith('CONFIG_OPENWRT_KERNEL_SEQUENCE=')]
    if len(values) != 1 or not re.fullmatch(r'[1-9][0-9]{0,5}', values[0]):
        raise ValueError('Invalid amd64 kernel sequence')
    sequence = int(values[0])
    if manifest:
        current = manifest.get('sequence')
        if (manifest.get('schema_version') != 3 or type(current) is not int or
                not 1 <= current <= 999999 or
                not manifest.get('kernel_release', '').endswith(f'-{current}-amd64')):
            raise ValueError('Invalid amd64 kernel group')
        major, minor = manifest_series(manifest)
        if not manifest.get('kernel_inputs_sha256'):
            sequence = current
        elif f'CONFIG_LINUX_{major}_{minor}=y' in lines:
            sequence = max(sequence, current)
    if not {'CONFIG_TARGET_x86_64=y', 'CONFIG_OPENWRT_KERNEL_UPGRADE=y',
            'CONFIG_OPENWRT_SYSTEMD=y', 'CONFIG_PACKAGE_kmod=y'} <= set(lines):
        raise ValueError('amd64 requires the native x86_64 systemd profile and kmod')
    headers = ('CONFIG_PACKAGE_kernel-dev-headers=y' in lines or 'CONFIG_NATIVE_AMD64_HEADERS=y' in lines)
    retired = re.compile(r'^(?:# )?CONFIG_(?:PACKAGE_(?:kmod-\S+|kernel|kernel-dev-headers|mac80211-uapi-headers)'
                         r'|OPENWRT_KERNEL_SEQUENCE|NATIVE_AMD64_(?:KERNEL|HEADERS))(?:=| )')
    result = [line for line in lines if not retired.match(line)]
    result.extend(['CONFIG_NATIVE_AMD64_KERNEL=y', f'CONFIG_OPENWRT_KERNEL_SEQUENCE={sequence}'])
    if headers:
        result.append('CONFIG_NATIVE_AMD64_HEADERS=y')
    return '\n'.join(result) + '\n'


def select_packages(repo: Path, config: Path, packageinfo: Path) -> dict:
    output = subprocess.check_output([
        str(repo / 'scripts/package-metadata.pl'), '--config', str(config),
        'kernel-selection', str(packageinfo),
    ], text=True)
    return json.loads(output)


def validate_config(config: Path) -> None:
    options = extract_kernel_config_signature(config)
    required = {
        'CONFIG_TARGET_BOARD': '"x86"',
        'CONFIG_TARGET_SUBTARGET': '"64"',
        **dict.fromkeys((
            'CONFIG_LINUX_7_4', 'CONFIG_OPENWRT_SYSTEMD', 'CONFIG_OPENWRT_KERNEL_UPGRADE',
            'CONFIG_USE_APK', 'CONFIG_SIGNED_PACKAGES', 'CONFIG_GRUB_EFI_IMAGES',
        ), 'y'),
    }
    mismatched = [f'{key}={value}' for key, value in required.items() if options.get(key) != value]
    if mismatched:
        raise ValueError('Track 1 requires ' + ', '.join(mismatched))
