#!/usr/bin/env python3
"""Project a normalized native userspace profile onto a prebuilt kernel group."""
import json
from pathlib import Path
import re
import sys


def project(text, manifest):
    if manifest.get('schema_version') != 3:
        return text
    sequence = int(manifest['sequence'])
    if sequence < 1 or not manifest['kernel_release'].endswith(f'-{sequence}-amd64'):
        raise ValueError('Invalid kernel group sequence')
    lines = text.splitlines()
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


if __name__ == '__main__':
    config, manifest = map(Path, sys.argv[1:])
    if manifest.is_file():
        text = config.read_text()
        output = project(text, json.loads(manifest.read_text()))
        if output != text:
            config.write_text(output)
