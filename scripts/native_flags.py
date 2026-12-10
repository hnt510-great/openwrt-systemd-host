#!/usr/bin/env python3
"""Export and validate native x86_64 compilation flags from OpenWrt .config."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shlex
import sys


TOOL_VARS = {
    'CC': 'gcc',
    'CXX': 'g++',
    'AR': 'ar',
    'NM': 'nm',
    'RANLIB': 'ranlib',
    'READELF': 'readelf',
    'STRIP': 'strip',
}

FORBIDDEN_ENV_KEYS = (
    'STAGING_DIR',
    'STAGING_DIR_HOST',
    'STAGING_DIR_HOSTPKG',
    'TOOLCHAIN_DIR',
    'TARGET_CROSS',
    'CROSS_COMPILE',
    'PKG_CONFIG_PATH',
    'PKG_CONFIG_LIBDIR',
    'PKG_CONFIG_SYSROOT_DIR',
    'ACLOCAL_INCLUDE',
    'CONFIG_SITE',
    'LD_LIBRARY_PATH',
    'LD_RUN_PATH',
    'LD_PRELOAD',
    'C_INCLUDE_PATH',
    'CPLUS_INCLUDE_PATH',
    'CPATH',
    'LIBRARY_PATH',
    'COMPILER_PATH',
    'GCC_EXEC_PREFIX',
)

FORBIDDEN_FLAG_PATTERNS = (
    '-specs=',
    '--sysroot',
    '-isysroot',
    'staging_dir',
    'toolchain-',
    'build_dir/',
)

FORBIDDEN_HOST_PATH_PREFIXES = (
    '/home/',
    '/root/',
    '/srv/',
    '/opt/',
    '/usr/local/',
    '/lib/x86_64-linux-gnu',
    '/usr/lib/x86_64-linux-gnu',
    '/usr/include/x86_64-linux-gnu',
)

PATH_TAKING_FLAGS = (
    '-I',
    '-L',
    '-isystem',
    '-idirafter',
    '-iquote',
    '-B',
    '-include',
    '-imacros',
)

WL_PATH_FLAGS = (
    '-L',
    '-R',
    '-rpath',
    '--rpath',
    '-rpath-link',
    '--rpath-link',
    '--dynamic-linker',
    '-dynamic-linker',
)

ALLOWED_SANDBOX_PATH_ENTRIES = frozenset({
    '/usr/bin',
    '/usr/sbin',
    '/bin',
    '/sbin',
})


def parse_dotconfig(config_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in config_path.read_text(errors='replace').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, val = line.split('=', 1)
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = val[1:-1]
        values[key.strip()] = val
    return values


def _is_enabled(cfg: dict[str, str], key: str) -> bool:
    return cfg.get(key) == 'y'


def _strip_forbidden_tokens(tokens: list[str]) -> list[str]:
    clean: list[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in ('--sysroot', '-isysroot'):
            skip_next = True
            continue
        if any(pat in tok for pat in FORBIDDEN_FLAG_PATTERNS):
            continue
        clean.append(tok)
    return clean


PROFILES = ('default', 'glibc', 'gcc-bootstrap', 'opt-o3')

CONFIG_FLAG_KEYS = (
    'CONFIG_TARGET_OPTIMIZATION',
    'CONFIG_PKG_CHECK_FORMAT_SECURITY',
    'CONFIG_PKG_ASLR_PIE_ALL',
    'CONFIG_PKG_ASLR_PIE_REGULAR',
    'CONFIG_PKG_CC_STACKPROTECTOR_ALL',
    'CONFIG_PKG_CC_STACKPROTECTOR_STRONG',
    'CONFIG_PKG_CC_STACKPROTECTOR_REGULAR',
    'CONFIG_PKG_FORTIFY_SOURCE_3',
    'CONFIG_PKG_FORTIFY_SOURCE_2',
    'CONFIG_PKG_FORTIFY_SOURCE_1',
    'CONFIG_PKG_RELRO_FULL',
    'CONFIG_PKG_RELRO_PARTIAL',
    'CONFIG_PKG_DT_RELR',
)

GLIBC_FORBIDDEN_FLAG_PREFIXES = (
    '-Os',
    '-fstack-protector',
    '-D_FORTIFY_SOURCE',
    '-Werror=format-security',
)

GCC_BOOTSTRAP_FORBIDDEN_ENV_KEYS = (
    'CC',
    'CXX',
    'CFLAGS',
    'CXXFLAGS',
    'CPPFLAGS',
    'LDFLAGS',
)

GCC_BOOTSTRAP_FLAG_VARS = (
    'STAGE1_CFLAGS',
    'BOOT_CFLAGS',
    'BOOT_LDFLAGS',
    'CFLAGS_FOR_TARGET',
    'CXXFLAGS_FOR_TARGET',
    'LDFLAGS_FOR_TARGET',
)

GCC_BOOTSTRAP_CPU_VARS = (
    'STAGE1_CFLAGS',
    'BOOT_CFLAGS',
    'CFLAGS_FOR_TARGET',
    'CXXFLAGS_FOR_TARGET',
)


def _strip_opt_tokens(tokens: list[str]) -> list[str]:
    return [tok for tok in tokens if not tok.startswith('-O')]


def _prefix_map_flag(prefix_map_pkg: str | None) -> list[str]:
    if not prefix_map_pkg:
        return []
    if '/' in prefix_map_pkg or '..' in prefix_map_pkg or any(ch.isspace() for ch in prefix_map_pkg):
        raise ValueError(f'Invalid prefix_map_pkg: {prefix_map_pkg!r}')
    return [f'-ffile-prefix-map=/work=/usr/src/{prefix_map_pkg}']


def derive_native_env(
    config_path: Path,
    profile: str = 'default',
    prefix_map_pkg: str | None = None,
) -> dict[str, str]:
    """Derive sanitized native x86_64 tool and compiler flags from an OpenWrt .config."""
    if profile not in PROFILES:
        raise ValueError(f'Unsupported native_flags profile {profile!r}; expected one of {PROFILES}')

    cfg = parse_dotconfig(config_path)

    opt_raw = cfg.get('CONFIG_TARGET_OPTIMIZATION', '-Os -pipe')
    opt_tokens = _strip_forbidden_tokens(shlex.split(opt_raw))
    prefix_flags = _prefix_map_flag(prefix_map_pkg)

    hardening_cflags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_CHECK_FORMAT_SECURITY'):
        hardening_cflags.extend(['-Wformat', '-Werror=format-security'])

    pic_flags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_ASLR_PIE_ALL') or _is_enabled(cfg, 'CONFIG_PKG_ASLR_PIE_REGULAR'):
        pic_flags.append('-fPIC')

    ssp_flags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_CC_STACKPROTECTOR_ALL'):
        ssp_flags.append('-fstack-protector-all')
    elif _is_enabled(cfg, 'CONFIG_PKG_CC_STACKPROTECTOR_STRONG'):
        ssp_flags.append('-fstack-protector-strong')
    elif _is_enabled(cfg, 'CONFIG_PKG_CC_STACKPROTECTOR_REGULAR'):
        ssp_flags.append('-fstack-protector')

    fortify_flags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_FORTIFY_SOURCE_3'):
        fortify_flags.append('-D_FORTIFY_SOURCE=3')
    elif _is_enabled(cfg, 'CONFIG_PKG_FORTIFY_SOURCE_2'):
        fortify_flags.append('-D_FORTIFY_SOURCE=2')
    elif _is_enabled(cfg, 'CONFIG_PKG_FORTIFY_SOURCE_1'):
        fortify_flags.append('-D_FORTIFY_SOURCE=1')

    relro_ldflags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_RELRO_FULL'):
        relro_ldflags.extend(['-Wl,-z,relro', '-Wl,-z,now'])
    elif _is_enabled(cfg, 'CONFIG_PKG_RELRO_PARTIAL'):
        relro_ldflags.append('-Wl,-z,relro')

    relr_ldflags: list[str] = []
    if _is_enabled(cfg, 'CONFIG_PKG_DT_RELR'):
        relr_ldflags.append('-Wl,-z,pack-relative-relocs')

    if profile == 'default':
        cflags = [
            '-march=x86-64', '-mtune=generic',
            *opt_tokens, *hardening_cflags, *pic_flags, *ssp_flags, *fortify_flags, *prefix_flags,
        ]
        ldflags = [*relro_ldflags, *relr_ldflags]
        env = dict(TOOL_VARS)
        env['CFLAGS'] = ' '.join(cflags)
        env['CXXFLAGS'] = ' '.join(cflags)
        env['LDFLAGS'] = ' '.join(ldflags)
    elif profile == 'opt-o3':
        non_opt = _strip_opt_tokens(opt_tokens)
        cflags = [
            '-march=x86-64', '-mtune=generic', '-O3',
            *non_opt, *hardening_cflags, *pic_flags, *ssp_flags, *fortify_flags, *prefix_flags,
        ]
        ldflags = [*relro_ldflags, *relr_ldflags]
        env = dict(TOOL_VARS)
        env['CFLAGS'] = ' '.join(cflags)
        env['CXXFLAGS'] = ' '.join(cflags)
        env['LDFLAGS'] = ' '.join(ldflags)
    elif profile == 'glibc':
        non_opt = _strip_opt_tokens(opt_tokens)
        cflags = ['-O2', *non_opt, '-march=x86-64', '-mtune=generic', *prefix_flags]
        ldflags = [*relr_ldflags]
        env = dict(TOOL_VARS)
        env['CFLAGS'] = ' '.join(cflags)
        env['CXXFLAGS'] = ' '.join(cflags)
        env['LDFLAGS'] = ' '.join(ldflags)
    elif profile == 'gcc-bootstrap':
        non_opt = _strip_opt_tokens(opt_tokens)
        stage1_cflags = ['-O2', *non_opt, '-march=x86-64', '-mtune=generic']
        boot_cflags = [
            '-O2', *non_opt, '-march=x86-64', '-mtune=generic',
            *pic_flags, *ssp_flags, *fortify_flags, *prefix_flags,
        ]
        target_cflags = [
            '-O2', *non_opt, '-march=x86-64', '-mtune=generic',
            *ssp_flags, *fortify_flags, *prefix_flags,
        ]
        boot_ldflags = [*relro_ldflags, *relr_ldflags]
        env = {
            'AR': 'ar',
            'NM': 'nm',
            'RANLIB': 'ranlib',
            'READELF': 'readelf',
            'STRIP': 'strip',
            'STAGE1_CFLAGS': ' '.join(stage1_cflags),
            'BOOT_CFLAGS': ' '.join(boot_cflags),
            'BOOT_LDFLAGS': ' '.join(boot_ldflags),
            'CFLAGS_FOR_TARGET': ' '.join(target_cflags),
            'CXXFLAGS_FOR_TARGET': ' '.join(target_cflags),
            'LDFLAGS_FOR_TARGET': ' '.join(boot_ldflags),
        }
    else:
        raise ValueError(f'Unhandled profile: {profile!r}')

    errors = validate_native_env(env, profile=profile)
    if errors:
        raise ValueError('Derived native environment failed self-check: ' + '; '.join(errors))
    return env


def _is_forbidden_path(path: str) -> bool:
    cleaned = path.lstrip('=')
    if cleaned in ('/tmp', '/var') or cleaned.startswith(('/tmp/', '/var/')):
        return True
    return any(prefix in cleaned for prefix in FORBIDDEN_HOST_PATH_PREFIXES)


def _validate_flag_tokens(flag_var: str, val: str, errors: list[str]) -> list[str]:
    try:
        tokens = shlex.split(val)
    except ValueError as exc:
        errors.append(f'Malformed quoting in {flag_var}: {exc}')
        return []
    for idx, tok in enumerate(tokens):
        if tok == '-specs':
            errors.append(f'Forbidden flag -specs leaked into {flag_var}: {val!r}')
        for pat in FORBIDDEN_FLAG_PATTERNS:
            if pat in tok:
                errors.append(f'Forbidden pattern {pat!r} leaked into {flag_var}: {val!r}')
        for prefix in FORBIDDEN_HOST_PATH_PREFIXES:
            if prefix in tok:
                errors.append(f'Host path prefix {prefix!r} leaked into {flag_var}: {val!r}')
        if tok in PATH_TAKING_FLAGS and idx + 1 < len(tokens):
            if _is_forbidden_path(tokens[idx + 1]):
                errors.append(f'Host/temp path leaked via {tok} into {flag_var}: {val!r}')
        else:
            for pflag in PATH_TAKING_FLAGS:
                if tok.startswith(pflag) and len(tok) > len(pflag):
                    if _is_forbidden_path(tok[len(pflag):]):
                        errors.append(f'Host/temp path leaked via {pflag} into {flag_var}: {val!r}')
                    break
        if tok.startswith('-Wl,'):
            wl_parts = tok[4:].split(',')
            for pidx, part in enumerate(wl_parts):
                if part.startswith(('-L', '-R')) and len(part) > 2 and _is_forbidden_path(part[2:]):
                    errors.append(f'Host/temp path leaked via -Wl,{part[:2]} into {flag_var}: {val!r}')
                elif '=' in part:
                    opt, rhs = part.split('=', 1)
                    if opt in WL_PATH_FLAGS and _is_forbidden_path(rhs):
                        errors.append(f'Host/temp path leaked via -Wl,{opt}= into {flag_var}: {val!r}')
                elif part in WL_PATH_FLAGS:
                    nxt_part = ''
                    if pidx + 1 < len(wl_parts):
                        nxt_part = wl_parts[pidx + 1]
                    elif idx + 1 < len(tokens) and tokens[idx + 1].startswith('-Wl,'):
                        nxt_part = tokens[idx + 1][4:].split(',', 1)[0]
                    if nxt_part and _is_forbidden_path(nxt_part):
                        errors.append(f'Host/temp path leaked via -Wl,{part} into {flag_var}: {val!r}')
        if 'prefix-map=' in tok:
            mapping = tok.split('prefix-map=', 1)[1]
            for side in mapping.split('='):
                if _is_forbidden_path(side):
                    errors.append(f'Host/temp path leaked via prefix-map into {flag_var}: {val!r}')
                    break
    return tokens


def _validate_cpu_baseline(flag_var: str, toks: list[str], errors: list[str]) -> None:
    if '-march=x86-64' not in toks or '-mtune=generic' not in toks:
        errors.append(f'Missing generic x86-64 CPU baseline in {flag_var}')
    for tok in toks:
        if tok.startswith('-march=') and tok != '-march=x86-64':
            errors.append(f'Non-baseline CPU arch {tok!r} in {flag_var}')
        if tok.startswith('-mtune=') and tok != '-mtune=generic':
            errors.append(f'Non-baseline CPU tune {tok!r} in {flag_var}')


def validate_native_env(env: dict[str, str], profile: str = 'default') -> list[str]:
    """Validate that a native compilation environment has no cross/host leaks."""
    errors: list[str] = []
    if profile not in PROFILES:
        return [f'Unsupported native_flags profile {profile!r}']

    for key in FORBIDDEN_ENV_KEYS:
        if key in env and env[key] != '':
            errors.append(f'Forbidden cross/host variable present: {key}')

    if 'PATH' in env:
        path_val = env['PATH']
        path_parts = path_val.split(':') if path_val else []
        if not path_parts or any(p not in ALLOWED_SANDBOX_PATH_ENTRIES for p in path_parts):
            errors.append(f'Forbidden PATH entry in sandbox env: {path_val!r}')

    if profile == 'gcc-bootstrap':
        for key in GCC_BOOTSTRAP_FORBIDDEN_ENV_KEYS:
            if key in env:
                errors.append(f'gcc-bootstrap profile forbids exporting {key}')
        for tool in ('AR', 'NM', 'RANLIB', 'READELF', 'STRIP'):
            actual = env.get(tool)
            expected = TOOL_VARS[tool]
            if actual != expected:
                errors.append(f'{tool}={actual!r}, expected {expected!r}')
        parsed_tokens: dict[str, list[str]] = {}
        for flag_var in GCC_BOOTSTRAP_FLAG_VARS:
            parsed_tokens[flag_var] = _validate_flag_tokens(flag_var, env.get(flag_var, ''), errors)
        for flag_var in GCC_BOOTSTRAP_CPU_VARS:
            _validate_cpu_baseline(flag_var, parsed_tokens.get(flag_var, []), errors)
        return errors

    for tool, expected in TOOL_VARS.items():
        actual = env.get(tool)
        if actual != expected:
            errors.append(f'{tool}={actual!r}, expected {expected!r}')

    parsed_tokens = {}
    for flag_var in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS'):
        parsed_tokens[flag_var] = _validate_flag_tokens(flag_var, env.get(flag_var, ''), errors)

    for flag_var in ('CFLAGS', 'CXXFLAGS'):
        toks = parsed_tokens.get(flag_var, [])
        _validate_cpu_baseline(flag_var, toks, errors)
        if profile == 'opt-o3':
            if '-O3' not in toks:
                errors.append(f'opt-o3 profile requires -O3 in {flag_var}')
            if '-Os' in toks:
                errors.append(f'opt-o3 profile forbids -Os in {flag_var}')

    if profile == 'glibc':
        for flag_var in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS'):
            toks = parsed_tokens.get(flag_var, [])
            for idx, tok in enumerate(toks):
                if any(tok.startswith(pfx) for pfx in GLIBC_FORBIDDEN_FLAG_PREFIXES):
                    errors.append(f'glibc profile forbids flag {tok!r} in {flag_var}')
                elif tok == '-D' and idx + 1 < len(toks) and toks[idx + 1].startswith('_FORTIFY_SOURCE'):
                    errors.append(f'glibc profile forbids flag -D {toks[idx + 1]!r} in {flag_var}')

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--config',
        type=Path,
        default=Path(__file__).resolve().parent.parent / 'configs/native-seed.config',
    )
    parser.add_argument('--profile', choices=PROFILES, default='default')
    parser.add_argument('--prefix-map-pkg', default=None)
    parser.add_argument('--format', choices=('json', 'shell'), default='json')
    parser.add_argument('--check', action='store_true', help='Validate derived env and exit')
    args = parser.parse_args(argv)

    env = derive_native_env(args.config, profile=args.profile, prefix_map_pkg=args.prefix_map_pkg)
    errors = validate_native_env(env, profile=args.profile)
    if errors:
        for err in errors:
            print(f'native_flags ERROR: {err}', file=sys.stderr)
        return 1

    if args.check:
        print(f'native_flags check OK (profile={args.profile})')
        return 0

    if args.format == 'json':
        print(json.dumps(env, indent=2, sort_keys=True))
    else:
        for k in sorted(env.keys()):
            print(f'export {k}={shlex.quote(env[k])}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
