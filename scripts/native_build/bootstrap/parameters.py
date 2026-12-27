"""Shared executable arguments and versions for the bootstrap fingerprint."""

from pathlib import Path
import shlex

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
        f'--with-headers={SYSROOT}/usr/include', '--enable-kernel=6.12.0',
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


def handoff_command(repo, config, seed_dir, gcc_source, work, gcc_build, glibc_src, jobs, *, m32=False):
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
            --libdir=/usr/lib --with-headers=/usr/include --enable-kernel=6.12.0 \
            --disable-profile --disable-werror --without-gd --without-cvs
        /usr/bin/make -r -j{jobs} -C /work/glibc-src objdir=/work/build -f Makefile -f /work/build/handoff.mk /work/build/libc_nonshared.a
        """,
    ]
    if m32:
        cc32 = f'{host_gcc}/gcc/xgcc -m32 -B{host_gcc}/gcc/ -B{runtime}/32/libgcc/ -B/usr/lib32/'
        command[-1] = f"""
        export CC={shlex.quote(cc32)} BUILD_CC={shlex.quote(c)}
        printf '#include <gnu/lib-names.h>\nint main(void) {{return sizeof(void *) != 4;}}\n' > stage1-32.c
        $CC -Wl,--no-as-needed -lgcc_s stage1-32.c -o stage1-32
        (unset LD_LIBRARY_PATH; ./stage1-32)
        libc_cv_slibdir=/usr/lib32 libc_cv_rtlddir=/lib use_ldconfig=no \
          /work/glibc-src/configure --build={TARGET} --host=i686-openwrt-linux-gnu --prefix=/usr \
            --libdir=/usr/lib32 --with-headers=/usr/include --enable-kernel=6.12.0 \
            --disable-profile --disable-werror --without-gd --without-cvs
        /usr/bin/make -r -j{jobs} -C /work/glibc-src objdir=/work/build -f Makefile -f /work/build/handoff.mk /work/build/libc_nonshared.a
        """
    return makefile, command


def link_specs(gcc_spec, sequence):
    sequence = sequence.replace("%{!fno-link-libatomic:-latomic_asneeded}", "")
    return (f'*link_libgcc:\n-L{SYSROOT}/usr/lib -L/bootstrap/startup\n\n'
            f'*libgcc:\n{gcc_spec}\n\n'
            f'*link_gcc_c_sequence:\n{sequence}\n')


def wrapper_command(name):
    driver = CC if name == 'gcc' else CXX
    common = [
        f'--sysroot={SYSROOT}', '-B/bootstrap/startup/', f'-B/bootstrap/binutils/{TARGET}/bin/',
        '-specs=/bootstrap/wrappers/link.specs', '-nostdinc', '-isystem', '/bootstrap/internal-headers',
        '-isystem', f'{SYSROOT}/usr/include', f'-Wl,-rpath-link,{SYSROOT}/usr/lib',
    ]
    extra = []
    if name == 'g++':
        extra = ['-nostdinc++', '-isystem', '/bootstrap/cxx-headers',
                 '-isystem', f'/bootstrap/cxx-headers/{TARGET}',
                 '-isystem', '/bootstrap/cxx-headers/backward']
    return [driver, *extra, *common]


SYSROOT_VERSION = 1
SANDBOX_VERSION = 1


def bootstrap_inputs():
    # Version non-parametric changes to tool selection, mount precedence and staging here.
    makefile, command = handoff_command(Path('<repo>'), '<config>', '<seed>', '<src>',
                                        '<work>', '<build>', '<glibc>', '<jobs>')
    return {
        'target': TARGET, 'environment': target_environment(),
        'driver': {name: driver_command(name) for name in ('gcc', 'g++', 'cc1', 'cc1plus', 'collect2')},
        'glibc': glibc_command('<host>', '/work/binutils/' + TARGET + '/bin/'),
        'startup': STARTUP, 'crt': HANDOFF_CRT, 'handoff_makefile': makefile,
        'handoff_command': command, 'sysroot_version': SYSROOT_VERSION, 'sandbox_version': SANDBOX_VERSION,
        'wrappers': {name: wrapper_command(name) for name in ('gcc', 'g++')},
        'link_specs': link_specs('<libgcc>', '<sequence>'),
    }
