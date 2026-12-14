#!/usr/bin/env python3
"""Build and verify an amd64 kernel package group from native Linux sources."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import kbuild_helpers

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'configs/kernel'
spec = importlib.util.spec_from_file_location('bundle', ROOT / 'scripts/kernel-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)

BUILTINS = ('MODULES X86_64 VIRTIO_BLK VIRTIO_NET VIRTIO_PCI SATA_AHCI BLK_DEV_NVME '
            'EXT4_FS F2FS_FS SQUASHFS SQUASHFS_LZ4 OVERLAY_FS SERIAL_8250 CGROUPS '
            'SECCOMP_FILTER BPF_SYSCALL KVM_INTEL KVM_AMD KVM_HYPERV BLK_DEV_INITRD').split()


def symbol(line):
    match = re.fullmatch(r'(CONFIG_\w+)=.+|# (CONFIG_\w+) is not set', line)
    if not match:
        raise ValueError(f'Invalid kernel config line: {line}')
    return match[1] or match[2]


def compose(paths):
    lines = {}
    for path in paths:
        for line in path.read_text().splitlines():
            if not line.strip() or line.startswith('# ') and not line.startswith('# CONFIG_'):
                continue
            key = symbol(line)
            if key.startswith('CONFIG_PACKAGE_') or key in lines:
                raise ValueError(f'{path}: forbidden or duplicate {key}')
            lines[key] = line
    return lines


def check_config(config, fragments):
    lines = set(config.read_text().splitlines())
    required = {f'CONFIG_{key}=y' for key in BUILTINS} | set(fragments.values())
    if required - lines:
        raise ValueError(f'Missing kernel requirements: {sorted(required - lines)}')


def check_modules(tree, release, external):
    expected = set((tree / 'modules.order').read_text().splitlines())
    for name in ('modules.builtin', 'modules.builtin.modinfo'):
        if not (tree / name).stat().st_size:
            raise ValueError(f'Empty {name}')
    if not expected or any(not p.startswith('kernel/') for p in expected):
        raise ValueError('Invalid modules.order')
    expected.update(f'extra/{name}.ko' for name in external)
    actual = {p.relative_to(tree).as_posix() for p in tree.rglob('*.ko')}
    if actual != expected:
        raise ValueError(f'Module inventory mismatch: {sorted(expected ^ actual)}')
    for rel in sorted(actual):
        path = tree / rel
        if path.is_symlink() or b'vermagic=' + release.encode() + b' ' not in path.read_bytes():
            raise ValueError(f'Wrong module release: {rel}')
    return sorted(actual)


def graph(release, version):
    def pin(component):
        return f'linux-{component}-{release}={version}'
    return {
        f'linux-base-{release}': [],
        f'linux-binary-{release}': [],
        f'linux-modules-{release}': [],
        f'linux-headers-{release}': [pin('base')],
        f'linux-image-{release}': [pin('base'), pin('binary'), pin('modules'),
                                   'openwrt-kernel-upgrade', 'openwrt-kernel-components=1', 'openwrt-kernel-groups=1'],
        'linux-image-amd64': [pin('image')],
        'linux-headers-amd64': [pin('headers'), 'gcc', 'make', 'binutils'],
    }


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


def pack(args, staging, output, release, version, external, grub_assets):
    linux = args.linux
    roots = {name: staging / name for name in graph(release, version)}
    for root in roots.values():
        root.mkdir(exist_ok=True)
    meta = Path('usr/lib/linux') / release
    base = roots['linux-base-' + release] / meta
    binary = roots['linux-binary-' + release] / meta
    base.mkdir(parents=True)
    binary.mkdir(parents=True)
    shutil.copyfile(linux / '.config', base / 'config')
    shutil.copyfile(linux / 'System.map', base / 'System.map')
    shutil.copyfile(linux / 'arch/x86/boot/bzImage', binary / 'vmlinuz')
    modules = roots['linux-modules-' + release] / 'usr/lib/modules' / release
    modules.parent.mkdir(parents=True)
    (staging / 'installed/lib/modules' / release).rename(modules)
    (modules / 'build').unlink()
    inventory = check_modules(modules, release, external)
    headers = roots['linux-headers-' + release]
    dev = headers / 'usr/src' / ('linux-headers-' + release)
    dev.parent.mkdir(parents=True)
    (staging / 'headers').rename(dev)
    shutil.copyfile(linux / '.config', dev / '.config')
    links = headers / 'usr/lib/modules' / release
    links.mkdir(parents=True)
    (links / 'build').symlink_to('../../../src/' + dev.name)
    files = {}
    for kind in ('base', 'binary', 'modules'):
        files.update(bundle.inventory(roots[f'linux-{kind}-{release}']))
    info = dict(schema=3, release=release, version=version, sequence=args.sequence,
                package='linux-image-' + release, files=files, modules=inventory,
                kernel_sha256=bundle.digest(binary / 'vmlinuz'), config_sha256=bundle.digest(base / 'config'))
    (base / 'image.json').write_text(json.dumps(info, indent=2, sort_keys=True) + '\n')
    deps = graph(release, version)
    deps['linux-headers-' + release].extend(sorted('so:' + lib for lib in kbuild_helpers.needed_libraries(dev)))
    apk = args.host / 'staging_dir/host/bin/apk'
    keys = args.host / 'keys'
    packages = {}
    for name, root in roots.items():
        kind = name.split('-')[1]
        tag = f'openwrt:kernel-{kind}={release}' if name.endswith(release) else 'openwrt:kernel-meta'
        path = bundle.package(apk, apk.with_name('fakeroot'), keys / 'private-key.pem',
                              root, output, name, version, deps[name], name, tag)
        subprocess.run([apk, 'verify', '--keys-dir', keys, path], check=True)
        packages[name] = dict(filename=path.name, sha256=bundle.digest(path), version=version,
                              arch='x86_64', source_path='kernel/linux', variant='')
    with tempfile.TemporaryDirectory(dir=staging) as root:
        subprocess.run([sys.executable, ROOT / 'scripts/apk-index.py', 'index', '--dir', output,
                        '--root', root, '--keys-dir', keys, '--apk', apk, '--sign', keys / 'private-key.pem',
                        '--arch', 'x86_64'], check=True)
    subprocess.run([apk, 'verify', '--keys-dir', keys, output / 'packages.adb'], check=True)
    copy_grub(grub_assets, output)
    shutil.copyfile(binary / 'vmlinuz', output / 'bzImage')
    shutil.copyfile(base / 'config', output / 'linux.config')
    manifest = dict(public_key_sha256=bundle.digest(keys / 'public-key.pem'),
                    grub_image_dir='grub', grub_image_sha256=grub_assets['grub_image_sha256'],
                    packages_dir='.', bzimage_path='bzImage', linux_config_path='linux.config',
                    kernel_version=version, index_sha256=bundle.digest(output / 'packages.adb'),
                    schema_version=3, kernel_release=release, sequence=args.sequence,
                    packages=packages, modules=inventory, bzimage_sha256=info['kernel_sha256'],
                    config_sha256=info['config_sha256'])
    (output / 'kernel-manifest.json').write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n')


def copy_grub(grub_assets, output):
    grub = output / 'grub'
    grub.mkdir()
    for filename, digest in grub_assets['grub_image_sha256'].items():
        if Path(filename).name != filename:
            raise ValueError('Invalid GRUB filename')
        shutil.copyfile(Path(grub_assets['grub_image_dir']) / filename, grub / filename)
        if bundle.digest(grub / filename) != digest:
            raise ValueError('GRUB media changed during assembly')


def main(args):
    if args.sequence < 1 or args.jobs < 1:
        raise ValueError('Sequence and parallelism must be positive')
    folder = args.work / 'm12'
    folder.mkdir(parents=True, exist_ok=True)
    root_spec = importlib.util.spec_from_file_location('native_root', ROOT / 'scripts/native-root.py')
    native = importlib.util.module_from_spec(root_spec)
    root_spec.loader.exec_module(native)
    tools = ['rsync', 'cpio', 'kmod', 'elfutils-dev', 'libopenssl-dev', 'pahole']
    state = folder / 'tools'
    state.mkdir(exist_ok=True)
    lock = args.repo / '.repo-index.flock'
    inputs = state / 'inputs.json'
    native.write_overlay_tool_inputs(ROOT, args.root, args.repo, lock, inputs, tools)
    native.overlay_install_unified(ROOT, args.root, args.manifest, state, args.repo,
                                   args.work / 'kernel-tools/staging_dir/pkginfo', lock, [], tools,
                                   tool_inputs=inputs)
    linux = args.linux = folder / 'linux'
    source, = (args.work / 'build_dir/linux-x86_64/kernel-phase').glob('linux-[0-9]*')
    stamps = {p.name for p in source.glob('.prepared_*') if not p.name.endswith('_check')}
    if not stamps or (linux.exists() and not all((linux / p).is_file() for p in stamps)):
        raise ValueError('Prepared source changed. Select a fresh M12 workspace before rebuilding.')
    if not linux.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            subprocess.run(['cp', '-a', '--reflink=auto', source, Path(temp) / 'linux'], check=True)
            (Path(temp) / 'linux').rename(linux)
    grub_assets = None
    if args.action == 'build':
        track_spec = importlib.util.spec_from_file_location('native_kernel_track', ROOT / 'scripts/native-kernel-track.py')
        track = importlib.util.module_from_spec(track_spec)
        track_spec.loader.exec_module(track)
        grub_assets = track.verify_assets(ROOT, args.config.parent / 'kernel-manifest.json',
                                         args.host / 'keys/public-key.pem', args.host / 'staging_dir/host/bin/apk')
    return build(args, folder, state, native, grub_assets)


def build(args, folder, state, native, grub_assets):
    linux = args.linux
    if args.action == 'check' and not (linux / '.config').exists():
        raise ValueError('Run make native-kernel-config first')
    version = '.'.join(re.search(rf'^{key}\s*=\s*(\d+)\s*$', (linux / 'Makefile').read_text(),
                                 re.M)[1] for key in ('VERSION', 'PATCHLEVEL', 'SUBLEVEL'))
    release = f'{version}-{args.sequence}-amd64'
    def kbuild(*goals, module=None):
        cmd = [sys.executable, ROOT / 'scripts/native-kbuild.py', '--repo', ROOT, '--linux', linux,
               '--root', args.root, '--manifest', args.manifest, '--jobs', str(args.jobs),
               '--overlay', state / 'overlay/upper', '--config', args.config]
        if module:
            cmd += ['--module', module]
        cmd += ['--', '-C', linux, 'ARCH=x86', f'KERNELRELEASE={release}',
                'KBUILD_BUILD_TIMESTAMP=@0', 'KBUILD_BUILD_USER=native', 'KBUILD_BUILD_HOST=amd64',
                'KBUILD_BUILD_VERSION=0',
                'KCFLAGS=-ffile-prefix-map=/work/linux=linux -ffile-prefix-map=/work/module=module -fno-caller-saves',
                'KAFLAGS=-ffile-prefix-map=/work/linux=linux']
        if module:
            cmd += [f'M={module}']
        fd = native.checkout_lock.inherited_lock_matches(native.checkout_lock.checkout_lock_path(ROOT))
        subprocess.run([*cmd, *goals], check=True, pass_fds=(fd,) if fd is not None else ())
    fragments = sorted((CONFIG / 'fragments').glob('*.config'))
    fixed = compose(fragments)
    base = CONFIG / 'amd64.config'
    config = linux / '.config'
    if args.action == 'savedefconfig':
        check_config(config, fixed)
        kbuild('savedefconfig')
        lines = compose([linux / 'defconfig'])
        base.write_text(''.join(v + '\n' for k, v in lines.items() if k not in fixed))
        return
    if args.action != 'check':
        config.write_text('\n'.join(compose([base, *fragments]).values()) + '\n')
        kbuild('olddefconfig')
    if args.action == 'menuconfig':
        kbuild('menuconfig')
    check_config(config, fixed)
    if args.action != 'build':
        print(config, bundle.digest(config))
        return
    if (folder / release).exists():
        raise ValueError(f'Development group {release} exists. Select a new NATIVE_AMD64_SEQUENCE.')
    external = json.loads((CONFIG / 'external-modules.json').read_text())
    kbuild('bzImage', 'modules')
    if (linux / 'include/config/kernel.release').read_text().strip() != release:
        raise ValueError('Unexpected kernel release')
    with tempfile.TemporaryDirectory(dir=linux, prefix='.amd64-') as tmp:
        stage = Path(tmp)
        install = [f'INSTALL_MOD_PATH={stage}/installed', 'INSTALL_MOD_STRIP=1', 'DEPMOD=true']
        kbuild(*install, 'modules_install')
        for name, path in external.items():
            with tempfile.TemporaryDirectory(dir=folder) as src:
                module = Path(src) / name
                shutil.copytree(ROOT / path, module)
                kbuild('modules', module=module)
                kbuild(*install, 'INSTALL_MOD_DIR=extra', 'modules_install', module=module)
        kbuild('run-command', f'KBUILD_RUN_COMMAND=ln -s /usr/sbin/kmod {stage}/depmod && {stage}/depmod -ae -F System.map -b {stage}/installed {release}')
        indexes = stage / 'installed/lib/modules' / release
        if not (indexes / 'modules.dep.bin').is_file():
            raise ValueError('Missing module dependency index')
        for index in indexes.glob('modules.*'):
            if index.name not in ('modules.order', 'modules.builtin', 'modules.builtin.modinfo',
                                  'modules.builtin.ranges'):
                index.unlink()
        kbuild('run-command', f'KBUILD_RUN_COMMAND=sh scripts/package/install-extmod-build {stage}/headers')
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            output = Path(temp) / 'group'
            pack(args, stage, output, release, f'{version}-r{args.sequence}', external, grub_assets)
            output.rename(folder / release)
    return folder / release


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['config', 'check', 'menuconfig', 'savedefconfig', 'build'])
    for option in ('root', 'manifest', 'work', 'host', 'config', 'repo'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--sequence', type=int, required=True)
    parser.add_argument('--jobs', type=int, default=16)
    main(parser.parse_args())
