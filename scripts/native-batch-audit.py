#!/usr/bin/env python3
"""Check native toolchain and builder APKs using their isolated installation roots."""

from __future__ import annotations

import argparse
import json
import mmap
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from native_build import hashing
from native_build.m2 import recipes, toolchain as m2
from native_build.apk import adbdump_json, verify_signed_apk_repo
from native_build.compat import scan_for_private_keys
from native_build.paths import find_host_apk, native_host_root
from native_build.root.policy import BUILDER_SUPPORT, CORE_ROOT_PACKAGES
from native_build.root.repository.producers import read_producers_ledger
from native_build.root.toolchain_packages import SUPPORT

SCRIPTS = Path(__file__).resolve().parent
LOADER = '/lib64/ld-linux-x86-64.so.2'
PATH_LEAK = re.compile(
    rb'(?:/[^\s;"\x00]+)?/(?:staging_dir|build_dir)/(?:host(?:pkg)?|target-[^/\s]+|toolchain-[^/\s]+)'
    rb'|/usr/lib/x86_64-linux-gnu|/usr/include/x86_64-linux-gnu|/usr/local/(?:bin|include|lib)'
)
WORKSPACE_LEAK = re.compile(rb'(?:^|[\s=;:\x22\x27])/(?:home|root|srv)/[^/\s;"\x27]+/')
BUILD_MOUNT_LEAK = re.compile(rb'/work/(?:src|build|destdir)(?:/|[\x00\s\x22\x27]|$)')


def command(*argv, env=None):
    return subprocess.run(argv, env=env, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=False).stdout


def scan_payload(path: Path, rel: str, path_tokens: tuple[bytes, ...], problems: list[str],
                 versions: dict, version_needs: dict, *, check_hardening=False) -> tuple[int, set]:
    if path.is_symlink():
        target = os.fsencode(os.readlink(path))
        if (PATH_LEAK.search(target) or WORKSPACE_LEAK.search(target) or BUILD_MOUNT_LEAK.search(target)
                or any(token in target for token in path_tokens)):
            problems.append(f'{rel}: host or cross path in link target')
        return 0, set()
    if not path.is_file():
        return 0, set()
    with path.open('rb') as f:
        magic = f.read(8)
    if magic.startswith(b'\x7fELF') or magic in (b'!<arch>\n', b'!<thin>\n'):
        with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as payload:
            if BUILD_MOUNT_LEAK.search(payload) or any(payload.find(token) >= 0 for token in path_tokens):
                problems.append(f'{rel}: checkout or build root path in compiled payload')
        dump = command('readelf', '-h', '-l', '-d', '-n', '-V', '-W', path)
        package, _, installed = rel.partition(':/')
        private = 'usr/lib/gcc/x86_64-openwrt-linux-gnu/16/32/'
        m32 = installed.startswith(('usr/lib32/', private))
        allowed = (*recipes.GCC_MULTILIB_PACKAGES.values(), *recipes.GLIBC_MULTILIB)
        declared = any(re.fullmatch(re.escape(name) + r'-[0-9][^-]*-r[0-9]+\.apk', package)
                       for name in allowed)
        if m32 != declared:
            problems.append(f'{rel}: unexpected Multilib package or path')
        machine, elf_class = ('Intel 80386', 'ELF32') if m32 else ('X86-64', 'ELF64')
        if (any(machine not in line for line in dump.splitlines() if 'Machine:' in line)
                or any(elf_class not in line for line in dump.splitlines() if 'Class:' in line)):
            problems.append(f'{rel}: unexpected {elf_class} architecture')
        prefix = 'so32:' if m32 else ''
        for interp in re.findall(r'Requesting program interpreter: ([^\]]+)', dump):
            if interp != ('/lib/ld-linux.so.2' if m32 else LOADER):
                problems.append(f'{rel}: unexpected interpreter {interp}')
        isa = re.search(r'x86 ISA needed:\s*(.*?)(?=, x86 |$)', dump, re.MULTILINE)
        if isa and re.search(r'x86-64-v[234]', isa[1]):
            problems.append(f'{rel}: non-baseline x86_64 ISA required')
        if check_hardening and magic.startswith(b'\x7fELF') and 'Dynamic section at offset' in dump:
            if check_hardening == 'pie' and 'Requesting program interpreter:' in dump and not re.search(r'\bType:\s+DYN\b', dump):
                problems.append(f'{rel}: dynamic executable is missing PIE')
            if 'GNU_RELRO' not in dump:
                problems.append(f'{rel}: missing GNU_RELRO')
            if not re.search(r'\b(?:BIND_NOW|NOW)\b', dump):
                problems.append(f'{rel}: missing BIND_NOW')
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
            versions.setdefault(prefix + name, set()).update(re.findall(r'\bName: (\S+)', definitions))
        library = None
        references = dump.partition('Version needs section')[2]
        for line in references.splitlines():
            match = re.search(r'\bFile: (\S+)', line)
            if match:
                library = prefix + match[1]
            elif library and (match := re.search(r'\bName: (\S+)', line)):
                version_needs.setdefault(rel, set()).add((library, match[1]))
        # Versioned Perl and glibc conversion plugins have a package-private
        # search directory. Verify sibling providers in this exact APK.
        for lib in sorted(needed):
            if any((directory / lib).is_file() for directory in private_dirs):
                needed.remove(lib)
        return 1, {prefix + name for name in needed}
    check_metadata = (path.suffix in ('.pc', '.cmake', '.la', '.so', '.spec')
                      or path.name in ('Config.pm', 'Config_heavy.pl', 'specs', 'gtype.state')
                      or ('/plugin/include/' in rel and path.suffix == '.h')
                      or path.name.startswith(('_sysconfigdata', '_sysconfig_vars')))
    if check_metadata or magic.startswith(b'#!'):
        with path.open('rb') as f:
            data = f.read()
        if magic.startswith(b'#!') and not check_metadata:
            if BUILD_MOUNT_LEAK.search(data) or any(token in data for token in path_tokens):
                problems.append(f'{rel}: host or build path in installed script')
            data = data.splitlines()[0]
        upstream_cmake_module = re.search(r':/usr/share/cmake-[^/]+/Modules/', rel)
        if upstream_cmake_module and rel.endswith('/FindDoxygen.cmake'):
            # An example in the upstream module's documentation.
            data = data.replace(b'OUTPUT_DIRECTORY       = /home/user/doxygen-example/build', b'')
        if rel.endswith(('/plugin/include/diagnostic.h', '/plugin/include/diagnostics/context.h')):
            # Verbatim GCC documentation for formatting chained diagnostic locations.
            data = re.sub(rb'In file included from "/usr/local/include/curses[.]h:5:\n'
                          rb'       from "/home/[^/"\n]+/src/nifty_printer[.]h:56:', b'', data)
        if re.search(r':/usr/lib/perl5/[0-9.]+/Config_heavy\.pl$', rel):
            defaults = (
                b"glibpth='/usr/shlib  /lib /usr/lib /usr/lib/386 /lib/386 /usr/ccs/lib /usr/ucblib "
                b"/usr/local/lib /lib64 /usr/lib64 /usr/local/lib64 '",
                b"locincpth='/usr/local/include /opt/local/include /usr/gnu/include /opt/gnu/include "
                b"/usr/GNU/include /opt/GNU/include'",
                b"loclibpth='/usr/local/lib /opt/local/lib /usr/gnu/lib /opt/gnu/lib /usr/GNU/lib /opt/GNU/lib'",
            )
            # Perl's Configure templates retain these platform defaults. The
            # effective include and library variables remain subject to scanning.
            data = b'\n'.join(line for line in data.splitlines() if line not in defaults)
        if ((not upstream_cmake_module and PATH_LEAK.search(data))
            or WORKSPACE_LEAK.search(data) or BUILD_MOUNT_LEAK.search(data)
            or any(token in data for token in path_tokens)):
            problems.append(f'{rel}: host or build path in installed metadata')
    return 0, set()


def scan_batch(apk, keys, files, path_tokens, *, check_hardening):
    problems, provides, needs = [], set(), {}
    versions, version_needs = {}, {}
    count = 0
    receipt = {}
    with tempfile.TemporaryDirectory(prefix='native-batch-apks.') as temp:
        for package in files:
            pkg_info = adbdump_json(apk, package)['info']
            provides.update(spec[3:].split('=')[0] for spec in pkg_info.get('provides', ())
                            if spec.startswith('so:'))
            provides.update(spec.split('=')[0] for spec in pkg_info.get('provides', ())
                            if spec.startswith('so32:'))
            receipt[package.name] = hashing.sha256_file(package)
            extracted = Path(temp) / 'payload'
            extracted.mkdir()
            command(apk, '--keys-dir', keys, 'extract', '--no-chown', '--destination', extracted, package)
            if scan_for_private_keys(extracted):
                problems.append(f'{package.name}: private key in package payload')
            for path in sorted(extracted.rglob('*')):
                rel = f'{package.name}:/{path.relative_to(extracted)}'
                objects, required = scan_payload(
                    path, rel, path_tokens, problems, versions, version_needs,
                    check_hardening=check_hardening)
                count += objects
                if required:
                    needs[rel] = required
            shutil.rmtree(extracted)
    result = {'apks': receipt, 'objects': count, 'problems': problems}
    return result, provides, needs, versions, version_needs


def audit(repo, m2_dir, repo_dir, root_manifest):
    apk = find_host_apk(repo)
    keys = native_host_root(repo) / 'keys'
    m2_manifest = json.loads((m2_dir / 'm2-manifest.json').read_text())
    installed = json.loads(root_manifest.read_text())
    m2_repo = m2_dir / 'repo'
    verify_signed_apk_repo(apk, m2_repo, keys)
    verify_signed_apk_repo(apk, repo_dir, keys)
    frozen = m2.manifest_repo_apks(m2_manifest)
    signed = m2.select_stage_apks(m2_repo, frozen, exact=True)
    if {path.name for path in signed} != set(m2_manifest['apks']):
        raise RuntimeError('M2 manifest does not match the exact frozen package selection')
    core_apks = [installed['installed_apks'][name] for name in CORE_ROOT_PACKAGES
                 if name not in BUILDER_SUPPORT]
    core_filenames = {entry['filename'] for entry in core_apks}
    for entry in core_apks:
        if hashing.sha256_file(repo_dir / entry['filename']) != entry['sha256']:
            raise RuntimeError(f'M3 root has a different signed APK: {entry["filename"]}')
    ledger = read_producers_ledger(repo_dir)
    core_origins = {adbdump_json(apk, repo_dir / name)['info'].get('origin')
                    for name in core_filenames}
    # Builder support shares origins with optional glibc and toolchain packages.
    # It must not pull those packages into the builder ABI closure.
    support = set(SUPPORT) - set(frozen)
    for name in support:
        if ledger.get(name, {}).get('track') != 'userspace':
            raise RuntimeError(f'Missing signed M3 builder support: {name}')
        if name in BUILDER_SUPPORT and installed['installed_apks'][name]['sha256'] != ledger[name]['sha256']:
            raise RuntimeError(f'M3 root has a different signed APK: {name}')
    m3_files = [repo_dir / rec['filename'] for name, rec in ledger.items()
                if rec['track'] == 'userspace'
                and (name in support or adbdump_json(apk, repo_dir / rec['filename'])['info'].get('origin') in core_origins)]
    if not core_filenames.issubset({path.name for path in m3_files}):
        raise RuntimeError('Signed userspace repository is missing M3 core packages')
    tokens = (os.fsencode(repo), os.fsencode(m2_dir), b'/work/host-gcc', b'/work/gcc-stage1',
              b'/host-ld.so', b'/host-lib', b'/bootstrap/sysroot', b'/bootstrap/wrappers/', b'/bootstrap/startup/')
    m2_result, m2_provides, m2_needs, m2_versions, m2_version_needs = scan_batch(
        apk, keys, sorted(signed), tokens,
        check_hardening='relro')
    if m2_result['apks'] != m2_manifest['apks']:
        raise RuntimeError('M2 manifest does not match the signed batch')
    m3_result, m3_provides, m3_needs, m3_versions, m3_version_needs = scan_batch(
        apk, keys, sorted(m3_files), tokens, check_hardening='pie')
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
    return {'M2': m2_result, 'M3': m3_result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS.parent)
    for name in ('m2-dir', 'repo-dir', 'root-manifest'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.repo.resolve(), args.m2_dir.resolve(), args.repo_dir.resolve(), args.root_manifest)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(any(batch['problems'] for batch in result.values()))


if __name__ == '__main__':
    sys.exit(main())
