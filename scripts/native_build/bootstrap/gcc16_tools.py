"""Fedora bootstrap-only dependencies. Never install RPMs into the host or final root."""

import json
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
from urllib.request import urlopen

from native_build.bootstrap import gcc16, parameters
from native_build.hashing import sha256_file
from native_build.m2.gcc_config import matches_x86_elf

LOCK = 'toolchain/gcc/gcc16-stage1.json'
BASE = 'https://dl.fedoraproject.org/pub/fedora/linux/updates/45/Everything/x86_64/Packages'
GCC = '16.2.1-3.fc45'
TRIPLE = 'x86_64-redhat-linux'
PRIVATE = f'lib/gcc/{TRIPLE}/16'
TOOLS = ('gnat1', 'd21', 'gnatbind', 'gnatlink', 'gnatmake', 'gnatls', 'gdc')


def sources(repo):
    locked = json.loads((repo / LOCK).read_text())
    names = {f'{name}-{GCC}.x86_64.rpm' for name in (
        'gcc', 'gcc-gnat', 'gcc-gdc', 'libgnat', 'libgnat-devel', 'libgnat-static',
        'libgphobos', 'libgphobos-static')}
    names.add(f'libgcc-{GCC}.i686.rpm')
    names.update(f'{name}-2.44-3.fc45.i686.rpm' for name in ('glibc', 'glibc-devel', 'glibc-static'))
    if set(locked) != names:
        raise ValueError('Unexpected Fedora bootstrap package set')
    return locked


def extract(repo, dl, dest, fetch=False):
    fingerprint = gcc16.metadata(repo)[0]['srpm']['fingerprint']
    locked = sources(repo)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        work = Path(temp)
        for name, digest in locked.items():
            rpm = work / name
            src = dl / name
            if fetch and not src.exists():
                with urlopen(f'{BASE}/{name[0]}/{name}', timeout=120) as data, rpm.open('wb') as output:
                    shutil.copyfileobj(data, output)
            else:
                shutil.copyfile(src, rpm)
            gcc16.checked(rpm, digest)
            gcc16.check_signature(rpm, work / 'rpmdb', gcc16.KEY, fingerprint)
            identity = subprocess.check_output(['rpm', '-qp', '--qf', '%{NEVRA}', rpm],
                                               env=gcc16.ENV, text=True)
            if identity + '.rpm' != name:
                raise ValueError(f'Wrong RPM identity: {identity}')
            root = dest / name.split('.')[-2]
            root.mkdir(parents=True, exist_ok=True)
            with subprocess.Popen(['rpm2cpio', rpm], stdout=subprocess.PIPE, env=gcc16.ENV) as proc:
                subprocess.run(['cpio', '-id', '--quiet', '--no-absolute-filenames', '--no-preserve-owner'],
                               cwd=root, stdin=proc.stdout, check=True, env=gcc16.ENV)
                if proc.wait():
                    raise RuntimeError(f'Cannot extract {name}')
            if fetch and not src.exists():
                with src.open('xb') as output, rpm.open('rb') as data:
                    shutil.copyfileobj(data, output)
    return locked


def verify(driver, sysroot):
    runtime = driver / 'runtime'
    for name in ('adalib', 'adainclude'):
        link = driver / 'startup' / name
        if not link.is_symlink() or link.readlink() != Path('..') / PRIVATE / name:
            raise ValueError(f'Invalid GNAT startup library path: {link}')

    for tool in TOOLS:
        path = driver / 'bin' / tool
        if not path.is_file() or not path.stat().st_mode & 0o111:
            raise ValueError(f'Missing Stage 1 bootstrap tool: {tool}')
        with path.with_suffix('.elf').open('rb') as stream:
            if not matches_x86_elf(stream.read(20), m32=False):
                raise ValueError(f'Wrong Stage 1 bootstrap architecture: {tool}')
        dump = subprocess.check_output(['readelf', '-dW', path.with_suffix('.elf')], env=gcc16.ENV, text=True)
        for name in re.findall(r'\(NEEDED\).*?\[(.*?)\]', dump):
            lib = runtime / name
            if not lib.is_file() or not lib.resolve().is_relative_to(runtime.resolve()):
                raise ValueError(f'Missing bootstrap runtime for {tool}: {name}')
    for name in ('adainclude/system.ads', 'adalib/libgnat.a', 'include/d/object.d', 'libgphobos.a'):
        if not (driver / PRIVATE / name).is_file():
            raise ValueError(f'Missing bootstrap input: {name}')
    for name in ('stubs-32.h', 'lib-names-32.h'):
        if not (sysroot / 'usr/include/gnu' / name).is_file():
            raise ValueError(f'Missing i686 glibc header: {name}')
    for name in parameters.HANDOFF_CRT:
        link = driver / 'startup/32' / name
        if not link.is_symlink() or link.readlink() != Path('/usr/lib32') / name:
            raise ValueError(f'Invalid i686 glibc startup path: {name}')
    for name in ('crtbegin.o', 'crtend.o'):
        with (driver / 'startup/32' / name).open('rb') as stream:
            if not matches_x86_elf(stream.read(20), m32=True):
                raise ValueError(f'Wrong Stage 1 CRT architecture: {name}')
    for name in (*parameters.HANDOFF_CRT, 'libc.so.6', 'ld-linux.so.2', 'libgcc_s.so.1'):
        with (sysroot / 'usr/lib32' / name).open('rb') as stream:
            if not matches_x86_elf(stream.read(20), m32=True):
                raise ValueError(f'Wrong bootstrap i686 ABI: {name}')

    cache = subprocess.check_output(['/usr/bin/ldconfig', '-p', '-C', sysroot / 'etc/ld.so.cache'],
                                    env=gcc16.ENV, text=True)
    for name in ('libc.so.6', 'libgcc_s.so.1'):
        if f'=> /usr/lib32/{name}\n' not in cache:
            raise ValueError(f'Missing i686 loader cache entry: {name}')


def install(repo, driver, sysroot, *, fetch=False):
    with tempfile.TemporaryDirectory(dir=driver.parent) as tmp:
        root = Path(tmp)
        locked = extract(repo, repo / 'dl', root, fetch)
        usr = root / 'x86_64/usr'
        private = driver / PRIVATE
        private.mkdir(parents=True)
        for name in ('adainclude', 'adalib', 'include/d'):
            shutil.copytree(usr / PRIVATE / name, private / name, symlinks=True)
        for name in ('libgphobos.a', 'libgdruntime.a', 'libgphobos.spec'):
            shutil.copy2(usr / PRIVATE / name, private / name)
        startup32 = driver / 'startup/32'
        startup32.mkdir()
        # Fedora searches ../lib for -m32 ahead of a bare -B/usr/lib32/.
        # Mirror the private 64-bit prefix so every CRT has an ABI-specific path.
        for name in parameters.HANDOFF_CRT:
            (startup32 / name).symlink_to(Path('/usr/lib32') / name)
        for name in ('libgcc.a', 'libgcc_eh.a', 'crtbegin.o', 'crtbeginS.o', 'crtbeginT.o',
                     'crtend.o', 'crtendS.o'):
            shutil.copy2(usr / PRIVATE / '32' / name, startup32 / name)
        (startup32 / 'libgcc_s_asneeded.so').write_text('INPUT ( AS_NEEDED ( -lgcc_s ) )\n')
        # gcc/ada/gcc-interface/Make-lang.in derives adalib from -print-libgcc-file-name.
        for name in ('adainclude', 'adalib'):
            (driver / 'startup' / name).symlink_to(Path('..') / PRIVATE / name)
        for name in ('libgnat', 'libgnarl'):
            for link in (private / 'adalib').glob(name + '*.so'):
                link.unlink()
        for name in ('libgnat-16.so', 'libgnarl-16.so', 'libgdruntime.so.7', 'libgphobos.so.7'):
            shutil.copy2(usr / 'lib64' / name, driver / 'runtime' / name)
        shutil.copy2(driver / 'startup/libgcc_s.so.1', driver / 'runtime')
        bindir = driver / 'bin'
        base = parameters.DRIVER_PATH
        for name in TOOLS:
            src = usr / ('libexec/gcc/' + TRIPLE + '/16' if name in ('gnat1', 'd21') else 'bin') / name
            shutil.copy2(src, bindir / (name + '.elf'))
            args = parameters.driver_command(name)
            if name == 'gdc':
                args += ['--sysroot=/', '-fno-use-linker-plugin', f'-B{base}/startup/',
                         f'-B{base}/bin/', '-B/usr/bin/', f'-specs={base}/link.specs']
                args.extend([f'-B{base}/{PRIVATE}/', f'-L{base}/{PRIVATE}', '-nostdinc', f'-I{base}/{PRIVATE}/include/d',
                             '-static-libphobos'])
            wrapper = bindir / name
            wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(args) + ' "$@"\n')
            wrapper.chmod(0o755)
        (bindir / 'gnatgcc').symlink_to('gcc')
        for name in ('gcc', 'g++'):
            wrapper = bindir / name
            command = wrapper.read_text().split('exec ', 1)[1]
            command = command.replace(' "$@"', f' -B{base}/{PRIVATE}/ "$@"')
            # Top-level configure checks -m32 before xgcc exists.
            # GNAT uses -nostdinc to suppress its Ada runtime, too.
            ada = command.replace(' -nostdinc ', f' -I{base}/{PRIVATE}/adainclude ')
            wrapper.write_text('#!/bin/sh\nfor opt do\n  case "$opt" in\n'
                               + '    ada|-xada|*.adb|*.ads) exec ' + ada.rstrip() + ' ;;\n'
                               + '  esac\ndone\nexec ' + command)
        specs = driver / 'link.specs'
        specs.write_text(specs.read_text().replace(
            f'-L/usr/lib -L{base}/startup',
            f'%{{m32:-L/usr/lib32 -L{base}/startup/32;:-L/usr/lib -L{base}/startup}}'))
        src = root / 'i686/usr'
        lib = sysroot / 'usr/lib32'
        lib.mkdir()
        shutil.copy2(root / 'i686/lib/libgcc_s.so.1', lib)
        for path in (src / 'lib').iterdir():
            if path.is_dir() or path.name.startswith('libgcc_s-'):
                continue
            if path.name.endswith(('.a', '.o', '.so')) or '.so.' in path.name:
                if path.is_symlink() and not path.resolve().is_relative_to(src.resolve()):
                    raise ValueError(f'External i686 RPM link: {path}')
                shutil.copy2(path, lib / path.name)
        (lib / 'libgcc_s.so').symlink_to('libgcc_s.so.1')
        for name in ('libc.so', 'libm.so', 'libm.a'):
            path = lib / name
            data = path.read_bytes()
            if not data.startswith((b'\x7fELF', b'!<arch>')):
                path.write_bytes(data.replace(b'/usr/lib/', b'').replace(b'/lib/', b''))
        (sysroot / 'usr/lib/ld-linux.so.2').symlink_to('../lib32/ld-linux.so.2')
        for name in ('stubs-32.h', 'lib-names-32.h'):
            shutil.copy2(src / 'include/gnu' / name, sysroot / 'usr/include/gnu')
        # Fedora's i686 loader searches /lib, which holds ELF64 here.
        (sysroot / 'etc').mkdir(exist_ok=True)
        subprocess.run(['unshare', '-Ur', '/usr/bin/ldconfig', '-r', sysroot, '-i', '-X',
                        '-f', '/dev/null', '/usr/lib32'], env=gcc16.ENV, check=True)
        verify(driver, sysroot)
        receipt = dict(rpms=locked, tools={name: sha256_file(bindir / (name + '.elf')) for name in TOOLS})
        (driver / 'bootstrap-rpms.json').write_text(json.dumps(receipt, indent=2) + '\n')
        return receipt
