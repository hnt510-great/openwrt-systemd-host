#!/usr/bin/env python3
"""Project a normalized native userspace profile onto the common amd64 kernel."""
import json
from pathlib import Path
import re
import sys


def project(text, manifest):
    lines = text.splitlines()
    enabled = 'CONFIG_NATIVE_AMD64_KERNEL=y' in lines
    if not enabled and manifest.get('schema_version') != 3:
        return text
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
        sequence = max(sequence, current) if manifest.get('kernel_inputs_sha256') else current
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
    text = config.read_text()
    output = project(text, json.loads(manifest.read_text()) if manifest.is_file() else {})
    if output != text:
        config.write_text(output)
