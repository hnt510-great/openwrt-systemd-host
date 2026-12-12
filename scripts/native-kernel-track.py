#!/usr/bin/env python3
"""Build, relocate, verify, and sync Track 1 (kernel, kmods, kernel-bundle, GRUB2 PC/EFI, firmware)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))


def _load_module(name: str, filename: str):
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


native_seed = _load_module('native_seed', 'native-seed.py')
native_root = _load_module('native_root', 'native-root.py')
kernel_inputs = _load_module('kernel_build_inputs', 'kernel-build-inputs.py')

DEFAULT_KERNEL_TREE_REL = 'build_dir/kernel-tree'
DEFAULT_CONFIG_REL = '.config'
MANIFEST_NAME = 'kernel-manifest.json'

REQUIRED_BUILTIN_KERNEL_OPTIONS = (
    'CONFIG_VIRTIO_BLK=y',
    'CONFIG_VIRTIO_NET=y',
    'CONFIG_VIRTIO_PCI=y',
    'CONFIG_SQUASHFS_LZ4=y',
    'CONFIG_EXT4_FS=y',
    'CONFIG_F2FS_FS=y',
    'CONFIG_SERIAL_8250=y',
    'CONFIG_OVERLAY_FS=y',
    'CONFIG_CGROUPS=y',
    'CONFIG_SECCOMP_FILTER=y',
)

REQUIRED_GRUB_IMAGE_FILES = (
    'boot.img',
    'gpt-core.img',
    'bootx64.efi',
    'boot_hybrid.img',
    'installer-eltorito.img',
    'installer-bootx64.efi',
)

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
    'CONFIG_GRUB_CONSOLE',
    'CONFIG_GRUB_BAUDRATE',
    'CONFIG_GRUB_FLOWCONTROL',
    'CONFIG_GRUB_BOOTOPTS',
    'CONFIG_GRUB_TIMEOUT',
    'CONFIG_TARGET_KERNEL_PARTSIZE',
    'CONFIG_TARGET_ROOTFS_PARTSIZE',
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
    'scripts/native-kbuild.py', 'scripts/kbuild_helpers.py', 'scripts/native-run.py',
    'scripts/native_flags.py', 'scripts/elf-abi.py',
    'include/kernel-version.mk',
    'include/kernel.mk',
    'include/kernel-build.mk',
    'include/kernel-defaults.mk',
    'include/target.mk',
    'include/netfilter.mk',
    'include/quilt.mk',
    'include/package-pack.mk',
    'env/kernel-config',
    'package/kernel/linux',
    'include/package-dumpinfo.mk',
    'scripts/metadata.pm',
    'scripts/kernel-bundle.py',
    'scripts/kernel-package.py',
    'scripts/package-metadata.pl',
    'scripts/kconfig.pl',
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def compute_kernel_build_inputs_sha256(
    repo: Path, config_path: Path, selection: dict | None = None, tools: dict | None = None,
) -> str:
    """Compute a deterministic digest of Track 1 kernel/kmod/GRUB build input files."""
    repo = repo.resolve()
    config = dict(line.split('=', 1) for line in config_path.read_text().splitlines()
                  if line.startswith('CONFIG_') and '=' in line)
    board = config['CONFIG_TARGET_BOARD'].strip('"')
    subtarget = config['CONFIG_TARGET_SUBTARGET'].strip('"')
    patchver = kernel_inputs.kernel_patchver(repo, config)
    generic = repo / 'target/linux/generic'
    target = repo / 'target/linux' / board
    roots = [repo / path for path in TRACK1_BUILD_INPUTS]
    if tools and 'host' in tools:
        roots += [repo / name for name in ('Makefile', 'rules.mk', 'package/Makefile', 'include/native-layout.mk',
                                          'include/package.mk', 'scripts/native-kernel-track.py')]
    recipes = {entry['source_path'] for entry in (selection or {}).values()}
    if 'firmware/intel-microcode' in recipes:
        recipes.add('system/iucode-tool')
    roots += [repo / 'package' / path for path in recipes]
    roots += kernel_inputs.kernel_patch_roots(repo, board, subtarget, patchver)
    roots += [generic / f'kernel-{patchver}',
              generic / f'config-{patchver}', target / 'Makefile', target / subtarget / 'target.mk']
    for directory in (target, target / subtarget):
        roots += [directory / name for name in (f'config-{patchver}', 'config-default', 'modules.mk', 'modules')]
    paths = {path for root in roots for path in kernel_inputs.files_under(root)}
    options = extract_kernel_config_signature(config_path)
    options.pop('CONFIG_OPENWRT_KERNEL_SEQUENCE', None)
    return kernel_inputs.digest({
        'files': {path.relative_to(repo).as_posix(): kernel_inputs.file_record(path) for path in paths},
        'config': options,
        'packages': selection or {},
        'tools': tools,
    })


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
            'CONFIG_LINUX_7_3', 'CONFIG_OPENWRT_SYSTEMD', 'CONFIG_OPENWRT_KERNEL_UPGRADE',
            'CONFIG_USE_APK', 'CONFIG_SIGNED_PACKAGES', 'CONFIG_GRUB_EFI_IMAGES',
        ), 'y'),
    }
    mismatched = [f'{key}={value}' for key, value in required.items() if options.get(key) != value]
    if mismatched:
        raise ValueError('Track 1 requires ' + ', '.join(mismatched))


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


def clean_host_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        'NATIVE_BUILD',
        'NATIVE_WORK_DIR',
        'NATIVE_ROOT_DIR',
        'NATIVE_ROOT_MANIFEST',
        'NATIVE_REPO_DIR',
        'NATIVE_CONFIG',
        'NATIVE_PREP_MODE',
        'OPENWRT_BUILD',
        'STAGING_DIR',
        'STAGING_DIR_HOST',
        'STAGING_DIR_HOSTPKG',
        'TOOLCHAIN_DIR',
        'TARGET_CROSS',
        'PKG_CONFIG_PATH',
        'CFLAGS',
        'CXXFLAGS',
        'LDFLAGS',
        'CPPFLAGS',
        'TMP_DIR',
        'TMPDIR',
    ):
        env.pop(key, None)
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    env['TZ'] = 'UTC'
    return env


def phase_parallelism(env, jobs):
    auth = os.environ.get('NATIVE_KERNEL_JOBSERVER', '')
    prefix = '--jobserver-auth=fifo:'
    if auth.startswith(prefix) and Path(auth[len(prefix):]).is_fifo():
        env['MAKEFLAGS'] = '-j ' + auth
        return []
    return [f'-j{jobs}']


def run_logged(cmd: list[str], cwd: Path, log_path: Path, env: dict[str, str]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('wb') as lf:
        lf.write(f'+ {" ".join(cmd)}\n'.encode('utf-8'))
        lf.flush()
        lock = native_root.checkout_lock
        fd = lock.inherited_lock_matches(lock.checkout_lock_path(env.get("NATIVE_KERNEL_CHECKOUT", cwd)))
        proc = subprocess.Popen(
            cmd,
            pass_fds=(fd,) if fd is not None else (),
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert proc.stdout is not None
        with proc.stdout:
            for line in proc.stdout:
                lf.write(line)
                sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f'Command failed (exit {rc}): {" ".join(cmd)} (see {log_path})')


def ensure_kernel_topdir(
    repo: Path,
    topdir: Path,
    config_text: str,
    *,
    reset: bool = False,
    force_write_config: bool = False,
) -> None:
    """Create or update isolated kernel-tree TOPDIR referencing repo read-only and sharing dl/."""
    if reset and topdir.exists():
        native_seed.make_tree_writable(topdir)
        shutil.rmtree(topdir)

    topdir.mkdir(parents=True, exist_ok=True)
    for entry in native_seed.TOPDIR_SYMLINK_ENTRIES:
        src = repo / entry
        dst = topdir / entry
        if src.exists() and not dst.exists() and not dst.is_symlink():
            os.symlink(src, dst)

    dl_dir = repo / 'dl'
    dl_dir.mkdir(parents=True, exist_ok=True)
    dst_dl = topdir / 'dl'
    if not dst_dl.exists() and not dst_dl.is_symlink():
        os.symlink(dl_dir, dst_dl)

    scripts_dir = topdir / 'scripts'
    scripts_dir.mkdir(parents=True, exist_ok=True)
    for item in sorted((repo / 'scripts').iterdir()):
        dst = scripts_dir / item.name
        if item.name == 'config':
            if not dst.exists():
                shutil.copytree(item, dst)
        elif not dst.exists() and not dst.is_symlink():
            os.symlink(item, dst)

    for sub in ('tmp', 'build_dir', 'staging_dir', 'bin', 'logs'):
        (topdir / sub).mkdir(parents=True, exist_ok=True)

    cfg_path = topdir / '.config'
    if force_write_config or not cfg_path.is_file() or reset or 'CONFIG_NATIVE_TOOLCHAIN=y' not in cfg_path.read_text():
        cfg_path.write_text(config_text)


def require_btf(path: Path) -> None:
    sections = subprocess.check_output(['readelf', '-SW', path], text=True)
    match = re.search(r'\] \.BTF\s+PROGBITS\s+\w+\s+\w+\s+(\w+)', sections)
    if not match or not int(match[1], 16):
        raise RuntimeError(f'Missing or empty .BTF section: {path}')


def verify_kernel_builtins(linux_config_path: Path) -> None:
    lines = set(linux_config_path.read_text(errors='replace').splitlines())
    missing = [opt for opt in REQUIRED_BUILTIN_KERNEL_OPTIONS if opt not in lines]
    if missing:
        raise RuntimeError(
            f'Kernel .config {linux_config_path} missing required built-in option(s): {missing}'
        )


def collect_and_verify_track1(
    repo: Path,
    topdir: Path,
    priv_key: Path,
    pub_key: Path,
    host_apk: Path,
    *,
    build_index: bool,
    build_inputs_sha256: str | None = None,
    kernel_config_signature: dict | None = None,
    tools: dict | None = None,
    linux_dir: Path | None = None,
    phase_config: Path | None = None,
    manifest_path: Path | None = None,
    evidence: dict | None = None,
) -> dict:
    """Collect Track 1 APKs, sign index, verify signatures & bzImage==vmlinuz, emit manifest."""
    if build_index and not build_inputs_sha256:
        raise ValueError('Track 1 builds must record their kernel input digest')
    manifest_path = manifest_path or topdir / MANIFEST_NAME
    saved = None if build_index else evidence or json.loads(manifest_path.read_text())
    if not build_index and not evidence and manifest_path.with_name(manifest_path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    if not build_index and not evidence and saved.get('schema_version') == 2:
        return verify_assets(repo, manifest_path, pub_key, host_apk)
    pkg_out_matches = sorted(topdir.glob('bin/systemd/targets/x86/64*/packages'))
    if evidence:
        pkg_out_matches = [Path(evidence['packages_dir'])]
    if not pkg_out_matches:
        raise RuntimeError(f'Missing Track 1 target package dir under {topdir}/bin/systemd/targets/x86/64*/packages')
    pkg_out_dir = pkg_out_matches[0]

    config = phase_config or topdir / '.config'
    if evidence:
        selection = {name: {k: rec[k] for k in ('source_path', 'variant')}
                     for name, rec in evidence['packages'].items()
                     if not name.startswith(('linux-image-', 'linux-headers-'))}
    else:
        selection = select_packages(repo, config, topdir / 'tmp/.packageinfo')
    kmods = sorted(name for name in selection if name.startswith('kmod-'))
    if build_index:
        # Shared packages go to base. Nonshared packages already live in the
        # target directory and are checked alongside these copies.
        base_dir = topdir / 'bin/systemd/packages/x86_64/base'
        candidates: dict[str, list[Path]] = {}
        for path in sorted(base_dir.glob('*.apk')):
            name = native_root._adbdump_json(host_apk, path)['info']['name']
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
        native_root.verify_signed_apk_repo(host_apk, pkg_out_dir, keys_dir)

    # Inspect exported APKs via apk adbdump.
    packages: dict[str, dict] = {}
    dependencies: dict[str, list[str]] = {}
    linux_image_apk: Path | None = None
    kernel_release = ''
    kernel_version = ''
    vermagic = ''

    for apk_path in sorted(pkg_out_dir.glob('*.apk')):
        dump = native_root._adbdump_json(host_apk, apk_path)
        info = dump.get('info') or {}
        name = info['name']
        ver = info['version']
        arch = info['arch']
        if name in packages:
            raise RuntimeError(f'Multiple Track 1 versions for {name} in {pkg_out_dir}')
        if arch not in ('x86_64', 'noarch'):
            raise RuntimeError(f'Unexpected Track 1 architecture for {name}: {arch}')
        tags = info.get('tags') or []

        producer = selection.get(name, {'source_path': 'kernel/linux', 'variant': ''})
        for tag in tags:
            if isinstance(tag, str) and tag.startswith('openwrt:kernel-image='):
                kernel_release = tag.split('=', 1)[1]
                linux_image_apk = apk_path
        if name == 'kernel':
            kernel_version = ver
            m_vm = re.search(r'~([0-9a-f]+)-r', ver)
            if m_vm:
                vermagic = m_vm.group(1)

        packages[name] = {
            'filename': apk_path.name,
            'version': ver,
            'arch': arch,
            'sha256': sha256_file(apk_path),
            **producer,
        }
        dependencies[name] = info.get('depends') or []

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

    # Locate bzImage and verify SHA-256 matches vmlinuz inside linux-image-<release> APK.
    bzimage_matches = sorted(topdir.glob('build_dir/target-*/linux-x86_64/bzImage'))
    if evidence:
        bzimage_matches = [Path(evidence['bzimage_path'])]
    elif linux_dir:
        bzimage_matches = list(linux_dir.glob('linux-*/arch/x86/boot/bzImage'))
        if len(bzimage_matches) != 1:
            raise RuntimeError(f'Ambiguous bzImage in {linux_dir}')
    if not bzimage_matches:
        bzimage_matches = sorted(topdir.glob('build_dir/target-*/linux-x86_64/linux-*/arch/x86/boot/bzImage'))
    if not bzimage_matches:
        raise RuntimeError(f'Missing Track 1 bzImage under {topdir}/build_dir/target-*/linux-x86_64/')
    bzimage = bzimage_matches[0]
    bzimage_sha = sha256_file(bzimage)

    with tempfile.TemporaryDirectory(prefix='kernel-vmlinuz-check.') as td:
        subprocess.run(
            [str(host_apk), 'extract', '--allow-untrusted', '--destination', td, str(linux_image_apk)],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        kernel_dir = Path(td) / 'usr/lib/openwrt-kernel' / kernel_release
        image = json.loads((kernel_dir / 'image.json').read_text())
        if (image['release'], image['version'], image['sequence'], image['kmods']) != (
            kernel_release, image_version, seq, kmods,
        ):
            raise RuntimeError('Kernel bundle metadata does not match the Track 1 kmod selection')
        modules = Path(td) / 'usr/lib/modules' / kernel_release
        if image['modules'] <= 0 or image['modules'] != sum(1 for _ in modules.rglob('*.ko')):
            raise RuntimeError('Kernel bundle module count does not match its payload')
        build_tools = tools if build_index else saved.get('kbuild_tools')
        if build_tools:
            linux_config = (kernel_dir / 'config').read_text().splitlines()
            if ('CONFIG_CC_IS_GCC=y' not in linux_config or
                    f'CONFIG_CC_VERSION_TEXT="{build_tools["compiler"]}"' not in linux_config):
                raise RuntimeError('Packaged Linux compiler differs from the audited GCC')
            if 'CONFIG_DEBUG_INFO_BTF_MODULES=y' in linux_config and 'kmod-button-hotplug' in selection:
                button, = modules.rglob('button-hotplug.ko')
                require_btf(button)
                if b'vermagic=' + kernel_release.encode() + b' ' not in button.read_bytes():
                    raise RuntimeError(f'Incorrect vermagic in {button}')
        if evidence or linux_dir:
            actual = Path(evidence['linux_config_path']) if evidence else bzimage.parents[3] / '.config'
            if actual.read_bytes() != (kernel_dir / 'config').read_bytes():
                raise RuntimeError('Linux configuration differs from signed kernel image')
            if not kernel_release.endswith(f'-{seq}-openwrt'):
                raise RuntimeError('Kernel release sequence mismatch')
        vmlinuz = kernel_dir / 'vmlinuz'
        if not vmlinuz.is_file():
            raise RuntimeError(f'linux-image APK {linux_image_apk.name} missing {vmlinuz.relative_to(td)}')
        vmlinuz_sha = sha256_file(vmlinuz)
        if vmlinuz_sha != bzimage_sha:
            raise RuntimeError(
                f'bzImage SHA-256 ({bzimage_sha}) != linux-image vmlinuz SHA-256 ({vmlinuz_sha})'
            )

    # Verify kernel built-in options.
    linux_cfg_matches = sorted(topdir.glob('build_dir/target-*/linux-x86_64/linux-*/.config'))
    if evidence or linux_dir:
        linux_cfg_matches = [actual]
    if not linux_cfg_matches:
        raise RuntimeError('Missing built Linux .config under kernel-tree')
    verify_kernel_builtins(linux_cfg_matches[0])
    if build_tools and 'CONFIG_DEBUG_INFO_BTF=y' in linux_config:
        require_btf(linux_cfg_matches[0].parent / 'vmlinux')

    # Verify GRUB2 image assets.
    grub_img_matches = sorted(topdir.glob('staging_dir/target-*/image/grub2'))
    if evidence:
        grub_img_matches = [Path(evidence['grub_image_dir'])]
    if not grub_img_matches:
        raise RuntimeError('Missing GRUB2 image asset dir under staging_dir/target-*/image/grub2')
    grub_img_dir = grub_img_matches[0]
    grub_image_sha256 = {}
    for fn in REQUIRED_GRUB_IMAGE_FILES:
        path = grub_img_dir / fn
        if not path.is_file():
            raise RuntimeError(f'Missing GRUB2 image asset: {path}')
        grub_image_sha256[fn] = sha256_file(path)

    host_bin_dir = topdir / 'staging_dir/host/bin'
    manifest = {
        'schema_version': 1,
        'kernel_release': kernel_release,
        'kernel_version': kernel_version,
        'vermagic': vermagic,
        'sequence': seq,
        'config_path': str(config.resolve()),
        'config_sha256': sha256_file(config),
        'bzimage_path': str(bzimage.resolve()),
        'bzimage_sha256': bzimage_sha,
        'grub_image_dir': str(grub_img_dir.resolve()),
        'host_bin_dir': str(host_bin_dir.resolve()),
        'packages_dir': str(pkg_out_dir.resolve()),
        'index_sha256': sha256_file(pkg_out_dir / 'packages.adb'),
        'public_key_sha256': sha256_file(pub_key),
        'kmods': kmods,
        'packages': packages,
    }
    if build_index or 'grub_image_sha256' in saved:
        manifest['grub_image_sha256'] = grub_image_sha256
    if build_index:
        manifest['kernel_config_signature'] = kernel_config_signature
        manifest['kernel_inputs_sha256'] = build_inputs_sha256
        manifest['kbuild_tools'] = tools
        manifest['created_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if not linux_dir:
            native_root._write_text_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    else:
        if evidence:
            for key in manifest.keys() - {'schema_version', 'host_bin_dir'}:
                if manifest[key] != evidence.get(key):
                    raise RuntimeError(f'Kernel asset mismatch: {key}')
            return evidence
        saved.pop('created_at', None)
        if 'kbuild_tools' in saved:
            manifest['kbuild_tools'] = saved['kbuild_tools']
        if 'kernel_config_signature' in saved:
            manifest['kernel_config_signature'] = saved['kernel_config_signature']
        if 'kernel_inputs_sha256' in saved:
            manifest['kernel_inputs_sha256'] = saved['kernel_inputs_sha256']
        if saved != manifest:
            changed = sorted(key for key in saved.keys() | manifest.keys() if saved.get(key) != manifest.get(key))
            raise RuntimeError(f'Track 1 artifacts differ from {manifest_path}: {", ".join(changed)}')
    return manifest


def relocate_kernel_tree(
    repo: Path,
    src_dir: Path,
    dst_dir: Path,
    priv_key: Path,
    pub_key: Path,
    host_apk: Path,
) -> dict:
    """Copy/relocate an existing verified Track 1 kernel-tree into dst_dir and rewrite manifest paths."""
    repo = repo.resolve()
    src_dir = src_dir.resolve()
    dst_dir = dst_dir.resolve()
    if not (src_dir / MANIFEST_NAME).is_file():
        raise FileNotFoundError(f'Missing source kernel manifest: {src_dir / MANIFEST_NAME}')
    if src_dir == dst_dir:
        raise ValueError('Source and destination kernel-tree directories must differ')

    dst_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=dst_dir.parent, prefix='.kernel-tree-relocate.'))
    staging_target = staging / 'tree'
    try:
        subprocess.run(
            ['cp', '-a', '--reflink=auto', str(src_dir), str(staging_target)],
            check=True,
        )
        # Retarget internal host tool symlinks (e.g. staging_dir/host/bin/xxd).
        host_bin = staging_target / 'staging_dir/host/bin'
        if host_bin.is_dir():
            for entry in host_bin.iterdir():
                if entry.is_symlink():
                    target = Path(os.readlink(entry))
                    if target.is_relative_to(src_dir):
                        entry.unlink()
                        os.symlink(dst_dir / target.relative_to(src_dir), entry)

        # Verify the copy before replacing any existing destination. Retain the
        # original build provenance, including its absence on older manifests.
        manifest_path = staging_target / MANIFEST_NAME
        saved = json.loads(manifest_path.read_text())
        relocated_paths = {}
        for key in ('bzimage_path', 'config_path', 'grub_image_dir', 'host_bin_dir', 'packages_dir'):
            rel = Path(saved[key]).relative_to(src_dir)
            saved[key] = str(staging_target / rel)
            relocated_paths[key] = str(dst_dir / rel)
        native_root._write_text_atomic(manifest_path, json.dumps(saved, indent=2, sort_keys=True) + '\n')
        collect_and_verify_track1(repo, staging_target, priv_key, pub_key, host_apk, build_index=False)
        saved.update(relocated_paths)
        native_root._write_text_atomic(manifest_path, json.dumps(saved, indent=2, sort_keys=True) + '\n')

        backup = dst_dir.with_name(f'.{dst_dir.name}.old.{os.getpid()}')
        if dst_dir.exists():
            os.replace(dst_dir, backup)
        try:
            os.replace(staging_target, dst_dir)
        except BaseException:
            if backup.exists() and not dst_dir.exists():
                os.replace(backup, dst_dir)
            raise
        if backup.exists():
            native_root._rm_tree(backup)
    finally:
        if staging.exists():
            native_root._rm_tree(staging)

    return saved


def check_kernel_reuse(
    repo: Path,
    topdir: Path,
    config_path: Path,
    priv_key: Path,
    pub_key: Path,
    host_apk: Path,
    selection: dict | None = None,
    tools: dict | None = None,
    manifest_path: Path | None = None,
) -> tuple[bool, str, dict | None]:
    """Determine if existing Track 1 assets in topdir can be reused directly for config_path."""
    manifest_path = manifest_path or topdir / MANIFEST_NAME
    kt_cfg = topdir / '.config'
    if not manifest_path.is_file() or not kt_cfg.is_file():
        return False, 'missing existing kernel-tree manifest or .config', None

    try:
        saved = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return False, f'unreadable kernel manifest: {exc}', None

    wanted_sig = extract_kernel_config_signature(config_path)
    if tools is not None:
        sequence = int(wanted_sig['CONFIG_OPENWRT_KERNEL_SEQUENCE'])
        releases = list(topdir.glob('build_dir/target-*/linux-x86_64/linux-*/include/config/kernel.release'))
        if (saved.get('sequence') != sequence or len(releases) != 1 or
                releases[0].read_text().strip() != saved.get('kernel_release') or
                not saved['kernel_release'].endswith(f'-{sequence}-openwrt')):
            return False, 'kernel sequence or prepared release differs from manifest', None
    existing_sig = saved.get('kernel_config_signature', extract_kernel_config_signature(kt_cfg))
    if wanted_sig != existing_sig:
        diffs = sorted(key for key in wanted_sig.keys() | existing_sig.keys()
                       if wanted_sig.get(key) != existing_sig.get(key))
        return False, f'kernel config options differ ({", ".join(diffs)})', None
    if selection is not None:
        built = saved.get('packages') or {}
        built = {name: {key: pkg[key] for key in ('source_path', 'variant')}
                 for name, pkg in built.items() if not name.startswith(('linux-image-', 'linux-headers-'))}
        if selection != built:
            return False, 'Track 1 package selection changed', None

    if not saved.get('kernel_inputs_sha256'):
        return False, 'existing Track 1 assets lack recorded build inputs', None
    cur_inputs = compute_kernel_build_inputs_sha256(repo, config_path, selection, tools)
    if saved['kernel_inputs_sha256'] != cur_inputs:
        return False, 'kernel build inputs changed since manifest was created', None
    if not saved.get('grub_image_sha256'):
        return False, 'existing Track 1 assets lack GRUB image digests', None

    try:
        manifest = collect_and_verify_track1(repo, topdir, priv_key, pub_key, host_apk, build_index=False,
                                             manifest_path=manifest_path)
    except Exception as exc:
        return False, f'existing kernel-tree verification failed: {exc}', None

    return True, 'kernel config and build inputs match verified Track 1 assets', manifest


def sync_track1_to_unified_repo(
    repo: Path,
    manifest: dict,
    unified_repo_dir: Path,
    sign_key: Path,
    pub_key: Path,
) -> None:
    """Import verified Track 1 APKs into the unified signed repo under track='kernel'."""
    pkg_dir = Path(manifest['packages_dir']).resolve()
    packages = manifest.get('packages') or {}
    specs: list[tuple[str, Path, str]] = []
    for name, entry in sorted(packages.items()):
        apk_path = pkg_dir / entry['filename']
        src_id = f"kernel:{entry.get('source_path', 'kernel/linux')}"
        if entry.get('variant'):
            src_id += f":{entry['variant']}"
        specs.append((name, apk_path, src_id))
    native_root.import_track_apks(
        repo=repo,
        repo_dir=unified_repo_dir,
        lock_file=unified_repo_dir / '.repo-index.flock',
        track='kernel',
        entries=specs,
        sign_key=sign_key,
        pub_key=pub_key,
        prune_missing_for_track=True,
    )


def kbuild_tool_record(work, root_manifest, tools):
    sources = json.loads((work / 'overlay/tool-sources.json').read_text())
    base = json.loads(root_manifest.read_text())['installed_apks']
    overlay = sources['overlay_packages']
    db = work / 'overlay/upper/usr/lib/apk/db/installed'
    packages = {}
    providers = {}
    for record in db.read_text().split('\n\n'):
        fields = dict(line.split(':', 1) for line in record.splitlines()
                      if line.startswith(('P:', 'D:', 'p:', 'V:', 'C:')))
        if 'P' not in fields:
            continue
        name = fields['P']
        packages[name] = fields
        for alias in fields.get('p', '').split():
            providers.setdefault(alias.partition('=')[0], []).append(name)
    pending = set(tools) | set('gcc ar binutils objdump make bash bc bison flex gawk coreutils findutils '
                               'diffutils grep sed xz perl python3 pkgconf libc-dev openssl-util'.split())
    selected = {}
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        fields = packages[name]
        apk = overlay.get(name) or base[name]
        if fields['V'] != apk['version']:
            raise RuntimeError(f'Kbuild tool version differs from installed APK: {name}')
        selected[name] = {key: apk[key] for key in ('version', 'filename', 'sha256')}
        selected[name]['identity'] = fields['C']
        for dep in fields.get('D', '').split():
            if dep.startswith('!'):
                continue
            dep = re.split('[<>=~]', dep)[0]
            owners = [dep] if dep in packages else providers.get(dep, [])
            if len(owners) != 1:
                raise RuntimeError(f'Unresolved installed Kbuild dependency {name}: {dep} ({owners})')
            pending.add(owners[0])
    return {'packages': selected, 'compiler_inputs_sha256': sha256_file(work / 'tmp/.compiler-inputs')}


def kernel_host_inputs(host_root):
    host = _load_module('native_host', 'native-host.py')
    expected = json.loads((host_root / host.MANIFEST_NAME).read_text())['tools']
    result = {}
    for name in (*host.KERNEL_HOST_BINS, 'apk', 'mkhash', 'tar', 'patch', 'quilt', 'sed',
                 'fakeroot', 'patchelf', 'xz', 'zstd'):
        path = host_root / 'staging_dir/host/bin' / name
        if not path.is_file() or not os.access(path, os.X_OK):
            raise RuntimeError(f'Missing kernel host tool {path}')
        result[name] = sha256_file(path)
        if result[name] != expected.get('bin/' + name):
            raise RuntimeError(f'Kernel host digest mismatch: {path}')
    for name in ('gcc', 'g++', 'ld', 'objcopy', 'strip', 'as', 'ar'):
        command = shutil.which(name, path=f'{host_root}/staging_dir/host/bin:/usr/bin:/bin')
        if not command:
            raise RuntimeError(f'Missing bare-metal GRUB tool: {name}')
        result[name] = sha256_file(Path(command))
    for rel, digest in expected.items():
        if rel.startswith('share/bison/'):
            if sha256_file(host_root / 'staging_dir/host' / rel) != digest:
                raise RuntimeError(f'Kernel host digest mismatch: {rel}')
            result[rel] = digest
    return result


def prepare_kernel_tools(repo, config, packageinfo, work, m2, root, manifest, apk_repo, jobs):
    host_inputs = (kernel_host_inputs(native_root.native_host_root(repo))
                   if os.environ.get('NATIVE_KERNEL_BACKEND') == 'unified' else None)
    tools = ['rsync', 'cpio', 'kmod', 'elfutils-dev']
    if 'CONFIG_KERNEL_DEBUG_INFO_BTF=y' in config.read_text().splitlines():
        tools.append('pahole')
    native_root.prepare_workspace(repo, m2, root, manifest, apk_repo, work)
    tmp = work / 'tmp'
    tmp.mkdir(exist_ok=True)
    shutil.copyfile(packageinfo, tmp / '.packageinfo')
    bootstrap = _load_module('native_bootstrap', 'native-bootstrap.py')
    bootstrap.write_compiler_inputs(work, m2)
    original = config.read_text().splitlines()
    tool_keys = {f'CONFIG_PACKAGE_{name}' for name in tools}
    lines = [line for line in original if line.split('=', 1)[0] not in tool_keys
             and line.removeprefix('# ').removesuffix(' is not set') not in tool_keys]
    batch = tmp / 'kernel-tools.config'
    native_root._write_text_atomic(batch, '\n'.join(lines + [key + '=y' for key in sorted(tool_keys)]) + '\n')
    metadata = str(repo / 'scripts/package-metadata.pl')
    for filename, options in (
        ('.packagedeps', ['--selective', '--config', str(batch), '--root-manifest', str(manifest),
                          '--repo-metadata', str(work / '.repo-metadata.json'), 'mk']),
        ('.packageauxvars', ['pkgaux']),
    ):
        result = subprocess.check_output([metadata, *options, str(packageinfo)], cwd=repo, text=True)
        native_root._write_text_atomic(tmp / filename, result)
    sources = native_root._lookup_packageinfo_sources(packageinfo)
    targets = sorted({sources[name].split(':')[0] + '/compile' for name in tools})
    env = native_seed._clean_make_env()
    env.update(OPENWRT_BUILD='1', NATIVE_BUILD='1', NATIVE_KERNEL_TOOLS='1')
    run_logged(['make', '-r', *phase_parallelism(env, jobs), f'NATIVE_CONFIG={batch}', f'NATIVE_WORK_DIR={work}',
                f'NATIVE_ROOT_DIR={root}', f'NATIVE_ROOT_MANIFEST={manifest}', f'NATIVE_M2_DIR={m2}',
                f'NATIVE_JOBS={jobs}', f'NATIVE_REPO_DIR={apk_repo}', *targets], repo, work / 'tools.log', env)
    inputs = work / 'tool-inputs.json'
    lock = apk_repo / '.repo-index.flock'
    native_root.write_overlay_tool_inputs(repo, root, apk_repo, lock, inputs, tools)
    native_root.overlay_install_unified(repo, root, manifest, work, apk_repo,
                                        work / 'staging_dir/pkginfo', lock, [], tools, tool_inputs=inputs)
    record = kbuild_tool_record(work, manifest, tools)
    lock_api = native_root.checkout_lock
    fd = lock_api.inherited_lock_matches(lock_api.checkout_lock_path(repo))
    command = [sys.executable, str(repo / 'scripts/native-run.py'), '--repo', str(repo),
               '--root-dir', str(root), '--root-manifest', str(manifest), '--config', str(config),
               '--overlay-upper', str(work / 'overlay/upper'), '--', 'sh', '-ec',
               'gcc --version && gcc -dumpmachine']
    identity = subprocess.check_output(command, text=True, pass_fds=(fd,) if fd is not None else ()).splitlines()
    record.update(compiler=identity[0], target=identity[-1])
    if host_inputs:
        record['host'] = host_inputs
    native_root._write_text_atomic(work / 'kbuild-inputs.json', json.dumps(record, sort_keys=True) + '\n')
    return record



ASSET_PATHS = {
    'config_path': 'phase.config', 'linux_config_path': 'linux.config',
    'release_path': 'kernel.release', 'bzimage_path': 'bzImage',
    'grub_image_dir': 'grub', 'packages_dir': 'packages',
}


def asset_id(data):
    return kernel_inputs.digest({k: v for k, v in data.items() if k != 'asset_dir'})


def resolve_assets(path):
    data = json.loads(path.read_text())
    if data.get('schema_version') != 2:
        raise ValueError(f'Expected v2 manifest: {path}')
    if data.get('asset_dir') != 'assets/' + asset_id(data):
        raise ValueError(f'Invalid asset identity: {path}')
    root = path.parent.resolve() / data['asset_dir']
    if root.resolve() != root or not root.is_dir():
        raise ValueError(f'Missing or unsafe asset directory: {root}')
    for key in ('kernel_inputs_sha256', 'kernel_config_signature', 'kbuild_tools', 'packages'):
        if not data.get(key):
            raise ValueError(f'Missing kernel evidence: {key}')
    for key, name in ASSET_PATHS.items():
        if data.get(key) != name:
            raise ValueError(f'Invalid asset path: {key}')
        data[key] = str(root / name)
    for item in root.rglob('*'):
        if item.is_symlink() or not (item.is_dir() or item.is_file()):
            raise ValueError(f'Unsafe kernel asset: {item}')
    for item in data['packages'].values():
        name = item['filename']
        if Path(name).name != name or not name.endswith('.apk'):
            raise ValueError(f'Invalid APK filename: {name}')
    for name, digest in data['files'].items():
        if name not in ('linux.config', 'kernel.release', 'vmlinux') or sha256_file(root / name) != digest:
            raise ValueError(f'Invalid kernel evidence: {name}')
    if not {'linux.config', 'kernel.release'} <= data['files'].keys():
        raise ValueError('Missing Linux evidence')
    if (root / 'kernel.release').read_text().strip() != data['kernel_release']:
        raise ValueError('Mismatched kernel.release')
    if 'CONFIG_DEBUG_INFO_BTF=y' in (root / 'linux.config').read_text().splitlines():
        if 'vmlinux' not in data['files']:
            raise ValueError('Missing vmlinux digest')
    return data


def verify_assets(repo, path, pub, apk):
    data = resolve_assets(path)
    return collect_and_verify_track1(repo, path.parent, None, pub, apk, build_index=False,
                                     evidence=data, phase_config=Path(data['config_path']))


def recover_assets(repo, path, priv, pub, apk, target):
    pending = path.with_name(path.name + '.pending')
    if not pending.exists():
        return
    record = json.loads(pending.read_text())
    if not target or record['repo'] != str(target.resolve()):
        raise RuntimeError(f'Resume kernel transaction with --sync-repo {record["repo"]}')
    # A previous manifest remains authoritative until the atomic switch.
    # On first import only, finish installing the verified new batch.
    current = path if path.is_file() else pending.with_suffix('.candidate')
    verified = verify_assets(repo, current, pub, apk)
    sync_track1_to_unified_repo(repo, verified, target, priv, pub)
    if current != path:
        os.replace(current, path)
    pending.unlink()


def install_assets(repo, path, source, priv, pub, apk, target):
    linux = Path(source['bzimage_path']).parents[3]
    files = {'linux.config': linux / '.config', 'kernel.release': linux / 'include/config/kernel.release'}
    if 'CONFIG_DEBUG_INFO_BTF=y' in files['linux.config'].read_text().splitlines():
        files['vmlinux'] = linux / 'vmlinux'
    data = dict(source, schema_version=2, files={k: sha256_file(v) for k, v in files.items()}, **ASSET_PATHS)
    data.pop('host_bin_dir', None)
    data['asset_dir'] = 'assets/' + asset_id(data)
    final = path.parent / data['asset_dir']
    if final.parent.resolve() != final.parent:
        raise ValueError('Unsafe asset destination')
    final.parent.mkdir(parents=True, exist_ok=True)
    if not final.exists():
        files.update({'phase.config': Path(source['config_path']), 'bzImage': Path(source['bzimage_path'])})
        for name in REQUIRED_GRUB_IMAGE_FILES:
            files['grub/' + name] = Path(source['grub_image_dir']) / name
        for name in ['packages.adb', *(p['filename'] for p in source['packages'].values())]:
            if Path(name).name != name:
                raise ValueError('Unsafe APK filename')
            files['packages/' + name] = Path(source['packages_dir']) / name
        with tempfile.TemporaryDirectory(dir=final.parent) as td:
            candidate = Path(td) / 'batch'
            for name, src in files.items():
                dst = candidate / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(['cp', '--reflink=auto', '--', src, dst], check=True)
                if sha256_file(dst) != sha256_file(src):
                    raise RuntimeError(f'Copy mismatch: {name}')
            candidate.rename(final)
    encoded = json.dumps(data, sort_keys=True, indent=2) + '\n'
    candidate = path.with_name(path.name + '.candidate')
    native_root._write_text_atomic(candidate, encoded)
    verified = verify_assets(repo, candidate, pub, apk)
    pending = path.with_name(path.name + '.pending')
    if target:
        native_root._write_text_atomic(pending, json.dumps({'repo': str(target.resolve())}))
        try:
            sync_track1_to_unified_repo(repo, verified, target, priv, pub)
        except BaseException:
            if path.is_file():
                recover_assets(repo, path, priv, pub, apk, target)
            raise
    if path.exists() and path.read_text() == encoded:
        candidate.unlink()
    else:
        os.replace(candidate, path)
    pending.unlink(missing_ok=True)
    return verified


def normalize_phase(repo, effective, packageinfo, output):
    """Use only the already scanned Kconfig inputs and compare producer variants."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        raw = Path(temp) / 'input'
        raw.write_text(build_kernel_config_text(effective))
        normalized = Path(temp) / 'config'
        env = dict(clean_host_env(), KCONFIG_CONFIG=str(normalized),
                   OPENWRT_KCONFIG_TMP_DIR=str(packageinfo.parent))
        subprocess.run([repo / 'scripts/config/conf', '-s', '--fatalrecursive', f'--defconfig={raw}',
                        repo / 'Config.in'], cwd=repo, env=env, check=True)
        wanted = select_packages(repo, effective, packageinfo)
        selected = select_packages(repo, normalized, packageinfo)
        if selected != wanted:
            changed = sorted(k for k in selected.keys() | wanted.keys() if selected.get(k) != wanted.get(k))
            raise RuntimeError(f'Kernel phase selection changed: {changed}')
        if not output.exists() or output.read_bytes() != normalized.read_bytes():
            os.replace(normalized, output)
    return wanted


def build_unified(repo, directory, effective, packageinfo, tools, common, jobs, inputs):
    work = packageinfo.parent.parent
    phase = directory / 'cache'
    config = directory / 'config'
    selected = normalize_phase(repo, effective, packageinfo, config)
    recipes = sorted({entry['source_path'] for entry in selected.values()})
    registry = directory / 'objects.json'
    # base-files and grub-none use the board directory even in userspace.
    # Never claim or prune that shared parent as part of a kernel batch.
    linux = work / 'build_dir/linux-x86_64/kernel-phase'
    ownership = {'work': str(work), 'linux': str(linux), 'cache': str(phase)}
    prior = json.loads(registry.read_text()) if registry.is_file() else {}
    for item in (linux, phase):
        if item.resolve() != item or (item.exists() and any(prior.get(k) != v for k, v in ownership.items())):
            raise RuntimeError(f'Unmanaged kernel objects: {item}')
    ownership['batch'] = next(v for v in common if v.startswith('KBUILD_INPUT_KEY='))
    if phase.exists() and prior.get('batch') != ownership['batch']:
        # A new selection cannot inherit old APKs or provider stamps. Keep the
        # old cache intact until the new assets have passed verification.
        os.rename(phase, directory / ('.previous-' + os.urandom(8).hex()))
    native_root._write_text_atomic(registry, json.dumps(ownership))
    tmp = phase / 'tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    metadata = tmp / '.packageinfo'
    if not metadata.is_symlink() or metadata.resolve() != packageinfo:
        metadata.unlink(missing_ok=True)
        metadata.symlink_to(packageinfo)
    deps = subprocess.check_output([repo / 'scripts/package-metadata.pl', '--selective', '--kernel-track',
                                    '--config', config, 'mk', packageinfo], cwd=repo, text=True)
    deps_path = packageinfo.parent / '.track1-packagedeps'
    # The two host prerequisites are already in the verified native-host set.
    deps = deps.replace('$(curdir)/boot/grub2/host/compile', '').replace(
        '$(curdir)/system/iucode-tool/host/compile', '')
    native_root._write_text_atomic(deps_path, deps)
    host = native_root.native_host_root(repo) / 'staging_dir/host'
    staging = phase / 'staging_dir/target-x86_64'
    output = phase / 'bin/systemd'
    for path in [linux / 'objects', staging / 'stamp', staging / 'pkginfo', staging / 'image',
                 staging / 'usr/include', staging / 'usr/lib', output / 'targets/x86/64/packages']:
        path.mkdir(parents=True, exist_ok=True)
    env = clean_host_env()
    env.update(OPENWRT_BUILD='1', NATIVE_KERNEL_CHECKOUT=str(repo), TOPDIR=str(repo),
               PATH=f'{host}/bin:/usr/bin:/bin', TMPDIR=str(tmp))
    options = ['NATIVE_BUILD=1', 'NATIVE_KERNEL_PHASE=1', 'NATIVE_KERNEL_BACKEND=unified',
               'NATIVE_KERNEL_RECIPES=' + ' '.join(recipes), f'NATIVE_CONFIG={config}',
               f'NATIVE_WORK_DIR={work}', f'PACKAGE_DEPS_FILE={deps_path}', f'TMP_DIR={tmp}',
               f'BUILD_DIR={linux}/objects', f'KERNEL_BUILD_DIR={linux}', f'STAGING_DIR={staging}',
               f'STAGING_DIR_HOST={host}', f'STAGING_DIR_HOSTPKG={phase}/hostpkg',
               f'OUTPUT_DIR={output}', f'BIN_DIR={output}/targets/x86/64',
               f'PACKAGE_DIR_ALL={phase}/packages', 'TOOLCHAIN_DIR=', 'TARGET_CROSS=',
               'CONFIG_AUTOREMOVE=', 'CONFIG_CCACHE=', *common]
    def run(log, *goals):
        run_logged(['make', '-r', *phase_parallelism(env, jobs), *goals, *options], repo, directory / 'logs' / log, env)
    run('04-target-linux.log', 'target/linux/compile')
    run('05-kmods-and-firmware.log', *(f'package/{r}/compile' for r in recipes if r != 'boot/grub2'))
    run('06-kernel-bundle.log', 'package/kernel-bundle')
    for variant in ('pc', 'efi'):
        run(f'07-grub2-{variant}.log', 'package/boot/grub2/compile', f'BUILD_VARIANT={variant}')
    if (kernel_host_inputs(native_root.native_host_root(repo)) != tools['host']
            or inputs != compute_kernel_build_inputs_sha256(repo, effective, selected, tools)):
        raise RuntimeError('Kernel inputs changed during build')
    return phase, linux


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--backend', choices=['legacy', 'unified'],
                        default=os.environ.get('NATIVE_KERNEL_BACKEND', 'legacy'))
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--config', '--router-config', dest='config', type=Path, default=None)
    parser.add_argument('--m2-dir', type=Path)
    parser.add_argument('--root-dir', type=Path)
    parser.add_argument('--root-manifest', type=Path)
    parser.add_argument('--packageinfo', type=Path)
    parser.add_argument('--migrate-from', type=Path, default=None)
    parser.add_argument('--sync-repo', type=Path, default=None)
    parser.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 8)
    parser.add_argument('--prepare-tools-only', action='store_true')
    parser.add_argument('--reset', action='store_true')
    parser.add_argument('--print-linux-config', action='store_true')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    unified = args.backend == 'unified'
    os.environ['NATIVE_KERNEL_BACKEND'] = args.backend
    workspace = (repo / os.environ.get('NATIVE_WORK_DIR', 'build_dir/native')).resolve()
    default = workspace / 'kernel' if unified else repo / DEFAULT_KERNEL_TREE_REL
    topdir = (repo / (args.output_dir or os.environ.get('NATIVE_KERNEL_DIR', default))).resolve()
    manifest_path = (repo / (args.manifest or os.environ.get('NATIVE_KERNEL_MANIFEST', topdir / MANIFEST_NAME))).resolve()
    cfg_path = (repo / (args.config or os.environ.get('NATIVE_CONFIG', DEFAULT_CONFIG_REL))).resolve()
    if args.print_linux_config:
        if not manifest_path.is_file() or manifest_path.with_name(manifest_path.name + '.pending').exists():
            return 1
        data = json.loads(manifest_path.read_text())
        if data['schema_version'] == 2:
            print(resolve_assets(manifest_path)['linux_config_path'])
        else:
            actual = Path(data['bzimage_path']).parents[3] / '.config'
            if not actual.is_file() or not actual.resolve().is_relative_to(topdir):
                return 1
            print(actual)
        return 0
    if unified and not args.verify_only and not args.migrate_from:
        if (workspace == repo / 'build_dir/native' and not args.packageinfo
                or args.packageinfo and (repo / args.packageinfo).resolve().parent.parent == repo / 'build_dir/native'):
            raise ValueError('During migration use an isolated NATIVE_WORK_DIR for unified builds')
        if not args.sync_repo or (repo / args.sync_repo).resolve() == repo / native_root.DEFAULT_UNIFIED_REPO_REL:
            raise ValueError('During migration use an isolated --sync-repo for unified builds')
    if unified and ((topdir / 'Makefile').exists() or topdir == repo / DEFAULT_KERNEL_TREE_REL):
        raise ValueError('Unified kernel output overlaps a legacy TOPDIR')
    if not unified and not args.verify_only and ((topdir / 'assets').exists() or (topdir / 'cache').exists()):
        raise ValueError('Legacy kernel output overlaps a unified workspace')
    host_apk = native_root.find_host_apk(repo)
    host_root = native_root.native_host_root(repo)
    priv_key = host_root / 'keys/private-key.pem'
    pub_key = host_root / 'keys/public-key.pem'

    if args.sync_repo:
        args.sync_repo = (repo / args.sync_repo).resolve()
    if unified and not args.verify_only:
        recover_assets(repo, manifest_path, priv_key, pub_key, host_apk, args.sync_repo)
    if args.migrate_from is not None and unified:
        old = (repo / args.migrate_from).resolve()
        for dest in (topdir, manifest_path.parent):
            if dest.is_relative_to(old) or old.is_relative_to(dest):
                raise ValueError('Kernel migration source and destination overlap')
        source = collect_and_verify_track1(repo, old, priv_key, pub_key, host_apk, build_index=False)
        if source['schema_version'] != 1:
            raise ValueError('Migration requires v1 evidence')
        install_assets(repo, manifest_path, source, priv_key, pub_key, host_apk, args.sync_repo)
        print(f'Verified migrated kernel {source["kernel_release"]}: {manifest_path}')
        return 0
    if args.migrate_from is not None:
        manifest = relocate_kernel_tree(repo, args.migrate_from, topdir, priv_key, pub_key, host_apk)
        if args.sync_repo is not None:
            sync_track1_to_unified_repo(repo, manifest, args.sync_repo.resolve(), priv_key, pub_key)
        print(
            f"Track 1 relocate & verify OK: {topdir} release={manifest['kernel_release']} "
            f"pkgs={len(manifest['packages'])} kmods={len(manifest['kmods'])} "
            f"bzImage={manifest['bzimage_sha256'][:16]}..."
        )
        return 0

    for p in (host_apk, pub_key, *((cfg_path, priv_key) if not args.verify_only else ())):
        if not p.is_file():
            raise FileNotFoundError(f'Missing prerequisite: {p}')

    if args.verify_only:
        if manifest_path.with_name(manifest_path.name + '.pending').exists():
            raise RuntimeError('Incomplete kernel transaction')
        manifest = collect_and_verify_track1(repo, topdir, priv_key, pub_key, host_apk, build_index=False,
                                             manifest_path=manifest_path)
        if args.sync_repo is not None:
            sync_track1_to_unified_repo(repo, manifest, args.sync_repo.resolve(), priv_key, pub_key)
        print(
            f"Track 1 verify OK: release={manifest['kernel_release']} "
            f"pkgs={len(manifest['packages'])} kmods={len(manifest['kmods'])} "
            f"bzImage={manifest['bzimage_sha256'][:16]}..."
        )
        return 0

    validate_config(cfg_path)
    outer_packageinfo = (repo / (args.packageinfo or workspace / 'tmp/.packageinfo')).resolve()
    wanted = select_packages(repo, cfg_path, outer_packageinfo)
    for name in ('grub2', 'grub2-efi'):
        if name not in wanted:
            raise RuntimeError(f'Missing Track 1 bootloader selection: {name}')

    root = (repo / (args.root_dir or os.environ.get('NATIVE_ROOT_DIR', 'build_dir/native-root'))).resolve()
    root_manifest = (repo / (args.root_manifest or os.environ.get('NATIVE_ROOT_MANIFEST', 'build_dir/native-root.manifest.json'))).resolve()
    work = outer_packageinfo.resolve().parent.parent / 'kernel-tools'
    apk_repo = (repo / (args.sync_repo or os.environ.get('NATIVE_REPO_DIR', native_root.DEFAULT_UNIFIED_REPO_REL))).resolve()
    m2_dir = (args.m2_dir or Path(os.environ.get('NATIVE_M2_DIR', repo / 'build_dir/native-m2'))).resolve()
    os.environ['NATIVE_M2_DIR'] = str(m2_dir)
    tools = prepare_kernel_tools(repo, cfg_path, outer_packageinfo, work, m2_dir,
                                 root, root_manifest, apk_repo, args.jobs)

    if args.prepare_tools_only:
        return 0

    if unified and manifest_path.is_file() and not args.reset:
        existing = verify_assets(repo, manifest_path, pub_key, host_apk)
        if (existing['kernel_config_signature'] == extract_kernel_config_signature(cfg_path)
                and existing['kernel_inputs_sha256'] == compute_kernel_build_inputs_sha256(repo, cfg_path, wanted, tools)):
            if args.sync_repo:
                sync_track1_to_unified_repo(repo, existing, args.sync_repo, priv_key, pub_key)
            print(f"Verified kernel reuse: {existing['kernel_release']}")
            return 0
    if not unified and not args.reset:
        reusable, reason, existing_manifest = check_kernel_reuse(
            repo, topdir, cfg_path, priv_key, pub_key, host_apk, wanted, tools, manifest_path)
        if reusable and existing_manifest is not None:
            if args.sync_repo is not None:
                sync_track1_to_unified_repo(repo, existing_manifest, args.sync_repo.resolve(), priv_key, pub_key)
            print(
                f"Track 1 reuse OK ({reason}): release={existing_manifest['kernel_release']} "
                f"pkgs={len(existing_manifest['packages'])} kmods={len(existing_manifest['kmods'])} "
                f"bzImage={existing_manifest['bzimage_sha256'][:16]}..."
            )
            return 0
        print(f'Track 1 incremental build required: {reason}')

    build_inputs_sha256 = compute_kernel_build_inputs_sha256(repo, cfg_path, wanted, tools)
    config_signature = extract_kernel_config_signature(cfg_path)
    cfg_text = build_kernel_config_text(cfg_path)
    if not unified:
        ensure_kernel_topdir(repo, topdir, cfg_text, reset=args.reset, force_write_config=True)
    env = clean_host_env()
    env['NATIVE_KERNEL_CHECKOUT'] = str(repo)
    logs_dir = topdir / 'logs'
    common_make_vars = [
        'NATIVE_KERNEL_TRACK=1',
        f'NATIVE_KERNEL_CHECKOUT={repo}', f'KBUILD_NATIVE_ROOT={root}',
        f'KBUILD_NATIVE_MANIFEST={root_manifest}', f'KBUILD_NATIVE_OVERLAY={work}/overlay/upper',
        f'KBUILD_NATIVE_JOBS={args.jobs}', f'KBUILD_NATIVE_REPO={apk_repo}',
        f'KBUILD_INPUT_KEY={build_inputs_sha256}-{config_signature["CONFIG_OPENWRT_KERNEL_SEQUENCE"]}',
        f'BUILD_KEY_APK_SEC={priv_key}',
        f'BUILD_KEY_APK_PUB={pub_key}',
        'USE_PREBUILT_HOST_APK=1',
        # The signed Track 1 manifest records these APKs before they enter the unified repo.
        'ROLLING_APK_DIR=',
    ]

    if unified:
        phase, linux = build_unified(repo, topdir, cfg_path, outer_packageinfo, tools,
                                     common_make_vars[1:], args.jobs, build_inputs_sha256)
        manifest = collect_and_verify_track1(
            repo, phase, priv_key, pub_key, host_apk, build_index=True,
            build_inputs_sha256=build_inputs_sha256, kernel_config_signature=config_signature,
            tools=tools, linux_dir=linux, phase_config=topdir / 'config')
        install_assets(repo, manifest_path, manifest, priv_key, pub_key, host_apk, args.sync_repo)
        registry = topdir / 'objects.json'
        record = json.loads(registry.read_text())
        record['manifest'] = sha256_file(manifest_path)
        record['inodes'] = {str(p): [p.stat().st_dev, p.stat().st_ino] for p in (phase, linux)}
        native_root._write_text_atomic(registry, json.dumps(record))
        return 0

    # 1. Normalize kernel-tree .config
    run_logged(['make', 'defconfig', *common_make_vars], topdir, logs_dir / '01-defconfig.log', env)
    config = topdir / '.config'
    if 'CONFIG_NATIVE_TOOLCHAIN=y' not in config.read_text().splitlines():
        raise RuntimeError(f'Host native toolchain is missing from {config}')
    packageinfo = topdir / 'tmp/.packageinfo'
    selected = select_packages(repo, config, packageinfo)
    if selected != wanted:
        changed = sorted(name for name in selected.keys() | wanted.keys()
                         if selected.get(name) != wanted.get(name))
        raise RuntimeError(f'Track 1 defconfig changed package selection: {", ".join(changed)}')

    deps_path = topdir / 'tmp/.track1-packagedeps'
    deps = subprocess.check_output(
        [str(repo / 'scripts/package-metadata.pl'), '--selective', '--kernel-track', '--config',
         str(config), 'mk', str(packageinfo)], cwd=topdir, env=env, text=True,
    )
    native_root._write_text_atomic(deps_path, deps)
    common_make_vars.append(f'PACKAGE_DEPS_FILE={deps_path}')

    # 2. Build and install OpenWrt host tools and initialize the native toolchain.
    run_logged(['make', f'-j{args.jobs}', 'tools/install', *common_make_vars], topdir, logs_dir / '02-tools.log', env)
    run_logged(['make', f'-j{args.jobs}', 'toolchain/install', *common_make_vars], topdir, logs_dir / '03-toolchain.log', env)

    # Bind verified native-host apk into kernel-tree staging_dir/host/bin/apk
    dst_apk = topdir / 'staging_dir/host/bin/apk'
    dst_apk.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(host_apk, dst_apk)

    # 3. Build Linux 7.3 kernel + selected kmods + kernel-bundle
    run_logged(
        ['make', f'-j{args.jobs}', 'target/linux/compile', *common_make_vars],
        topdir, logs_dir / '04-target-linux.log', env,
    )

    try:
        previous = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        previous = {}
    previous_packages = previous.get('packages', {})

    # Retire known outputs from the previous selection. Leave any unexpected
    # new packages for collect_and_verify_track1() to report.
    base_dir = topdir / 'bin/systemd/packages/x86_64/base'
    for pkg_out_dir in sorted(topdir.glob('bin/systemd/targets/x86/64*/packages')):
        for pattern in ('linux-image-*.apk', 'linux-headers-*.apk'):
            for path in pkg_out_dir.glob(pattern):
                path.unlink()
        for name, entry in previous_packages.items():
            # Shared packages are copied from base again after building.
            filename = entry['filename']
            if name not in selected or (base_dir / filename).is_file():
                (pkg_out_dir / filename).unlink(missing_ok=True)

    targets = sorted({
        f"package/{entry['source_path']}/compile" for entry in selected.values()
        if entry['source_path'] != 'boot/grub2'
    })
    run_logged(
        ['make', f'-j{args.jobs}', *targets, *common_make_vars],
        topdir, logs_dir / '05-kmods-and-firmware.log', env,
    )
    run_logged(
        ['make', '-j1', 'package/kernel-bundle', *common_make_vars],
        topdir, logs_dir / '06-kernel-bundle.log', env,
    )

    # 4. Build GRUB2 PC/EFI assets; their prerequisite builds the host tools.
    staged_grub = sorted(topdir.glob('staging_dir/target-*/image/grub2'))
    recorded_digests = previous.get('grub_image_sha256', {})
    cached_grub = staged_grub or any(topdir.glob('bin/systemd/targets/x86/64*/packages/grub2-*.apk'))
    if cached_grub and any(
        not staged_grub
        or not (staged_grub[0] / name).is_file()
        or sha256_file(staged_grub[0] / name) != recorded_digests.get(name)
        for name in REQUIRED_GRUB_IMAGE_FILES
    ):
        # Regenerate the unverified assets instead of recording their current bytes.
        for grub_variant in ('pc', 'efi'):
            run_logged(
                ['make', 'package/boot/grub2/clean', f'BUILD_VARIANT={grub_variant}', *common_make_vars],
                topdir, logs_dir / f'07a-grub2-clean-{grub_variant}.log', env,
            )
        for directory in staged_grub:
            for name in REQUIRED_GRUB_IMAGE_FILES:
                (directory / name).unlink(missing_ok=True)
    for grub_variant in ('pc', 'efi'):
        run_logged(
            ['make', f'-j{args.jobs}', 'package/boot/grub2/compile', f'BUILD_VARIANT={grub_variant}', *common_make_vars],
            topdir, logs_dir / f'07b-grub2-{grub_variant}.log', env,
        )

    # 5. Collect, sign index, verify signatures & bzImage==vmlinuz, emit kernel-manifest.json
    if build_inputs_sha256 != compute_kernel_build_inputs_sha256(repo, cfg_path, wanted, tools):
        raise RuntimeError('Track 1 source inputs changed during the build')
    manifest = collect_and_verify_track1(
        repo, topdir, priv_key, pub_key, host_apk, build_index=True,
        build_inputs_sha256=build_inputs_sha256, kernel_config_signature=config_signature, tools=tools,
        manifest_path=manifest_path,
    )
    if args.sync_repo is not None:
        sync_track1_to_unified_repo(repo, manifest, args.sync_repo.resolve(), priv_key, pub_key)
    print(
        f"Track 1 build OK: release={manifest['kernel_release']} "
        f"pkgs={len(manifest['packages'])} kmods={len(manifest['kmods'])} "
        f"bzImage={manifest['bzimage_sha256'][:16]}..."
    )
    return 0


if __name__ == '__main__':
    if ('--verify-only' in sys.argv and not any(a.startswith('--sync-repo') for a in sys.argv)
            or '--print-linux-config' in sys.argv):
        sys.exit(main())
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    tree = parser.parse_known_args()[0].repo.resolve()
    lock = native_root.checkout_lock
    with lock.acquire_checkout_lock(tree) as (fd, identity, _):
        os.environ.update({lock.ENV_FD: str(fd), lock.ENV_ID: identity})
        sys.exit(main())
