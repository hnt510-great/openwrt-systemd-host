"""Read-only installer ISO checks shared by host tests and manual VM drivers."""
import gzip
import hashlib
import json
import runpy
import struct
import subprocess
from fnmatch import fnmatchcase

from installer_fixture import ROOT
import apply
from native_test import APK, unsquashfs_tool


def check_live_firmware(packages, listing):
    # Inspect non-empty files, independent of GPU generation, ABI and compression.
    files = set()
    for line in listing.splitlines():
        if line.startswith('-'):
            _, _, size, _, _, path = line.split(maxsplit=5)
            if int(size):
                path = path.removeprefix('squashfs-root/usr/lib/firmware/')
                files.add(path.removesuffix('.zst').removesuffix('.xz'))
    patterns = []
    if 'wireless-regdb' in packages:
        patterns.extend(('regulatory.db', 'regulatory.db.p7s'))
    for family in ('dmc', 'guc', 'huc'):
        if f'i915-firmware-{family}' in packages:
            patterns.append(f'i915/*_{family}*.bin')
    missing = [p for p in patterns if not any(fnmatchcase(name, p) for name in files)]
    if missing:
        raise ValueError(f'Firmware missing from live installer squashfs: {missing}')


def check_iso(iso, work):
    report, _ = _check_iso(iso, work)
    return report


def _check_iso(iso, work):
    report = subprocess.run(['xorriso', '-indev', str(iso), '-report_el_torito', 'plain'], capture_output=True, text=True, check=True)
    (work / 'el-torito.txt').write_text(report.stdout + report.stderr)
    if 'BIOS' not in report.stdout + report.stderr or 'UEFI' not in report.stdout + report.stderr:
        raise ValueError('Missing hybrid BIOS/UEFI boot entries')
    with iso.open('rb') as f:
        mbr = f.read(512)
        entries = [mbr[446 + n*16:462 + n*16] for n in range(4)]
        if entries[1][4] != 0xef or entries[2][4] != 0x83:
            raise ValueError('Expected MBR p2 ESP and p3 Linux payload')
        offset = struct.unpack_from('<I', entries[2], 8)[0] * 512
    manifest_path = work / 'manifest.json'
    subprocess.run(['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/install/manifest.json', str(manifest_path)], capture_output=True, check=True)
    manifest = json.loads(manifest_path.read_text())
    config_path = work / 'grub.cfg'
    subprocess.run(['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/boot/grub/grub.cfg', str(config_path)], capture_output=True, check=True)
    grub = config_path.read_text()
    if grub.count('initrd /boot/installer-initramfs.gz') != 2 or 'noinitrd' in grub:
        raise ValueError('Both installer entries must load the optical bootstrap')
    entries = [line.split() for line in grub.splitlines() if line.lstrip().startswith('linux ')]
    if len(entries) != 2 or any('sysctl.kernel.firmware_config.force_sysfs_fallback=0' not in args
                                for args in entries):
        raise ValueError('Both installer entries must disable forced sysfs firmware fallback')
    signature = f'{struct.unpack_from("<I", mbr, 440)[0]:08x}'
    if grub.count('openwrt.installer.signature=' + signature) != 2:
        raise ValueError('GRUB media identity does not match the hybrid MBR')
    bootstrap = work / 'installer-initramfs.gz'
    subprocess.run(['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/boot/installer-initramfs.gz', str(bootstrap)], capture_output=True, check=True)
    initrd = gzip.decompress(bootstrap.read_bytes())
    if b'installer bootstrap:' not in initrd:
        raise ValueError('Installer bootstrap missing init')
    digest = hashlib.sha256()
    remaining = manifest['squashfs_size']
    with iso.open('rb') as f:
        f.seek(offset)
        while remaining:
            chunk = f.read(min(4*1024**2, remaining))
            if not chunk: raise ValueError('Truncated payload')
            digest.update(chunk)
            remaining -= len(chunk)
    if digest.hexdigest() != manifest['squashfs_sha256']:
        raise ValueError('Appended payload does not match manifest')
    unsquash = unsquashfs_tool()
    listing = subprocess.check_output([str(unsquash), '-o', str(offset), '-l', str(iso)], text=True)
    (work / 'squashfs-list.txt').write_text(listing)
    paths = set(listing.splitlines())
    db_text = subprocess.check_output(
        [str(unsquash), '-o', str(offset), '-cat', str(iso), 'usr/lib/apk/db/installed'], text=True)
    base_pkgs = {line[2:] for line in db_text.splitlines() if line.startswith('P:')}
    if manifest['kernel_release'].endswith('-amd64'):
        if 'kmodloader' in listing or b'kmodloader' in initrd or 'kmodloader-compat' in json.dumps(manifest):
            raise ValueError('Legacy loader on amd64 installer media')
        firmware = subprocess.check_output(
            [str(unsquash), '-o', str(offset), '-ll', str(iso), 'usr/lib/firmware'], text=True)
        check_live_firmware(base_pkgs, firmware)
    if 'squashfs-root/etc/uci-defaults/99-multiuser' not in paths:
        raise ValueError('Missing tracked multiuser defaults')
    for path in ('etc/uci-defaults/99-zz-example-user', 'etc/uci-defaults/99-zzz-local-settings', 'etc/config/passwall', 'etc/config/network'):
        if 'squashfs-root/' + path in paths: raise ValueError('Personal overlay entered ISO: ' + path)
    passwd = subprocess.check_output([str(unsquash), '-o', str(offset), '-cat', str(iso), 'etc/passwd'], text=True)
    if any(line.startswith('example-user:') for line in passwd.splitlines()): raise ValueError('Personal account entered ISO')
    return {'hybrid_boot': 'pass', 'kernel_release': manifest['kernel_release'],
            'payload_sha256': digest.hexdigest(), 'clean_rootfs': 'pass',
            'mbr_signature': signature, 'payload_offset': offset}, base_pkgs


def check_components(iso, work):
    base, base_pkgs = _check_iso(iso, work)
    manifest = json.loads((work / 'manifest.json').read_text())
    if manifest.get('format_version') != 2:
        raise ValueError(f"Expected manifest format_version=2, got {manifest.get('format_version')}")
    install = work / 'install'
    comp_dir = install / 'components'
    comp_dir.mkdir(parents=True)
    subprocess.run(
        ['xorriso', '-osirrox', 'on', '-indev', str(iso), '-extract', '/install/components', str(comp_dir)],
        capture_output=True, check=True,
    )
    catalog = apply.load_components_catalog(manifest, install)
    repo_index = comp_dir / 'repo/packages.adb'
    if not list((comp_dir / 'keys').glob('*.pem')):
        raise ValueError('Missing offline repository public key')
    subprocess.run([APK, 'verify', '--keys-dir', comp_dir / 'keys', repo_index],
                   capture_output=True, check=True)

    cfg = json.loads((ROOT / 'configs/installer-components.json').read_text())
    base_cfg = cfg['base']
    release = manifest['kernel_release']
    if release.endswith('-amd64'):
        builder = runpy.run_path(str(ROOT / 'scripts/build-installer-components.py'))
        base_cfg = builder['amd64_catalog'](base_cfg, catalog['base_firmware'])
        required = {f'linux-{kind}-{release}' for kind in ('base', 'binary', 'modules', 'image')}
        if not required <= base_pkgs:
            raise ValueError(f'Incomplete amd64 base kernel: {sorted(required - base_pkgs)}')
        if {'kernel', 'linux-image-openwrt', 'kernel-dev-headers'} & base_pkgs or any(
                name.startswith('kmod-') for name in base_pkgs):
            raise ValueError('Legacy kernel packages in amd64 base squashfs')
    missing = [p for p in base_cfg['required_packages'] if p not in base_pkgs]
    if missing:
        raise ValueError(f'Base squashfs missing required packages: {missing}')
    leaked = [p for p in base_cfg['forbidden_packages'] if p in base_pkgs]
    if leaked:
        raise ValueError(f'Component packages leaked into base squashfs: {leaked}')

    base['format_version'] = 2
    base['base_package_count'] = len(base_pkgs)
    base['offline_repo_apk_count'] = len(catalog['repo_files'])
    base['repo_index_sha256'] = manifest['repo_index_sha256']
    base['components'] = [component['id'] for component in catalog['components']]
    return base, manifest, catalog
