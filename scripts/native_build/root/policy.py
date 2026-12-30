"""Package selections and filesystem policy for native roots."""

from __future__ import annotations

from native_build.compat import native_seed


# Zero-M1 Wave 2 runtime & build-tool packages installed into seed-root-m3
# alongside M2, builder support and Wave 1. All *-dev packages remain strictly repo-only.
WAVE2_ROOT_PACKAGES = (
    # Wave 2a
    'libcrypt-compat',
    'perl',
    'libopenssl3',
    'libopenssl-conf',
    'openssl-util',
    'bison',
    'gperf',
    'nasm',
    # Wave 2b
    'autoconf',
    'autoconf-archive',
    'missing-macros',
    'automake',
    'libtool',
    'flex',
    # GNU bc configures its lexer/parser against Wave 2 flex and bison.
    'bc',
    'libpython3-3.14',
    'python3',
    'ninja',
    'cmake',
    # Wave 2c
    'libxml2-16',
    'gettext-tools',
    # Wave 2d
    'python3-flit-core',
    'python3-installer',
    'python3-packaging',
    'python3-pyproject-hooks',
    'python3-build',
    'python3-wheel',
    'python3-setuptools',
    'meson',
    'python3-markupsafe',
    'python3-jinja2',
)

M3_PACKAGE_MIGRATIONS = {
    'coreutils-*': {'action': 'merged', 'replacement': ['coreutils']},
    'perlbase-*': {'action': 'merged', 'replacement': ['perl']},
    'python3-base': {'action': 'merged', 'replacement': ['libpython3-3.14', 'python3']},
    'python3-light': {'action': 'merged', 'replacement': ['libpython3-3.14', 'python3']},
    'python3-*-src': {'action': 'removed', 'replacement': ['python3']},
    'findutils-find': {'action': 'merged', 'replacement': ['findutils']},
    'findutils-xargs': {'action': 'merged', 'replacement': ['findutils']},
    'xz-utils': {'action': 'split', 'replacement': ['liblzma', 'liblzma-dev', 'xz']},
    'bzip2': {'action': 'split', 'replacement': ['libbz2-1.0', 'libbz2-dev', 'bzip2']},
    'libtool-bin': {'action': 'replaced', 'replacement': ['libtool', 'libltdl7', 'libltdl-dev']},
    'cmake-bin': {'action': 'replaced', 'replacement': ['cmake']},
    'libintl-full': {'action': 'removed', 'replacement': ['libc', 'gettext-tools']},
    'libiconv-full': {'action': 'removed', 'replacement': ['libc']},
    'libxcrypt': {'action': 'replaced', 'replacement': ['libcrypt-compat', 'libcrypt-compat-dev']},
}

# Zero-M1 Wave 1 runtime & GNU/Shell packages installed into m3-wave1-root
# alongside M2 and builder support. All *-dev packages remain strictly repo-only.
WAVE1_ROOT_PACKAGES = (
    # Wave 1a runtime libraries & core CLI
    'libpcre2',
    'terminfo',
    'libncurses6',
    'libreadline8',
    'libattr',
    'libacl',
    'libcap',
    'libgmp10',
    'libmpfr6',
    'libmpc3',
    'libffi',
    'libexpat',
    'libbz2-1.0',
    'bzip2',
    'liblzma',
    'xz',
    'liblz4-1',
    'lz4',
    'libmd0',
    'libbsd0',
    'libunistring',
    'libsqlite3-0',
    'sqlite3-cli',
    'libgdbm',
    'libelf1',
    'libdw1',
    'libasm1',
    'elfutils',
    'libuuid1',
    'libblkid1',
    'libmount1',
    'libsmartcols1',
    'libfdisk1',
    'getopt',
    'flock',
    'hexdump',
    'mount-utils',
    'blkid',
    'lsblk',
    'fdisk',
    'setsid',
    'taskset',
    'logger',
    'column',
    'rev',
    'uuidgen',
    # Wave 1b GNU tools & Shell
    'm4',
    'sed',
    'grep',
    'diffutils',
    'patch',
    'findutils',
    'coreutils',
    'bash',
    'gawk',
    'less',
    'tar',
    'gzip',
    'zstd',
    'which',
    'libmagic',
    'file',
)

BUILDER_SUPPORT = ('ldd', 'glibc-locale-utf8')
CORE_ROOT_PACKAGES = tuple(sorted(set(WAVE1_ROOT_PACKAGES) | set(WAVE2_ROOT_PACKAGES) | set(BUILDER_SUPPORT)))

# M1 pure Shell/GNU scaffolding allowed in the temporary Wave 1 bootstrap root.
# Strictly excludes all M1 toolchain/C-lib/headers, perl, python3, bison, and locate.
M1_SCAFFOLD_EXACT = (
    'bash',
    'coreutils',
    'sed',
    'grep',
    'gawk',
    'diffutils',
    'findutils-find',
    'findutils-xargs',
    'm4',
    'tar',
    'gzip',
    'bzip2',
    'xz',
    'xz-utils',
    'libpcre2',
    'libncurses6',
    'terminfo',
    'libreadline8',
    'libattr',
    'libacl',
    'libcap',
    'libgmp10',
    'libbz2-1.0',
    'liblzma',
)

# 7 legacy unversioned development symlinks shipped inside M1 runtime library APKs.
M1_LEGACY_DEV_SO_LINKS = (
    'usr/lib/libpcre2-8.so',
    'usr/lib/libpcre2-posix.so',
    'usr/lib/libacl.so',
    'usr/lib/libattr.so',
    'usr/lib/libcap.so',
    'usr/lib/libreadline.so',
    'usr/lib/libhistory.so',
)

# Packages strictly forbidden in m3-wave1-bootstrap-root (on top of M1's global blacklist).
BOOTSTRAP_FORBIDDEN_EXACT = {
    'perl',
    'bison',
    'findutils-locate',
    'python3',
    'python3-base',
    'python3-light',
    'libpython3',
    'zlib-dev',
    'libzstd-dev',
    'libc-static',
    'glibc-extra-libs',
}

BOOTSTRAP_FORBIDDEN_PREFIXES = (
    'perlbase-',
    'python3-',
    'libpython3',
)

STATIC_PASSWD = (
    'root:x:0:0:root:/root:/usr/bin/bash\n'
    'builder:x:1000:1000:OpenWrt Native Builder:/work:/usr/bin/bash\n'
    'nobody:x:65534:65534:nobody:/nonexistent:/usr/bin/false\n'
)

STATIC_GROUP = (
    'root:x:0:\n'
    'builder:x:1000:\n'
    'nogroup:x:65534:\n'
)

STATIC_SHELLS = (
    '/bin/sh\n'
    '/bin/bash\n'
    '/usr/bin/sh\n'
    '/usr/bin/bash\n'
)

STATIC_HOSTS = (
    '127.0.0.1 localhost\n'
    '::1 localhost\n'
)


def is_m3_forbidden(pkg: str) -> bool:
    if pkg.endswith('-dev') and pkg != 'libc-dev':
        return True
    if pkg in (
        'libc-static', 'glibc-extra-libs', 'findutils-locate',
        'libltdl7', 'libxml2-utils', 'libintl-full',
        'apk', 'apk-mbedtls', 'apk-openssl', 'busybox', 'systemd', 'kmod',
        'python3-base', 'python3-light',
    ):
        return True
    if pkg.startswith(('perlbase-', 'coreutils-')) or pkg.endswith('-src'):
        return True
    return False


def is_wave1_forbidden(pkg: str) -> bool:
    if (pkg.endswith('-dev') and pkg != 'libc-dev') or pkg in BOOTSTRAP_FORBIDDEN_EXACT:
        return True
    if any(pkg.startswith(pfx) for pfx in BOOTSTRAP_FORBIDDEN_PREFIXES):
        return True
    if pkg in ('apk', 'apk-mbedtls', 'apk-openssl', 'busybox', 'systemd', 'kmod'):
        return True
    return False


def is_bootstrap_forbidden(pkg: str) -> bool:
    if native_seed.is_forbidden_pkg(pkg):
        return True
    if pkg in BOOTSTRAP_FORBIDDEN_EXACT:
        return True
    return any(pkg.startswith(pfx) for pfx in BOOTSTRAP_FORBIDDEN_PREFIXES)


def builder_m2_packages(manifest):
    # Only historical bundles provided the two builder tools from the M2 repository.
    support = BUILDER_SUPPORT if manifest.get('schema_version') == 1 else ()
    return sorted(set(manifest['installed_packages']).union(support))
