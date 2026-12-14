"""Build the temporary x86_64 sysroot for the native host-GCC bootstrap."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import time

from native_build.apk import adbdump_json
from native_build.bootstrap import seed
from native_build.compat import load_script
from native_build.m2 import toolchain as m2
from native_build.root.policy import M1_SCAFFOLD_EXACT
from native_build.root.repository.imports import lookup_packageinfo_sources

TARGET = 'x86_64-openwrt-linux-gnu'
CC = '/usr/bin/gcc'
CXX = '/usr/bin/g++'
BOOTSTRAP = '/bootstrap'
SYSROOT = f'{BOOTSTRAP}/sysroot'


def target_environment():
    return {'PATH': f'{BOOTSTRAP}/wrappers:{BOOTSTRAP}/binutils/{TARGET}/bin:/usr/bin:/bin',
            'CC': f'{BOOTSTRAP}/wrappers/gcc', 'CXX': f'{BOOTSTRAP}/wrappers/g++',
            'PKG_CONFIG': '/usr/bin/pkgconf', 'PKG_CONFIG_SYSROOT_DIR': SYSROOT,
            'PKG_CONFIG_LIBDIR': f'{SYSROOT}/usr/lib/pkgconfig:{SYSROOT}/usr/share/pkgconfig',
            'CONFIG_SITE': '/dev/null', 'CCACHE_DISABLE': '1'}


DRIVER_PATH = '/work/host-gcc'
STARTUP = ('Scrt1.o', 'crt1.o', 'rcrt1.o', 'crti.o', 'crtn.o')
HANDOFF_CRT = (*STARTUP, 'gcrt1.o')


def glibc_command(host_triple, tools):
    env = {'CC': f'{CC} --sysroot={SYSROOT} -B{tools}', 'BUILD_CC': CC,
           'CFLAGS': '-O2', 'libc_cv_slibdir': '/usr/lib', 'libc_cv_rtlddir': '/lib64',
           'use_ldconfig': 'no', 'libc_cv_ssp': 'no', 'libc_cv_ssp_strong': 'no'}
    return [
        f'--build={host_triple}', f'--host={TARGET}',
        '--prefix=/usr', '--libdir=/usr/lib', '--sysconfdir=/etc',
        f'--with-headers={SYSROOT}/usr/include', '--enable-kernel=6.6.0',
        '--disable-profile', '--disable-werror', '--without-gd', '--without-cvs',
    ], env


def driver_command(name):
    bootstrap_path = DRIVER_PATH
    common = ['--sysroot=/', '-fno-use-linker-plugin', f'-B{bootstrap_path}/startup/',
              f'-B{bootstrap_path}/bin/', '-B/usr/bin/', f'-specs={bootstrap_path}/link.specs',
              '-nostdinc', '-isystem', f'{bootstrap_path}/internal-headers',
              '-isystem', '/usr/include']
    loader = [f'{bootstrap_path}/runtime/ld-linux-x86-64.so.2',
              '--library-path', f'{bootstrap_path}/runtime']
    extra = []
    if name == 'g++':
        extra = ['-nostdinc++', '-isystem', f'{bootstrap_path}/cxx-headers',
                 '-isystem', f'{bootstrap_path}/cxx-headers/{TARGET}',
                 '-isystem', f'{bootstrap_path}/cxx-headers/backward']
    flags = extra + common if name in ('gcc', 'g++') else []
    return [*loader, f'{bootstrap_path}/bin/{name}.elf', *flags]


def handoff_command(repo, config, seed_dir, gcc_source, work, gcc_build, glibc_src, jobs):
    host_gcc = '/work/gcc-stage1'
    runtime = f'{host_gcc}/{TARGET}'
    c = f'{host_gcc}/gcc/xgcc -B{host_gcc}/gcc/ -B{runtime}/libgcc/'
    cxx = (
        f'{host_gcc}/gcc/xg++ -B{host_gcc}/gcc/ -B{runtime}/libgcc/ -nostdinc++ '
        f'-isystem {runtime}/libstdc++-v3/include '
        f'-isystem {runtime}/libstdc++-v3/include/{TARGET} '
        '-isystem /work/src/libstdc++-v3/libsupc++ '
        f'-L{runtime}/libstdc++-v3/src/.libs'
    )
    makefile = (
        'nonshared_stamps := $(addprefix $(common-objpfx),$(addsuffix /stamp.oS,$(subdirs)))\n'
        '$(nonshared_stamps): $(common-objpfx)%/stamp.oS: | csu/subdir_lib\n'
        '\t$(MAKE) -r -C $* $@\n'
    )
    command = [
        '/usr/bin/python3', str(repo / 'scripts/native-pkg.py'), '--repo', str(repo),
        '--stage', 'm1', '--seed-dir', str(seed_dir), '--config', str(config),
        '--profile', 'glibc', '--src-dir', str(gcc_source), '--build-dir', str(work),
        '--extra-ro-bind', f'{gcc_build}:{host_gcc}', '--extra-ro-bind', f'{glibc_src}:/work/glibc-src',
        '--ro-src', '--script',
        f"""
        export CC={shlex.quote(c)} CXX={shlex.quote(cxx)} BUILD_CC={shlex.quote(c)}
        export LD_LIBRARY_PATH={runtime}/libstdc++-v3/src/.libs:{runtime}/libgcc
        printf '#include <stdio.h>\nint main(void) {{ return puts("STAGE1_C_OK") < 0; }}\n' > stage1.c
        printf '#include <string>\n#include <stdexcept>\nint main() {{ try {{ throw std::string("ok"); }} catch (const std::string &s) {{ return s.size() != 2; }} }}\n' > stage1.cc
        $CC -v -H -Wl,-t stage1.c -o stage1-c
        $CXX -v -H -Wl,-t stage1.cc -o stage1-cxx
        ./stage1-c
        ./stage1-cxx
        libc_cv_slibdir=/usr/lib libc_cv_rtlddir=/lib64 use_ldconfig=no \
          /work/glibc-src/configure --build={TARGET} --host={TARGET} --prefix=/usr \
            --libdir=/usr/lib --with-headers=/usr/include --enable-kernel=6.6.0 \
            --disable-profile --disable-werror --without-gd --without-cvs
        /usr/bin/make -r -j{jobs} -C /work/glibc-src objdir=/work/build -f Makefile -f /work/build/handoff.mk /work/build/libc_nonshared.a
        """,
    ]
    return makefile, command


def bootstrap_inputs():
    # Version non-parametric changes to tool selection, mount precedence and staging here.
    makefile, command = handoff_command(Path('<repo>'), '<config>', '<seed>', '<src>',
                                        '<work>', '<build>', '<glibc>', '<jobs>')
    return {
        'target': TARGET, 'environment': target_environment(),
        'driver': {name: driver_command(name) for name in ('gcc', 'g++', 'cc1', 'cc1plus', 'collect2')},
        'glibc': glibc_command('<host>', '/work/binutils/' + TARGET + '/bin/'),
        'startup': STARTUP, 'crt': HANDOFF_CRT, 'handoff_makefile': makefile,
        'handoff_command': command, 'sysroot_version': 1, 'sandbox_version': 1,
        'overlay_packages': m2.overlay_packages(), 'overlay_version': 1,
    }


def package_sandbox(base, work, env, command, *, ro_binds, rw_binds, chdir, sysroot):
    for name in ('wrappers/gcc', 'wrappers/g++', 'sysroot/usr/lib/libc.so',
                 'sysroot/usr/lib/ld-linux-x86-64.so.2'):
        if not (base / name).is_file():
            raise RuntimeError(f'M1 host-gcc package stage is missing {base / name}')
    cmd = ['/usr/bin/bwrap', '--unshare-user', '--unshare-net', '--unshare-pid',
           '--die-with-parent',
           '--symlink', 'usr/bin', '/bin', '--ro-bind', str(sysroot / 'usr/lib/ld-linux-x86-64.so.2'),
           '/lib64/ld-linux-x86-64.so.2',
           '--symlink', 'usr/lib', '/lib',
           '--ro-bind-try', '/etc/alternatives', '/etc/alternatives',
           '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp',
           *(arg for name in ('wrappers', 'binutils', 'startup', 'cxx-headers', 'internal-headers')
             for arg in ('--ro-bind', str(base / name), f'{BOOTSTRAP}/{name}')),
           '--ro-bind', str(sysroot), SYSROOT, '--ro-bind', str(sysroot / 'usr/lib'), '/usr/lib',
           *(arg for host_file, destination in json.loads((base / 'host-tool-mounts.json').read_text())
             for arg in ('--ro-bind', host_file, destination)),
           '--bind', str(work), '/work']
    for option, binds in (('--ro-bind', ro_binds), ('--bind', rw_binds)):
        for source, target in binds:
            cmd.extend((option, str(source), target))
    cmd.extend(('--chdir', chdir, '--clearenv'))
    for name, value in (env | target_environment()).items():
        cmd.extend(('--setenv', name, value))
    return cmd + ['--', *command]


def file_receipt(directory: Path) -> dict:
    files = {}
    for path in sorted(directory.rglob('*')):
        relative = path.relative_to(directory).as_posix()
        if path.is_symlink():
            files[relative] = {'link': str(path.readlink())}
        elif path.is_file():
            files[relative] = {'sha256': seed.sha256_file(path)}
    return files


class MissingProvider(RuntimeError):
    """A scaffold dependency has no provider in a completed wave."""


class Bootstrap:
    def __init__(self, repo: Path, config: Path, output: Path, jobs: int):
        self.repo = repo
        self.config = config
        self.output = output
        self.jobs = jobs
        self.logs = output / 'logs'
        self.logs.mkdir(parents=True, exist_ok=True)
        self.log = self.logs / 'm1-sysroot.log'
        self.sysroot = output / 'sysroot'
        self.libdir = self.sysroot / 'usr/lib'
        self.libdir.mkdir(parents=True, exist_ok=True)
        self.env = {'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C',
                    'HOME': '/tmp', 'CONFIG_SITE': '/dev/null', 'CCACHE_DISABLE': '1'}
        self.host_triple = subprocess.check_output([CC, '-dumpmachine'], text=True).strip()
        if self.host_triple.split('-', 1)[0] != 'x86_64' or self.host_triple == TARGET:
            raise RuntimeError(f'M1 host-gcc requires a separate x86_64 GCC, found {self.host_triple}')
        self.initial_identity = self.source_record(repo)
        self.inputs_file = self.output / 'sysroot-sources.json'
        self.sources = json.loads(self.inputs_file.read_text()) if self.inputs_file.is_file() else {}

    def run(self, cwd: Path, args, env=None, *, log=None):
        """Give build tools a stable workspace without exposing other checkouts."""
        env = self.env | (env or {})
        command = [
            '/usr/bin/bwrap', '--unshare-user', '--unshare-net', '--unshare-pid',
            '--die-with-parent', '--ro-bind', '/usr', '/usr',
            '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib64', '/lib64',
            '--symlink', 'usr/lib', '/lib',
            '--ro-bind-try', '/etc/alternatives', '/etc/alternatives', '--dev', '/dev', '--proc', '/proc',
            '--tmpfs', '/tmp', '--bind', str(self.output), '/work',
            '--ro-bind', str(self.output), BOOTSTRAP,
            '--ro-bind', str(self.repo / 'dl'), '/downloads',
            '--chdir', self.path(cwd), '--clearenv',
        ]
        for name, value in env.items():
            command.extend(('--setenv', name, value))
        command.extend(('--', *args))
        log = log or self.log
        with log.open('a') as stream:
            stream.write(f'\n$ {shlex.join(command)}\n')
            stream.flush()
            started = time.monotonic()
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
            stream.write(f'\nexit={result.returncode} elapsed={time.monotonic() - started:.3f}s\n')
        if result.returncode:
            raise RuntimeError(f'M1 host-gcc failed running {shlex.join(args)}. See {log}')

    def path(self, path: Path) -> str:
        return '/work/' + path.relative_to(self.output).as_posix()

    def inputs(self, spec) -> tuple[dict, dict]:
        inputs = m2.effective_build_inputs(self.repo, self.config, (spec,), root_stage='m1')['packages'][spec.target]
        fields = dict(line.split('=', 1) for line in inputs['make'].splitlines()
                      if '=' in line and line and not line[0].isspace())
        return fields, inputs

    @staticmethod
    def source_record(repo):
        def git(directory, *argv):
            return subprocess.check_output(['git', '-C', str(directory), *argv], text=True).strip()

        trees = {'main': repo}
        trees.update({str(path.relative_to(repo)): path
                      for path in sorted((repo / 'feeds').iterdir())
                      if path.is_dir() and (path / '.git').exists()})
        revisions = {name: {'commit': git(path, 'rev-parse', 'HEAD'),
                            'tracked_diff_sha256': hashlib.sha256(subprocess.check_output(
                                ['git', '-C', str(path), 'diff', '--binary', 'HEAD', '--'])).hexdigest()}
                     for name, path in trees.items()}
        for name, tree in trees.items():
            paths = subprocess.check_output(
                ['git', '-C', str(tree), 'ls-files', '--others', '--exclude-standard', '-z', '--',
                 *(['scripts', 'include', 'package', 'configs', 'toolchain', 'tools'] if name == 'main'
                   else ['.'])]).split(b'\0')
            revisions[name]['untracked_inputs'] = {
                str(path): seed.sha256_file(tree / path) for raw in paths if raw
                if (path := Path(raw.decode())) and (tree / path).is_file()}
        tools = {}
        for name in ('gcc', 'g++', 'ar', 'as', 'ld', 'make', 'bash', 'bison', 'perl', 'python3',
                     'readelf', 'bwrap', 'tar'):
            tool = Path('/usr/bin', name).resolve()
            version_arg = '-V' if name == 'perl' else '--version'
            version = subprocess.check_output([str(tool), version_arg], text=True, stderr=subprocess.STDOUT)
            tools[name] = {'path': str(tool), 'sha256': seed.sha256_file(tool),
                           'version': next(line for line in version.splitlines() if line.strip())}
        return {'revisions': revisions, 'submodules': git(repo, 'submodule', 'status'),
                'tools': tools, 'bootstrap_script_sha256': seed.sha256_file(Path(__file__))}

    def unpack(self, spec, *, patches=True) -> Path:
        fields, inputs = self.inputs(spec)
        archive = self.repo / 'dl' / fields['PKG_SOURCE']
        if not archive.is_file():
            raise RuntimeError(f'M1 {spec.target} needs locked source {archive}')
        digest = seed.sha256_file(archive)
        if digest != inputs['source_sha256']:
            raise RuntimeError(f'M1 {spec.target} source digest mismatch: {archive}')
        src = self.output / 'sources' / fields['PKG_NAME']
        if src.exists():
            raise RuntimeError(f'M1 source directory already exists: {src}')
        src.mkdir(parents=True)
        self.run(src, ['tar', '--extract', '--file', f'/downloads/{archive.name}',
                       '--strip-components=1'])
        if patches:
            patch_dir = self.repo / fields['PATCH_DIR']
            if not patch_dir.is_dir():
                patch_dir = self.repo / spec.target / fields['PATCH_DIR']
            for entry, digest in inputs['patches']:
                path = patch_dir / entry.split()[0]
                destination = self.output / 'patches' / fields['PKG_NAME'] / path.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(path.read_bytes())
                if seed.sha256_file(destination) != digest:
                    raise RuntimeError(f'M1 patch changed during preparation: {path}')
                self.run(src, ['patch', '-p1', '-i', self.path(destination)])
        self.sources[archive.name] = inputs
        self.inputs_file.write_text(json.dumps(self.sources, indent=2, sort_keys=True) + '\n')
        return src

    def headers(self):
        uapi, *_ = m2.m2_2_specs()
        src = self.unpack(uapi)
        self.run(src, ['make', f'-j{self.jobs}', 'ARCH=x86', f'HOSTCC={CC}',
                       'INSTALL_HDR_PATH=/work/sysroot/usr', 'headers_install'])

    def binutils(self):
        spec = m2.m2_2_specs()[3][0]
        src = self.unpack(spec)
        build = self.output / 'binutils-build'
        build.mkdir()
        self.run(build, [
            self.path(src / 'configure'), f'--prefix={self.path(self.output / "binutils")}',
            f'--target={TARGET}', f'--with-sysroot={SYSROOT}', '--disable-nls',
            '--disable-werror', '--disable-gdb', '--disable-gprofng', '--disable-sim',
            '--without-zstd', '--without-debuginfod', '--disable-gold',
        ], {'CC': CC, 'CXX': CXX})
        self.run(build, ['make', f'-j{self.jobs}', 'INFO_DEPS='])
        self.run(build, ['make', 'INFO_DEPS=', 'install'])

    def glibc(self):
        spec = m2.m2_2_specs()[1]
        src = self.unpack(spec)
        self.build_glibc(src)

    def build_glibc(self, src: Path):
        build = self.output / 'glibc-build'
        build.mkdir()
        tools = self.path(self.output / 'binutils' / TARGET / 'bin') + '/'
        args, env = glibc_command(self.host_triple, tools)
        self.run(build, [self.path(src / 'configure'), *args], env)
        self.run(build, ['make', f'-j{self.jobs}'])
        self.run(build, ['make', 'install_root=/work/sysroot', 'install'])
        for name in ('libc.so', 'libm.so', 'libm.a'):
            script = self.libdir / name
            script.write_text(script.read_text().replace('/usr/lib/', '').replace('/lib64/', ''))
        self.merge_usr()

    def merge_usr(self):
        for name, target in {'lib': 'usr/lib', 'lib64': 'usr/lib', 'bin': 'usr/bin',
                             'sbin': 'usr/sbin', 'usr/lib64': 'lib'}.items():
            path = self.sysroot / name
            destination = path.parent / target
            if path.is_symlink() and path.readlink() == Path(target):
                continue
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                for item in path.iterdir():
                    item.rename(destination / item.name)
                path.rmdir()
            path.symlink_to(target)
        for name in ('dev', 'proc', 'tmp', 'work'):
            (self.sysroot / name).mkdir(exist_ok=True)


    def compiler(self):
        """Select only explicit sysroot paths for target inputs."""
        wrappers = self.output / 'wrappers'
        wrappers.mkdir(exist_ok=True)
        startup = self.output / 'startup'
        startup.mkdir(exist_ok=True)
        self.host_runtime = {}
        for name in ('crtbegin.o', 'crtbeginS.o', 'crtbeginT.o', 'crtend.o', 'crtendS.o',
                     'libgcc.a', 'libgcc_eh.a', 'libgcc_s.so.1'):
            path = Path(subprocess.check_output([CC, f'-print-file-name={name}'], text=True).strip())
            if not path.is_file():
                raise RuntimeError(f'M1 host GCC startup file missing: {name}')
            shutil.copyfile(path, startup / name)
            self.host_runtime[name] = {'path': str(path.resolve()), 'sha256': seed.sha256_file(path)}
        (startup / 'libgcc_s.so').unlink(missing_ok=True)
        (startup / 'libgcc_s.so').symlink_to('libgcc_s.so.1')
        (self.output / 'host-gcc-startup.json').write_text(
            json.dumps(self.host_runtime, indent=2, sort_keys=True) + '\n')

        (startup / 'libgcc_s_asneeded.so').write_text('INPUT ( AS_NEEDED ( -lgcc_s ) )\n')
        for name in STARTUP:
            (startup / name).unlink(missing_ok=True)
            (startup / name).symlink_to(f'../sysroot/usr/lib/{name}')

        self.internal_headers = subprocess.check_output(
            [CC, '-print-file-name=include'], text=True).strip()
        shutil.copytree(self.internal_headers, self.output / 'internal-headers', dirs_exist_ok=True)
        spec = wrappers / 'link.specs'
        default_specs = subprocess.check_output([CC, '-dumpspecs'], text=True)
        gcc_spec = default_specs.split('*libgcc:\n', 1)[1].split('\n', 1)[0]
        sequence = default_specs.split('*link_gcc_c_sequence:\n', 1)[1].split('\n', 1)[0]
        sequence = sequence.replace("%{!fno-link-libatomic:-latomic_asneeded}", "")
        spec.write_text(f'*link_libgcc:\n-L{SYSROOT}/usr/lib -L/bootstrap/startup\n\n'
                        f'*libgcc:\n{gcc_spec}\n\n'
                        f'*link_gcc_c_sequence:\n{sequence}\n')
        common = [
            f'--sysroot={SYSROOT}', '-B/bootstrap/startup/', f'-B/bootstrap/binutils/{TARGET}/bin/',
            '-specs=/bootstrap/wrappers/link.specs', '-nostdinc', '-isystem', '/bootstrap/internal-headers',
            '-isystem', f'{SYSROOT}/usr/include', f'-Wl,-rpath-link,{SYSROOT}/usr/lib',
        ]
        for name, driver in (('gcc', CC), ('g++', CXX)):
            extra = []
            if name == 'g++':
                extra = ['-nostdinc++', '-isystem', '/bootstrap/cxx-headers',
                         '-isystem', f'/bootstrap/cxx-headers/{TARGET}',
                         '-isystem', '/bootstrap/cxx-headers/backward']
            wrapper = wrappers / name
            wrapper.write_text(f'#!/bin/sh\nexec {shlex.join([driver, *extra, *common])} "$@"\n')
            wrapper.chmod(0o755)
        for name, driver in (('cc', 'gcc'), ('c++', 'g++')):
            (wrappers / name).unlink(missing_ok=True)
            (wrappers / name).symlink_to(driver)

    def runtime(self):
        # Standalone libstdc++ uses generated build-tree headers. Its build
        # compiler must not introduce the distro's C++ headers or libstdc++.
        src = self.unpack(m2.m2_1_spec())
        gcc_version = self.inputs(m2.m2_1_spec())[0]['PKG_VERSION']
        build = self.output / 'libstdcxx-build'
        build.mkdir()
        env = self.target_env()
        self.run(build, [
            self.path(src / 'libstdc++-v3/configure'), f'--build={TARGET}', f'--host={TARGET}',
            f'--target={TARGET}', '--prefix=/usr', '--libdir=/usr/lib',
            f'--with-gxx-include-dir=/usr/include/c++/{gcc_version}',
            '--enable-libstdcxx-dual-abi', '--with-default-libstdcxx-abi=new',
            '--enable-clocale=gnu', '--disable-multilib', '--disable-nls',
            '--disable-libstdcxx-pch', '--disable-libstdcxx-debug', '--disable-werror',
        ], env)
        self.run(build, ['make', f'-j{self.jobs}'], env)
        # Keep temporary C++ runtime distinct from the files Stage 2/3 consume.
        runtime = self.output / 'cxx-install'
        runtime.mkdir()
        self.run(build, ['make', 'DESTDIR=/work/cxx-install', 'install'], env)
        (self.output / 'cxx-headers').symlink_to(f'cxx-install/usr/include/c++/{gcc_version}')
        for lib in sorted(runtime.glob('usr/lib*/libstdc++.so*')):
            if not lib.name.endswith('.py'):
                shutil.copy2(lib, self.libdir / lib.name, follow_symlinks=False)
        if not (self.libdir / 'libstdc++.so').is_file():
            raise RuntimeError(f'M1 standalone libstdc++ installation is missing: {runtime}')

    def compression(self):
        zlib, zstd, _ = m2.m2_2_specs()[2]
        env = self.target_env()
        src = self.unpack(zlib)
        self.run(src, ['./configure', '--zlib-compat', '--prefix=/usr', '--libdir=/usr/lib',
                       '--sharedlibdir=/usr/lib'], env)
        self.run(src, ['make', f'-j{self.jobs}'], env)
        self.run(src, ['make', 'DESTDIR=/work/sysroot', 'install'], env)
        src = self.unpack(zstd)
        flags = ['PREFIX=/usr', 'LIBDIR=/usr/lib', 'INCLUDEDIR=/usr/include', 'ZSTD_LEGACY_SUPPORT=7']
        self.run(src, ['make', '-C', 'lib', f'-j{self.jobs}', *flags, 'libzstd-release', 'libzstd.pc'], env)
        self.run(src, ['make', '-C', 'lib', *flags, 'DESTDIR=/work/sysroot',
                       'install-shared', 'install-includes', 'install-pc'], env)

    def target_env(self):
        return target_environment() | {'CFLAGS': '-O2', 'CXXFLAGS': '-O2'}

    def probe(self):
        probes = self.output / 'probes'
        probes.mkdir(exist_ok=True)
        (probes / 'startup').mkdir(exist_ok=True)
        (probes / 'main.c').write_text('#include <stdio.h>\nint main(void) { return puts("M1_C_OK") < 0; }\n')
        (probes / 'library.cc').write_text(
            '#include <stdexcept>\n#include <string>\n'
            'extern void fail(const std::string &message) { throw std::runtime_error(message); }\n')
        (probes / 'main.cc').write_text(
            '#include <stdexcept>\n#include <string>\n#include <iostream>\n'
            'extern void fail(const std::string &);\n'
            'int main() { try { fail("M1_CXX_OK"); } catch (const std::runtime_error &e) {'
            ' std::cout << e.what() << "\\n"; return 0; } return 1; }\n')
        (probes / 'compression.c').write_text(r'''#include <string.h>
#include <stdio.h>
#include <zlib.h>
#include <zstd.h>
int main(void) {
  const char source[] = "native bootstrap";
  char compressed[128], restored[sizeof source];
  unsigned long compressed_size = sizeof compressed, restored_size = sizeof restored;
  if (compress((unsigned char *) compressed, &compressed_size,
               (const unsigned char *) source, sizeof source) != Z_OK ||
      uncompress((unsigned char *) restored, &restored_size,
                 (const unsigned char *) compressed, compressed_size) != Z_OK ||
      restored_size != sizeof source || memcmp(restored, source, sizeof source))
    return 1;
  size_t size = ZSTD_compress(compressed, sizeof compressed, source, sizeof source, 1);
  if (ZSTD_isError(size) ||
      ZSTD_decompress(restored, sizeof restored, compressed, size) != sizeof source ||
      memcmp(restored, source, sizeof source))
    return 2;
  puts("M1_COMPRESSION_OK");
  return 0;
}
''')
        log = self.logs / 'm1-compiler-probes.log'
        for cmd in (['gcc', '-v', '-H', '-Wl,-t', 'main.c', '-o', 'c-probe'],
                    ['gcc', '-v', '-H', '-Wl,-t', 'compression.c', '-lz', '-lzstd', '-o', 'compression-probe'],
                    ['g++', '-v', '-H', '-shared', '-fPIC', '-Wl,-t', 'library.cc', '-o', 'libprobe.so'],
                    ['g++', '-v', '-H', '-Wl,-t', 'main.cc', '-L.', '-lprobe', '-o', 'cxx-probe']):
            self.run(probes, cmd, self.target_env(), log=log)
        for name in ('c-probe', 'cxx-probe', 'compression-probe'):
            with log.open('a') as stream:
                subprocess.run(
                    ['/usr/bin/bwrap', '--unshare-user', '--unshare-net', '--unshare-pid',
                     '--ro-bind', str(self.sysroot), '/', '--ro-bind', str(probes), '/work',
                     '--ro-bind', str(self.output / 'startup'), '/work/startup', '--clearenv', '--',
                     '/lib64/ld-linux-x86-64.so.2', '--library-path', '/work:/usr/lib:/work/startup',
                     f'/work/{name}'], stdout=stream, stderr=subprocess.STDOUT, check=True)



    def python(self):
        spec = m2.PackageBuildSpec('package/feeds/packages/python3', ('python3',), {})
        src = self.unpack(spec)
        build = self.output / 'python-build'
        build.mkdir()
        env = self.target_env() | {'py_cv_module__bz2': 'n/a'}
        self.run(build, [self.path(src / 'configure'), '--prefix=/usr',
                         '--without-ensurepip', '--disable-test-modules', '--disable-shared',
                         '--with-system-expat=no', '--with-tzpath=/usr/share/zoneinfo'], env,
                 log=self.logs / 'm1-python.log')
        self.run(build, ['make', f'-j{self.jobs}'], env, log=self.logs / 'm1-python.log')
        dest = self.output / 'python-install'
        dest.mkdir()
        self.run(build, ['make', f'DESTDIR={self.path(dest)}', 'install'], env,
                 log=self.logs / 'm1-python.log')
        self.install_python_runtime(self.sysroot)

    def install_python_runtime(self, root: Path):
        source = self.output / 'python-install/usr'
        launcher = source / 'bin/python3'
        executable = launcher.resolve(strict=True)
        # GCC's fixincludes scans /usr/include. Keep the temporary Python
        # development files out of both roots used to build GCC and glibc.
        bindir = root / 'usr/bin'
        bindir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(executable, bindir / executable.name)
        shutil.copy2(launcher, bindir / launcher.name, follow_symlinks=False)
        runtime = source / 'lib' / executable.name
        shutil.copytree(runtime, root / 'usr/lib' / runtime.name, symlinks=True,
                        ignore=shutil.ignore_patterns('config-*'))

    def stage1_driver(self):
        island = self.output / 'stage1-driver'
        host_bin = island / 'bin'
        host_bin.mkdir(parents=True)
        runtime = island / 'runtime'
        runtime.mkdir()
        bootstrap_path = DRIVER_PATH
        host_tools = {
            'gcc': Path(CC), 'g++': Path(CXX),
            **{name: Path(subprocess.check_output([CC, f'-print-prog-name={name}'],
                                                  text=True).strip())
               for name in ('cc1', 'cc1plus', 'collect2')},
        }
        receipt = {}
        for name, src in host_tools.items():
            file = host_bin / f'{name}.elf'
            shutil.copy2(src, file)
            deps = subprocess.check_output(['/usr/bin/ldd', str(src)], text=True, env=self.env)
            for dependency in re.findall(r'^\s*(?:[^\s]+ => )?(/[^\s]+)\s', deps, re.MULTILINE):
                path = Path(dependency)
                shutil.copy2(path, runtime / path.name)
            receipt[name] = {'path': str(src.resolve()), 'sha256': seed.sha256_file(src),
                             'version': subprocess.check_output(
                                 [str(src), '--version'], text=True, stderr=subprocess.STDOUT
                             ).splitlines()[0] if name in ('gcc', 'g++') else ''}
        internal = Path(subprocess.check_output([CC, '-print-file-name=include'], text=True).strip())
        shutil.copytree(internal, island / 'internal-headers')
        shutil.copytree((self.output / 'cxx-headers').resolve(), island / 'cxx-headers')
        shutil.copytree(self.output / 'startup', island / 'startup', symlinks=True)
        for name in STARTUP:
            link = island / 'startup' / name
            link.unlink()
            link.symlink_to('/usr/lib/' + name)
        specs = (self.output / 'wrappers/link.specs').read_text()
        (island / 'link.specs').write_text(
            specs.replace(SYSROOT, '').replace('/bootstrap/startup', bootstrap_path + '/startup'))
        for name in host_tools:
            wrapper = host_bin / name
            command = shlex.join(driver_command(name))
            wrapper.write_text(f'#!/bin/sh\nexec {command} "$@"\n')
            wrapper.chmod(0o755)
        (island / 'host-tools.json').write_text(json.dumps(receipt, indent=2) + '\n')

    def seal(self, host_dir: Path):
        seed_root = self.output / seed.SEED_ROOT_NAME
        seed_root.symlink_to('sysroot', target_is_directory=True)
        if seed.host_tool_mount_receipt(self.output) != self.host_tool_identity or self.source_record(self.repo) != self.initial_identity:
            raise RuntimeError('M1 source checkout or host tools changed during construction')
        manifest = self.output / seed.HOST_GCC_M2_MANIFEST
        public = host_dir / 'keys/public-key.pem'
        seed.freeze_tree_readonly(seed_root.resolve())
        seed.freeze_tree_readonly(self.output / 'stage1-driver')
        scaffold = json.loads((self.output / seed.HOST_GCC_M3_MANIFEST).read_text())
        tool_root = self.output / 'm2-tools-root'
        seed.freeze_tree_readonly(tool_root)
        tree_sha256 = seed.compute_tree_sha256(seed_root)
        files = self.output / 'm2-input-files.json'
        files.write_text(json.dumps({
            'stage1_sysroot': file_receipt(seed_root.resolve()),
            'stage1_host_driver': file_receipt(self.output / 'stage1-driver'),
            'formal_libc_build_tools': file_receipt(tool_root),
        }, indent=2, sort_keys=True) + '\n')
        manifest.write_text(json.dumps({
            'kind': 'm1-host-gcc-m2', 'schema_version': 2,
            'generation_id': f'm1-host-gcc-{tree_sha256[:16]}',
            'public_key_sha256': seed.sha256_file(public),
            'config_sha256': seed.sha256_file(self.config),
            'root_tree_sha256': tree_sha256,
            'stage1_driver_tree_sha256': seed.compute_tree_sha256(self.output / 'stage1-driver'),
            'm2_tools_tree_sha256': seed.compute_tree_sha256(tool_root),
            'scaffold_index_sha256': scaffold['index_sha256'],
            'file_inventory_sha256': seed.sha256_file(files),
            'scaffold_closures_sha256': seed.sha256_file(self.output / 'scaffold-closures.json'),
            'build_input_identity': self.initial_identity,
            'host_tool_mounts': self.host_tool_identity,
            'sources': self.sources,
        }, indent=2, sort_keys=True) + '\n')

    def prepare_host_tools(self, host_dir):
        commands = '''ar as awk basename bash bison bzip2 c++ cat cc chmod cmp comm cp cpp cut date dd
            diff diff3 dirname echo egrep env expr false fgrep file find flex g++ gawk gcc gencat getconf
            getopt git grep gunzip gzip head hostname id install join ld ln locale ls m4 make mkdir mktemp
            mv nm nproc objcopy objdump od paste patch perl pkg-config pkgconf printf pwd python3 ranlib readelf
            readlink realpath rm rmdir sed sh sha256sum sleep sort split stat strings strip tail tar tee
            test touch tr true uname uniq wc xargs xz yacc yes zcat zstd'''.split()
        files = [Path('/usr/bin') / name for name in commands]
        compiler = Path(subprocess.check_output([CC, '-print-prog-name=cc1'], text=True).strip()).parent
        files.extend(p for p in compiler.iterdir() if p.is_file())
        mounts = {str(p): str(p.resolve()) for p in files if p.is_file()}
        for file in (self.output / 'binutils').rglob('*'):
            if file.is_file() and file.stat().st_mode & 0o111:
                mounts['/bootstrap/' + str(file.relative_to(self.output))] = str(file.resolve())
        programs = list(map(Path, set(mounts.values())))
        dynamic = []
        for program in programs:
            if program.is_file():
                with program.open('rb') as file:
                    if file.read(4) == b'\x7fELF':
                        dynamic.append(program)
        listings = subprocess.check_output(['/usr/bin/ldd', *map(str, dynamic)], text=True)
        if '=> not found' in listings:
            raise RuntimeError('Missing host build-tool runtime library')
        # Keep host executable dependencies out of the target loader's namespace.
        # The copied host executables retain their code and use a private host interpreter.
        directory = self.output / 'host-tool-images'
        directory.mkdir(exist_ok=True)
        patchelf = host_dir / 'staging_dir/host/bin/patchelf'
        interpreter = '/host-ld.so'
        for name in re.findall(r'(/(?:usr/)?lib(?:64)?/[^\s:]+) \(0x', listings):
            mounts['/usr/lib64/' + Path(name).name] = str(Path(name).resolve(strict=True))
        mounts[interpreter] = str(Path('/lib64/ld-linux-x86-64.so.2').resolve(strict=True))
        for original in dynamic:
            headers = subprocess.check_output(['readelf', '-lW', original], text=True)
            if 'Requesting program interpreter:' not in headers:
                continue
            file = directory / hashlib.sha256(bytes(original)).hexdigest()
            shutil.copy2(original, file)
            subprocess.run([patchelf, '--set-interpreter', interpreter, file], check=True)
            for dest, src in list(mounts.items()):
                if src == str(original):
                    mounts[dest] = str(file)

        for name in ('/usr/share/perl5', '/usr/share/bison', '/usr/share/misc', '/usr/share/gawk',
                     '/usr/lib64/perl5', '/usr/lib64/gconv',
                     *map(str, Path('/usr/lib64').glob('python3.*'))):
            if Path(name).is_dir():
                mounts[name] = str(Path(name).resolve())
        (self.output / 'host-tool-mounts.json').write_text(
            json.dumps(sorted((src, dest) for dest, src in mounts.items())) + '\n')

    def tool_closure(self, declared, providers, base):
        pending = list(declared)
        selected = set()
        while pending:
            dep = pending.pop()
            name, _, required = dep.partition('=')
            if name in ('libc', 'libpthread', 'librt', 'libgcc1', 'libstdcpp6'):
                continue
            if name.startswith('so:') and (base / 'usr/lib' / name[3:]).is_file():
                continue
            if name not in providers:
                raise MissingProvider(f'No signed M1 provider for {dep}')
            path, info, version = providers[name]
            if required and required != version:
                raise RuntimeError(f'M1 dependency {dep} differs from {path.name}')
            if path not in selected:
                selected.add(path)
                pending.extend(info.get('depends', []))
        return sorted(selected)

    def scaffold(self, packageinfo: Path, host_dir: Path):
        """Build native recipes with the M1 sysroot, then select signed Wave 1 inputs."""
        sources = lookup_packageinfo_sources(packageinfo)
        for name, base in (('findutils-find', 'findutils'), ('findutils-xargs', 'findutils'),
                           ('xz-utils', 'xz')):
            sources[name] = sources[base]
        work = self.output / 'scaffold-work'
        public = host_dir / 'keys/public-key.pem'
        topdir = self.output / seed.TOPDIR_NAME
        topdir.mkdir(exist_ok=True)
        for name, file in [('staging_dir', host_dir / 'staging_dir'),
                           ('private-key.pem', host_dir / 'keys/private-key.pem'),
                           ('public-key.pem', public), ('.config', self.config)]:
            link = topdir / name
            if not link.is_symlink():
                link.symlink_to(file)
        apk = host_dir / 'staging_dir/host/bin/apk'
        # Dependencies arrive from the prior signed files without reaching the M2 repository.
        selections = [
            ('libncurses', 'libncurses-dev', 'terminfo'),
            ('libreadline', 'libreadline-dev'),
            ('libattr', 'libattr-dev'), ('libacl', 'libacl-dev'),
            ('libcap', 'libcap-dev'), ('libgmp', 'libgmp-dev'),
            ('libpcre2', 'libpcre2-16', 'libpcre2-32', 'libpcre2-dev'),
            ('libbz2', 'libbz2-dev', 'bzip2'),
            ('liblzma', 'liblzma-dev', 'xz', 'xz-utils'),
            ('liblz4', 'liblz4-dev'),
            ('bash',), ('coreutils', *sorted(name for name in sources if name.startswith('coreutils-'))),
            ('sed',), ('grep',), ('gawk',), ('diffutils',),
            ('findutils-find', 'findutils-xargs'), ('m4',), ('tar',), ('gzip',),
            ('make',), ('bison',), ('perl',), m2.BINUTILS_ALL_PACKAGES,
        ]
        env = seed._clean_make_env()
        env['NATIVE_HOST_ROOT'] = str(host_dir)
        package_records = {}
        runtime = self.sysroot / 'usr/lib/libgcc_s.so.1'
        if not runtime.exists():
            shutil.copyfile(self.output / 'startup/libgcc_s.so.1', runtime)
        self.prepare_host_tools(host_dir)
        self.host_tool_identity = seed.host_tool_mount_receipt(self.output)
        providers = {}
        closures = {}
        base = self.output / 'scaffold-base'
        subprocess.run(['cp', '-a', '--reflink=auto', self.sysroot, base], check=True)
        pending = {}
        for names in selections:
            recipe = sources[names[0]].split(':', 1)[0]
            if any(sources[name].split(':', 1)[0] != recipe for name in names):
                raise RuntimeError(f'M1 tools span multiple source recipes: {names}')
            spec = m2.PackageBuildSpec(
                recipe, names, {'NATIVE_BOOTSTRAP_STAGE': 'm1-host-tools',
                                'NATIVE_BOOTSTRAP_PERL': '1' if names == ('perl',) else '',
                                'NATIVE_HOST_ROOT': str(host_dir)})
            fields, inputs = self.inputs(spec)
            declared = (fields['NATIVE_RESOLVED_DEV_DEPENDS'] + ' ' + fields['NATIVE_RESOLVED_TOOL_DEPENDS']).split()
            pending[names] = (spec, fields, inputs, declared)

        def build_recipe(names, closure, jobs):
            spec, fields, inputs, declared = pending[names]
            recipe = spec.target
            recipe_work = work / names[0]
            apks = recipe_work / 'stages/m1-tools/packages'
            layer = self.output / 'recipe-sysroots' / names[0]
            layer.parent.mkdir(exist_ok=True)
            subprocess.run(['cp', '-a', '--reflink=auto', base, layer], check=True)
            if closure:
                m2._extract_apks_into_upper(self.repo, self.output, closure, layer,
                                             self.logs / f'{names[0]}-deps.log', overwrite=True)
            command = m2.build_make_cmd(
                self.repo, self.output, recipe_work, 'm1-tools', spec, jobs,
                overlay_upper=layer, elf_abi_bootstrap_root=layer, root_stage='m1-host-tools', config=self.config)
            log = self.logs / f'm1-tools-{names[0]}.log'
            m2._run_logged(command, self.repo, log, repo=self.repo, env=env)
            archive = self.repo / 'dl' / fields['PKG_SOURCE']
            if not archive.is_file() or seed.sha256_file(archive) != inputs['source_sha256']:
                raise RuntimeError(f'M1 scaffold source identity mismatch: {recipe}: {archive}')
            produced = []
            for path in sorted(apks.glob('*.apk')):
                package = seed.apk_package_name(path.name)
                if package in names or any(re.fullmatch(re.escape(base) + r'-?\d+(?:\.\d+)*',
                                                        package) for base in names):
                    produced.append(path)
            if not produced:
                raise RuntimeError(f'M1 tools recipe did not produce signed files: {recipe}')
            return produced

        # Only completed waves publish providers. Each Make invocation has its own
        # staging tree, and all recipes in a wave share the caller's job budget.
        built = {}
        while pending:
            ready = {}
            for names, (_, _, _, declared) in pending.items():
                try:
                    ready[names] = self.tool_closure(declared, providers, base)
                except MissingProvider as error:
                    blocked = error
            if not ready:
                raise blocked
            workers = min(4, max(1, self.jobs), len(ready))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {names: pool.submit(build_recipe, names, closure, max(1, self.jobs // workers))
                           for names, closure in ready.items()}
                for names, future in futures.items():
                    built[names] = future.result()
            for names, closure in ready.items():
                spec, fields, inputs, declared = pending.pop(names)
                self.sources[f"{fields['PKG_SOURCE']}:{spec.target}"] = inputs
                closures[spec.target] = {'declared': declared,
                                         'apks': {p.name: seed.sha256_file(p) for p in closure}}
                for path in built[names]:
                    info = adbdump_json(apk, path)['info']
                    name = info['name']
                    package_records[name] = path
                    for capability in [name + '=' + info['version'], *info.get('provides', [])]:
                        alias, _, version = capability.partition('=')
                        providers[alias] = (path, info, version)

        # Preserve the original overlay precedence regardless of completion order.
        for names in selections:
            m2._extract_apks_into_upper(self.repo, self.output, built[names], self.sysroot,
                                        self.logs / f'm1-tools-{names[0]}.extract.log', overwrite=True)
        (self.output / 'scaffold-closures.json').write_text(json.dumps(closures, sort_keys=True) + '\n')
        # The isolated build Python is only used by GCC and glibc.
        self.python()
        seed.apply_openwrt_alternatives(self.sysroot)
        scaffold = set(M1_SCAFFOLD_EXACT) | {
            name for name in package_records if name.startswith('coreutils-')
        }
        missing = scaffold - package_records.keys()
        if missing:
            raise RuntimeError(f'M1 tools repository is missing packages: {sorted(missing)}')
        selected = m2.assemble_and_index_repo(
            self.repo, self.output, self.output / seed.REPO_DIR_NAME,
            [package_records[name] for name in sorted(scaffold)], self.logs / 'm1-scaffold-index.log')
        keys = self.sysroot / 'etc/apk/keys'
        keys.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(public, keys / 'public-key.pem')
        record = {'kind': 'm1-host-gcc-scaffold', 'schema_version': 1,
                  'public_key_sha256': seed.sha256_file(public),
                  'config_sha256': seed.sha256_file(self.config),
                  'index_sha256': seed.sha256_file(self.output / seed.REPO_DIR_NAME / 'packages.adb'),
                  'apks': {path.name: seed.sha256_file(path) for path in selected}}
        record['generation_id'] = f'm1-scaffold-{record["index_sha256"][:16]}'
        (self.output / seed.HOST_GCC_M3_MANIFEST).write_text(json.dumps(record, indent=2) + '\n')
        names = set(scaffold) | {'make', 'bison', 'perl'} | set(m2.BINUTILS_ALL_PACKAGES)
        self.formal_tools([package_records[name] for name in sorted(names)])

    def formal_tools(self, archives):
        """Build the lower layer used after installing the formal libc."""
        staging = self.output / 'm2-tools-root'
        staging.mkdir()
        m2._extract_apks_into_upper(self.repo, self.output, archives, staging,
                                     self.logs / 'm2-tools-extract.log')
        for rel in ('usr/lib', 'usr/bin', 'usr/sbin', 'dev', 'proc', 'tmp', 'work'):
            (staging / rel).mkdir(parents=True, exist_ok=True)
        for name, target in {'lib': 'usr/lib', 'lib64': 'usr/lib', 'bin': 'usr/bin',
                             'sbin': 'usr/sbin', 'usr/lib64': 'lib'}.items():
            (staging / name).symlink_to(target)
        for library in sorted(self.libdir.glob('libz*.so.*')):
            shutil.copy2(library, staging / 'usr/lib' / library.name, follow_symlinks=False)
        self.install_python_runtime(staging)
        seed.apply_openwrt_alternatives(staging)


def stage1_handoff(repo, config, seed_dir, m2_dir, version, jobs):
    gcc_build = m2_dir / 'stages' / m2.M2_FINAL_STAGE / 'build_dir' / f'gcc-{version}-build'
    gcc_source = gcc_build.with_name(f'gcc-{version}')
    glibc_src = seed_dir / 'sources/glibc'
    top = m2_dir / 'layers' / 'm2-stage1-crt'
    work = top / 'build'
    work.mkdir(parents=True)
    log = m2_dir / 'logs' / m2.M2_FINAL_STAGE / '00-gcc-stage1-handoff.log'
    for name in ('xgcc', 'xg++', 'cc1', 'cc1plus'):
        if not (gcc_build / 'gcc' / name).is_file():
            raise RuntimeError(f'M2 Stage 1 is missing {gcc_build / "gcc" / name}')
    # Let glibc select all nonshared archive members for this configuration.
    # csu generates the startup objects and headers needed by the sub-makes.
    makefile, command = handoff_command(repo, config, seed_dir, gcc_source, work, gcc_build, glibc_src, jobs)
    (work / 'handoff.mk').write_text(makefile)
    m2._run_logged(command, repo, log, repo=repo, env=m2._make_env())
    upper = top / 'upper'
    lib = upper / 'usr/lib'
    lib.mkdir(parents=True)
    inputs = {}
    for name in HANDOFF_CRT:
        file = work / 'csu' / name
        if not file.is_file() and name in ('crti.o', 'crtn.o'):
            file = work / name
        shutil.copy2(file, lib / name)
        inputs[name] = seed.sha256_file(file)
    nonshared = work / 'libc_nonshared.a'
    shutil.copy2(nonshared, lib / nonshared.name)
    inputs[nonshared.name] = seed.sha256_file(nonshared)
    seed.freeze_tree_readonly(upper)
    (top / 'inputs.json').write_text(json.dumps({
        'stage1_files': load_script('native-stage1-handoff').inventory(gcc_build),
        'stage1_compiler': {name: seed.sha256_file(gcc_build / 'gcc' / name)
                            for name in ('xgcc', 'xg++', 'cc1', 'cc1plus')},
        'probes': {name: seed.sha256_file(work / name) for name in ('stage1-c', 'stage1-cxx')},
        'libc_startfiles': inputs,
        'layer_sha256': seed.compute_tree_sha256(upper),
        'gcc_startfiles_and_runtime': {
            path.name: seed.sha256_file(path)
            for path in sorted((gcc_build / TARGET / 'libgcc').glob('*'))
            if path.is_file() and path.name.startswith(('crtbegin', 'crtend', 'libgcc'))
        },
    }, indent=2, sort_keys=True) + '\n')
    return upper


def resume_stage1_handoff(m2_dir: Path, version: str):
    base = m2_dir / 'layers/m2-stage1-crt'
    receipt = base / 'inputs.json'
    if not receipt.is_file():
        return None
    record = json.loads(receipt.read_text())
    upper = base / 'upper'
    if seed.compute_tree_sha256(upper) != record['layer_sha256']:
        raise RuntimeError(f'M2 Stage 1 handoff digest mismatch: {upper}')
    build = m2_dir / 'stages' / m2.M2_FINAL_STAGE / 'build_dir' / f'gcc-{version}-build'
    load_script('native-stage1-handoff').verify(build, receipt)
    return upper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'config', 'output'):
        parser.add_argument(f'--{name}', type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument('--jobs', type=int, required=True)
    parser.add_argument('--from-step', choices=('headers', 'binutils', 'glibc', 'compiler', 'runtime', 'compression', 'probe', 'scaffold'), default='headers')
    parser.add_argument('--packageinfo', type=Path)
    parser.add_argument('--host-dir', type=Path)
    args = parser.parse_args()
    if (args.packageinfo is None) != (args.host_dir is None):
        parser.error('--packageinfo and --host-dir must be supplied together')
    build = Bootstrap(args.repo, args.config, args.output, args.jobs)
    try:
        steps = ('headers', 'binutils', 'glibc', 'compiler', 'runtime', 'compression', 'probe')
        if args.from_step == 'compiler':
            build.merge_usr()
        if args.from_step == 'scaffold':
            if args.host_dir is None:
                parser.error('scaffold requires --packageinfo and --host-dir')
            build.compiler()
        else:
            for step in steps[steps.index(args.from_step):]:
                getattr(build, step)()
        if args.host_dir and args.from_step != 'probe':
            build.scaffold(args.packageinfo.resolve(), args.host_dir.resolve())
            build.stage1_driver()
            build.seal(args.host_dir.resolve())
        build.inputs_file.write_text(json.dumps(build.sources, indent=2, sort_keys=True) + '\n')
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'native-host-gcc: {exc}\n')
