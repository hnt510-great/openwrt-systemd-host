"""Verify historical and current kernel manifests, signed payloads and boot media."""

from __future__ import annotations

import datetime
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from native_build.apk import adbdump_json, verify_signed_apk_files
from native_build.hashing import sha256_file
from native_build.filesystem import write_text_atomic
from native_build.inputs import digest
from native_build.kernel import legacy
from native_build.kernel.inputs import LEGACY_VERSION, compute_kernel_build_inputs_sha256, validate_input_record
from native_build.kernel.legacy import extract_kernel_config_signature
from native_build.kernel.packaging import bundle, graph
from native_build.kernel.profile import select_packages
from native_build.paths import SCRIPTS_DIR, find_host_apk


REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_HOST_DIR_REL = 'build_dir/native-host/staging_dir/host'
MANIFEST_NAME = 'kernel-manifest.json'
REQUIRED_GRUB_ASSETS = (
    'boot.img',
    'gpt-core.img',
    'bootx64.efi',
)
INSTALLER_GRUB_ASSETS = ('boot_hybrid.img', 'installer-eltorito.img', 'installer-bootx64.efi')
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
ASSET_PATHS = {
    'config_path': 'phase.config', 'linux_config_path': 'linux.config',
    'release_path': 'kernel.release', 'bzimage_path': 'bzImage',
    'grub_image_dir': 'grub', 'packages_dir': 'packages',
}
AMD64_PATHS = {
    'bzimage_path': 'bzImage', 'grub_image_dir': 'grub',
    'linux_config_path': 'linux.config', 'packages_dir': '.',
}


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
    if not build_index and not evidence and saved.get('schema_version') in (2, 3):
        return verify_assets(repo, manifest_path, pub_key, host_apk)
    pkg_out_matches = sorted(topdir.glob('bin/systemd/targets/x86/64*/packages'))
    if evidence:
        pkg_out_matches = [Path(evidence['packages_dir'])]
    if not pkg_out_matches:
        raise RuntimeError(f'Missing Track 1 target package dir under {topdir}/bin/systemd/targets/x86/64*/packages')
    pkg_out_dir = pkg_out_matches[0]

    config = phase_config or topdir / '.config'
    if evidence:
        selection = legacy.saved_selection(evidence['packages'])
    else:
        selection = select_packages(repo, config, topdir / 'tmp/.packageinfo')
    kmods = sorted(name for name in selection if name.startswith('kmod-'))
    legacy.verify_index(repo, topdir, pkg_out_dir, selection, host_apk, pub_key, priv_key,
                        build_index=build_index)

    # Inspect exported APKs via apk adbdump.
    packages: dict[str, dict] = {}
    dependencies: dict[str, list[str]] = {}
    linux_image_apk: Path | None = None
    kernel_release = ''
    kernel_version = ''
    vermagic = ''

    for apk_path in sorted(pkg_out_dir.glob('*.apk')):
        dump = adbdump_json(host_apk, apk_path)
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

    seq, image_version = legacy.verify_generation(
        config, selection, packages, dependencies, kmods, kernel_release, kernel_version, vermagic)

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
            write_text_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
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
        built = legacy.saved_selection(saved.get('packages') or {})
        if selection != built:
            return False, 'Track 1 package selection changed', None

    if not saved.get('kernel_inputs_sha256'):
        return False, 'existing Track 1 assets lack recorded build inputs', None
    if saved.get('kernel_inputs_version') != LEGACY_VERSION:
        return False, 'kernel input format changed', None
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


def asset_id(data):
    return digest({k: v for k, v in data.items() if k != 'asset_dir'})


def validate_release_record(data):
    """Check a raw manifest even when a frozen release has no local asset tree."""
    validate_input_record(data)
    schema = data.get('schema_version')
    if schema not in (1, 2, 3) or not data.get('kernel_inputs_sha256'):
        raise ValueError('Missing formal kernel build inputs')
    if schema in (2, 3) and data.get('asset_dir') != 'assets/' + asset_id(data):
        raise ValueError('Invalid formal kernel asset identity')
    if schema == 3 and not all(data.get(key) for key in (
            'support_inputs_sha256', 'support_packages', 'kbuild_tools')):
        raise ValueError('A development amd64 group cannot be released')


def resolve_assets(path):
    data = json.loads(path.read_text())
    validate_input_record(data)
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
    for name, expected in data['files'].items():
        if name not in ('linux.config', 'kernel.release', 'vmlinux') or sha256_file(root / name) != expected:
            raise ValueError(f'Invalid kernel evidence: {name}')
    if not {'linux.config', 'kernel.release'} <= data['files'].keys():
        raise ValueError('Missing Linux evidence')
    if (root / 'kernel.release').read_text().strip() != data['kernel_release']:
        raise ValueError('Mismatched kernel.release')
    if 'CONFIG_DEBUG_INFO_BTF=y' in (root / 'linux.config').read_text().splitlines():
        if 'vmlinux' not in data['files']:
            raise ValueError('Missing vmlinux digest')
    return data


def verify_assets(repo, path, pub, apk, *, recovering=False):
    if not recovering and path.with_name(path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    if json.loads(path.read_text()).get('schema_version') == 3:
        return load_and_verify_kernel_manifest(path, pub, installer_enabled=True, host_apk=apk,
                                               recovering=recovering)
    data = resolve_assets(path)
    return collect_and_verify_track1(repo, path.parent, None, pub, apk, build_index=False,
                                     evidence=data, phase_config=Path(data['config_path']))


def is_track1_allowed_package(pkg_name: str, km_packages: dict) -> bool:
    package = km_packages.get(pkg_name, {})
    producer = package.get('source_path', '')
    return (
        producer.startswith('firmware/')
        or pkg_name.startswith('kmod-')
        or (producer == 'boot/grub2' and package.get('variant') in ('pc', 'efi'))
        or (producer == 'custom/kernel-dev-headers' and pkg_name == 'kernel-dev-headers')
        or (producer == 'kernel/mac80211' and pkg_name == 'mac80211-uapi-headers')
        or (producer == 'kernel/linux'
            and (pkg_name == 'kernel' or pkg_name.startswith(('linux-image-', 'linux-headers-', 'linux-base-',
                                                          'linux-binary-', 'linux-modules-'))))
    )


def validate_amd64_packages(manifest, names, installed=None):
    release = manifest['kernel_release']
    if not release.endswith(f"-{manifest['sequence']}-amd64"):
        raise RuntimeError('Inconsistent amd64 kernel release')
    version = manifest['packages']['linux-image-amd64']['version']
    if manifest['packages'].get('linux-headers-amd64', {}).get('version') != version:
        raise RuntimeError('Missing or mismatched amd64 header tracker')
    if installed is not None:
        for kind in ('image', 'headers'):
            tracker = 'linux-' + kind + '-amd64'
            if kind == 'headers' and tracker not in installed:
                continue
            entry = installed.get(tracker, {})
            if entry.get('version') != version or f'linux-{kind}-{release}={version}' not in entry.get('depends', []):
                raise RuntimeError('Incorrect installed tracker: ' + tracker)
    retired = {'kernel', 'kmodloader-compat', 'kernel-dev-headers', 'linux-image-openwrt', 'mac80211-uapi-headers'}
    for name in names:
        if name in retired or name.startswith('kmod-'):
            raise RuntimeError(f'Retired kernel package in amd64 image: {name}')
        if installed is not None:
            for dep in installed.get(name, {}).get('depends', []):
                target = re.split(r'[<>=~]', dep, maxsplit=1)[0]
                if target in retired or target.startswith('kmod-'):
                    raise RuntimeError(f'Retired kernel dependency in amd64 package: {name} -> {dep}')
    for kind in ('base', 'binary', 'modules', 'image', 'headers'):
        package = f'linux-{kind}-{release}'
        if manifest['packages'].get(package, {}).get('version') != version:
            raise RuntimeError('Missing or mismatched kernel component: ' + package)
        if installed is not None:
            if kind == 'headers' and 'linux-headers-amd64' not in installed and package not in installed:
                continue
            if installed.get(package, {}).get('version') != version:
                raise RuntimeError('Incorrect installed kernel component: ' + package)
            if kind in ('base', 'binary', 'modules'):
                deps = installed.get('linux-image-' + release, {}).get('depends', [])
                if f'{package}={version}' not in deps:
                    raise RuntimeError('Missing exact kernel dependency: ' + package)


def verify_group(manifest, apk, public_key):
    """Bind loose boot files and manifest identities to the signed packages."""
    folder = Path(manifest['packages_dir'])
    release = manifest['kernel_release']
    version = manifest['kernel_version']
    match = re.fullmatch(r'(\d+\.\d+(?:\.\d+)?)-(\d+)-amd64', release)
    if not match or version != f'{match[1]}-r{match[2]}':
        raise ValueError('Invalid amd64 kernel version')
    expected = graph(release, version)
    if set(manifest['packages']) != set(expected):
        raise ValueError('Incomplete amd64 group or unexpected packages')
    files = []
    for name, entry in manifest['packages'].items():
        path = folder / f'{name}-{version}.apk'
        if (entry['filename'] != path.name or entry['version'] != version or path.is_symlink()
                or entry['arch'] != 'x86_64' or entry['source_path'] != 'kernel/linux'
                or entry['variant'] or bundle.digest(path) != entry['sha256']):
            raise ValueError('Invalid kernel package: ' + name)
        files.append(path)
    index = folder / 'packages.adb'
    if set(folder.glob('*.apk')) != set(files):
        raise ValueError('Unexpected file in signed amd64 package group')
    if index.is_symlink() or bundle.digest(index) != manifest['index_sha256']:
        raise ValueError('Invalid kernel package index')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        keys = root / 'keys'
        keys.mkdir()
        shutil.copyfile(public_key, keys / public_key.name)
        subprocess.run([apk, 'verify', '--keys-dir', keys, index, *files],
                       stdout=subprocess.DEVNULL, check=True)
        rebuilt = root / 'packages.adb'
        subprocess.run([apk, 'mkndx', '--keys-dir', keys, '--output', rebuilt, *sorted(files)],
                       stdout=subprocess.DEVNULL, check=True)

        def entries(path):
            return json.loads(subprocess.check_output([apk, 'adbdump', '--format', 'json', path]))['packages']

        packages = entries(index)
        if (len(packages) != len(expected) or {p['name'] for p in packages} != set(expected)
                or packages != entries(rebuilt)):
            raise ValueError('Kernel package index differs from signed packages')
        for entry in packages:
            if (entry['version'] != version or entry['arch'] != 'x86_64'
                    or not set(expected[entry['name']]) <= set(entry.get('depends', []))):
                raise ValueError('Invalid kernel dependencies: ' + entry['name'])
        payload = root / 'payload'
        payload.mkdir()
        subprocess.run([apk, 'extract', '--keys-dir', keys, '--destination', payload, *files],
                       stdout=subprocess.DEVNULL, check=True)
        meta = payload / 'usr/lib/linux' / release
        info = json.loads((meta / 'image.json').read_text())
        if (info['release'] != release or info['version'] != version or info['schema'] != 3
                or info['sequence'] != manifest['sequence'] or info['modules'] != manifest['modules']
                or bundle.digest(meta / 'vmlinuz') != manifest['bzimage_sha256']
                or bundle.digest(meta / 'config') != manifest['config_sha256']):
            raise ValueError('Signed image differs from kernel manifest')


def load_and_verify_kernel_manifest(
    kernel_manifest_path: Path,
    public_key_path: Path,
    *,
    installer_enabled: bool = False,
    host_apk: Path | None = None,
    recovering: bool = False,
) -> dict:
    """Verify Track 1 kernel manifest, bzImage, and bare-metal GRUB assets (zero reads of kernel host/bin)."""
    if not kernel_manifest_path.is_file():
        raise FileNotFoundError(f'Missing Track 1 kernel manifest: {kernel_manifest_path}')
    km = json.loads(kernel_manifest_path.read_text(encoding='utf-8'))
    validate_input_record(km)
    if not recovering and kernel_manifest_path.with_name(kernel_manifest_path.name + '.pending').exists():
        raise RuntimeError('Incomplete kernel transaction')
    if km.get('schema_version') == 2:
        km = verify_assets(REPO_ROOT, kernel_manifest_path, public_key_path,
                           host_apk or find_host_apk(REPO_ROOT))

    if km.get('schema_version') == 3:
        host_apk = host_apk or REPO_ROOT / DEFAULT_HOST_DIR_REL / 'bin/apk'
        root = kernel_manifest_path.parent.resolve()
        if 'asset_dir' in km:
            if (km['asset_dir'] != 'assets/' + asset_id(km) or
                    not all(km.get(key) for key in ('support_packages', 'support_inputs_sha256',
                                                   'kernel_inputs_sha256', 'kbuild_tools'))):
                raise RuntimeError('Invalid amd64 kernel asset identity')
            root = root / km['asset_dir']
            if root.resolve() != root or not root.is_dir():
                raise RuntimeError('Missing or unsafe amd64 kernel assets')
            support = root / 'support'
            apks = []
            for name, entry in km['support_packages'].items():
                path = support / entry['filename']
                if (path.parent != support or path.resolve() != path or name in km['packages'] or
                        path.name != f"{name}-{entry['version']}.apk" or
                        not is_track1_allowed_package(name, km['support_packages']) or
                        not entry['source_path'].startswith(('firmware/', 'boot/grub2')) or
                        sha256_file(path) != entry['sha256']):
                    raise RuntimeError(f'Invalid amd64 support package: {name}')
                apks.append(path)
            if set(support.glob('*.apk')) != set(apks):
                raise ValueError('Unexpected support APK')
            verify_signed_apk_files(host_apk, public_key_path.parent, apks)
        elif 'support_packages' in km:
            raise RuntimeError('Missing amd64 asset directory')
        for key, expected in AMD64_PATHS.items():
            path = root / expected
            if km.get(key) != expected or path.is_symlink():
                raise RuntimeError(f'Invalid amd64 asset path: {key}')
            km[key] = str(path.resolve())
        if sha256_file(Path(km['linux_config_path'])) != km['config_sha256']:
            raise RuntimeError('Kernel config digest mismatch')
        if 'kbuild_tools' in km:
            compiler = km['kbuild_tools']['compiler']
            if f'CONFIG_CC_VERSION_TEXT="{compiler}"' not in Path(km['linux_config_path']).read_text().splitlines():
                raise RuntimeError('Packaged amd64 kernel compiler differs from the audited GCC')
        validate_amd64_packages(km, km['packages'])
        verify_group(km, host_apk, public_key_path)

    pub_sha = sha256_file(public_key_path)
    if km.get('public_key_sha256') != pub_sha:
        raise RuntimeError(
            f'Kernel manifest public key SHA-256 mismatch: '
            f"{km.get('public_key_sha256')} != {pub_sha}"
        )

    bzimage = Path(km['bzimage_path'])
    if not bzimage.is_file():
        raise FileNotFoundError(f'Missing Track 1 bzImage: {bzimage}')
    actual_bz_sha = sha256_file(bzimage)
    if actual_bz_sha != km.get('bzimage_sha256'):
        raise RuntimeError(
            f'Track 1 bzImage SHA-256 mismatch: {actual_bz_sha} != {km.get("bzimage_sha256")}'
        )

    grub_dir = Path(km['grub_image_dir'])
    grub_digests = km.get('grub_image_sha256') or {}
    required_grub_assets = REQUIRED_GRUB_ASSETS + (INSTALLER_GRUB_ASSETS if installer_enabled else ())
    for asset in required_grub_assets:
        path = grub_dir / asset
        if not path.is_file() or path.is_symlink():
            raise FileNotFoundError(f'Missing Track 1 GRUB asset: {path}')
        if asset not in grub_digests:
            raise RuntimeError(f'Missing digest for {path} in {kernel_manifest_path} (run "make kernel-tree")')
        if sha256_file(path) != grub_digests[asset]:
            raise RuntimeError(f'Track 1 GRUB asset SHA-256 mismatch: {path} (run "make kernel-tree")')

    km_pkgs = km.get('packages') or {}
    if not km_pkgs:
        raise RuntimeError(f'Kernel manifest {kernel_manifest_path} lists zero Track 1 packages')
    for name in sorted(km_pkgs):
        if not is_track1_allowed_package(name, km_pkgs):
            raise RuntimeError(f'Disallowed Track 1 package in kernel manifest: {name}')

    return km
