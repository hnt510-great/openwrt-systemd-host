#!/usr/bin/env python3
"""Check native toolchain and builder APKs using their isolated installation roots."""

from __future__ import annotations

import argparse
import importlib.util
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

SCRIPTS = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('native_batch_root', SCRIPTS / 'native-root.py')
root = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(root)
LOADER = '/lib64/ld-linux-x86-64.so.2'
PATH_LEAK = re.compile(
    rb'(?:/[^\s;"\x00]+)?/(?:staging_dir|build_dir)/(?:host(?:pkg)?|target-[^/\s]+|toolchain-[^/\s]+)'
    rb'|/usr/lib/x86_64-linux-gnu|/usr/include/x86_64-linux-gnu|/usr/local/(?:bin|include|lib)'
)
WORKSPACE_LEAK = re.compile(rb'(?:^|[\s=;:\x22\x27])/(?:home|root|srv)/[^/\s;"\x27]+/')


def command(*argv, env=None):
    return subprocess.run(argv, env=env, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=False).stdout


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


M2_ABI = ('libc.so.6', 'libstdc++.so.6', 'libgcc_s.so.1', 'libz.so.1', 'libzstd.so.1')
M3_ABI = ('libssl.so.3', 'libcrypto.so.3', 'libpcre2-8.so.0', 'libxml2.so.16', 'libncursesw.so.6')


def old_abi(previous: Path, candidate: Path, libraries=M2_ABI) -> dict:
    results = {}
    for soname in libraries:
        before, after = previous / 'usr/lib' / soname, candidate / 'usr/lib' / soname
        exports = dynamic_symbols(before, include_unversioned=True)
        replacement = dynamic_symbols(after, include_unversioned=True) if after.is_file() else set()
        results[soname] = {'baseline_symbols': len(exports),
                           'missing': sorted(exports - replacement),
                           'missing_soname': not after.is_file()}
    return results


def gcc_baseline(downloads: Path, version: str, candidate: Path) -> dict:
    baseline = f'libstdc++-v3/config/abi/post/x86_64-linux-gnu/baseline_symbols.txt'
    with tarfile.open(downloads / f'gcc-{version}.tar.xz') as tar:
        data = tar.extractfile(f'gcc-{version}/{baseline}').read().decode()
    expected = {line.split(':')[-1].replace('@@', '@') for line in data.splitlines()
                if line.startswith(('FUNC:', 'OBJECT:', 'TLS:'))}
    actual = dynamic_symbols(candidate / 'usr/lib/libstdc++.so.6')
    return {'reference': baseline, 'symbols': len(expected), 'missing': sorted(expected - actual)}


def scan_payload(path: Path, rel: str, path_tokens: tuple[bytes, ...], problems: list[str],
                 versions: dict, version_needs: dict) -> tuple[int, set]:
    if path.is_symlink():
        target = os.fsencode(os.readlink(path))
        if PATH_LEAK.search(target) or WORKSPACE_LEAK.search(target) or any(token in target for token in path_tokens):
            problems.append(f'{rel}: host or cross path in link target')
        return 0, set()
    if not path.is_file():
        return 0, set()
    with path.open('rb') as f:
        magic = f.read(8)
    if magic.startswith(b'\x7fELF') or magic in (b'!<arch>\n', b'!<thin>\n'):
        with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as payload:
            if any(payload.find(token) >= 0 for token in path_tokens):
                problems.append(f'{rel}: checkout or build root path in compiled payload')
        dump = command('readelf', '-h', '-l', '-d', '-V', '-W', path)
        if any('X86-64' not in line for line in dump.splitlines() if 'Machine:' in line):
            problems.append(f'{rel}: non-x86-64 object')
        for interp in re.findall(r'Requesting program interpreter: ([^\]]+)', dump):
            if interp != LOADER:
                problems.append(f'{rel}: unexpected interpreter {interp}')
        private_dirs = []
        installed_path = rel.partition(':/')[2]
        for rpath in re.findall(r'(?:RPATH|RUNPATH)\).*?\[(.*?)\]', dump):
            if rpath == '$ORIGIN' and installed_path.startswith('usr/lib/gconv/'):
                private_dirs.append(path.parent)
            elif (installed_path.startswith('usr/bin/perl')
                  and re.fullmatch(r'/usr/lib/perl5/[0-9.]+/CORE', rpath)):
                package_root = path.parents[len(Path(installed_path).parts) - 1]
                private_dirs.append(package_root / rpath.removeprefix('/'))
            else:
                problems.append(f'{rel}: unexpected RPATH/RUNPATH {rpath!r}')
        needed = set(re.findall(r'\(NEEDED\).*?\[(.*?)\]', dump))
        soname = re.search(r'\(SONAME\).*?\[(.*?)\]', dump)
        definitions = dump.partition('Version definition section')[2].partition('Version needs section')[0]
        if definitions:
            name = soname[1] if soname else path.name
            versions.setdefault(name, set()).update(re.findall(r'\bName: (\S+)', definitions))
        library = None
        references = dump.partition('Version needs section')[2]
        for line in references.splitlines():
            match = re.search(r'\bFile: (\S+)', line)
            if match:
                library = match[1]
            elif library and (match := re.search(r'\bName: (\S+)', line)):
                version_needs.setdefault(rel, set()).add((library, match[1]))
        # Versioned Perl and glibc conversion plugins have a package-private
        # search directory. Verify sibling providers in this exact APK.
        for lib in sorted(needed):
            if any((directory / lib).is_file() for directory in private_dirs):
                needed.remove(lib)
        return 1, needed
    check_metadata = path.suffix in ('.pc', '.cmake', '.la') or path.name == 'Config.pm' or path.name.startswith('_sysconfigdata')
    if check_metadata or magic.startswith(b'#!'):
        with path.open('rb') as f:
            data = f.read() if check_metadata else f.readline()
        upstream_cmake_module = re.search(r':/usr/share/cmake-[^/]+/Modules/', rel)
        if upstream_cmake_module and rel.endswith('/FindDoxygen.cmake'):
            # An example in the upstream module's documentation.
            data = data.replace(b'OUTPUT_DIRECTORY       = /home/user/doxygen-example/build', b'')
        if ((not upstream_cmake_module and PATH_LEAK.search(data))
            or WORKSPACE_LEAK.search(data) or any(token in data for token in path_tokens)):
            problems.append(f'{rel}: host or build path in installed metadata')
    return 0, set()


def scan_batch(apk, keys, files, path_tokens):
    problems, provides, needs = [], set(), {}
    versions, version_needs = {}, {}
    count = 0
    receipt = {}
    with tempfile.TemporaryDirectory(prefix='native-batch-apks.') as temp:
        for package in files:
            pkg_info = root._adbdump_json(apk, package)['info']
            provides.update(spec[3:].split('=')[0] for spec in pkg_info.get('provides', ())
                            if spec.startswith('so:'))
            receipt[package.name] = root.native_seed.sha256_file(package)
            extracted = Path(temp) / 'payload'
            extracted.mkdir()
            command(apk, '--keys-dir', keys, 'extract', '--no-chown', '--destination', extracted, package)
            if root.native_seed._scan_for_private_keys(extracted):
                problems.append(f'{package.name}: private key in package payload')
            for path in extracted.rglob('*'):
                rel = f'{package.name}:/{path.relative_to(extracted)}'
                objects, required = scan_payload(path, rel, path_tokens, problems, versions, version_needs)
                count += objects
                if required:
                    needs[rel] = required
            shutil.rmtree(extracted)
    return {'apks': receipt, 'objects': count, 'problems': problems}, provides, needs, versions, version_needs


def run_native(args, work: Path, cmd, *, toolchain=False, env=None):
    launcher = [sys.executable, str(SCRIPTS / 'native-run.py'), '--repo', str(args.repo),
                '--config', str(args.config), '--work', str(work)]
    if toolchain:
        launcher += ['--stage', 'm2', '--seed-dir', str(args.m2_dir)]
    else:
        launcher += ['--root-dir', str(args.root_dir), '--root-manifest', str(args.root_manifest)]
    return command(*launcher, '--', *cmd, env=env).strip()


def consumer_probes(args, work):
    source = work / 'library.cc'
    source.write_text('#include <string>\nstd::string sample() { return "ABI_OK"; }\n')
    (work / 'main.cc').write_text('#include <string>\n#include <iostream>\nstd::string sample();\n'
                                  'int main() { std::cout << sample() << "\\n"; }\n')
    outputs = {}
    for abi in (0, 1):
        flag = f'-D_GLIBCXX_USE_CXX11_ABI={abi}'
        for cmd in [
            ['/usr/bin/g++', flag, '-shared', '-fPIC', '/work/library.cc', '-o', '/work/libsample.so'],
            ['/usr/bin/g++', flag, '-Wl,-z,now', '/work/main.cc', '-L/work', '-lsample', '-o', '/work/sample'],
        ]:
            old = argparse.Namespace(**vars(args))
            old.m2_dir = args.previous_m2
            run_native(old, work, cmd, toolchain=True)
        outputs[f'old_m2_abi_{abi}'] = run_native(
            args, work, [LOADER, '--library-path', '/work:/usr/lib', '/work/sample'], toolchain=True)
        if outputs[f'old_m2_abi_{abi}'] != 'ABI_OK':
            raise RuntimeError(f'Previous M2 program failed with C++ ABI {abi}')
    for name, options in (('cmake', ['--version']), ('ninja', ['--version']),
                          ('perl', ['-e', 'use GDBM_File; print "PERL_OK"']),
                          ('python3', ['-c', 'import ssl, sqlite3, ctypes; print("PYTHON_OK")'])):
        shutil.copyfile(args.previous_root / 'usr/bin' / name, work / name)
        outputs[f'old_m3_{name}'] = run_native(args, work, [LOADER, f'/work/{name}', *options])
        outputs[f'old_m3_{name}_libraries'] = run_native(args, work, [LOADER, '--list', f'/work/{name}'])
    (work / 'main.c').write_text('int main(void) { return 0; }\n')
    (work / 'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.16)\n'
                                         'project(native_audit C)\nadd_executable(probe main.c)\n')
    (work / 'meson.build').write_text("project('native_audit', 'c')\nexecutable('probe', 'main.c')\n")
    (work / 'configure.ac').write_text('AC_INIT([native-audit], [1])\nAC_PROG_CC\nAC_OUTPUT\n')
    outputs['new_m3_builders'] = run_native(args, work, ['/usr/bin/bash', '-ec',
        'autoconf; ./configure; gcc -o autotools-probe main.c; ./autotools-probe; '
        'cmake -S . -B cmake-build -G Ninja; cmake --build cmake-build; ./cmake-build/probe; '
        'meson setup meson-build; meson compile -C meson-build; ./meson-build/probe; '
        'perl -e "use GDBM_File"; python3 -c "import ssl, sqlite3, ctypes"; echo BUILDERS_OK'])
    return outputs


def isolation_probes(args, work: Path, contamination: Path):
    marker = 'openwrt_host_sentinel'
    for filename in (f'{marker}.h', f'lib{marker}.so', marker, f'{marker}.py', f'{marker}.pm',
                     f'{marker}.pc', f'{marker}Config.cmake'):
        (contamination / filename).write_text(f'# {marker}\n')
    (contamination / marker).chmod(0o755)
    variables = ('CPATH', 'LIBRARY_PATH', 'LD_LIBRARY_PATH', 'PKG_CONFIG_PATH', 'CMAKE_PREFIX_PATH',
                 'PYTHONPATH', 'PERL5LIB', 'MANPATH')
    env = dict(os.environ, **{var: str(contamination) for var in variables})
    env['PATH'] = f'{contamination}:' + env['PATH']
    outputs = {}
    for batch in ('M2', 'M3'):
        if batch == 'M2':
            cmd = ['/usr/bin/gcc', '-print-search-dirs']
        else:
            cmd = ['/usr/bin/bash', '-ec',
                   f'! command -v {marker}; env; ! pkg-config --exists {marker}; '
                   f'python3 -c "import importlib.util; assert importlib.util.find_spec(\'{marker}\') is None"; '
                   f'perl -e \'die if grep /{contamination.name}/, @INC\'; '
                   'cat /proc/self/mountinfo']
        outputs[batch] = run_native(args, work, cmd, toolchain=batch == 'M2', env=env)
        if str(contamination) in outputs[batch]:
            raise RuntimeError(f'{batch} sandbox consumed the host sentinel directory')
    (work / 'host-marker.c').write_text(f'#include <{marker}.h>\n')
    try:
        run_native(args, work, ['/usr/bin/gcc', '-E', '/work/host-marker.c'], toolchain=True, env=env)
    except subprocess.CalledProcessError as error:
        if f'{marker}.h: No such file or directory' not in error.stderr:
            raise
        outputs['M2_host_header_unavailable'] = True
    else:
        raise RuntimeError('M2 compiler consumed a host-only header')
    bad_pc = contamination / 'bad.pc'
    bad_pc.write_text(f'prefix={contamination}\n')
    problems = []
    scan_payload(bad_pc, 'bad.pc', (os.fsencode(contamination),), problems, {}, {})
    if not problems:
        raise RuntimeError('Host metadata scanner missed the negative control')
    return outputs


def audit(args):
    os.environ['NATIVE_M2_DIR'] = str(args.m2_dir)
    apk = root.find_host_apk(args.repo)
    keys = root.native_host_root(args.repo) / 'keys'
    m2_manifest = json.loads((args.m2_dir / 'm2-manifest.json').read_text())
    installed = json.loads(args.root_manifest.read_text())
    m2_repo = args.m2_dir / 'repo'
    root.verify_signed_apk_repo(apk, m2_repo, keys)
    root.verify_signed_apk_repo(apk, args.repo_dir, keys)
    core_apks = [installed['installed_apks'][name] for name in root.CORE_ROOT_PACKAGES]
    core_filenames = {entry['filename'] for entry in core_apks}
    for entry in core_apks:
        if root.native_seed.sha256_file(args.repo_dir / entry['filename']) != entry['sha256']:
            raise RuntimeError(f'M3 root has a different signed APK: {entry["filename"]}')
    core_origins = {root._adbdump_json(apk, args.repo_dir / name)['info'].get('origin')
                    for name in core_filenames}
    m3_files = [args.repo_dir / rec['filename'] for rec in root._read_producers_ledger(args.repo_dir).values()
                if rec['track'] == 'userspace'
                and root._adbdump_json(apk, args.repo_dir / rec['filename'])['info'].get('origin') in core_origins]
    if not core_filenames.issubset({path.name for path in m3_files}):
        raise RuntimeError('Signed userspace repository is missing M3 core packages')
    tokens = (os.fsencode(args.repo), os.fsencode(args.root_dir), os.fsencode(args.m2_dir))
    m2_result, m2_provides, m2_needs, m2_versions, m2_version_needs = scan_batch(
        apk, keys, [m2_repo / filename for filename in sorted(m2_manifest['apks'])], tokens)
    if m2_result['apks'] != m2_manifest['apks']:
        raise RuntimeError('M2 manifest does not match the signed batch')
    m3_result, m3_provides, m3_needs, m3_versions, m3_version_needs = scan_batch(
        apk, keys, sorted(m3_files), tokens)
    loader_and_libs = m2_provides | m3_provides | {Path(LOADER).name}
    for result, needs, provided in ((m2_result, m2_needs, m2_provides | {Path(LOADER).name}),
                                     (m3_result, m3_needs, loader_and_libs)):
        result['problems'] += [f'{file}: unresolved {name}' for file, libs in needs.items()
                               for name in sorted(libs - provided)]
    for result, needs, providers in ((m2_result, m2_version_needs, {}),
                                     (m3_result, m3_version_needs, m3_versions)):
        result['version_references'] = sum(map(len, needs.values()))
        result['problems'] += [
            f'{file}: unresolved {library} version {version}'
            for file, references in needs.items() for library, version in sorted(references)
            if version not in (m2_versions.get(library, set()) | providers.get(library, set()))
        ]
    paths = {'M2': m2_result, 'M3': m3_result}
    candidate = args.m2_dir / 'm2-toolchain-root'
    old = args.previous_m2 / 'm2-toolchain-root'
    version = next(name[4:].rsplit('-r', 1)[0] for name in m2_manifest['apks']
                   if re.fullmatch(r'gcc-[0-9.]+-r[0-9]+\.apk', name))
    paths['M2']['previous_abi'] = old_abi(old, candidate)
    paths['M2']['gcc_abi'] = gcc_baseline(args.repo / 'dl', version, candidate)
    paths['M3']['previous_abi'] = old_abi(args.previous_root, args.root_dir, M3_ABI)
    with tempfile.TemporaryDirectory(prefix='native-batch-runtime.') as temp:
        work = Path(temp) / 'work'
        work.mkdir()
        contamination = Path(temp) / 'outside-work'
        contamination.mkdir()
        paths['runtime'] = consumer_probes(args, work)
        paths['host_isolation'] = isolation_probes(args, work, contamination)
    failed = any(paths[stage]['problems'] for stage in ('M2', 'M3'))
    failed |= any(item['missing'] or item['missing_soname'] for stage in ('M2', 'M3')
                  for item in paths[stage]['previous_abi'].values())
    failed |= bool(paths['M2']['gcc_abi']['missing'])
    paths['passed'] = not failed
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS.parent)
    for key in ('m2-dir', 'repo-dir', 'root-dir', 'root-manifest', 'config', 'previous-m2', 'previous-root'):
        parser.add_argument(f'--{key}', type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    try:
        with root.checkout_lock.acquire_checkout_lock(args.repo) as (fd, identity, _):
            os.set_inheritable(fd, True)
            os.environ[root.checkout_lock.ENV_FD] = str(fd)
            os.environ[root.checkout_lock.ENV_ID] = identity
            report = audit(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'native-batch-audit: {error}\n{getattr(error, "stderr", "") or ""}')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
