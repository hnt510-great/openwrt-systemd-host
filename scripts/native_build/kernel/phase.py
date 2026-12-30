"""Normalize kernel selections and execute the isolated Make phases."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from native_build.filesystem import write_text_atomic
from native_build.kernel import amd64, external, profile
from native_build.kernel.cache import (
    check_ownership, prepared_timestamp, rotate_batch, rotate_support, stage_verified_grub,
)
from native_build.kernel.inputs import manifest_inputs
from native_build.kernel.legacy import build_kernel_config_text
from native_build.kernel.process import clean_host_env, phase_parallelism, run_logged
from native_build.kernel.profile import amd64_enabled, select_packages
from native_build.kernel.support import check_grub_modules
from native_build.kernel.tools import kernel_host_inputs
from native_build.paths import native_host_root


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
        if amd64_enabled(effective):
            normalized.write_text(profile.project(normalized.read_text(), {}))
            mapping = repo / 'configs/kernel/external-modules.json'
            if (external.select(mapping, effective) != external.select(mapping, normalized)
                    or amd64.config_paths(mapping.parent, profile=effective)
                    != amd64.config_paths(mapping.parent, profile=normalized)):
                raise RuntimeError('Kernel phase external driver selection changed')
        wanted = select_packages(repo, effective, packageinfo)
        selected = select_packages(repo, normalized, packageinfo)
        if selected != wanted:
            changed = sorted(k for k in selected.keys() | wanted.keys() if selected.get(k) != wanted.get(k))
            raise RuntimeError(f'Kernel phase selection changed: {changed}')
        if not output.exists() or output.read_bytes() != normalized.read_bytes():
            os.replace(normalized, output)
    return wanted


def build_unified(repo, directory, effective, packageinfo, tools, common, jobs, inputs, *,
                  collect, reuse_linux=False, previous_manifest=None, verified_grub=None, external_stage=None):
    work = packageinfo.parent.parent
    modern = amd64_enabled(effective)
    phase = directory / 'cache'
    config = directory / 'config'
    selected = normalize_phase(repo, effective, packageinfo, config)
    recipes = sorted({entry['source_path'] for entry in selected.values()})
    registry = directory / 'objects.json'
    # base-files and grub-none use the board directory even in userspace.
    # Never claim or prune that shared parent as part of a kernel batch.
    linux = work / 'build_dir/linux-x86_64' / ('amd64-phase' if modern else 'kernel-phase')
    ownership = {'work': str(work), 'linux': str(linux), 'cache': str(phase)}
    prior = json.loads(registry.read_text()) if registry.is_file() else {}
    check_ownership(prior, ownership)
    ownership['batch'] = next(v for v in common if v.startswith('KBUILD_INPUT_KEY='))
    if modern:
        # Keep the support package objects outside KERNEL_BUILD_DIR. Linux
        # preparation may remove that directory on a new input key.
        ownership['linux_batch'] = ownership['batch']
        ownership['support'] = manifest_inputs(inputs)['support_inputs_sha256']
        rotate_support(phase, prior, ownership['support'], previous_manifest)
    else:
        rotate_batch(directory, phase, linux, prior, ownership, inputs)
    write_text_atomic(registry, json.dumps(ownership))
    tmp = phase / 'tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    write_text_atomic(phase / 'inputs.json', json.dumps(inputs, sort_keys=True))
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
    write_text_atomic(deps_path, deps)
    host = native_host_root(repo) / 'staging_dir/host'
    staging = phase / 'staging_dir/target-x86_64'
    output = phase / 'bin/systemd'
    objects = (phase if modern else linux) / 'objects'
    for path in [objects, staging / 'stamp', staging / 'pkginfo', staging / 'image',
                 staging / 'usr/include', staging / 'usr/lib', output / 'targets/x86/64/packages']:
        path.mkdir(parents=True, exist_ok=True)
    env = clean_host_env()
    env.update(OPENWRT_BUILD='1', NATIVE_KERNEL_CHECKOUT=str(repo), TOPDIR=str(repo),
               PATH=f'{host}/bin:/usr/bin:/bin', TMPDIR=str(tmp))
    if ownership['linux_batch'] != ownership['batch']:
        timestamp = prepared_timestamp(linux)
        if timestamp:
            env.setdefault('KBUILD_BUILD_TIMESTAMP', timestamp)
    options = ['NATIVE_BUILD=1', 'NATIVE_KERNEL_PHASE=1',
               'NATIVE_KERNEL_RECIPES=' + ' '.join(recipes), f'NATIVE_CONFIG={config}',
               f'NATIVE_WORK_DIR={work}', f'PACKAGE_DEPS_FILE={deps_path}', f'TMP_DIR={tmp}',
               f'BUILD_DIR={objects}', f'KERNEL_BUILD_DIR={linux}', f'STAGING_DIR={staging}',
               f'STAGING_DIR_HOST={host}', f'STAGING_DIR_HOSTPKG={phase}/hostpkg',
               f'OUTPUT_DIR={output}', f'BIN_DIR={output}/targets/x86/64',
               f'PACKAGE_DIR_ALL={phase}/packages', 'TOOLCHAIN_DIR=', 'TARGET_CROSS=',
               'CONFIG_AUTOREMOVE=', 'CONFIG_CCACHE=', *common]
    def run(log, *goals, flags=options):
        run_logged(['make', '-r', *phase_parallelism(env, jobs), *goals, *flags], repo, directory / 'logs' / log, env)
    if modern:
        if not all(r == 'boot/grub2' or r.startswith('firmware/') for r in recipes):
            raise RuntimeError(f'Unexpected amd64 support recipes: {recipes}')
        if not reuse_linux:
            run('04-target-linux.log', 'target/linux/prepare')
            external.prepare(repo, external_stage, inputs['linux'].get('external_recipes', {}), run, options)
        options.append(f'KERNEL_BUILD_DIR={phase}/boot')
        if len(recipes) > 1:
            run('05-firmware.log', *(f'package/{r}/compile' for r in recipes if r != 'boot/grub2'))
    else:
        run('04-target-linux.log', 'target/linux/compile',
            flags=[ownership['linux_batch'] if arg == ownership['batch'] else arg for arg in options])
        run('05-kmods-and-firmware.log', *(f'package/{r}/compile' for r in recipes if r != 'boot/grub2'))
        run('06-kernel-bundle.log', 'package/kernel-bundle')
    if verified_grub is not None:
        stage_verified_grub(verified_grub, staging / 'image', output / 'targets/x86/64/packages')
        print('Firmware-only refresh: reused verified GRUB images and APKs', flush=True)
    else:
        for variant in ('pc', 'efi'):
            run(f'07-grub2-{variant}.log', 'package/boot/grub2/compile', f'BUILD_VARIANT={variant}')
            if modern:
                check_grub_modules(phase / 'boot' / f'grub-{variant}')
    if (kernel_host_inputs(native_host_root(repo)) != tools['host']
            or inputs != collect(config, selected, tools, inputs)):
        raise RuntimeError('Kernel inputs changed during build')
    return phase, linux
