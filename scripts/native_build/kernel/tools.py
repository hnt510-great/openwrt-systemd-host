"""Prepare and record the signed Kbuild tools and host programs."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from native_build.apk import verify_signed_apk_files
from native_build.bootstrap.pipeline import write_compiler_inputs
from native_build.compat import checkout_lock, clean_make_env
from native_build.hashing import sha256_file
from native_build.host import tools as host
from native_build.filesystem import write_text_atomic
from native_build.kernel.process import phase_parallelism, run_logged
from native_build.m2.toolchain import M2_MANIFEST_NAME
from native_build.paths import native_host_root
from native_build.root.metadata import compute_idir_dev_hash
from native_build.root.overlay import overlay_install_unified, write_overlay_tool_inputs
from native_build.root.repository.imports import lookup_packageinfo_sources
from native_build.root.workspace import prepare_workspace


def requested_tools(config):
    flags = set(config.read_text().splitlines())
    modern = 'CONFIG_NATIVE_AMD64_KERNEL=y' in flags
    tools = ['rsync', 'cpio', 'kmod', 'elfutils-dev']
    if modern or 'CONFIG_KERNEL_DEBUG_INFO_BTF=y' in flags:
        tools.append('pahole')
    if modern:
        tools.append('libopenssl-dev')
    return tools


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


def package_input(paths, public, name, record):
    """Hash only the payload of the exact signed APK selected for the sandbox."""
    filename = record['filename']
    if Path(filename).name != filename or filename != f"{name}-{record['version']}.apk":
        raise ValueError(f'Unexpected Kbuild APK filename: {filename}')
    # A lower-root tool can differ from the current repository build. Never
    # substitute a same-name APK or a possibly stale staging .dev-hash for it.
    with tempfile.TemporaryDirectory(prefix='kbuild-tool-') as tmp:
        package = Path(tmp) / filename
        for directory in (paths.repo, public / 'active/current/native'):
            source = directory / filename
            if source.is_symlink() or not source.is_file():
                continue
            shutil.copyfile(source, package)
            if sha256_file(package) != record['sha256']:
                continue
            verify_signed_apk_files(paths.apk, paths.keys, [package])
            payload = Path(tmp) / 'payload'
            payload.mkdir()
            subprocess.run([paths.apk, 'extract', '--keys-dir', paths.keys, '--destination', payload, package],
                           check=True, stdout=subprocess.DEVNULL)
            return {'payload_sha256': compute_idir_dev_hash(payload).strip()}
    # No exact archive for this installed or historical package. Its full
    # identity is still a conservative input, never proof of equivalence.
    return record


def kernel_host_inputs(host_root):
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


def tool_config_text(config, tools):
    original = config.read_text().splitlines()
    # The tool batch precedes, and cannot depend on, a signed kernel group.
    original = [line for line in original if not line.startswith('CONFIG_NATIVE_AMD64_')]
    tool_keys = {f'CONFIG_PACKAGE_{name}' for name in tools}
    lines = [line for line in original if line.split('=', 1)[0] not in tool_keys
             and line.removeprefix('# ').removesuffix(' is not set') not in tool_keys]
    return '\n'.join(lines + [key + '=y' for key in sorted(tool_keys)]) + '\n'


def prepare_kernel_tools(repo, config, packageinfo, work, m2, root, manifest, apk_repo, jobs):
    host_inputs = kernel_host_inputs(native_host_root(repo))
    tools = requested_tools(config)
    tmp = work / 'tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(packageinfo, tmp / '.packageinfo')
    prepare_workspace(repo, m2, root, manifest, apk_repo, work)
    write_compiler_inputs(work, m2)
    batch = tmp / 'kernel-tools.config'
    write_text_atomic(batch, tool_config_text(config, tools))
    metadata = str(repo / 'scripts/package-metadata.pl')
    for filename, options in (
        ('.packagedeps', ['--selective', '--config', str(batch), '--root-manifest', str(manifest),
                          '--m2-manifest', str(m2 / M2_MANIFEST_NAME),
                          '--repo-metadata', str(work / '.repo-metadata.json'), 'mk']),
        ('.packageauxvars', ['pkgaux']),
    ):
        result = subprocess.check_output([metadata, *options, str(packageinfo)], cwd=repo, text=True)
        write_text_atomic(tmp / filename, result)
    sources = lookup_packageinfo_sources(packageinfo)
    targets = sorted({sources[name].split(':')[0] + '/compile' for name in tools})
    env = clean_make_env()
    env.update(OPENWRT_BUILD='1', NATIVE_BUILD='1', NATIVE_KERNEL_TOOLS='1')
    run_logged(['make', '-r', *phase_parallelism(env, jobs), f'NATIVE_CONFIG={batch}', f'NATIVE_WORK_DIR={work}',
                f'NATIVE_ROOT_DIR={root}', f'NATIVE_ROOT_MANIFEST={manifest}', f'NATIVE_M2_DIR={m2}',
                f'NATIVE_JOBS={jobs}', f'NATIVE_REPO_DIR={apk_repo}', *targets], repo, work / 'tools.log', env)
    inputs = work / 'tool-inputs.json'
    lock = apk_repo / '.repo-index.flock'
    write_overlay_tool_inputs(repo, root, apk_repo, lock, inputs, tools)
    overlay_install_unified(repo, root, manifest, work, apk_repo,
                            work / 'staging_dir/pkginfo', lock, [], tools, tool_inputs=inputs)
    record = kbuild_tool_record(work, manifest, tools)
    fd = checkout_lock.inherited_lock_matches(checkout_lock.checkout_lock_path(repo))
    command = [sys.executable, str(repo / 'scripts/native-run.py'), '--repo', str(repo),
               '--root-dir', str(root), '--root-manifest', str(manifest), '--config', str(config),
               '--overlay-upper', str(work / 'overlay/upper'), '--', 'sh', '-ec',
               'gcc --version && gcc -dumpmachine']
    identity = subprocess.check_output(command, text=True, pass_fds=(fd,) if fd is not None else ()).splitlines()
    record.update(compiler=identity[0], target=identity[-1])
    record['host'] = host_inputs
    write_text_atomic(work / 'kbuild-inputs.json', json.dumps(record, sort_keys=True) + '\n')
    return record
