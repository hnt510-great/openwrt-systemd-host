"""Construct the seven amd64 package payloads, exact dependencies and signed index."""

from __future__ import annotations

import json
import kbuild_helpers
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from native_build.compat import load_script
from native_build.kernel import external as drivers
from native_build.kernel.decision import release_series
from native_build.kernel.kbuild import EXTERNAL_GOALS, RELEASE
from native_build.paths import SCRIPTS_DIR
from native_build.kernel.support import copy_grub


ROOT = SCRIPTS_DIR.parent


bundle = load_script('kernel-bundle')


def check_modules(tree, release, external):
    expected = set((tree / 'modules.order').read_text().splitlines())
    for name in ('modules.builtin', 'modules.builtin.modinfo'):
        if not (tree / name).stat().st_size:
            raise ValueError(f'Empty {name}')
    if not expected or any(not p.startswith('kernel/') for p in expected):
        raise ValueError('Invalid modules.order')
    # Kbuild preserves subdirectories of an external module. Check all
    # declared names against the tree and reject duplicate module identities.
    originals = expected | set((tree / 'modules.builtin').read_text().splitlines())
    names = {Path(filename).stem.replace('-', '_') for filename in originals}
    for name in external:
        identity = Path(name).name.replace('-', '_')
        if identity in names:
            raise ValueError(f'Duplicate kernel module: {name}')
        names.add(identity)
        expected.add(f'extra/{name}.ko')
    actual = {p.relative_to(tree).as_posix() for p in tree.rglob('*.ko')}
    if actual != expected:
        raise ValueError(f'Module inventory mismatch: {sorted(expected ^ actual)}')
    for rel in sorted(actual):
        path = tree / rel
        if path.is_symlink() or b'vermagic=' + release.encode() + b' ' not in path.read_bytes():
            raise ValueError(f'Wrong module release: {rel}')
    return sorted(actual)


def graph(release, version):
    # Signed groups before 7.4 predate series-aware kernelctl.
    upgrade = 'openwrt-kernel-upgrade>=1-r4'
    if release != RELEASE and release_series(release) < (7, 4):
        upgrade = 'openwrt-kernel-upgrade'

    def pin(component):
        return f'linux-{component}-{release}={version}'
    return {
        f'linux-base-{release}': [],
        f'linux-binary-{release}': [],
        f'linux-modules-{release}': [],
        f'linux-headers-{release}': [pin('base')],
        f'linux-image-{release}': [pin('base'), pin('binary'), pin('modules'),
                                   upgrade, 'openwrt-kernel-components=1', 'openwrt-kernel-groups=1'],
        'linux-image-amd64': [pin('image')],
        'linux-headers-amd64': [pin('headers'), 'gcc', 'make', 'binutils'],
    }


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
                    external_modules=sorted(external),
                    packages=packages, modules=inventory, bzimage_sha256=info['kernel_sha256'],
                    config_sha256=info['config_sha256'])
    (output / 'kernel-manifest.json').write_text(json.dumps(manifest, sort_keys=True, indent=2) + '\n')


def install(args, folder, release, version, external, grub_assets, kbuild):
    """Install and filter module indexes and assemble the prepared header tree."""
    linux = args.linux
    with tempfile.TemporaryDirectory(dir=linux, prefix='.amd64-') as tmp:
        stage = Path(tmp)
        install = [f'INSTALL_MOD_PATH={stage}/installed', 'INSTALL_MOD_STRIP=1', 'DEPMOD=true']
        kbuild(*install, 'modules_install')
        outputs = []
        enabled = {line.partition('=')[0] for line in (linux / '.config').read_text().splitlines()
                   if line.endswith(('=y', '=m'))}
        providers = {dep for spec in external.values() if isinstance(spec, dict)
                     for dep in spec.get('symbol_dependencies', ())}
        symbols = {}
        for name, spec in external.items():
            if isinstance(spec, str):
                source, parts = ROOT / spec, [(None, [name], [], [])]
                if not source.resolve(strict=True).is_relative_to(ROOT.resolve()):
                    raise ValueError(f'External source escapes checkout: {name}')
            else:
                missing = set(spec.get('requires', ())) - enabled
                if missing:
                    raise ValueError(f'{name} requires {sorted(missing)}')
                source, parts = drivers.source(args.external_stage, name, spec, enabled)
            with tempfile.TemporaryDirectory(dir=folder) as src:
                module = Path(src) / name
                shutil.copytree(source, module, symlinks=True)
                if isinstance(spec, dict) and 'prepare_target' in spec:
                    kbuild('run-command', f"KBUILD_RUN_COMMAND=make -C /work/module {spec['prepare_target']}",
                           module=module)
                needed = spec.get('symbol_dependencies', ()) if isinstance(spec, dict) else ()
                for subdir, expected, flags, tests in parts:
                    if needed:
                        paths = (path for dep in needed for path in symbols[dep])
                        flags = [*flags, 'KBUILD_EXTRA_SYMBOLS=' + ' '.join(map(str, paths))]
                    # Ordered Kbuild invocations share one source root. For
                    # example Jool's second and third builds read the first
                    # one's Module.symvers via KBUILD_EXTRA_SYMBOLS.
                    kbuild(*flags, *EXTERNAL_GOALS, module=module, subdir=subdir)
                    built = module / (subdir or '.')
                    if name in providers:
                        exported = built / 'Module.symvers'
                        if exported.is_symlink() or not exported.stat().st_size:
                            raise ValueError(f'Missing module exports for {name}')
                        saved = stage / 'symbols' / name / (subdir or '.') / 'Module.symvers'
                        saved.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(exported, saved)
                        symbols.setdefault(name, []).append(saved)
                    order = (built / 'modules.order').read_text().splitlines()
                    declared = expected + tests
                    if sorted(order) != sorted(f'{filename}.o' for filename in declared):
                        raise ValueError(f'Unexpected Kbuild outputs for {name}: {order}')
                    if set(outputs).intersection(expected):
                        raise ValueError(f'Duplicate external output from {name}')
                    outputs.extend(expected)
                    # Some upstream builds include self-test modules that the
                    # package does not ship. Validate all built files, then copy
                    # only the enumerated production outputs into the group.
                    destination = stage / 'external' / name if tests else stage / 'installed'
                    kbuild(*flags, f'INSTALL_MOD_PATH={destination}', *install[1:],
                           'INSTALL_MOD_DIR=extra', 'modules_install', module=module, subdir=subdir)
                    if tests:
                        relative = Path('lib/modules') / release / 'extra'
                        tree = destination / relative
                        if {p.relative_to(tree).as_posix() for p in tree.rglob('*.ko')} != {
                                filename + '.ko' for filename in declared}:
                            raise ValueError(f'Unexpected installed outputs for {name}')
                        for filename in expected:
                            target = stage / 'installed' / relative / (filename + '.ko')
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(tree / (filename + '.ko'), target, follow_symlinks=False)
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
            pack(args, stage, output, release, version, outputs, grub_assets)
            output.rename(folder / release)
