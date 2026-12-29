"""Select the requested kernel layout and project the normalized package graph."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from native_build.kernel.decision import manifest_series
from native_build.kernel.legacy import extract_kernel_config_signature


# Preserve each requested PCI, USB or SDIO device family after retiring
# the per-driver APKs. The mt76 metapackage selects MT7603 and MT76x2 PCI.
WIRELESS_DRIVERS = {
    'MT7601U': ('mt7601u',),
    'ATH10K': ('ath10k', 'ath10k-smallbuffers', 'ath10k-ct', 'ath10k-ct-smallbuffers'),
    'MT76X0E': ('mt76x0e',),
    'MT76X0U': ('mt76x0u',),
    'MT76X2E': ('mt76x2', 'mt76'),
    'MT76X2U': ('mt76x2u',),
    'MT7603E': ('mt7603', 'mt76'),
    'MT7615E': ('mt7615e',),
    'MT7663S': ('mt7663s',),
    'MT7663U': ('mt7663u',),
    'MT7915E': ('mt7915e',),
    'MT7921E': ('mt7921e',),
    'MT7921S': ('mt7921s',),
    'MT7921U': ('mt7921u',),
    'MT7925E': ('mt7925e',),
    'MT7925U': ('mt7925u',),
    'MT7996E': ('mt7996e',),
}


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
    # Preserve standalone driver requests when dropping the per-driver APKs.
    drivers = {
        'GPIO_BUTTON_HOTPLUG': 'gpio-button-hotplug',
        'GPIO_NCT5104D': 'gpio-nct5104d',
        'TRELAY': 'trelay',
        'UBOOTENV_NVRAM': 'ubootenv-nvram',
        'NTFS': 'fs-ntfs',
        'AMNEZIAWG': 'amneziawg',
        'CRYPTODEV': 'cryptodev',
        'IPT_COOVA': 'ipt-coova',
        'IPT_RTPENGINE': 'ipt-rtpengine',
        'IPT_WGOBFS': 'ipt-wgobfs',
        'JOOL': 'jool-netfilter',
        'MDIO_NETLINK': 'mdio-netlink',
        'NETATOP': 'netatop',
        'PF_RING': 'pf-ring',
        'DAHDI': 'dahdi',
        'OSLEC': 'oslec',
        'NAT46': 'nat46',
        'DMX_USB': 'usb-serial-dmx_usb_module',
        'LTTNG': 'lttng',
        'RTSP': 'nf-nathelper-rtsp',
        'V4L2LOOPBACK': 'v4l2loopback',
    }
    # Only out-of-tree x_tables extensions need explicit selection. In-tree
    # kmod-ipt-* entries belong to the common amd64 kernel configuration.
    extensions = (
        'account', 'asn', 'chaos', 'condition', 'delude', 'dhcpmac',
        'dnetmap', 'fuzzy', 'geoip', 'iface', 'ipmark', 'ipp2p',
        'ipv4options', 'length2', 'logmark', 'lscan', 'lua', 'proto',
        'psd', 'quota2', 'sysrq', 'tarpit',
    )
    drivers.update((f'IPT_{name.upper()}', f'ipt-{name}') for name in extensions)
    drivers.update(WIRELESS_DRIVERS)
    retired = re.compile(r'^(?:# )?CONFIG_(?:PACKAGE_(?:kmod-\S+|kernel|kernel-dev-headers|mac80211-uapi-headers)'
                         r'|OPENWRT_KERNEL_SEQUENCE|NATIVE_AMD64_(?:KERNEL|HEADERS|' + '|'.join(drivers) + r'))(?:=| )')
    result = [line for line in lines if not retired.match(line)]
    result.extend(['CONFIG_NATIVE_AMD64_KERNEL=y', f'CONFIG_OPENWRT_KERNEL_SEQUENCE={sequence}'])
    if headers:
        result.append('CONFIG_NATIVE_AMD64_HEADERS=y')
    for option, package in drivers.items():
        request = f'CONFIG_NATIVE_AMD64_{option}=y'
        packages = (package,) if isinstance(package, str) else package
        if request in lines or any(f'CONFIG_PACKAGE_kmod-{name}={v}' in lines
                                   for name in packages for v in ('m', 'y')):
            result.append(request)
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
