"""GCC 16 configure expectations shared by Make preflight and Stage 3 replay."""

from __future__ import annotations

import re

from native_build.bootstrap.parameters import TARGET


# Historical format-2 inputs predate the expanded configure selection.
BASELINE = {'languages': 'c,c++', 'multilib': 'no'}

# config-lang.in names and the target libraries built after ordinary bootstrap.
# Bootstrapped libraries (notably D's libphobos) must still compare in both stages.
FRONTENDS = {
    'fortran': ('f951', ('libgfortran', 'libbacktrace')),
    'objc': ('cc1obj', ('libobjc',)),
    'obj-c++': ('cc1objplus', ('libobjc',)),
    'go': ('go1', ('libgo', 'libffi', 'libbacktrace')),
    'm2': ('cc1gm2', ('libgm2',)),
    'algol68': ('a681', ('libga68',)),
    'cobol': ('cobol1', ('libgcobol',)),
    'ada': ('gnat1', ('libada',)),
    'd': ('d21', ()),
}

# Explicit negative options in the original recipe and their historical defaults.
DEFAULTS = {'libsanitizer': 'no', 'decimal-float': 'no', 'isl': 'no'}
ENABLE = {'bootstrap', 'lto', 'languages', 'multilib', 'offload-targets', 'offload-defaulted',
          'libsanitizer', 'decimal-float', 'libitm', 'cet', 'libgcobol', 'libstdcxx-backtrace', 'host-pie'}
WITH = {'build-config', 'gcc-major-version-only', 'multilib-list', 'abi', 'cuda-driver',
        'isl', 'tls', 'libstdcxx-zoneinfo', 'arch_32', 'arch_64'}


def _members(value: str, allowed: set[str], name: str) -> set[str]:
    parts = value.split(',')
    if len(set(parts)) != len(parts) or not set(parts) <= allowed:
        raise ValueError(f'Invalid GCC {name}: {value!r}')
    return set(parts)


def selection(tokens: list[str]) -> dict[str, str]:
    """Use only resolved configure flags. Never derive expectations from config.log."""
    options = {}
    for key in ('build', 'host', 'target'):
        values = [t.split('=', 1)[1] for t in tokens if t.startswith(f'--{key}=')]
        if values and values != [TARGET]:
            raise ValueError(f'Invalid GCC {key}: {values}')
    for token in tokens:
        match = re.fullmatch(r'--(enable|disable|with|without)-([^=]+)(?:=(.*))?', token)
        if not match:
            continue
        kind, name, value = match.groups()
        if name not in (ENABLE if kind in ('enable', 'disable') else WITH):
            continue
        if name == 'build-config' and kind != 'with':
            raise ValueError('Expected --with-build-config=no')
        if name in options:
            raise ValueError(f'Repeated GCC configure option: {name}')
        if kind in ('disable', 'without'):
            if value is not None:
                raise ValueError(f'Invalid GCC configure option: {token}')
            value = 'no'
        elif value is None:
            value = 'yes'
        if not value or '$' in value:
            raise ValueError(f'Unresolved GCC configure option: {token}')
        options[name] = value

    # i386 OPTION_DEFAULT_SPECS applies a generic arch before either ABI default.
    if options.keys() & {'arch_32', 'arch_64'} and any(t.startswith('--with-arch=') for t in tokens):
        raise ValueError('GCC --with-arch overrides the per-ABI defaults')
    if options.pop('lto', 'yes') != 'yes':
        raise ValueError('GCC requires LTO support')
    for name, expected in (('bootstrap', 'yes'), ('build-config', 'no'), ('gcc-major-version-only', 'yes')):
        if options.pop(name, None) != expected:
            raise ValueError(f'Expected GCC {name}={expected}')
    return validate({k: v for k, v in options.items() if DEFAULTS.get(k) != v})


def validate(options: dict[str, str]) -> dict[str, str]:
    """Validate the same normalized selection in Make inputs and archived manifests."""
    allowed = (ENABLE | WITH) - {'bootstrap', 'lto', 'build-config', 'gcc-major-version-only'}
    if not isinstance(options, dict) or not options.keys() <= allowed or any(
        not isinstance(v, str) or not v or '$' in v or DEFAULTS.get(k) == v for k, v in options.items()
    ):
        raise ValueError('Invalid GCC configure selection')
    for key in ('offload-defaulted', 'libsanitizer', 'libitm', 'libgcobol'):
        if key in options and options[key] not in ('yes', 'no'):
            raise ValueError(f'Invalid GCC {key} selection')
    languages = _members(options.get('languages', ''), set(FRONTENDS) | {'c', 'c++', 'lto'}, 'languages')
    if not {'c', 'c++'} <= languages:
        raise ValueError('GCC must include C and C++')
    if options.get('abi', 'm64') not in ('64', 'm64'):
        raise ValueError('GCC must default to the 64-bit ABI')
    if options.get('multilib') == 'yes':
        abis = {'m64', 'm32'}
        if _members(options.get('multilib-list', 'm64,m32'), abis, 'multilib-list') != abis:
            raise ValueError('GCC Multilib requires m64,m32 without x32')
    elif options.get('multilib') != 'no' or 'multilib-list' in options:
        raise ValueError('Missing or contradictory GCC Multilib selection')
    if 'offload-targets' in options:
        _members(options['offload-targets'], {'nvptx-none', 'amdgcn-amdhsa'}, 'offload targets')
    elif options.get('offload-defaulted') == 'yes':
        raise ValueError('Missing GCC offload targets')
    if options.get('libgcobol') == 'yes' and 'cobol' not in languages:
        raise ValueError('libgcobol requires the COBOL frontend')
    return options


def frontend_binaries(config: dict[str, str]) -> set[str]:
    return {FRONTENDS[lang][0] for lang in config['languages'].split(',') if lang in FRONTENDS}


def post_compare_libraries(config: dict[str, str]) -> set[str]:
    libraries = {'libquadmath'}
    if config == BASELINE:
        libraries.add('libatomic')  # Historical 01B comparison policy.
    if config.get('libitm') != 'no':
        libraries.add('libitm')
    if config.get('libsanitizer') == 'yes':
        libraries.add('libsanitizer')
    languages = config['languages'].split(',')
    for lang in languages:
        if lang in FRONTENDS:
            libraries.update(FRONTENDS[lang][1])
    if 'd' in languages:
        libraries.discard('libbacktrace')
    if config.get('libgcobol') == 'no':
        libraries.discard('libgcobol')
    if config['multilib'] == 'yes':
        libraries |= {f'32/{name}' for name in libraries}
    return libraries


def verify_stage1(config: dict[str, str], files: dict, tokens: list[str]) -> None:
    """Reject a stale handoff before launching the remaining bootstrap stages."""
    if selection(tokens) != config:
        raise ValueError('GCC Stage 1 configure selection conflicts with M2 inputs')
    # Only Ada and D join the existing C/C++ and LTO frontends in stage1-bubble.
    required = {f'gcc/{name}' for name in frontend_binaries(config) & {'gnat1', 'd21'}}
    if 'gnat1' in frontend_binaries(config):
        required.add('gcc/gnatbind')
        required.update(f'ada-generators/{name}' for name in ('gen_il-main', 'xsnamest', 'xoscons'))
    if 'd21' in frontend_binaries(config):
        required.add('gcc/gdc')
        required.update(f'{TARGET}/libphobos/{path}' for path in (
            'libdruntime/gcc/config.d', 'libdruntime/gcc/libbacktrace.d',
            'src/libgphobos.spec', 'src/.libs/libgphobos.a'))
    if config['multilib'] == 'yes':
        required.update(f'{TARGET}/32/{path}' for path in (
            'libgcc/crtbegin.o', 'libgcc/crtend.o', 'libgcc/libgcc.a', 'libstdc++-v3/src/.libs/libstdc++.a',
        ))
    missing = {path for path in required if not isinstance(files.get(path), str)}
    if missing:
        raise ValueError(f'Missing GCC Stage 1 outputs: {sorted(missing)}')


def matches_x86_elf(header: bytes, *, m32: bool) -> bool:
    """Check ELF class, little-endian data and e_machine together, excluding x32."""
    elf_class, machine = (1, 3) if m32 else (2, 62)
    return (len(header) >= 20 and header[:4] == b'\x7fELF' and header[4] == elf_class
            and header[5] == 1 and int.from_bytes(header[18:20], 'little') == machine)
