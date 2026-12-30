"""Compose the common amd64 configuration and build Linux and external modules."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from native_build.compat import checkout_lock
from native_build.kernel import external as drivers, kbuild as commands, packaging
from native_build.kernel.decision import manifest_series, release_series
from native_build.kernel.packaging import ROOT, bundle
from native_build.kernel.profile import WIRELESS_DRIVERS
from native_build.root.overlay import overlay_install_unified, write_overlay_tool_inputs


CONFIG = ROOT / 'configs/kernel'
BUILTINS = ('MODULES X86_64 VIRTIO_BLK VIRTIO_NET VIRTIO_PCI SATA_AHCI BLK_DEV_NVME '
            'EXT4_FS F2FS_FS SQUASHFS SQUASHFS_LZ4 OVERLAY_FS SERIAL_8250 CGROUPS '
            'SECCOMP_FILTER BPF_SYSCALL KVM_INTEL KVM_AMD KVM_HYPERV BLK_DEV_INITRD').split()


def config_paths(directory, external=None, profile=None):
    optional = [directory / item['fragment'] for item in (external or {}).values()
                if isinstance(item, dict) and 'fragment' in item]
    local = set(external or {})
    if local.intersection({'gpio-button-hotplug', 'gpio-nct5104d'}):
        optional.append(directory / 'optional/gpio.config')
    for driver in sorted(local.intersection({'gpio-button-hotplug', 'gpio-nct5104d', 'ubootenv-nvram'})):
        optional.append(directory / f'optional/{driver}.config')
    if profile is not None:
        enabled = {line.split('=', 1)[0] for line in profile.read_text().splitlines()
                   if line.startswith('CONFIG_') and line.endswith(('=y', '=m'))}
        if 'CONFIG_PACKAGE_beep' in enabled:
            optional.append(directory / 'optional/pcspkr.config')
        if enabled.intersection({'CONFIG_OPENSSL_ENGINE_BUILTIN_AFALG', 'CONFIG_PACKAGE_libopenssl-afalg',
                                 'CONFIG_WOLFSSL_HAS_AFALG', 'CONFIG_PACKAGE_cryptsetup',
                                 'CONFIG_PACKAGE_kafs-client'}):
            optional.append(directory / 'optional/af-alg.config')
        if 'CONFIG_NATIVE_AMD64_NTFS' in enabled:
            optional.append(directory / 'optional/ntfs.config')
        wireless = {name for name in WIRELESS_DRIVERS if f'CONFIG_NATIVE_AMD64_{name}' in enabled}
        if 'CONFIG_PACKAGE_mt76-test' in enabled:
            optional.append(directory / 'optional/mt76-test.config')
            wireless.update(('MT7615E', 'MT7663U', 'MT7663S', 'MT7915E', 'MT7921E',
                             'MT7921U', 'MT7921S', 'MT7925E', 'MT7925U'))
        optional.extend(directory / f'optional/{name.lower()}.config' for name in sorted(wireless))
        if 'CONFIG_SELINUX' in enabled or 'CONFIG_KERNEL_SECURITY_SELINUX' in enabled:
            optional.append(directory / 'optional/selinux.config')
    return [directory / 'amd64.config', *sorted((directory / 'fragments').glob('*.config')), *optional]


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


def linux_version(linux):
    makefile = (linux / 'Makefile').read_text()
    return '.'.join(re.search(rf'^{key}\s*=\s*(\d+)\s*$', makefile, re.M)[1]
                    for key in ('VERSION', 'PATCHLEVEL', 'SUBLEVEL'))


def build(args, folder, state, grub_assets):
    linux = args.linux
    if args.action == 'check' and not (linux / '.config').exists():
        raise ValueError('Run make native-kernel-config first')
    version = linux_version(linux)
    release = commands.RELEASE.format(version=version, sequence=args.sequence)
    if args.action == 'build' and release_series(release) != args.series:
        raise ValueError('Prepared Linux series differs from the kernel plan')

    def kbuild(*goals, module=None, subdir=None):
        cmd = [sys.executable, ROOT / 'scripts/native-kbuild.py', '--repo', ROOT, '--linux', linux,
               '--root', args.root, '--manifest', args.manifest, '--jobs', str(args.jobs),
               '--overlay', state / 'overlay/upper', '--config', args.config]
        if module:
            cmd += ['--module', module]
        source = module / subdir if subdir else module
        cmd += ['--', *commands.amd64_args(args.config, release, linux, source)]
        fd = checkout_lock.inherited_lock_matches(checkout_lock.checkout_lock_path(ROOT))
        subprocess.run([*cmd, *goals], check=True, pass_fds=(fd,) if fd is not None else ())
    external = drivers.select(CONFIG / 'external-modules.json', args.config)
    base, *fragments = config_paths(CONFIG, external, args.config)
    fixed = compose(fragments)
    config = linux / '.config'
    if args.action == 'savedefconfig':
        check_config(config, fixed)
        kbuild('savedefconfig')
        lines = compose([linux / 'defconfig'])
        base.write_text(''.join(v + '\n' for k, v in lines.items() if k not in fixed))
        return
    if args.action != 'check':
        config.write_text('\n'.join(compose([base, *fragments]).values()) + '\n')
        kbuild(*commands.CONFIG_GOALS)
    if args.action == 'menuconfig':
        kbuild('menuconfig')
    check_config(config, fixed)
    if args.action != 'build':
        print(config, bundle.digest(config))
        return
    if (folder / release).exists():
        raise ValueError(f'Development group {release} exists. Select a new NATIVE_AMD64_SEQUENCE.')
    if not getattr(args, 'external_stage', None) and any(isinstance(value, dict) for value in external.values()):
        raise ValueError('Use native-kernel for a signed group with external package sources')
    kbuild(*commands.BUILD_GOALS)
    if (linux / 'include/config/kernel.release').read_text().strip() != release:
        raise ValueError('Unexpected kernel release')
    apk_version = commands.APK_VERSION.format(version=version, sequence=args.sequence)
    packaging.install(args, folder, release, apk_version, external, grub_assets, kbuild)
    return folder / release


def develop(args):
    if not 1 <= args.sequence <= 999999 or args.jobs < 1:
        raise ValueError('Expected a sequence in 1..999999 and positive parallelism')
    folder = args.work / 'm12'
    source, = (args.work / 'build_dir/linux-x86_64/kernel-phase').glob('linux-[0-9]*')
    if args.action == 'build':
        from native_build.kernel.history import check_allocation, default_public
        release = commands.RELEASE.format(version=linux_version(source), sequence=args.sequence)
        args.series = release_series(release)
        check_allocation(default_public(ROOT), args.work, folder / 'kernel-manifest.json',
                         args.sequence, {}, series=args.series)
    folder.mkdir(parents=True, exist_ok=True)
    tools = ['rsync', 'cpio', 'kmod', 'elfutils-dev', 'libopenssl-dev', 'pahole']
    state = folder / 'tools'
    state.mkdir(exist_ok=True)
    lock = args.repo / '.repo-index.flock'
    inputs = state / 'inputs.json'
    write_overlay_tool_inputs(ROOT, args.root, args.repo, lock, inputs, tools)
    overlay_install_unified(ROOT, args.root, args.manifest, state, args.repo,
                            args.work / 'kernel-tools/staging_dir/pkginfo', lock, [], tools,
                            tool_inputs=inputs)
    linux = args.linux = folder / 'linux'
    stamps = {p.name for p in source.glob('.prepared_*') if not p.name.endswith('_check')}
    if not stamps or (linux.exists() and not all((linux / p).is_file() for p in stamps)):
        raise ValueError('Prepared source changed. Select a fresh M12 workspace before rebuilding.')
    if not linux.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            subprocess.run(['cp', '-a', '--reflink=auto', source, Path(temp) / 'linux'], check=True)
            (Path(temp) / 'linux').rename(linux)
    grub_assets = None
    if args.action == 'build':
        from native_build.kernel.verification import verify_assets
        grub_assets = verify_assets(ROOT, args.config.parent / 'kernel-manifest.json',
                                    args.host / 'keys/public-key.pem', args.host / 'staging_dir/host/bin/apk')
        if manifest_series(grub_assets) == args.series and grub_assets['sequence'] == args.sequence:
            raise ValueError('A development group must use a fresh kernel sequence')
    return build(args, folder, state, grub_assets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['config', 'check', 'menuconfig', 'savedefconfig', 'build'])
    for option in ('root', 'manifest', 'work', 'host', 'config', 'repo'):
        parser.add_argument('--' + option, type=Path, required=True)
    parser.add_argument('--sequence', type=int, required=True)
    parser.add_argument('--jobs', type=int, default=16)
    develop(parser.parse_args())
