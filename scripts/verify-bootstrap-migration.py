#!/usr/bin/env python3
"""Run the one-time ABI and runtime migration checks against a frozen reference."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile

from native_build import hashing
from native_build.apk import adbdump_json, index_apk_files, verify_apk_files_signed
from native_build.compat import checkout_lock, clean_make_env, load_script, run_m2_logged
from native_build.filesystem import write_text_atomic
from native_build.paths import find_host_apk
from native_build.root.assembly import assemble_native_root
from native_build.root.repository.producers import read_producers_ledger

from native_build.bootstrap import pipeline as bootstrap
audit = load_script('native-batch-audit')
elf_abi = load_script('elf-abi')
LOADER = audit.LOADER
from native_build.m2 import toolchain as m2
SCRIPTS, checked, command = bootstrap.SCRIPTS, bootstrap.checked, audit.command


def dynamic_symbols(library: Path, *, include_unversioned=False) -> set[str]:
    symbols = set()
    for line in command('readelf', '--dyn-syms', '--wide', library).splitlines():
        fields = line.split()
        if (len(fields) < 8 or not fields[0].endswith(':') or not fields[0][:-1].isdigit()
            or fields[4] not in ('GLOBAL', 'WEAK', 'UNIQUE')
            or fields[5] not in ('DEFAULT', 'PROTECTED') or fields[6] == 'UND'):
            continue
        name, _, version = fields[7].replace('@@', '@').partition('@')
        if version and version != 'GLIBC_PRIVATE':
            symbols.add(f'{name}@{version}')
        elif (fields[6] == 'ABS' and name != 'GLIBC_PRIVATE'
              and re.fullmatch(r'(?:GLIBCXX|CXXABI|GLIBC|GCC|ZLIB)_[A-Z0-9_.]+', name)):
            symbols.add(name)
        elif include_unversioned and not version and fields[6] != 'ABS':
            symbols.add(name)
    return symbols


def public_exports(path):
    exports = set()
    for line in command('readelf', '--dyn-syms', '--wide', path).splitlines():
        fields = line.split()
        if (len(fields) >= 8 and fields[0][:-1].isdigit() and fields[6] != 'UND'
                and fields[4] in ('GLOBAL', 'WEAK', 'UNIQUE') and fields[5] in ('DEFAULT', 'PROTECTED')
                and not fields[7].endswith('@GLIBC_PRIVATE')):
            size = fields[2] if fields[3] in ('OBJECT', 'TLS') else ''
            exports.add((fields[7], fields[3], fields[4], fields[5], size))
    return exports


def signed_library_abi(apk, previous, old_keys, candidates, keys, *, whole_repository=False, exclude=(), old_installed=()):
    infos = [(adbdump_json(apk, file)['info'], file) for file in candidates]
    names = {info['name']: file for info, file in infos}
    origins = {info['origin'] for info, _ in infos if info.get('origin')}
    if len(names) != len(candidates):
        raise RuntimeError('Duplicate candidate package identity in ABI comparison')
    index = previous / 'packages.adb'
    command(apk, '--keys-dir', old_keys, 'verify', index)
    old_index = adbdump_json(apk, index)['packages']
    origins.update(entry['origin'] for entry in old_index if entry['name'] in old_installed
                   and entry['name'] not in exclude and entry.get('origin'))
    old_packages = [entry for entry in old_index if entry['name'] not in exclude
                    and (whole_repository or entry['name'] in old_installed or entry['name'] in names
                         or entry.get('origin') in origins)]
    archives = [previous / f'{p["name"]}-{p["version"]}.apk' for p in old_packages]
    indexed = index_apk_files(apk, old_keys, archives)['packages']
    if {p['name']: p['hashes'] for p in indexed} != {p['name']: p['hashes'] for p in old_packages}:
        raise RuntimeError(f'Old ABI payload differs from the frozen signed index: {previous}')
    results = {}
    with tempfile.TemporaryDirectory(prefix='native-library-abi.') as tmp:
        for package in old_packages:
            name = package['name']
            old = previous / f'{name}-{package["version"]}.apk'
            with tempfile.TemporaryDirectory(dir=tmp) as pair:
                libs = {'new': {}}
                packages = [('old', old, old_keys)]
                if name in names:
                    packages.append(('new', names[name], keys))
                for label, package, keydir in packages:
                    dest = Path(pair) / label
                    dest.mkdir()
                    command(apk, '--keys-dir', keydir, 'extract', '--no-chown', '--destination', dest, package)
                    entries = {}
                    for file in (dest / 'usr/lib').glob('*.so*'):
                        if file.is_file() and not file.is_symlink():
                            info = elf_abi.elf(file)
                            if info and info['soname']:
                                entries[info['soname']] = public_exports(file)
                    libs[label] = entries
                for soname, symbols in libs['old'].items():
                    results[f'{old.name}/{soname}'] = {
                        'baseline_symbols': len(symbols), 'missing': sorted(symbols - libs['new'].get(soname, set())),
                        'missing_soname': soname not in libs['new']}
    return results


def verify_baseline(directory: Path, args, apk):
    """Bind the external reference to the frozen signed roots and package identities."""
    root_dir = directory / 'root'
    m2_dir = directory / 'm2'
    m2_root = m2_dir / 'm2-toolchain-root'
    for path in (root_dir, m2_dir, m2_root, directory / 'installed-apks'):
        if not path.resolve().is_relative_to(directory.resolve()):
            raise RuntimeError(f'Old ABI reference escapes its snapshot: {path}')
    for previous, proposed in ((root_dir, args.root_dir), (m2_dir, args.m2_dir)):
        if previous.resolve() == proposed.resolve() or (
            previous.exists() and proposed.exists() and previous.samefile(proposed)
        ):
            raise RuntimeError(f'Old ABI reference points to the candidate: {previous}')
    if directory.resolve().is_relative_to(args.repo.resolve()):
        raise RuntimeError(f'Old ABI reference must be outside the build checkout: {directory}')

    for name, manifest, payload in (('M2', m2_dir / 'm2-manifest.json', m2_root),
                                     ('M3', directory / 'root-manifest.json', root_dir)):
        data = json.loads(manifest.read_text())
        if not payload.is_dir() or hashing.compute_tree_sha256(payload) != data['root_tree_sha256']:
            raise RuntimeError(f'Old {name} root digest mismatch: {payload}')
        key = payload / 'etc/apk/keys/public-key.pem'
        if hashing.sha256_file(key) != data['public_key_sha256']:
            raise RuntimeError(f'Old {name} public key mismatch: {key}')
        if name == 'M2':
            repo_dir = m2_dir / 'repo'
            packages = data['apks']
            expected_index = data['index_sha256']
        else:
            repo_dir = directory / 'installed-apks'
            packages = {entry['filename']: entry['sha256'] for entry in data['installed_apks'].values()}
            expected_index = data['repo_index_sha256']
        index = repo_dir / 'packages.adb'
        if not index.is_file() or hashing.sha256_file(index) != expected_index:
            raise RuntimeError(f'Old {name} signed repository index mismatch: {index}')
        for filename, digest in packages.items():
            path = repo_dir / filename
            if not path.is_file() or hashing.sha256_file(path) != digest:
                raise RuntimeError(f'Old {name} signed APK mismatch: {path}')
        command(apk, 'verify', '--keys-dir', key.parent, index, *[repo_dir / name for name in packages])
    args.previous_m2 = m2_dir
    args.previous_root = root_dir


def gcc_baseline(downloads: Path, version: str, candidate: Path) -> dict:
    baseline = f'libstdc++-v3/config/abi/post/x86_64-linux-gnu/baseline_symbols.txt'
    with tarfile.open(downloads / f'gcc-{version}.tar.xz') as tar:
        data = tar.extractfile(f'gcc-{version}/{baseline}').read().decode()
    expected = {line.split(':')[-1].replace('@@', '@') for line in data.splitlines()
                if line.startswith(('FUNC:', 'OBJECT:', 'TLS:'))}
    actual = dynamic_symbols(candidate / 'usr/lib/libstdc++.so.6')
    return {'reference': baseline, 'symbols': len(expected), 'missing': sorted(expected - actual)}


def run_native(args, work: Path, cmd, *, toolchain=False, env=None):
    launcher = [sys.executable, str(SCRIPTS / 'native-run.py'), '--repo', str(args.repo),
                '--config', str(args.config), '--work', str(work)]
    if toolchain:
        launcher += ['--stage', 'm2', '--seed-dir', str(args.m2_dir)]
    else:
        launcher += ['--root-dir', str(args.root_dir), '--root-manifest', str(args.root_manifest)]
    return command(*launcher, '--', *cmd, env=env).strip()


def checked_loader_listing(output, *, probe_library=False):
    paths = re.findall(r'(?<!\S)/[^\s()]+', output)
    acceptable = ('/usr/lib/', '/lib/', '/lib64/')
    if (not paths or not any(path.endswith('/libc.so.6') for path in paths)
            or any(not path.startswith(acceptable) and not (probe_library and path == '/work/libsample.so')
                   for path in paths)):
        raise RuntimeError(f'Unexpected candidate runtime library resolution: {output}')
    return output


def consumer_probes(args, work):
    source = work / 'library.cc'
    source.write_text('#include <string>\nstd::string sample() { return std::string(160, \'x\'); }\n'
                      'void throw_sample() { throw sample(); }\n')
    (work / 'main.cc').write_text('#include <string>\n#include <iostream>\nstd::string sample();\n'
                                  'void throw_sample();\nint main() { auto value = sample(); '
                                  'if (value != std::string(160, \'x\')) return 1; try { throw_sample(); } '
                                  'catch (const std::string &s) { if (s != value) return 2; '
                                  'std::cout << "ABI_OK\\n"; return 0; } return 3; }\n')
    outputs = {}
    for abi in ('default', 0, 1):
        flags = [] if abi == 'default' else [f'-D_GLIBCXX_USE_CXX11_ABI={abi}']
        for cmd in [
            ['/usr/bin/g++', *flags, '-shared', '-fPIC', '/work/library.cc', '-o', '/work/libsample.so'],
            ['/usr/bin/g++', *flags, '-Wl,-z,now', '/work/main.cc', '-L/work', '-lsample',
             '-o', '/work/sample'],
        ]:
            # verify_baseline already checked this signed historical root. Its
            # installed package set belongs to the previous toolchain generation.
            command('bwrap', '--unshare-all', '--ro-bind', args.previous_m2 / 'm2-toolchain-root', '/',
                    '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--bind', work, '/work',
                    '--chdir', '/work', '--clearenv', '--setenv', 'PATH', '/usr/bin:/bin', '--', *cmd)
        outputs[f'old_m2_abi_{abi}'] = run_native(
            args, work, [LOADER, '--library-path', '/work:/usr/lib', '/work/sample'], toolchain=True)
        outputs[f'old_m2_abi_{abi}_libraries'] = checked_loader_listing(run_native(
            args, work, [LOADER, '--library-path', '/work:/usr/lib', '--list', '/work/sample'],
            toolchain=True), probe_library=True)
        if outputs[f'old_m2_abi_{abi}'] != 'ABI_OK':
            raise RuntimeError(f'Previous M2 program failed with C++ ABI {abi}')
    for name, options in (('perl', ['-e', 'use GDBM_File; print "PERL_OK"']),
                          ('python3', ['-c', 'import ssl, sqlite3, ctypes; print("PYTHON_OK")'])):
        shutil.copyfile(args.previous_root / 'usr/bin' / name, work / name)
        outputs[f'old_m3_{name}_sha256'] = hashing.sha256_file(work / name)
        outputs[f'old_m3_{name}'] = run_native(args, work, [LOADER, f'/work/{name}', *options])
        outputs[f'old_m3_{name}_libraries'] = checked_loader_listing(run_native(
            args, work, [LOADER, '--list', f'/work/{name}']))
    (work / 'main.c').write_text('int main(void) { return 0; }\n')
    (work / 'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.16)\n'
                                         'project(native_audit C)\nadd_executable(probe main.c)\n')
    old_tools = ('cmake', 'ninja')
    mounts = []
    for name in old_tools:
        old_file = args.previous_root / 'usr/bin' / name
        outputs[f'old_m3_{name}_sha256'] = hashing.sha256_file(old_file)
        mounts += ['--ro-bind', old_file, f'/usr/bin/{name}']
    outputs['old_m3_cmake_ninja'] = command('bwrap', '--unshare-all', '--ro-bind', args.root_dir, '/',
        *mounts, '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--bind', work, '/work',
        '--chdir', '/work', '--clearenv', '--setenv', 'HOME', '/tmp', '--setenv', 'PATH', '/usr/bin:/bin',
        '--', '/usr/bin/bash', '-ec', 'cmake -S . -B old-build -G Ninja; ninja -C old-build; ./old-build/probe')
    (work / 'meson.build').write_text("project('native_audit', 'c')\nexecutable('probe', 'main.c')\n")
    (work / 'configure.ac').write_text('AC_INIT([native-audit], [1])\nAC_PROG_CC\nAC_OUTPUT\n')
    outputs['new_m3_builders'] = run_native(args, work, ['/usr/bin/bash', '-ec',
        'autoconf; ./configure; gcc -o autotools-probe main.c; ./autotools-probe; '
        'cmake -S . -B cmake-build -G Ninja; cmake --build cmake-build; ./cmake-build/probe; '
        'meson setup meson-build; meson compile -C meson-build; ./meson-build/probe; '
        'perl -e "use GDBM_File"; '
        'python3 -c "import ssl, sqlite3, ctypes; from markupsafe import _speedups"; echo BUILDERS_OK'])
    plugin = run_native(args, work, ['/usr/bin/gcc', '-print-file-name=plugin'], toolchain=True)
    (work / 'plugin.cc').write_text(
        '#include "gcc-plugin.h"\n#include <mpfr.h>\n#include <mpc.h>\n#include "plugin-version.h"\n'
        'int plugin_is_GPL_compatible;\nint plugin_init(plugin_name_args*, plugin_gcc_version* v) '
        '{return plugin_default_version_check(v, &gcc_version) ? 0 : 1;}\n')
    run_native(args, work, ['/usr/bin/g++', '-fPIC', '-shared', '-fno-rtti', '-I' + plugin + '/include',
                            '/work/plugin.cc', '-o', '/work/plugin.so'], toolchain=True)
    run_native(args, work, ['/usr/bin/gcc', '-fplugin=/work/plugin.so', '/work/main.c',
                            '-o', '/work/plugin-consumer'], toolchain=True)
    outputs['plugin_consumer'] = run_native(args, work, ['/work/plugin-consumer'], toolchain=True)
    return outputs


def thread_db_probe(args, work):
    """Exercise the debugger callback ABI through the candidate dynamic loader."""
    source = work / 'thread-db.c'
    source.write_text(r'''
#include <dlfcn.h>
#include <proc_service.h>
#include <stdio.h>
#include <thread_db.h>

ps_err_e ps_pdread(struct ps_prochandle *p, psaddr_t a, void *b, size_t n) { return PS_ERR; }
ps_err_e ps_pdwrite(struct ps_prochandle *p, psaddr_t a, const void *b, size_t n) { return PS_ERR; }
ps_err_e ps_lgetregs(struct ps_prochandle *p, lwpid_t l, prgregset_t r) { return PS_ERR; }
ps_err_e ps_lsetregs(struct ps_prochandle *p, lwpid_t l, const prgregset_t r) { return PS_ERR; }
ps_err_e ps_lgetfpregs(struct ps_prochandle *p, lwpid_t l, prfpregset_t *r) { return PS_ERR; }
ps_err_e ps_lsetfpregs(struct ps_prochandle *p, lwpid_t l, const prfpregset_t *r) { return PS_ERR; }
pid_t ps_getpid(struct ps_prochandle *p) { return -1; }
ps_err_e ps_pglobal_lookup(struct ps_prochandle *p, const char *o, const char *s, psaddr_t *a) {
    return PS_NOSYM;
}

int main(void) {
    void *module = dlopen("/usr/lib/libthread_db.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!module) {
        fputs(dlerror(), stderr);
        return 1;
    }
    td_err_e (*initialize)(void) = dlsym(module, "td_init");
    if (!initialize || initialize() != TD_OK)
        return 2;
    puts("THREAD_DB_OK");
    return 0;
}
''')
    run_native(args, work, ['/usr/bin/gcc', '-rdynamic', '/work/thread-db.c',
                            '-o', '/work/thread-db'], toolchain=True)
    output = run_native(args, work, ['/work/thread-db'], toolchain=True)
    if output != 'THREAD_DB_OK':
        raise RuntimeError(f'M2 libthread_db callback probe failed: {output}')
    binary = work / 'thread-db'
    exports = sorted(symbol for symbol in dynamic_symbols(binary, include_unversioned=True)
                     if symbol.startswith('ps_'))
    return {'output': output, 'fixture_sha256': hashing.sha256_file(binary),
            'exports': exports}


def flex_probe(args, work):
    source = work / 'flex-callback.c'
    source.write_text('int yylex(void) { return 0; }\n')
    run_native(args, work, ['/usr/bin/gcc', '-rdynamic', '/work/flex-callback.c',
                            '-l:libfl.so.2', '-o', '/work/flex-callback'])
    run_native(args, work, ['/work/flex-callback'])
    binary = work / 'flex-callback'
    exports = sorted(symbol for symbol in dynamic_symbols(binary, include_unversioned=True)
                     if symbol == 'yylex')
    if not exports:
        raise RuntimeError('M3 libfl callback probe did not export yylex')
    library = args.root_dir / 'usr/lib/libfl.so.2'
    return {'fixture_sha256': hashing.sha256_file(binary), 'exports': exports,
            'library': '/' + library.resolve().relative_to(args.root_dir).as_posix()}


def ordinary_package_probe(args, candidate, selected_m2, selected_root, root_manifest, stage_repo):
    """Exercise the top-level package target using only a signed candidate batch."""
    # The probe builds which against the supplied toolchain. A stale candidate
    # would cause the top-level Makefile to replace that toolchain during the test.
    decision = m2.decide(selected_m2 / m2.M2_MANIFEST_NAME, m2.effective_build_inputs(args.repo, args.config))
    if decision['decision'] != 'inputs match':
        raise RuntimeError('The selected M2 was built with different inputs from the current checkout')
    errors = m2.verify_m2_root(selected_m2, repo=args.repo, check_apk_audit=False)
    if errors:
        raise RuntimeError('Invalid M2 for the ordinary package probe: ' + ', '.join(errors))
    attempt = candidate / 'which'
    attempt.mkdir()
    work = attempt / 'work'
    repository = attempt / 'repo'
    build_root = attempt / 'build-root'
    consumer = attempt / 'consumer-root'
    manifest = attempt / 'build-root.json'
    log = attempt / 'compile.log'
    shutil.copytree(stage_repo, repository)
    checked(['cp', '-a', '--reflink=auto', str(selected_root), str(build_root)], args.repo)
    record = json.loads(root_manifest.read_text())
    record['repo_dir'] = str(repository)
    record['root_dir'] = str(build_root)
    write_text_atomic(manifest, json.dumps(record, indent=2, sort_keys=True) + '\n')
    env = clean_make_env()
    for key in ('NATIVE_BUILD', 'NATIVE_DRY_RUN', 'NATIVE_ALLOW_M2_EXPERIMENTAL'):
        env.pop(key, None)
    env.update(NATIVE_M2_DIR=str(selected_m2), NATIVE_HOST_ROOT=str(args.host_dir))
    command = [
        'make', '-r', f'-j{args.jobs}', 'V=s', f'NATIVE_CONFIG={args.config}',
        f'NATIVE_WORK_DIR={work}', f'NATIVE_REPO_DIR={repository}', f'NATIVE_ROOT_DIR={build_root}',
        f'NATIVE_ROOT_MANIFEST={manifest}', f'NATIVE_M2_DIR={selected_m2}',
        f'NATIVE_HOST_ROOT={args.host_dir}',
        'NATIVE_EXTRA_PACKAGES=which',
        'package/feeds/packages/which/compile',
    ]
    run_m2_logged(command, args.repo, log, repo=args.repo, env=env)
    if not list((work / 'build_dir').glob('which-*/.built')):
        raise RuntimeError(f'Ordinary package compilation did not produce a fresh which build stamp: {log}')
    file = read_producers_ledger(repository)['which']['filename']
    outputs = list((work / 'build_dir').glob(f'which-*/apk-*/which/{file}'))
    if len(outputs) != 1 or hashing.sha256_file(outputs[0]) != hashing.sha256_file(repository / file):
        raise RuntimeError(f'Fresh which APK differs from the published candidate: {file}')
    archive = outputs[0]
    verify_apk_files_signed(find_host_apk(args.repo), args.host_dir / 'keys/public-key.pem',
                            [archive])
    digest = hashing.sha256_file(archive)
    payload = attempt / 'which-payload'
    payload.mkdir()
    checked([str(find_host_apk(args.repo)), '--keys-dir', str(args.host_dir / 'keys'),
             'extract', '--no-chown', '--destination', str(payload), str(archive)], args.repo)
    executable = 'usr/libexec/which-gnu'
    executable_digest = hashing.sha256_file(payload / executable)
    consumer_manifest = consumer.with_suffix('.json')
    installed = assemble_native_root(args.repo, selected_m2, repository, consumer, consumer_manifest)
    if installed['installed_apks']['which']['sha256'] != digest:
        raise RuntimeError(f'Fresh consumer root did not install the selected which APK: {archive}')
    receipt = checked(
        [sys.executable, str(SCRIPTS / 'native-run.py'), '--repo', str(args.repo),
         '--root-dir', str(consumer), '--root-manifest', str(consumer_manifest),
         '--config', str(args.config), '--', '/usr/bin/bash', '-ec',
         'which sh; readlink /usr/bin/which; sha256sum "$(readlink -f /usr/bin/which)"'],
        args.repo, env=env, capture=True)
    if receipt.strip().splitlines() != ['/usr/bin/sh', '/' + executable, f'{executable_digest}  /{executable}']:
        raise RuntimeError(f'which execution did not use the executable in {archive}')
    record = {
        'apk': file, 'apk_sha256': digest, 'root_generation': installed['generation_id'],
        'compile_log_sha256': hashing.sha256_file(log),
        'executable_sha256': executable_digest,
        'stdout': receipt, 'exit_code': 0,
    }
    return record


def verify(args):
    os.environ.update(NATIVE_M2_DIR=str(args.m2_dir), NATIVE_HOST_ROOT=str(args.host_dir))
    apk = find_host_apk(args.repo)
    keys = args.host_dir / 'keys'
    verify_baseline(args.baseline, args, apk)
    report = audit.audit(args.repo, args.m2_dir, args.repo_dir, args.root_manifest)
    old = args.previous_m2 / 'm2-toolchain-root'
    old_installed = json.loads((args.baseline / 'root-manifest.json').read_text())['installed_apks']
    for stage, directory, previous, old_keys in (
        ('M2', args.m2_dir / 'repo', args.previous_m2 / 'repo', old / 'etc/apk/keys'),
        ('M3', args.repo_dir, args.baseline / 'installed-apks', args.previous_root / 'etc/apk/keys'),
    ):
        files = [directory / name for name in report[stage]['apks']]
        exclude = {adbdump_json(apk, args.m2_dir / 'repo' / name)['info']['name']
                   for name in report['M2']['apks']} if stage == 'M3' else ()
        report[stage]['old_abi'] = signed_library_abi(
            apk, previous, old_keys, files, keys, whole_repository=stage == 'M2', exclude=exclude,
            old_installed=old_installed if stage == 'M3' else ())
    gcc_version = m2.parse_apk_installed_db(args.m2_dir / 'm2-toolchain-root/usr/lib/apk/db/installed')['gcc']
    report['gcc_abi'] = gcc_baseline(args.repo / 'dl', gcc_version.rsplit('-r', 1)[0],
                                     args.m2_dir / 'm2-toolchain-root')
    with bootstrap.candidate_directory(Path(tempfile.gettempdir())) as work:
        report['runtime'] = consumer_probes(args, work)
        report['thread_db'] = thread_db_probe(args, work)
        report['flex'] = flex_probe(args, work)
        report['which'] = ordinary_package_probe(args, work, args.m2_dir, args.root_dir,
                                                 args.root_manifest, args.repo_dir)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS.parent)
    for name in ('baseline', 'config', 'host-dir', 'm2-dir', 'root-dir', 'root-manifest', 'repo-dir'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(), required=True)
    parser.add_argument('--jobs', type=int, default=1)
    args = parser.parse_args()
    with checkout_lock.acquire_checkout_lock(args.repo) as (fd, identity, _):
        os.set_inheritable(fd, True)
        os.environ[checkout_lock.ENV_FD] = str(fd)
        os.environ[checkout_lock.ENV_ID] = identity
        report = verify(args)
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(bool(report['gcc_abi']['missing'] or any(
        report[stage]['problems'] or any(entry['missing'] or entry['missing_soname']
                                         for entry in report[stage]['old_abi'].values())
        for stage in ('M2', 'M3'))))


if __name__ == '__main__':
    sys.exit(main())
