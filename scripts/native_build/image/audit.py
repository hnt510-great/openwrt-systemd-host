"""Check the packaged module tree, Kbuild helpers and ELF dependencies."""

from __future__ import annotations

import kbuild_helpers
import re
import struct
import tempfile
from pathlib import Path

from native_build.image.common import run
from native_build.kernel.decision import release_series


KBUILD_HELPERS = kbuild_helpers.HELPERS
KBUILD_LOADER = kbuild_helpers.LOADER


def check_helper_libraries(dependencies):
    # Linux 7.4 also installs gen_init_cpio under scripts/. It is not an
    # external module build tool and must not add undeclared dependencies.
    packaged = set().union(*(libs for name, libs in dependencies.items() if name in KBUILD_HELPERS))
    extra = dependencies.get('scripts/gen_init_cpio', set()) - packaged
    if extra:
        raise RuntimeError(f'Uncovered gen_init_cpio dependencies: {sorted(extra)}')


def inspect_elf_header(path: Path) -> tuple[bool, int | None]:
    with path.open('rb') as f:
        hdr = f.read(20)
    if len(hdr) < 18 or hdr[:4] != b'\x7fELF':
        return False, None
    endian = '<' if hdr[5] == 1 else '>'
    e_type = struct.unpack(endian + 'H', hdr[16:18])[0]
    return True, e_type


def audit_kbuild_helpers(
    host_apk: Path, pub_keys_dir: Path, headers_apk: Path, libc_apk: Path,
    dest: Path, kernel_release: str, entries=(),
) -> int:
    headers = dest / 'headers'
    libc = dest / 'libc'
    for apk, directory in ((headers_apk, headers), (libc_apk, libc)):
        directory.mkdir()
        run([host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', directory, apk], capture=True)
    libraries = {}
    for name in ('libc.so.6', Path(KBUILD_LOADER).name):
        versions = run(['readelf', '-VW', libc / 'usr/lib' / name], capture=True)
        definitions = versions.partition('Version definition section')[2].partition('Version needs section')[0]
        libraries[name] = set(re.findall(r'\bName: (\S+)', definitions)) - {'GLIBC_PRIVATE'}

    extracted = set()
    prefix = f'usr/src/linux-headers-{kernel_release}/'
    allowed = KBUILD_HELPERS
    if release_series(kernel_release) >= (7, 4):
        allowed = allowed | {'scripts/gen_init_cpio'}
    helpers = {}
    for path in sorted(headers.rglob('*')):
        if path.is_symlink() or not path.is_file():
            continue
        is_elf, elf_type = inspect_elf_header(path)
        if not is_elf:
            continue
        rel = path.relative_to(headers).as_posix()
        if not rel.startswith(prefix) or rel.removeprefix(prefix) not in allowed or elf_type not in (2, 3):
            raise RuntimeError(f'Unexpected ELF in {headers_apk.name}: {rel}')
        metadata = run(['readelf', '-hldVW', path], capture=True)
        interpreter = re.findall(r'Requesting program interpreter: ([^\]]+)', metadata)
        needed = set(re.findall(r'\(NEEDED\).*?\[(.*?)\]', metadata))
        for name in sorted(needed - libraries.keys()):
            if name not in kbuild_helpers.LIBRARIES:
                raise RuntimeError(f'{rel} requires unapproved library {name}')
            try:
                entry = kbuild_helpers.provider(entries, name)
            except ValueError as error:
                raise RuntimeError(f'{rel}: {error}') from error
            directory = dest / entry['name']
            if directory not in extracted:
                directory.mkdir()
                run([host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', directory,
                     entry['path']], capture=True)
                extracted.add(directory)
            library_path = (directory / 'usr/lib' / name).resolve(strict=True)
            if not library_path.is_relative_to(directory):
                raise RuntimeError(f'{rel}: {name} resolves outside its signed provider')
            versions = run(['readelf', '-VW', library_path], capture=True)
            definitions = versions.partition('Version definition section')[2].partition('Version needs section')[0]
            libraries[name] = set(re.findall(r'\bName: (\S+)', definitions))
        if (interpreter != [KBUILD_LOADER] or not needed <= libraries.keys()
                or not re.search(r'Machine:\s+Advanced Micro Devices X86-64', metadata)
                or re.search(r'\((?:RPATH|RUNPATH)\)', metadata)):
            raise RuntimeError(f'Incompatible Kbuild ELF in {headers_apk.name}: {rel}')
        library = ''
        for line in metadata.partition('Version needs section')[2].splitlines():
            if match := re.search(r'\bFile: (\S+)', line):
                library = match[1]
            if (match := re.search(r'\bName: (\S+)', line)) and match[1] not in libraries.get(library, ()):
                raise RuntimeError(f'{rel} requires unsupported {library} version {match[1]}')
        if re.search(rb'/(?:home|root|tmp)/[^\x00 ]+|/(?:staging_dir|build_dir)/|'
                     rb'/usr/(?:local/(?:lib|include)|(?:lib|include)/x86_64-linux-gnu)/',
                     path.read_bytes()):
            raise RuntimeError(f'Host path in Kbuild helper: {rel}')
        helpers[rel.removeprefix(prefix)] = needed
    check_helper_libraries(helpers)
    missing = {'scripts/basic/fixdep', 'scripts/mod/modpost', 'tools/objtool/objtool'} - helpers.keys()
    if missing:
        raise RuntimeError(f'Missing Kbuild helpers in {headers_apk.name}: {sorted(missing)}')
    return len(helpers)


def audit_track1_payloads(
    host_apk: Path,
    pub_keys_dir: Path,
    track1_apks: list[Path],
    kernel_release: str,
    headers_apk: Path | None = None,
    libc_apk: Path | None = None, entries=(),
) -> dict[str, int]:
    """Audit kernel, bare-metal GRUB and prepared Kbuild ELF payloads."""
    counts = {'kmod_ko_elf': 0, 'grub_mod_elf': 0}
    with tempfile.TemporaryDirectory(prefix='native-image-t1-audit.') as td:
        ext_dir = Path(td) / 'kernel'
        ext_dir.mkdir()
        run(
            [host_apk, 'extract', '--keys-dir', pub_keys_dir, '--destination', ext_dir, *track1_apks],
            capture=True,
        )
        mod_prefixes = (
            f'usr/lib/modules/{kernel_release}/',
            f'lib/modules/{kernel_release}/',
        )
        grub_prefix = 'usr/share/openwrt-kernel/grub/'
        for p in sorted(ext_dir.rglob('*')):
            if p.is_symlink() or not p.is_file():
                continue
            is_elf, e_type = inspect_elf_header(p)
            if not is_elf:
                continue
            rel = p.relative_to(ext_dir).as_posix()
            if e_type == 1 and rel.startswith(mod_prefixes) and rel.endswith('.ko'):
                counts['kmod_ko_elf'] += 1
                continue
            if e_type == 1 and rel.startswith(grub_prefix) and rel.endswith('.mod'):
                counts['grub_mod_elf'] += 1
                continue
            raise RuntimeError(
                f'Track 1 ELF payload audit violation: {rel} has e_type={e_type} '
                '(only ET_REL .ko kernel modules and GRUB bare-metal .mod assets are allowed in Track 1)'
            )
        if headers_apk is not None:
            if libc_apk is None:
                raise RuntimeError('Kbuild helper audit requires the signed target libc APK')
            counts['kbuild_helper_elf'] = audit_kbuild_helpers(
                host_apk, pub_keys_dir, headers_apk, libc_apk, Path(td), kernel_release, entries,
            )
    return counts
