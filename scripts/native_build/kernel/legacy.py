"""Schema 2 Kconfig projection, saved selection, APK staging and per-driver rules."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from native_build.apk import adbdump_json, verify_signed_apk_repo


KERNEL_TARGET_CONFIG_KEYS = (
    'CONFIG_TARGET_BOARD',
    'CONFIG_TARGET_SUBTARGET',
    'CONFIG_TARGET_PROFILE',
    'CONFIG_ARCH',
    'CONFIG_OPENWRT_SYSTEMD',
    'CONFIG_OPENWRT_KERNEL_UPGRADE',
    'CONFIG_OPENWRT_KERNEL_SEQUENCE',
    'CONFIG_USE_APK',
    'CONFIG_SIGNED_PACKAGES',
    'CONFIG_GRUB_EFI_IMAGES',
    # GRUB menu settings and partition sizes are consumed only by image/disk.py.
    'CONFIG_TARGET_OPTIMIZATION',
    'CONFIG_EXTRA_OPTIMIZATION',
    'CONFIG_TARGET_ROOTFS_INITRAMFS',
    'CONFIG_STRIP_KERNEL_EXPORTS',
    'CONFIG_EXTERNAL_KERNEL_TREE',
    'CONFIG_USE_RFKILL',
    'CONFIG_WIFI_SCRIPTS_UCODE',
    'CONFIG_LEDS_TRIGGERS',
)


TRACK1_BUILD_INPUTS = (
    'scripts/kbuild_helpers.py', 'scripts/elf-abi.py', 'scripts/apk-index.py', 'scripts/patch-kernel.sh',
    'include/kernel-version.mk',
    'include/kernel.mk',
    'include/kernel-build.mk',
    'include/kernel-defaults.mk',
    'include/target.mk',
    'include/netfilter.mk',
    'include/quilt.mk',
    'include/package-pack.mk',
    'include/package-defaults.mk',
    'env/kernel-config',
    'package/kernel/linux',
    'include/package-dumpinfo.mk',
    'scripts/metadata.pm',
    'scripts/kernel-bundle.py',
    'scripts/kernel-package.py',
    'scripts/package-metadata.pl',
    'scripts/kconfig.pl',
)


def extract_kernel_config_signature(config_path: Path) -> dict:
    """Identify kernel and backports options independent of userspace image selection."""
    return dict(
        (key, val)
        for key, _, val in (line.partition('=') for line in config_path.read_text().splitlines())
        if key in KERNEL_TARGET_CONFIG_KEYS or key.startswith((
            'CONFIG_KERNEL_', 'CONFIG_LINUX_', 'CONFIG_TARGET_INITRAMFS_',
            'CONFIG_PACKAGE_CFG80211_', 'CONFIG_PACKAGE_MAC80211_',
            'CONFIG_PACKAGE_IWLWIFI_', 'CONFIG_PACKAGE_RTLWIFI_', 'CONFIG_PACKAGE_RTW',
            'CONFIG_PACKAGE_ATH_', 'CONFIG_PACKAGE_B43_', 'CONFIG_PACKAGE_BRCM80211_',
            'CONFIG_PACKAGE_RT2X00_', 'CONFIG_ATH', 'CONFIG_B43_', 'CONFIG_BRCMFMAC_',
        ))
    )


def build_kernel_config_text(config_path: Path) -> str:
    """Derive isolated Track 1 kernel-tree .config from root .config."""
    lines: list[str] = []
    drop_prefixes = (
        'CONFIG_BPF_TOOLCHAIN_',
        '# CONFIG_BPF_TOOLCHAIN_',
        'CONFIG_EXTERNAL_TOOLCHAIN',
        '# CONFIG_EXTERNAL_TOOLCHAIN',
        'CONFIG_NATIVE_TOOLCHAIN',
        '# CONFIG_NATIVE_TOOLCHAIN',
        'CONFIG_GDB',
        '# CONFIG_GDB',
        'CONFIG_PACKAGE_grub2-editenv',
        '# CONFIG_PACKAGE_grub2-editenv',
        'CONFIG_PACKAGE_grub2-bios-setup',
        '# CONFIG_PACKAGE_grub2-bios-setup',
        'CONFIG_SIGN_EACH_PACKAGE',
        '# CONFIG_SIGN_EACH_PACKAGE',
    )
    raw_lines = config_path.read_text().splitlines()
    for raw in raw_lines:
        if raw.startswith(drop_prefixes):
            continue
        lines.append(raw)

    lines.extend([
        '# Track 1 overrides (use host native GCC toolchain directly)',
        'CONFIG_DEVEL=y',
        'CONFIG_EXTERNAL_TOOLCHAIN=y',
        'CONFIG_NATIVE_TOOLCHAIN=y',
        '# CONFIG_GDB is not set',
        'CONFIG_BPF_TOOLCHAIN_NONE=y',
        '# CONFIG_BPF_TOOLCHAIN_BUILD_LLVM is not set',
        '# CONFIG_PACKAGE_grub2-editenv is not set',
        '# CONFIG_PACKAGE_grub2-bios-setup is not set',
        'CONFIG_USE_APK=y',
        'CONFIG_SIGNED_PACKAGES=y',
        'CONFIG_SIGN_EACH_PACKAGE=y',
        'CONFIG_OPENWRT_SYSTEMD=y',
        'CONFIG_OPENWRT_KERNEL_UPGRADE=y',
        'CONFIG_GRUB_EFI_IMAGES=y',
    ])
    return '\n'.join(lines) + '\n'


def saved_selection(packages):
    # Use recorded providers and variants when verifying a historical batch.
    # The current profile, package scan and live module rules may differ.
    return {name: {key: entry[key] for key in ('source_path', 'variant')}
            for name, entry in packages.items() if not name.startswith(('linux-image-', 'linux-headers-'))}


def verify_index(repo, topdir, pkg_out_dir, selection, host_apk, pub_key, priv_key, *, build_index):
    """Combine shared and target APKs only while signing a new index."""
    if build_index:
        # Shared packages go to base. Nonshared packages already live in the
        # target directory and are checked alongside these copies.
        base_dir = topdir / 'bin/systemd/packages/x86_64/base'
        candidates: dict[str, list[Path]] = {}
        for path in sorted(base_dir.glob('*.apk')):
            name = adbdump_json(host_apk, path)['info']['name']
            candidates.setdefault(name, []).append(path)
        for name in sorted(selection):
            matches = candidates.get(name, [])
            if len(matches) > 1:
                raise RuntimeError(f'Multiple Track 1 base APKs for {name}: {matches}')
            if matches:
                shutil.copy2(matches[0], pkg_out_dir / matches[0].name)

    # Build signed packages.adb using native-host keypair.
    with tempfile.TemporaryDirectory(prefix='.idx-keys.') as td:
        td_path = Path(td)
        keys_dir = td_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        if build_index:
            subprocess.run(
                [
                    sys.executable,
                    str(repo / 'scripts/apk-index.py'),
                    'index',
                    '--dir', str(pkg_out_dir),
                    '--apk', str(host_apk),
                    '--root', str(td_path),
                    '--keys-dir', str(keys_dir),
                    '--sign', str(priv_key),
                    '--arch', 'x86_64',
                ],
                check=True,
            )
        verify_signed_apk_repo(host_apk, pkg_out_dir, keys_dir)


def verify_generation(config, selection, packages, dependencies, kmods, kernel_release, kernel_version, vermagic):
    """Verify the per-driver ABI, tracker and exact image/headers dependencies."""
    # Verify required packages exist.
    expected_pkgs = set(selection) | {'linux-image-openwrt', f'linux-image-{kernel_release}'}
    if 'kernel-dev-headers' in selection:
        expected_pkgs.add(f'linux-headers-{kernel_release}')
    missing = expected_pkgs - packages.keys()
    unexpected = packages.keys() - expected_pkgs
    if missing or unexpected or not kernel_release:
        raise RuntimeError(f'Track 1 APK set mismatch: missing={sorted(missing)}, unexpected={sorted(unexpected)}')
    sequence = re.search(r'^CONFIG_OPENWRT_KERNEL_SEQUENCE=(\d+)$', config.read_text(), re.MULTILINE)
    if not sequence or not vermagic:
        raise RuntimeError('Missing Track 1 sequence or kernel vermagic')
    seq = int(sequence.group(1))
    kmod_version_prefix = f'1000.{seq}.{kernel_version.split("~", 1)[0]}'
    for name in kmods:
        if not packages[name]['version'].startswith((kmod_version_prefix + '.', kmod_version_prefix + '-r')):
            raise RuntimeError(f'{name} does not match Track 1 kernel generation {kernel_release}')
        if 'linux-image-openwrt>=1' not in dependencies[name]:
            raise RuntimeError(f'{name} is missing its parallel-kernel dependency')

    image_name = f'linux-image-{kernel_release}'
    image_version = packages[image_name]['version']
    if f'{image_name}={image_version}' not in dependencies['linux-image-openwrt']:
        raise RuntimeError('linux-image-openwrt must require the exact bundled kernel')
    if 'kernel-dev-headers' in selection:
        headers_name = f'linux-headers-{kernel_release}'
        if (packages[headers_name]['version'] != image_version
                or f'{headers_name}={image_version}' not in dependencies['kernel-dev-headers']):
            raise RuntimeError('kernel-dev-headers must require the exact bundled headers')
    return seq, image_version
