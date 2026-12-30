"""Prepare the initial native build root and replace an outdated M2 toolchain."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from native_build.bootstrap.gcc import Bootstrap
from native_build.host import tools as host
from native_build.m2 import toolchain as m2
from native_build.m2.decision import decide, explain

from native_build import hashing
from native_build.apk import (
    adbdump_json, apk_header_paths, verify_apk_files_signed, verify_signed_apk_repo,
)
from native_build.compat import checkout_lock, clean_make_env, load_script, native_seed, run_m2_logged
from native_build.filesystem import link_or_copy, rm_tree, write_text_atomic
from native_build.inputs import digest
from native_build.paths import WAVE1_MANIFEST_NAME, find_host_apk, native_host_root
from native_build.root import toolchain_packages
from native_build.root.assembly import assemble_native_root
from native_build.root.bootstrap.initial import assemble_bootstrap_root
from native_build.root.bootstrap.wave1 import assemble_wave1_root
from native_build.root.metadata import seed_m2_baseline, seed_wave1_baseline
from native_build.root.policy import (
    CORE_ROOT_PACKAGES, M1_SCAFFOLD_EXACT, WAVE1_ROOT_PACKAGES, WAVE2_ROOT_PACKAGES,
)
from native_build.root.repository.imports import (
    import_m2_to_repo, import_track_apks, lookup_packageinfo_sources,
)
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME, read_producers_ledger
from native_build.root.verification import verify_native_root

SCRIPTS = Path(__file__).resolve().parents[2]
UAPI_SPEC = m2.m2_2_specs()[0]
UAPI_PACKAGE, = UAPI_SPEC.select_packages


def checked(cmd, cwd, *, env=None, capture=False):
    return subprocess.run(cmd, cwd=cwd, env=env, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None, close_fds=False).stdout


@contextmanager
def candidate_directory(parent):
    path = Path(tempfile.mkdtemp(dir=parent, prefix='.native-bootstrap.'))
    try:
        yield path
    except BaseException:
        print(f'Candidate logs and intermediate outputs retained at {path}', file=sys.stderr)
        raise
    else:
        rm_tree(path)


def build_m1(repo, config, candidate, host_dir, packageinfo, jobs):
    output = candidate / 'm1'
    builder = Bootstrap(repo, config, output, jobs)
    for step in ('headers', 'binutils', 'glibc', 'compiler', 'runtime', 'compression', 'probe'):
        getattr(builder, step)()
    builder.scaffold(packageinfo, host_dir)
    builder.stage1_driver()
    builder.seal(host_dir)
    return output


def package_entries(repo_dir, track):
    return [(name, repo_dir / record['filename'], record.get('source', ''))
            for name, record in read_producers_ledger(repo_dir).items()
            if record.get('track') == track]


def import_packages(repo, destination, track, entries, keys, **kwargs):
    if entries:
        import_track_apks(repo, destination, destination / '.repo-index.flock',
                          track, entries, keys / 'private-key.pem', keys / 'public-key.pem',
                          **kwargs)


def uapi_digest(m2_dir):
    manifest = json.loads((m2_dir / m2.M2_MANIFEST_NAME).read_text())
    return next(sha for filename, sha in manifest['apks'].items()
                if filename.startswith(f'{UAPI_PACKAGE}-'))


def transfer_uapi(repo, repo_dir, m2_dir, keys):
    current = read_producers_ledger(repo_dir).get(UAPI_PACKAGE)
    if current is not None and current.get('track') == 'm2':
        import_packages(
            repo, repo_dir, 'userspace',
            [(UAPI_PACKAGE, repo_dir / current['filename'], UAPI_SPEC.target)],
            keys, previous_uapi_sha256=uapi_digest(m2_dir),
        )


def build_uapi(repo, config, work, repo_dir, m2_dir, root_dir, manifest, keys):
    transfer_uapi(repo, repo_dir, m2_dir, keys)
    verbose = bool(os.environ.get('OPENWRT_VERBOSE'))
    command = ['make', '-r', '--no-print-directory']
    if not verbose:
        command.append('-s')
    command += [
        '-C', str(repo / UAPI_SPEC.target),
        f'TOPDIR={repo}', f'BUILD_SUBDIR={UAPI_SPEC.target}',
        'NATIVE_BUILD=1', f'NATIVE_SELECT_PACKAGES={UAPI_PACKAGE}',
        f'DOTCONFIG={config}', f'NATIVE_WORK_DIR={work}', f'NATIVE_REPO_DIR={repo_dir}',
        f'NATIVE_ROOT_DIR={root_dir}', f'NATIVE_ROOT_MANIFEST={manifest}',
        f'NATIVE_M2_DIR={m2_dir}', 'compile',
    ]
    env = clean_make_env()
    env['NATIVE_M2_DIR'] = str(m2_dir)
    try:
        output = checked(command, repo, env=env, capture=not verbose)
    except subprocess.CalledProcessError as error:
        if error.stdout:
            sys.stderr.write(error.stdout)
        raise
    if output:
        log = work / 'tmp' / f'{UAPI_PACKAGE}.log'
        write_text_atomic(log, output)
        print(f'Prepared Linux UAPI headers (log: {log})', flush=True)


def bootstrap_tool_repo(repo, scratch, seed_dir, m2_dir):
    """Keep partially restored M3 tools out of the temporary M1 scaffold."""
    source = scratch / 'repo'
    names = (*m2.M2_ROOT_APKS, *toolchain_packages.SUPPORT)
    if set(read_producers_ledger(source)) == set(names):
        return source
    # A restore may already have imported bash or other Wave 1 packages
    # before discovering an incomplete tool closure or a failed smoke test.
    target = scratch / 'bootstrap-repo'
    paths = m2.select_stage_apks(m2_dir / 'repo', m2.M2_ROOT_APKS, exact=True)
    paths += m2.select_stage_apks(source, toolchain_packages.SUPPORT)
    m2.assemble_and_index_repo(repo, seed_dir, target, paths, scratch / 'logs/m3-bootstrap-repo.log')
    return target


def tool_batch_config(configuration, sources):
    """Retain recipe features but leave package selection to the M3 tool graph."""
    package_keys = {f'CONFIG_PACKAGE_{name}' for name in sources}
    lines = []
    for line in configuration.read_text().splitlines():
        key = line.removeprefix('# ').removesuffix(' is not set').partition('=')[0]
        # PACKAGE_* also names recipe options, e.g. PACKAGE_TAR_POSIX_ACL.
        # Only binary packages in .packageinfo are roots of the selective graph.
        if key in package_keys or key.startswith('CONFIG_NATIVE_AMD64_'):
            continue
        lines.append(line)
    return '\n'.join(lines) + '\n'


def build_core_tools(repo, configuration, packageinfo, scratch, seed_dir, m2_dir, jobs):
    """Build both tool waves from their declared package dependencies."""
    tool_work = scratch / 'tools-work'
    tmp = tool_work / 'tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(packageinfo, tmp / '.packageinfo')
    sources = lookup_packageinfo_sources(packageinfo)
    host_apk = find_host_apk(repo)
    wave1 = set(WAVE1_ROOT_PACKAGES)
    wave2 = set(WAVE2_ROOT_PACKAGES)
    recipes = {}
    outputs = set()
    for name in wave1 | wave2:
        base = name
        if name not in sources:
            # OpenWrt appends the ABI suffix to binary APK names.
            base = max((key for key in sources if name.startswith(key)
                        and re.fullmatch(r'-?\d+(?:\.\d+)*', name[len(key):])), key=len, default='')
        if not base:
            raise RuntimeError(f'No source recipe for native build tool {name}')
        recipes[name] = sources[base].split(':', 1)[0]
        outputs.add(base)

    # Wave 1 producers must also emit the development APKs consumed in
    # Wave 2. Resolve both sets of roots together and build just the targets
    # for each batch. Unrelated siblings (e.g. hardware engines) stay out.
    cfg = scratch / 'm3-tools.config'
    cfg.write_text(tool_batch_config(configuration, sources))

    env = clean_make_env()
    env.update(OPENWRT_BUILD='1', NATIVE_M2_DIR=str(m2_dir), NATIVE_BUILD='1',
               NATIVE_HOST_ROOT=str(native_host_root(repo)))
    tools_repo = scratch / 'tool-apks'
    perl_repo = scratch / 'perl-apks'
    bootstrap_repo = bootstrap_tool_repo(repo, scratch, seed_dir, m2_dir)
    env['NATIVE_BOOTSTRAP_APK_DIR'] = str(bootstrap_repo)
    assemble_bootstrap_root(repo, m2_dir, seed_dir, scratch, bootstrap_repo=bootstrap_repo)

    def make_batch(stage, recipe_names, repo_dir, label, flags=(), *, available=WAVE1_MANIFEST_NAME,
                   tool_repo=None):
        selected_recipes = set(recipe_names)
        if tool_repo is not None:
            # Recursive Make also visits dependencies outside this batch. Only
            # the explicit targets may install the temporary tool.
            flags = [*flags, f'NATIVE_BOOTSTRAP_TOOL_REPO={tool_repo}',
                     'NATIVE_BOOTSTRAP_TOOL_TARGETS=' + ' '.join(sorted(selected_recipes))]
        graph = ['perl', str(SCRIPTS / 'package-metadata.pl'), '--selective', '--config', str(cfg),
                 '--extra-packages', ' '.join(sorted(outputs)),
                 '--m2-manifest', str(m2_dir / m2.M2_MANIFEST_NAME)]
        if stage == 'm3-wave1':
            graph += ['--root-manifest', str(scratch / available)]
        metadata = checked(graph + ['mk', str(packageinfo)], repo, capture=True)
        (tmp / '.packagedeps').write_text(metadata)
        aux = checked(['perl', str(SCRIPTS / 'package-metadata.pl'), 'pkgaux', str(packageinfo)],
                      repo, capture=True)
        (tmp / '.packageauxvars').write_text(aux)
        cmd = ['make', '-r', f'-j{jobs}', f'NATIVE_CONFIG={cfg}', f'NATIVE_WORK_DIR={tool_work}',
               f'NATIVE_REPO_DIR={repo_dir}', f'NATIVE_BOOTSTRAP_STAGE={stage}',
               f'NATIVE_BOOTSTRAP_SEED={scratch}', f'NATIVE_M2_DIR={m2_dir}',
               f'NATIVE_JOBS={jobs}', *flags,
               *(name + '/compile' for name in sorted(selected_recipes))]
        run_m2_logged(cmd, repo, scratch / 'logs' / f'{label}.log', repo=repo, env=env)

    # Populate the OpenWrt ELF provider metadata for the M2 libraries.
    seed_m2_baseline(repo, m2_dir, tool_work, bootstrap_repo=bootstrap_repo)
    first = {recipes[name] for name in wave1}
    second = {recipes[name] for name in wave2}
    uapi_dir = UAPI_SPEC.target.removeprefix('package/')
    satisfied = [f'NATIVE_BOOTSTRAP_SATISFIED={uapi_dir}']
    make_batch('m3-wave1-bootstrap', first, tools_repo, 'm3-wave1', satisfied)
    assemble_wave1_root(repo, m2_dir, tools_repo, scratch, bootstrap_repo=bootstrap_repo)

    # Compile the temporary Perl separately so none of its stamps or APKs can
    # masquerade as the final Perl, even when resuming an interrupted build.
    perl_cmd = ['make', '-r', '-C', str(repo / recipes['perl']),
                f'TOPDIR={repo}', f'BUILD_SUBDIR={recipes["perl"]}',
                f'DOTCONFIG={configuration}', f'NATIVE_WORK_DIR={scratch / "perl-work"}',
                f'NATIVE_REPO_DIR={perl_repo}', 'NATIVE_BOOTSTRAP_PERL=1',
                'NATIVE_SELECT_PACKAGES=perl', 'NATIVE_BOOTSTRAP_STAGE=m3-wave1',
                f'NATIVE_BOOTSTRAP_SEED={scratch}', f'NATIVE_JOBS={jobs}', 'compile']
    seed_m2_baseline(repo, m2_dir, scratch / 'perl-work', bootstrap_repo=bootstrap_repo)
    seed_wave1_baseline(repo, scratch, scratch / 'perl-work')
    run_m2_logged(perl_cmd, repo, scratch / 'logs/m3-temporary-perl.log', repo=repo, env=env)
    perl_info = json.loads((scratch / WAVE1_MANIFEST_NAME).read_text())
    perl_file, = m2.select_stage_apks(perl_repo, ('perl',))
    verify_apk_files_signed(host_apk, m2_dir / m2.M2_ROOT_NAME / 'etc/apk/keys/public-key.pem', [perl_file])
    info = adbdump_json(host_apk, perl_file)['info']
    perl_info['overlay_tools'] = {'perl': {'version': info['version'], 'filename': perl_file.name,
                                           'sha256': hashing.sha256_file(perl_file)}}
    (scratch / 'tools-available.json').write_text(json.dumps(perl_info))
    # Only libcrypt-compat can see temporary Perl. Keep the dependency on
    # final Perl for OpenSSL and all other consumers in the second graph.
    crypt = recipes['libcrypt-compat']
    satisfied_dirs = {uapi_dir} | {name.removeprefix('package/') for name in first}
    make_batch('m3-wave1', {crypt}, tools_repo, 'm3-libcrypt',
               ['NATIVE_BOOTSTRAP_SATISFIED=' + ' '.join(sorted(satisfied_dirs))],
               available='tools-available.json', tool_repo=perl_repo)
    satisfied_dirs.add(crypt.removeprefix('package/'))
    make_batch('m3-wave1', second - {crypt}, tools_repo, 'm3-wave2',
               ['NATIVE_BOOTSTRAP_SATISFIED=' + ' '.join(sorted(satisfied_dirs))])
    verify_signed_apk_repo(host_apk, tools_repo, m2_dir / m2.M2_ROOT_NAME / 'etc/apk/keys')
    return tools_repo


def copy_core_tools(repo, source, destination, keys, extras):
    if not (source / PRODUCERS_LEDGER_NAME).is_file():
        return False
    with (source / '.repo-index.flock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        return import_core_tools(repo, source, destination, keys, extras)


def import_core_tools(repo, source, destination, keys, extras):
    ledger = read_producers_ledger(source)
    required = set(CORE_ROOT_PACKAGES) | set(extras)
    origins = {ledger[name]['source'].split(':', 1)[0] for name in (*WAVE1_ROOT_PACKAGES, *WAVE2_ROOT_PACKAGES)
               if name in ledger and ledger[name].get('source')}
    siblings = {name for name, entry in ledger.items()
                if entry.get('source', '').split(':', 1)[0] in origins}
    available = set(read_producers_ledger(destination))
    for track, selection in (('userspace', required | siblings), ('kernel', set(extras))):
        entries = [(name, source / ledger[name]['filename'], ledger[name].get('source', ''))
                   for name in sorted(selection - available) if name in ledger and ledger[name].get('track') == track]
        import_packages(repo, destination, track, entries, keys)
        available.update(name for name, _, _ in entries)
    return required <= available


def smoke_root(repo, selected_m2, candidate_root, manifest, config):
    env = clean_make_env()
    env['NATIVE_M2_DIR'] = str(selected_m2)
    checked([sys.executable, str(SCRIPTS / 'native-run.py'), '--repo', str(repo),
             '--root-dir', str(candidate_root), '--root-manifest', str(manifest),
             '--config', str(config), '--', '/usr/bin/bash', '-ec',
             'gcc -dumpmachine; ld --version; perl -e "use GDBM_File"; python3 -c "import ssl"; zstd --version'],
            repo, env=env)


def activate(repo, repo_dir, root_dir, manifest, m2_dir, candidate, keys, published_m2, work):
    """Commit the changed batch under the caller's checkout lock, with scoped undo."""
    staging_repo = candidate / 'repo'
    m2_entries = package_entries(staging_repo, 'm2')
    user_entries = package_entries(staging_repo, 'userspace')
    selected = {name for name, _, _ in m2_entries + user_entries}
    names = {path.name for _, path, _ in m2_entries + user_entries}
    names.update(('packages.adb', '.repo-index.manifest', PRODUCERS_LEDGER_NAME))
    repo_dir.mkdir(parents=True, exist_ok=True)
    root_dir.parent.mkdir(parents=True, exist_ok=True)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    m2_dir.parent.mkdir(parents=True, exist_ok=True)
    lock = repo_dir / '.repo-index.flock'
    with tempfile.TemporaryDirectory(dir=repo_dir, prefix='.m2-undo.') as saved, lock.open('a') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        ledger = read_producers_ledger(repo_dir)
        names.update(ledger[name]['filename'] for name in selected if name in ledger)
        # A replacement M2 relinquishes every formerly frozen extra. Keep
        # their bytes in the rollback set until userspace and both roots commit.
        if published_m2 is not None:
            names.update(item['filename'] for item in ledger.values() if item['track'] == 'm2')
        old_digest = None
        if ledger.get(UAPI_PACKAGE, {}).get('track') == 'm2':
            matches = sorted((m2_dir / 'repo').glob(f'{UAPI_PACKAGE}-*.apk'))
            if len(matches) != 1:
                raise RuntimeError('Cannot verify the previous M2 UAPI for producer handoff')
            verify_apk_files_signed(find_host_apk(repo), keys / 'public-key.pem', matches)
            old_digest = hashing.sha256_file(matches[0])
        backup_repo = Path(saved)
        for name in names:
            if (repo_dir / name).is_file():
                link_or_copy(repo_dir / name, backup_repo / name)
        moved = []
        try:
            import_packages(repo, repo_dir, 'm2', m2_entries, keys, held_lock=held,
                            prune_missing_for_track=published_m2 is not None)
            import_packages(repo, repo_dir, 'userspace', user_entries, keys,
                            previous_uapi_sha256=old_digest, held_lock=held)
            record_path = candidate / 'root.json'
            record = json.loads(record_path.read_text())
            record['root_dir'] = str(root_dir)
            record['repo_dir'] = str(repo_dir)
            record['repo_index_sha256'] = hashing.sha256_file(repo_dir / 'packages.adb')
            record_path.write_text(json.dumps(record, sort_keys=True, indent=2) + '\n')
            swaps = [(candidate / 'root', root_dir), (record_path, manifest)]
            if published_m2 is not None:
                swaps.append((published_m2, m2_dir))
            for index, (new, live) in enumerate(swaps):
                old = live.with_name(f'.{live.name}.prior-{os.getpid()}-{index}')
                had_old = live.exists()
                if had_old:
                    os.replace(live, old)
                moved.append((live, old, had_old))
                os.replace(new, live)
            # Commit last, inside the rollback scope. The workspace can be
            # on a different filesystem from the candidate.
            receipts = toolchain_packages.RECEIPTS
            write_text_atomic(work / receipts, (candidate / receipts).read_text())
        except BaseException:
            for live, old, had_old in reversed(moved):
                if live.exists():
                    rm_tree(live)
                if had_old:
                    os.replace(old, live)
            (repo_dir / 'packages.adb').unlink(missing_ok=True)
            for name in sorted(names, key=lambda name: name == 'packages.adb'):
                if (backup_repo / name).exists():
                    os.replace(backup_repo / name, repo_dir / name)
                else:
                    (repo_dir / name).unlink(missing_ok=True)
            raise
        for _, old, had_old in moved:
            if had_old:
                rm_tree(old)


def compiler_stamp(inputs: dict) -> str:
    # GCC loads the plugin binaries. Their private libtool descriptors are
    # packaging metadata, still covered by the full inventory and Kbuild.
    return digest({name: value for name, value in inputs.items()
                   if not re.fullmatch(r'usr/lib/gcc/[^/]+/[^/]+/plugin/[^/]+\.la', name)}) + '\n'


def write_compiler_inputs(work: Path, toolchain: Path, *, host_apk: Path | None = None) -> None:
    """Only real compiler/linker/libc changes invalidate non-noarch build stamps."""
    m2_root = toolchain / m2.M2_ROOT_NAME
    manifest = json.loads((toolchain / m2.M2_MANIFEST_NAME).read_text())
    output = work / 'tmp/.compiler-inputs'
    cache = output.with_suffix('.generation')
    stamp = output.with_suffix('.stamp')
    identity = manifest['root_tree_sha256']
    try:
        previous = json.loads(output.read_text())
    except (OSError, ValueError):
        previous = None
    old_value = compiler_stamp(previous) if isinstance(previous, dict) and previous else None
    gcc_tools = ('usr/bin/cpp', 'usr/bin/gcc-ar', 'usr/bin/gcc-nm', 'usr/bin/gcc-ranlib',
                 'usr/bin/gcov', 'usr/bin/gcov-tool', 'usr/bin/gcov-dump', 'usr/bin/lto-dump',
                 'usr/lib/bfd-plugins/liblto_plugin.so')
    if (old_value and all(name in previous for name in gcc_tools)
            and cache.is_file() and cache.read_text() == identity
            and stamp.is_file() and stamp.read_bytes() == old_value.encode()):
        return
    apk = host_apk or find_host_apk(SCRIPTS.parent)
    uapi = next(name for name in manifest['apks'] if name.startswith(f'{UAPI_PACKAGE}-'))
    uapi_files = set(apk_header_paths(apk, toolchain / 'repo' / uapi))
    inputs = {}

    def record(path: Path) -> None:
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(m2_root):
            raise RuntimeError(f'M2 compiler input resolves outside its root: {path}')
        inputs[path.relative_to(m2_root).as_posix()] = hashing.sha256_file(resolved)

    for name in ('usr/bin/gcc', 'usr/bin/g++', 'usr/bin/as', 'usr/bin/ld', 'usr/bin/ar',
                 'usr/bin/ranlib', 'usr/bin/nm', 'usr/bin/objcopy', 'usr/bin/strip',
                 'usr/lib/libc.so.6', 'usr/lib/libgcc_s.so.1', 'usr/lib/libstdc++.so.6'):
        record(m2_root / name)
    for name in gcc_tools:
        record(m2_root / name)
    for directory in ('usr/include', 'usr/lib/gcc', 'usr/libexec/gcc'):
        for path in (m2_root / directory).rglob('*'):
            relative = path.relative_to(m2_root).as_posix()
            if path.is_file() and relative not in uapi_files:
                record(path)
    for pattern in ('*.o', '*.a', '*.so'):
        for path in (m2_root / 'usr/lib').glob(pattern):
            if path.is_file():
                record(path)
    value = compiler_stamp(inputs)
    # Older workspaces configured packages against the inventory itself.
    # Carry its timestamp only after comparing the actual compiler inputs.
    migrate = not stamp.exists() and old_value == value
    changed = write_text_atomic(stamp, value)
    if migrate:
        old = output.stat()
        os.utime(stamp, ns=(old.st_atime_ns, old.st_mtime_ns))
    elif not changed and old_value != value:
        # A legacy checkout may have changed the compiler without updating
        # the separate stamp. Returning to the original compiler also matters.
        stamp.touch()
    write_text_atomic(output, json.dumps(inputs, sort_keys=True) + '\n')
    write_text_atomic(cache, identity)


def ensure(args):
    repo, config, work = args.repo, args.config, args.work_dir
    m2_dir, host_dir, repo_dir = args.m2_dir, args.host_dir, args.repo_dir
    root_dir, manifest = args.root_dir, args.root_manifest
    keys = host_dir / 'keys'
    os.environ['NATIVE_HOST_ROOT'] = str(host_dir)
    os.environ['NATIVE_M2_DIR'] = str(m2_dir)
    m2_dir.parent.mkdir(parents=True, exist_ok=True)
    inputs = m2.effective_build_inputs(repo, config)
    m2_manifest = m2_dir / m2.M2_MANIFEST_NAME
    decision = decide(m2_manifest, inputs, lambda: m2.verify_m2_root(
        m2_dir, repo=repo, check_apk_verify=True, check_apk_audit=False))
    rebuild = decision['decision'] == 'rebuild'
    host_errors = host.verify_native_host(repo, host_dir, m2_dir)
    root_errors = [] if rebuild else verify_native_root(root_dir, manifest, m2_dir=m2_dir, repo=repo, check_apk_audit=False)
    if (m2_manifest.exists() or manifest.is_file() or (repo_dir / 'packages.adb').is_file()) and not all(
        (keys / name).is_file() for name in ('private-key.pem', 'public-key.pem')
    ):
        raise RuntimeError('Existing native assets require the original native-host signing keypair')
    if host_errors and (host_dir / host.MANIFEST_NAME).is_file():
        raise RuntimeError('native-host verification failed:\n' + '\n'.join(host_errors))
    explain(decision)
    restore = rebuild or host_errors or root_errors
    if not restore:
        import_m2_to_repo(repo, m2_dir, repo_dir, keys / 'private-key.pem', keys / 'public-key.pem')
        toolchain_packages.ensure_packages(repo, m2_dir, repo_dir, config, work, toolchain_packages.SUPPORT)
        write_compiler_inputs(work, m2_dir)
        build_uapi(repo, config, work, repo_dir, m2_dir, root_dir, manifest, keys)
        entry = read_producers_ledger(repo_dir)[UAPI_PACKAGE]
        installed = json.loads(manifest.read_text()).get('uapi', {})
        if installed.get('sha256') != entry['sha256']:
            print(f'Root: refresh only {entry["filename"]}, retaining installed tools', flush=True)
            assemble_native_root(repo, m2_dir, repo_dir, root_dir, manifest, uapi_only=True)
        else:
            print('Root: reuse', flush=True)
        print(f'Native toolchain inputs unchanged: {inputs["sha256"][:16]}', flush=True)
        return

    print('Root: ' + ('build against candidate M2' if rebuild else 'restore from signed repository'), flush=True)
    with candidate_directory(m2_dir.parent) as candidate:
        staging_repo = candidate / 'repo'
        selected_m2 = m2_dir

        def get_m1():
            m1_dir = args.seed_dir or build_m1(repo, config, candidate, host_dir, args.packageinfo, args.jobs)
            errors = native_seed.verify_host_gcc_seed(m1_dir, config)
            if errors:
                raise RuntimeError('Invalid M1 seed: ' + ', '.join(errors))
            if hashing.sha256_file(m1_dir / native_seed.TOPDIR_NAME / 'public-key.pem') != hashing.sha256_file(keys / 'public-key.pem'):
                raise RuntimeError('The M1 seed uses a different signing key')
            return m1_dir

        if host_errors:
            key_source = keys if (keys / 'public-key.pem').is_file() else (
                args.seed_dir / native_seed.TOPDIR_NAME if args.seed_dir else None)
            host.build_native_host(repo=repo, output_dir=host_dir, mode='bootstrap-from-source',
                                   seed_dir=args.seed_dir or candidate / 'm1', m2_dir=m2_dir,
                                   key_dir=key_source, generate_new_keys=key_source is None, jobs=args.jobs)
        m1_dir = None
        if rebuild:
            print('Preparing M1 for candidate M2', flush=True)
            m1_dir = get_m1()
            selected_m2 = candidate / 'm2'
            gcc_recipe = inputs['packages']['package/feeds/packages/gcc']
            uapi_spec = (UAPI_SPEC,)
            bootstrap_uapi = m2.effective_build_inputs(repo, config, uapi_spec)
            _, compare = m2.run_m2_1(
                repo, m1_dir, selected_m2, args.jobs, config, gcc_recipe['version'],
                expected_config=gcc_recipe.get('gcc_config'),
            )
            m2.run_m2_2(repo, m1_dir, selected_m2, args.jobs, config)
            m2.assemble_m2_toolchain_root(repo, m1_dir, selected_m2, compare, inputs, bootstrap_uapi)

        import_m2_to_repo(repo, selected_m2, staging_repo, keys / 'private-key.pem',
                          keys / 'public-key.pem', bootstrap_uapi=True)
        # Seed the cache for a restore without exposing provisional receipts
        # or dropping unrelated userspace records on successful activation.
        receipts = toolchain_packages.RECEIPTS
        if (work / receipts).is_file():
            write_text_atomic(candidate / receipts, (work / receipts).read_text())
        toolchain_packages.ensure_packages(repo, selected_m2, staging_repo, config, candidate,
                                           toolchain_packages.SUPPORT, reuse_from=repo_dir)
        try:
            previous_root = json.loads(manifest.read_text())
        except (FileNotFoundError, ValueError):
            previous_root = {}
        extras = previous_root.get('extra_root_packages', [])
        candidate_root, candidate_manifest = candidate / 'root', candidate / 'root.json'
        ready = False
        if not rebuild and copy_core_tools(repo, repo_dir, staging_repo, keys, extras):
            try:
                assemble_native_root(repo, selected_m2, staging_repo, candidate_root,
                                     candidate_manifest, extra_root_packages=extras)
                smoke_root(repo, selected_m2, candidate_root, candidate_manifest, config)
                ready = True
            except (RuntimeError, subprocess.CalledProcessError) as error:
                print(f'Rebuilding the core tool closure: {error}', flush=True)
        if not ready:
            if m1_dir is None:
                print('Root: core tools incomplete or smoke check failed, preparing M1', flush=True)
                m1_dir = get_m1()
            tools = build_core_tools(repo, config, args.packageinfo, candidate, m1_dir,
                                     selected_m2, args.jobs)
            import_packages(repo, staging_repo, 'userspace', package_entries(tools, 'userspace'), keys)
            if extras:
                previous = json.loads(manifest.read_text())['installed_apks']
                missing = previous.keys() - read_producers_ledger(staging_repo).keys()
                ledger = read_producers_ledger(repo_dir)
                for track in ('userspace', 'kernel'):
                    entries = [(name, repo_dir / ledger[name]['filename'], ledger[name].get('source', ''))
                               for name in sorted(missing) if ledger.get(name, {}).get('track') == track]
                    import_packages(repo, staging_repo, track, entries, keys)
            assemble_native_root(repo, selected_m2, staging_repo, candidate_root,
                                 candidate_manifest, extra_root_packages=extras)
            smoke_root(repo, selected_m2, candidate_root, candidate_manifest, config)
        build_uapi(repo, config, candidate / 'uapi-work', staging_repo, selected_m2,
                   candidate_root, candidate_manifest, keys)
        assemble_native_root(repo, selected_m2, staging_repo, candidate_root, candidate_manifest,
                             extra_root_packages=extras, force=True)
        report = load_script('native-batch-audit').audit(repo, selected_m2, staging_repo, candidate_manifest)
        for stage, batch in report.items():
            if batch['problems']:
                raise RuntimeError(f'{stage} package audit failed:\n' + '\n'.join(batch['problems']))
        if rebuild:
            if bootstrap_uapi != m2.effective_build_inputs(repo, config, uapi_spec):
                raise RuntimeError('Bootstrap UAPI inputs changed while preparing the candidate')
        if inputs != m2.effective_build_inputs(repo, config):
            raise RuntimeError('M2 build inputs changed while preparing the candidate')
        activate(repo, repo_dir, root_dir, manifest, m2_dir, candidate, keys,
                 selected_m2 if rebuild else None, work)
        write_compiler_inputs(work, m2_dir)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'config', 'work-dir', 'repo-dir', 'host-dir', 'm2-dir',
                 'root-dir', 'root-manifest', 'packageinfo'):
        parser.add_argument(f'--{name}', type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument('--seed-dir', type=lambda s: Path(s).resolve())
    parser.add_argument('--jobs', type=int, required=True)
    try:
        args = parser.parse_args()
        with checkout_lock.acquire_checkout_lock(args.repo) as (fd, identity, _):
            os.set_inheritable(fd, True)
            os.environ[checkout_lock.ENV_FD] = str(fd)
            os.environ[checkout_lock.ENV_ID] = identity
            ensure(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'native-bootstrap: {error}\n')
