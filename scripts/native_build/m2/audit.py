"""Independent M2-C audit suite: B2 compare, B3-B5 repo/root ELF & APK audit, B6-B8 zero-M1 probes."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zlib


from native_build.apk import adbdump_json, verify_apk_files_signed
from native_build.bootstrap import gcc16, seed as native_seed
from native_build.compat import checkout_lock
from native_build.runner.environment import reject_unaudited_overrides
import native_flags
from native_build.m2 import gcc_config, recipes, toolchain as native_m2

SCRIPTS_DIR = Path(__file__).resolve().parents[2]


EXPECTED_PT_INTERP = '/lib64/ld-linux-x86-64.so.2'

REQUIRED_REPO_SONAMES = (
    'libc.so.6',
    'libm.so.6',
    'libmvec.so.1',
    'libgcc_s.so.1',
    'libstdc++.so.6',
    'libatomic.so.1',
    'libquadmath.so.0',
    'libgomp.so.1',
    'libz.so.1',
    'libzstd.so.1',
)

GLIBC_EMPTY_STUB_ARCHIVES = (
    'usr/lib/libpthread.a',
    'usr/lib/libdl.a',
    'usr/lib/librt.a',
    'usr/lib/libutil.a',
    'usr/lib/libanl.a',
)


def parse_apk_name_version(filename: str) -> tuple[str, str]:
    """Split '<pkg>-<ver>.apk' into (pkg, ver)."""
    stem = filename[:-4] if filename.endswith('.apk') else filename
    pkg = native_seed.apk_package_name(filename)
    ver = stem[len(pkg) + 1:] if stem.startswith(pkg + '-') else ''
    return pkg, ver


def parse_elf_rebuild_reservations(rebuilds_mk: Path) -> set[tuple[str, str]]:
    """Parse configs/apk-elf-rebuilds.mk into reserved (pkg, version) pairs."""
    reserved: set[tuple[str, str]] = set()
    if not rebuilds_mk.is_file():
        return reserved
    pat = re.compile(r'^ELF_REBUILD_(.+?)_([0-9][^:=]*):=(.+)$')
    for raw_line in rebuilds_mk.read_text(errors='replace').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        m = pat.match(line)
        if not m:
            continue
        pkg, old_ver, new_ver = m.group(1), m.group(2).strip(), m.group(3).strip()
        reserved.add((pkg, old_ver))
        reserved.add((pkg, new_ver))
    return reserved


def expected_linux_version_code(version_str: str) -> int:
    parts = [int(x) for x in version_str.split('.')]
    while len(parts) < 3:
        parts.append(0)
    return (parts[0] << 16) + (parts[1] << 8) + parts[2]


def expected_uapi_output(version_str: str) -> str:
    """Match the three components printed by the LINUX_VERSION_CODE probe."""
    code = expected_linux_version_code(version_str)
    return f'{code >> 16}.{(code >> 8) & 255}.{code & 255}'


def _run_readelf(args: list[str], path: Path) -> str:
    res = subprocess.run(
        ['readelf', *args, str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return res.stdout


def extract_gcc_comments(path: Path) -> list[str]:
    """Return all GCC: comment strings from readelf -p .comment on an ELF, .o, or .a file."""
    out = _run_readelf(['-p', '.comment'], path)
    comments: list[str] = []
    for line in out.splitlines():
        m = re.search(r'\[\s*[0-9a-fA-F]+\]\s+(GCC:.*)$', line)
        if m:
            comments.append(m.group(1).strip())
    return comments


def inspect_elf_metadata(path: Path) -> dict[str, object]:
    """Inspect ELF machine, type, PT_INTERP, RPATH/RUNPATH, SONAME, RELRO, BIND_NOW, RELR, Build-ID."""
    hdr = _run_readelf(['-hW'], path)
    phdr = _run_readelf(['-lW'], path)
    dyn = _run_readelf(['-dW'], path)
    notes = _run_readelf(['-nW'], path)

    elf_type = None
    machine = None
    for line in hdr.splitlines():
        s = line.strip()
        if s.startswith('Type:'):
            elf_type = s.split(':', 1)[1].strip()
        elif s.startswith('Machine:'):
            machine = s.split(':', 1)[1].strip()

    interp = None
    m_interp = re.search(r'\[Requesting program interpreter:\s*([^\]]+)\]', phdr)
    if m_interp:
        interp = m_interp.group(1).strip()

    has_relro = 'GNU_RELRO' in phdr
    has_dynamic = 'Dynamic section at offset' in dyn
    rpaths: list[str] = []
    soname = None
    has_bind_now = False
    has_relr = False
    for line in dyn.splitlines():
        if '(RPATH)' in line or '(RUNPATH)' in line:
            rpaths.append(line.strip())
        if '(SONAME)' in line:
            ms = re.search(r'Library soname:\s*\[([^\]]+)\]', line)
            if ms:
                soname = ms.group(1)
        if '(BIND_NOW)' in line:
            has_bind_now = True
        elif '(FLAGS)' in line and 'BIND_NOW' in line:
            has_bind_now = True
        elif '(FLAGS_1)' in line and re.search(r'\bNOW\b', line):
            has_bind_now = True
        if '(RELR)' in line:
            has_relr = True

    has_build_id = 'Build ID:' in notes
    return {
        'type': elf_type,
        'machine': machine,
        'interp': interp,
        'has_dynamic': has_dynamic,
        'rpaths': rpaths,
        'soname': soname,
        'has_relro': has_relro,
        'has_bind_now': has_bind_now,
        'has_relr': has_relr,
        'has_build_id': has_build_id,
    }


def _toolchain_manifest(output_dir: Path) -> dict:
    return json.loads((output_dir / native_m2.M2_MANIFEST_NAME).read_text())


def _gcc_version(manifest: dict) -> str:
    return native_m2.manifest_gcc_version(manifest)


def audit_compare(output_dir: Path) -> dict[str, object]:
    """Recompute the independent comparison using the archived batch version."""
    output_dir = output_dir.resolve()
    errors: list[str] = []
    stage = native_m2.M2_FINAL_STAGE
    try:
        res_boot = native_m2._load_or_audit_compare(output_dir, stage, 'm2.1', f'{stage}/01-gcc-bootstrap.log')
    except (KeyError, TypeError, ValueError) as exc:
        return {'passed': False, 'errors': [str(exc)]}

    if not res_boot.get('passed'):
        errors.extend(f'm2.1: {e}' for e in res_boot.get('errors', []))

    report_path = output_dir / native_m2.M2_COMPARE_REPORT_NAME
    manifest_path = output_dir / native_m2.M2_MANIFEST_NAME
    if not report_path.is_file():
        errors.append(f'Missing archived compare report: {report_path}')
    else:
        try:
            archived = json.loads(report_path.read_text())
        except (OSError, ValueError) as exc:
            errors.append(f'Invalid archived compare report {report_path}: {exc}')
        else:
            if not (isinstance(archived, dict) and archived.get('passed') is True and archived.get('status') == 'pass'):
                errors.append(f'Archived compare report did not pass: {report_path}')
            else:
                arch_sub = archived.get('bootstrap')
                if not isinstance(arch_sub, dict):
                    errors.append('Archived compare report missing bootstrap record')
                else:
                    for field in (
                        'passed',
                        'gcc_config',
                        'config_checks',
                        'skipped_post_compare_target_subdirs',
                        'stage_current',
                        'stage_final',
                        'stage_last',
                        'layout',
                        'compared_objects',
                        'differing_objects',
                        'missing_stage2',
                        'missing_stage3',
                        'stage3_binary_provenance',
                    ):
                        if arch_sub.get(field) != res_boot.get(field):
                            errors.append(
                                f'Archived compare report bootstrap.{field} differs from live recomputation'
                            )

        if not manifest_path.is_file():
            errors.append(f'Missing M2 manifest for compare report digest check: {manifest_path}')
        else:
            try:
                manifest = json.loads(manifest_path.read_text())
            except (OSError, ValueError) as exc:
                errors.append(f'Invalid M2 manifest {manifest_path}: {exc}')
            else:
                cev = manifest.get('compare_evidence') if isinstance(manifest, dict) else None
                if not isinstance(cev, dict):
                    errors.append('M2 manifest missing compare_evidence')
                else:
                    compact = cev.get('bootstrap')
                    if 'gcc_config' in res_boot or compact is not None:
                        fields = ('gcc_config', 'config_checks', 'stage3_binary_provenance')
                        if not isinstance(compact, dict) or any(compact.get(k) != res_boot.get(k) for k in fields):
                            errors.append('M2 manifest bootstrap differs from live recomputation')
                    actual_sha = native_seed.sha256_file(report_path)
                    if cev.get('report_sha256') != actual_sha:
                        errors.append(
                            f'M2 manifest report_sha256 mismatch against archived {report_path.name}'
                        )
                    if cev.get('report_rel') != native_m2.M2_COMPARE_REPORT_NAME:
                        errors.append(
                            f'M2 manifest report_rel={cev.get("report_rel")!r}, expected {native_m2.M2_COMPARE_REPORT_NAME!r}'
                        )

    return {
        'passed': not errors,
        'errors': errors,
        'bootstrap': res_boot,
    }


GCC_RUNTIME_SONAMES = {
    'libgcc1': 'libgcc_s.so.1',
    'libstdcpp6': 'libstdc++.so.6',
    'libatomic1': 'libatomic.so.1',
    'libquadmath1': 'libquadmath.so.0',
    'libgomp1': 'libgomp.so.1',
}


RUNTIME32 = {f'lib32-{name[3:]}': soname for name, soname in GCC_RUNTIME_SONAMES.items()}
ALL_RUNTIMES = GCC_RUNTIME_SONAMES | recipes.GCC_EXTRA_SONAMES | RUNTIME32


# Development links can point across APKs only to the matching runtime.
GCC_DEV_RUNTIMES = {
    'gcc-libitm': ('libitm1',),
    'gcc-gfortran': ('libgfortran5',),
    'gcc-objc': ('libobjc4',),
    'gcc-go': ('libgo25',),
    'gcc-algol68': ('libga68-2',),
    'gcc-gdc': ('libgphobos7', 'libgdruntime7'),
    'gcc-gnat': ('libgnat16', 'libgnarl16'),
    'gcc-sanitizers': ('libasan8', 'libhwasan0', 'liblsan0', 'libubsan1', 'libtsan2'),
    'gcc-gm2': tuple(f'libm2{lib}21' for lib in ('cor', 'iso', 'log', 'min', 'pim')),
    'gcc-multilib': (*RUNTIME32, *recipes.GCC_EXTRA_SONAMES),
    'gcc-plugin-nvptx': ('gcc-plugin-nvptx',),
    'gcc-plugin-amdgcn': ('gcc-plugin-amdgcn',),
}


def gcc_development_links(pkg: str, private: Path) -> dict[Path, Path]:
    sonames = ALL_RUNTIMES | {'gcc-plugin-nvptx': 'libgomp-plugin-nvptx.so.1',
                              'gcc-plugin-amdgcn': 'libgomp-plugin-gcn.so.1'}
    m32 = pkg == 'gcc-multilib'
    parent = private / '32' if m32 else private
    libdir = Path('usr/lib32' if m32 else 'usr/lib')
    links = {}
    for runtime in GCC_DEV_RUNTIMES.get(pkg, ()):
        soname = sonames[runtime]
        if soname == 'libgcc_s.so.1':
            continue  # The unversioned name must be a linker script.
        if soname.startswith(('libgnat-', 'libgnarl-')):
            dev = parent / 'adalib' / soname.replace('-16.so', '.so')
        else:
            dev = parent / soname.rsplit('.', 1)[0]
        links[dev] = Path(os.path.relpath(libdir / soname, dev.parent))
    return links


def gcc_package_errors(
    pkg: str, version: str, info: dict, driver_version: str, directory: Path, owners: dict[Path, str],
) -> list[str]:
    """Check signed payloads independently of the feed's install manifest."""
    errors = []
    if (info.get('name'), info.get('version')) != (pkg, version):
        errors.append(f'GCC APK identity mismatch: {pkg}-{version}')
    deps = info.get('depends', [])
    if (pkg in native_m2.GCC_FRONTENDS or pkg.startswith('gcc-')) and f'gcc={driver_version}' not in deps:
        errors.append(f'{pkg} requires an exact dependency on gcc={driver_version}')
    if (pkg in ALL_RUNTIMES or pkg == 'lib32-gcc-extra') and any(re.match(r'^gcc(?:$|[=<>~])', dep) for dep in deps):
        errors.append(f'{pkg} must not depend on gcc')

    release = driver_version.rsplit('-r', 1)[0]
    private = Path('usr/lib/gcc') / native_m2.M2_GCC_TARGET_TRIPLE / gcc16.install_version(release)
    expected_links = {}
    if pkg == 'gcc':
        expected_links[Path('usr/lib/bfd-plugins/liblto_plugin.so')] = (
            Path('..') / private.relative_to('usr/lib') / 'liblto_plugin.so')
        for binary in ('cc1', 'cc1plus', 'lto1', 'collect2', 'lto-wrapper', 'liblto_plugin.so'):
            path = directory / private / binary
            if path.is_symlink() or not path.is_file():
                errors.append(f'Missing private GCC file: {binary}')
        for soname in GCC_RUNTIME_SONAMES.values():
            if soname != 'libgcc_s.so.1':
                expected_links[private / soname.rsplit('.', 1)[0]] = Path('../../..') / soname
        for path, target in expected_links.items():
            link = directory / path
            if not link.is_symlink() or link.readlink() != target:
                errors.append(f'Invalid GCC development link: {path} -> {target}')
    libdir = Path('usr/lib32' if pkg in RUNTIME32 else 'usr/lib')
    if pkg in ALL_RUNTIMES:
        runtime = directory / libdir / ALL_RUNTIMES[pkg]
        if not runtime.is_file():
            errors.append(f'Missing runtime {runtime.name} in {pkg}')
    for binary in native_m2.GCC_FRONTENDS.get(pkg, ()):
        path = directory / private / binary
        if path.is_symlink() or not path.is_file():
            errors.append(f'Missing private frontend {binary} in {pkg}')

    optional_links = gcc_development_links(pkg, private) if release == gcc16.VERSION else {}
    for path in directory.rglob('*'):
        if not path.is_symlink() and not path.is_file():
            continue
        rel = path.relative_to(directory)
        if rel in owners:
            errors.append(f'Duplicate GCC file {rel} in {pkg} and {owners[rel]}')
        owners[rel] = pkg
        if pkg in ALL_RUNTIMES and not rel.is_relative_to('usr/lib/apk/packages'):
            soname = ALL_RUNTIMES[pkg]
            if rel.parent != libdir or not re.fullmatch(re.escape(soname) + r'(?:\.[0-9]+)*', rel.name):
                errors.append(f'Unexpected runtime payload in {pkg}: {rel}')
        if not path.is_symlink() or rel in expected_links:
            continue
        target = path.readlink()
        if optional_links.get(rel) == target:
            continue
        # Other aliases stay next to the real file in this same APK.
        if target.name != str(target) or not path.is_file() or path.with_name(target.name).is_symlink():
            errors.append(f'Invalid GCC package link in {pkg}: {rel} -> {target}')
    return errors


def _i686_archive(path: Path) -> bool:
    result = subprocess.run(['readelf', '-hW', str(path)], env=dict(os.environ, LC_ALL='C'),
                            capture_output=True, text=True, check=False)
    classes = re.findall(r'^\s*Class:\s+(\S+)', result.stdout, re.MULTILINE)
    machines = re.findall(r'^\s*Machine:\s+(.+)$', result.stdout, re.MULTILINE)
    return (result.returncode == 0 and len(classes) == len(machines)
            and set(classes) == {'ELF32'} and set(machines) == {'Intel 80386'})


def _m32_payload(pkg: str, rel: str, multilib: bool) -> bool:
    private = f'usr/lib/gcc/{native_m2.M2_GCC_TARGET_TRIPLE}/{gcc16.install_version(gcc16.VERSION)}/32/'
    in_m32_dir = rel.startswith(('usr/lib32/', private))
    declared = multilib and pkg in (*recipes.GCC_MULTILIB_PACKAGES.values(), *recipes.GLIBC_MULTILIB)
    if in_m32_dir != declared:
        raise ValueError(f'GCC Multilib package/path mismatch: {pkg}:{rel}')
    return declared


def audit_repo(repo: Path, output_dir: Path, seed_dir: Path, *, extensions: Path | None = None) -> dict[str, object]:
    """Run B3 + B4 static full-repo audit of all signed APKs in m2-toolchain-repo."""
    repo = repo.resolve()
    output_dir = output_dir.resolve()
    seed_dir = seed_dir.resolve()

    repo_dir = output_dir / native_m2.M2_REPO_DIR_NAME
    root_dir = output_dir / native_m2.M2_ROOT_NAME
    keys_dir = root_dir / 'etc/apk/keys'
    index_path = repo_dir / 'packages.adb'

    errors: list[str] = []
    stats: dict[str, object] = {
        'apk_count': 0,
        'elf_scanned': 0,
        'archive_scanned': 0,
        'gcc_comments_checked': 0,
        'comment_counts': {},
        'bad_comments': [],
        'rpath_violations': [],
        'interp_violations': [],
        'hardening_violations': [],
        'found_sonames': [],
        'version_collisions': [],
    }

    host_apk = native_m2._find_host_apk(output_dir, repo=repo, seed_dir=seed_dir)
    if host_apk is None:
        return {'passed': False, 'errors': ['Missing host apk binary'], 'stats': stats}
    if not repo_dir.is_dir() or not index_path.is_file():
        return {'passed': False, 'errors': [f'Missing M2 repo or packages.adb at {repo_dir}'], 'stats': stats}
    if not keys_dir.is_dir():
        return {'passed': False, 'errors': [f'Missing M2 keys dir at {keys_dir}'], 'stats': stats}

    apks = sorted(repo_dir.glob('*.apk'))
    manifest = _toolchain_manifest(output_dir)
    stats['apk_count'] = len(apks)
    stats['local_rebuild_versions'] = []

    # 1. Host apk verify against M2 root's public-key.pem only.
    ver_res = subprocess.run(
        [
            str(host_apk.resolve()), 'verify',
            '--keys-dir', str(keys_dir.resolve()),
            str(index_path.resolve()),
            *[str(p.resolve()) for p in apks],
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if ver_res.returncode != 0:
        detail = ver_res.stderr.strip() or ver_res.stdout.strip() or f'exit {ver_res.returncode}'
        errors.append(f'apk verify failed: {detail}')

    # 2. Check package inventory, apk-elf-rebuilds.mk reservations, and M1 version collisions.
    reserved = parse_elf_rebuild_reservations(repo / 'configs/apk-elf-rebuilds.mk')
    m1_pairs: set[tuple[str, str]] = set()
    m1_repo_dir = seed_dir / native_seed.REPO_DIR_NAME
    if m1_repo_dir.is_dir():
        for m1_apk in m1_repo_dir.glob('*.apk'):
            m1_pairs.add(parse_apk_name_version(m1_apk.name))

    seen_pkgs: set[str] = set()
    for apk_path in apks:
        pkg, ver = parse_apk_name_version(apk_path.name)
        if pkg in seen_pkgs:
            errors.append(f'Duplicate APK in M2 repository: {pkg}')
        seen_pkgs.add(pkg)
        if (pkg, ver) in reserved:
            stats['local_rebuild_versions'].append(f'{pkg}={ver}')
        if (pkg, ver) in m1_pairs:
            msg = f'Version collides with M1 seed repo: {pkg}={ver}'
            errors.append(msg)
            stats['version_collisions'].append(msg)

    try:
        expected_pkgs = set(native_m2.manifest_repo_apks(manifest))
    except (KeyError, TypeError, ValueError) as exc:
        return {'passed': False, 'errors': [f'Invalid GCC inputs: {exc}'], 'stats': stats}
    if seen_pkgs != expected_pkgs:
        extra = sorted(seen_pkgs - expected_pkgs)
        missing = sorted(expected_pkgs - seen_pkgs)
        if extra:
            errors.append(f'Unexpected APKs in m2-toolchain-repo: {extra}')
        if missing:
            errors.append(f'Missing expected APKs in m2-toolchain-repo: {missing}')
    if 'libquadmath0' in seen_pkgs or 'libquadmath1' not in seen_pkgs:
        errors.append('Expected libquadmath1 (not libquadmath0) in m2-toolchain-repo')

    # Keep the optional full-toolchain audit independent of M2 membership.
    if extensions is not None:
        from native_build.root.repository.producers import read_producers_ledger
        from native_build.root.toolchain_packages import OUTPUTS
        try:
            ledger = read_producers_ledger(extensions)
            owners = {name: source for source, names in OUTPUTS.items() for name in names}
            owners.update(recipes.GCC_LATE_PLUGINS)
            packages = native_m2.select_stage_apks(extensions, tuple(owners))
            verify_apk_files_signed(host_apk, keys_dir / 'public-key.pem', [extensions / 'packages.adb', *packages])
            for path in packages:
                name, version = parse_apk_name_version(path.name)
                entry = ledger.get(name, {})
                if (entry.get('track') != 'userspace' or entry.get('source') != owners[name]
                        or entry.get('filename') != path.name or entry.get('sha256') != native_seed.sha256_file(path)):
                    errors.append(f'Invalid userspace toolchain owner or digest: {path.name}')
                if (name, version) in m1_pairs:
                    errors.append(f'Userspace version collides with M1: {path.name}')
            stats['userspace_apk_count'] = len(packages)
            apks.extend(packages)
        except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
            return {'passed': False, 'errors': errors + [str(exc)], 'stats': stats}

    # 3. Unpack every APK and scan all ELF / .o / .a / .pc / UAPI / GCC files.
    found_sonames: set[str] = set()
    sonames32 = set()
    expected_uapi_ver = manifest['kernel_uapi_version']
    gcc_version = _gcc_version(manifest)
    try:
        multilib = (gcc_version == gcc16.VERSION and
                    native_m2._manifest_gcc_config(manifest)['multilib'] == 'yes')
    except (KeyError, TypeError, ValueError) as exc:
        return {'passed': False, 'errors': [f'Invalid GCC configuration: {exc}'], 'stats': stats}
    inputs = manifest.get('build_inputs') or manifest.get('gcc_build_inputs')
    identity = (native_m2.compiler_identity(inputs) if inputs
                else f'(OpenWrt GCC {gcc_version} native-m2) {gcc_version}')
    expected_comment = f'GCC: {identity}'
    expected_uapi_code = expected_linux_version_code(expected_uapi_ver)
    versions = dict(map(parse_apk_name_version, manifest['apks']))
    driver_version = versions['gcc']
    gcc_owners = {}

    with tempfile.TemporaryDirectory(prefix='native-m2-repo-audit.') as td:
        tmp_root = Path(td)
        for apk_path in apks:
            pkg, version = parse_apk_name_version(apk_path.name)
            ext_dir = tmp_root / apk_path.stem
            ext_dir.mkdir(parents=True, exist_ok=True)
            ext_res = subprocess.run(
                [
                    str(host_apk.resolve()),
                    '--keys-dir', str(keys_dir.resolve()),
                    'extract', '--no-chown',
                    '--destination', str(ext_dir.resolve()),
                    str(apk_path.resolve()),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if ext_res.returncode != 0:
                errors.append(f'apk extract failed for {apk_path.name}: {ext_res.stderr.strip()}')
                continue

            if multilib and pkg in ('libc32', 'libc32-dev', 'gcc-libitm', 'gcc-plugin-nvptx', 'gcc-plugin-amdgcn'):
                deps = adbdump_json(host_apk, apk_path)['info'].get('depends', [])
                peer = {'libc32': 'lib32-gcc1', 'gcc-libitm': 'libitm1'}.get(pkg)
                if peer and peer not in deps:
                    errors.append(f'{pkg} missing runtime dependency {peer}')
                if pkg.startswith('gcc-plugin-') and f"libgomp1={versions.get('libgomp1')}" not in deps:
                    errors.append(f'{pkg} missing matching libgomp1')
                if pkg == 'libc32-dev':
                    for header in ('stubs-32.h', 'lib-names-32.h'):
                        if not (ext_dir / 'usr/include/gnu' / header).is_file():
                            errors.append(f'{pkg} missing {header}')
            if pkg in native_m2.GCC_APK_NAMES:
                info = adbdump_json(host_apk, apk_path)['info']
                if multilib and pkg == 'gcc':
                    private = ext_dir / 'usr/lib/gcc' / native_m2.M2_GCC_TARGET_TRIPLE / '16'
                    if not (private / 'libisl.so.23').is_file():
                        errors.append('Missing private GCC Graphite library')
                errors.extend(gcc_package_errors(pkg, version, info, driver_version, ext_dir, gcc_owners))

            # Package-specific content checks.
            if pkg == 'linux-uapi-headers':
                vh = ext_dir / 'usr/include/linux/version.h'
                if not vh.is_file():
                    errors.append('linux-uapi-headers missing usr/include/linux/version.h')
                else:
                    m_code = re.search(r'#define\s+LINUX_VERSION_CODE\s+(\d+)', vh.read_text())
                    if not m_code or int(m_code.group(1)) != expected_uapi_code:
                        errors.append(
                            f'linux-uapi-headers LINUX_VERSION_CODE mismatch (expected {expected_uapi_code} for {expected_uapi_ver})'
                        )
                for stray in ext_dir.rglob('*'):
                    if stray.name in ('.install', '..install.cmd'):
                        errors.append(f'Stray kernel build stamp in linux-uapi-headers: {stray.relative_to(ext_dir)}')

            if pkg == 'libc':
                libc_so = ext_dir / 'usr/lib/libc.so.6'
                if not libc_so.is_file():
                    errors.append('libc APK missing usr/lib/libc.so.6')
                else:
                    raw = libc_so.read_bytes()
                    for req_bytes in (b'/usr/lib/gconv', b'/usr/share/locale', b'/usr/lib/locale'):
                        if req_bytes not in raw:
                            errors.append(f'libc.so.6 missing embedded path {req_bytes.decode()}')
                    if b'\x00/share/locale\x00' in raw:
                        errors.append('libc.so.6 still embeds legacy M1 /share/locale path')
                if not (ext_dir / 'usr/lib/libmvec.so.1').exists():
                    errors.append('libc APK missing usr/lib/libmvec.so.1')

            if pkg == 'libc-dev':
                libc_script = ext_dir / 'usr/lib/libc.so'
                if not libc_script.is_file():
                    errors.append('libc-dev missing usr/lib/libc.so linker script')
                else:
                    txt = libc_script.read_text(errors='replace')
                    if '/usr/lib/' in txt or '/lib/' in txt or '/lib64/' in txt:
                        errors.append('libc-dev usr/lib/libc.so contains absolute library paths')
                    if not re.search(
                        r'GROUP\s*\(\s*libc\.so\.6\s+libc_nonshared\.a\s+AS_NEEDED\s*\(\s*ld-linux-x86-64\.so\.2\s*\)\s*\)',
                        txt,
                    ):
                        errors.append('libc-dev usr/lib/libc.so missing expected GROUP(...) directive')
                for stub_rel in GLIBC_EMPTY_STUB_ARCHIVES:
                    sp = ext_dir / stub_rel
                    if not sp.is_file() or sp.read_bytes() != b'!<arch>\n':
                        errors.append(f'libc-dev missing or invalid 8-byte stub archive: {stub_rel}')

            if pkg == 'gcc':
                if gcc_version == native_m2.M2_GCC_VERSION:
                    private = ext_dir / 'usr/lib/gcc' / native_m2.M2_GCC_TARGET_TRIPLE / '16'
                    for filename in ('libatomic_asneeded.so', 'libgcc_s_asneeded.so'):
                        if not (private / filename).is_file():
                            errors.append(f'gcc APK missing GCC linker script: {filename}')
                    link = private / 'libatomic_asneeded.a'
                    if not link.is_symlink() or link.readlink() != Path('libatomic.a') or not link.is_file():
                        errors.append('gcc APK missing static libatomic_asneeded.a link')
                for req_rel in (
                    'usr/bin/gcc-ar',
                    'usr/bin/gcc-nm',
                    'usr/bin/gcc-ranlib',
                    'usr/lib/bfd-plugins/liblto_plugin.so',
                ):
                    rp = ext_dir / req_rel
                    if not rp.exists() and not rp.is_symlink():
                        errors.append(f'gcc APK missing required file/symlink: {req_rel}')
                if list(ext_dir.rglob('gcc_env.sh')):
                    errors.append('gcc APK contains forbidden legacy gcc_env.sh')

            if pkg in ('zlib-dev', 'libzstd-dev'):
                pcs = list(ext_dir.rglob('*.pc'))
                if not pcs:
                    errors.append(f'{pkg} missing .pc file')
                for pc in pcs:
                    pc_txt = pc.read_text(errors='replace')
                    for leak in ('/home/', '/work', 'staging_dir'):
                        if leak in pc_txt:
                            errors.append(f'{pkg} {pc.name} leaks host/build path {leak!r}')

            # Scan every regular file inside this APK.
            for fpath in sorted(ext_dir.rglob('*')):
                if fpath.is_symlink() or not fpath.is_file():
                    continue
                rel = fpath.relative_to(ext_dir).as_posix()
                with fpath.open('rb') as fh:
                    header = fh.read(20)
                    magic = header[:8]

                is_elf = magic.startswith(b'\x7fELF')
                is_archive = magic == b'!<arch>\n'
                if not is_elf and not is_archive:
                    continue

                try:
                    m32 = _m32_payload(pkg, rel, multilib)
                except ValueError as exc:
                    errors.append(str(exc))
                    continue
                if is_archive:
                    if fpath.stat().st_size == 8:
                        continue
                    if m32 and not _i686_archive(fpath):
                        errors.append(f'{apk_path.name}:{rel}: expected i686 archive members')
                    stats['archive_scanned'] = int(stats['archive_scanned']) + 1
                else:
                    stats['elf_scanned'] = int(stats['elf_scanned']) + 1

                # .comment audit (ELF, .o, and .a archives):
                # - Zero host GCC comments across the signed repository.
                # Check compiler identity where an ELF retains its .comment section.
                comments = extract_gcc_comments(fpath)
                comment_counts: dict[str, int] = stats['comment_counts']  # type: ignore[assignment]
                is_gcc_pkg = pkg in native_m2.GCC_APK_NAMES
                for comment in comments:
                    stats['gcc_comments_checked'] = int(stats['gcc_comments_checked']) + 1
                    comment_counts[comment] = comment_counts.get(comment, 0) + 1
                    if comment == expected_comment:
                        continue
                    msg = f'{apk_path.name}:{rel}: unexpected .comment {comment!r}'
                    errors.append(msg)
                    stats['bad_comments'].append(msg)
                if (
                    is_gcc_pkg
                    and comments
                    and expected_comment not in comments
                ):
                    msg = (
                        f'{apk_path.name}:{rel}: final GCC package missing stage3 .comment '
                        f'{expected_comment!r} (found: {sorted(set(comments))})'
                    )
                    errors.append(msg)
                    stats['bad_comments'].append(msg)

                if not is_elf:
                    continue

                meta = inspect_elf_metadata(fpath)
                if not gcc_config.matches_x86_elf(header, m32=m32):
                    expected_abi = 'i686' if m32 else 'x86_64'
                    errors.append(f'{apk_path.name}:{rel}: expected {expected_abi} ELF, got {meta["machine"]!r}')
                if meta['rpaths']:
                    # Upstream glibc intentionally sets RPATH=[$ORIGIN] on CJK gconv modules
                    # under usr/lib/gconv/ so they load sibling libGB/libJIS/libKSC tables.
                    # Every other RPATH/RUNPATH (including empty [] or any host/cross path) is forbidden.
                    is_allowed_gconv_origin = (
                        pkg == 'glibc-gconv'
                        and rel.startswith('usr/lib/gconv/')
                        and all('[$ORIGIN]' in entry for entry in meta['rpaths'])
                    )
                    if not is_allowed_gconv_origin:
                        msg = f'{apk_path.name}:{rel}: forbidden RPATH/RUNPATH {meta["rpaths"]}'
                        errors.append(msg)
                        stats['rpath_violations'].append(msg)
                expected_interp = '/lib/ld-linux.so.2' if m32 else EXPECTED_PT_INTERP
                if meta['interp'] is not None and meta['interp'] != expected_interp:
                    msg = f'{apk_path.name}:{rel}: unexpected PT_INTERP {meta["interp"]!r}'
                    errors.append(msg)
                    stats['interp_violations'].append(msg)
                if meta['soname']:
                    (sonames32 if m32 else found_sonames).add(str(meta['soname']))

                is_relocatable = bool(meta['type'] and 'REL' in str(meta['type']))
                if not is_relocatable and meta['has_dynamic']:
                    if not meta['has_relro']:
                        msg = f'{apk_path.name}:{rel}: missing GNU_RELRO'
                        errors.append(msg)
                        stats['hardening_violations'].append(msg)
                    if not meta['has_bind_now']:
                        msg = f'{apk_path.name}:{rel}: missing BIND_NOW'
                        errors.append(msg)
                        stats['hardening_violations'].append(msg)

    if extensions is not None or 'libc32' in expected_pkgs:
        stats['sonames32'] = sorted(sonames32)
        for name in sorted({'libc.so.6', 'ld-linux.so.2', *RUNTIME32.values()} - sonames32):
            errors.append(f'Missing i686 SONAME: {name}')
        for name in sorted(set(recipes.GCC_EXTRA_SONAMES.values()) - found_sonames):
            errors.append(f'Missing GCC SONAME: {name}')
    stats['found_sonames'] = sorted(found_sonames)
    missing_sonames = [s for s in REQUIRED_REPO_SONAMES if s not in found_sonames]
    if missing_sonames:
        errors.append(f'Missing required SONAMEs in m2-toolchain-repo: {missing_sonames}')

    return {
        'passed': not errors,
        'errors': errors,
        'stats': stats,
    }


def audit_root(repo: Path, output_dir: Path, seed_dir: Path) -> dict[str, object]:
    """Run B4 + B5 root verification and seed-root-m1 immutability check."""
    repo = repo.resolve()
    output_dir = output_dir.resolve()
    seed_dir = seed_dir.resolve()

    errors = native_m2.verify_m2_root(
        output_dir,
        check_apk_verify=True,
        check_apk_audit=True,
        repo=repo,
        seed_dir=seed_dir,
    )

    seed_unchanged: bool | None = None
    manifest_path = output_dir / native_m2.M2_MANIFEST_NAME
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME
    if manifest_path.is_file() and seed_root.is_dir():
        try:
            manifest = json.loads(manifest_path.read_text())
            recorded_seed_sha = manifest.get('seed_root_sha256')
            if recorded_seed_sha:
                actual_seed_sha = native_seed.compute_tree_sha256(seed_root)
                seed_unchanged = actual_seed_sha == recorded_seed_sha
                if not seed_unchanged:
                    errors.append(
                        f'seed-root-m1 tree SHA-256 diverged from M2 manifest: '
                        f'{actual_seed_sha} != {recorded_seed_sha}'
                    )
        except (OSError, ValueError) as exc:
            errors.append(f'Failed comparing seed_root_sha256: {exc}')

    return {
        'passed': not errors,
        'errors': errors,
        'seed_root_unchanged': seed_unchanged,
    }


def _run_m2_sandbox(
    repo: Path,
    output_dir: Path,
    work_dir: Path,
    command: list[str],
    *,
    overlay_upper: Path | None = None,
    chdir: str = '/work',
    env_pairs: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a command directly inside zero-M1 m2-toolchain-root via native-run.py --stage m2."""
    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / 'native-run.py'),
        '--repo', str(repo.resolve()),
        '--stage', 'm2',
        '--seed-dir', str(output_dir.resolve()),
        '--work', str(work_dir.resolve()),
        '--chdir', chdir,
    ]
    if overlay_upper is not None:
        cmd.extend(['--overlay-upper', str(overlay_upper.resolve())])
    for kv in (env_pairs or []):
        cmd.extend(['--env', kv])
    cmd.append('--')
    cmd.extend(command)
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        pass_fds=native_m2._inherited_pass_fds(repo),
    )


def recode_lto_zlib(source: Path, destination: Path, zstd: Path) -> int:
    """Produce a zlib LTO fixture from the same input instructions."""
    table = subprocess.check_output(['objdump', '-h', source], text=True)
    sections = re.findall(r'^\s*\d+\s+(\.gnu\.lto_\S+)', table, re.MULTILINE)
    with tempfile.TemporaryDirectory(prefix='native-lto-sections.') as td:
        paths = {name: Path(td) / f'section-{i}' for i, name in enumerate(sections)}
        extract = [arg for name, path in paths.items() for arg in ('--dump-section', f'{name}={path}')]
        subprocess.run(['objcopy', *extract, source, Path(td) / 'scratch.o'], check=True)
        update = []
        streams = 0
        for name, path in paths.items():
            data = path.read_bytes()
            if name.startswith('.gnu.lto_.lto.') and len(data) == 8 and data[6:] == b'\x01\x00':
                encoded = data[:6] + b'\0\0'
            elif data.startswith(b'\x28\xb5\x2f\xfd'):
                raw = subprocess.check_output([zstd, '-dc'], input=data)
                encoded = zlib.compress(raw)
                if zlib.decompress(encoded) != raw:
                    raise RuntimeError(f'Changed LTO input bytes in {name}')
                streams += 1
            else:
                continue
            path.write_bytes(encoded)
            update += ['--update-section', f'{name}={path}']
        if streams == 0 or len(update) != 2 * (streams + 1):
            raise RuntimeError('Missing Zstandard LTO streams or compression header')
        subprocess.run(['objcopy', *update, source, destination], check=True)
    return streams


def run_zero_m1_probes(repo: Path, output_dir: Path, seed_dir: Path, *, support_repo: Path | None = None) -> dict[str, object]:
    """Run B6-B8 zero-M1 standalone read-only mount probes against m2-toolchain-root."""
    repo = repo.resolve()
    output_dir = output_dir.resolve()
    seed_dir = seed_dir.resolve()
    m2_root = output_dir / native_m2.M2_ROOT_NAME
    seed_root = seed_dir / native_seed.SEED_ROOT_NAME

    errors: list[str] = []
    probes: dict[str, dict[str, object]] = {}

    if not m2_root.is_dir():
        return {'passed': False, 'errors': [f'Missing {m2_root}'], 'probes': probes}

    manifest = _toolchain_manifest(output_dir)
    pkgversion = f'OpenWrt GCC {_gcc_version(manifest)} native-m2'
    m2_sha_before = native_seed.compute_tree_sha256(m2_root)
    seed_sha_before = native_seed.compute_tree_sha256(seed_root) if seed_root.is_dir() else None

    def _record(name: str, ok: bool, detail: dict[str, object]) -> None:
        probes[name] = {'passed': ok, **detail}
        if not ok:
            errors.append(f'probe {name} failed: {detail.get("error") or detail}')

    with tempfile.TemporaryDirectory(prefix='native-m2-probes.') as td:
        work = Path(td) / 'work'
        work.mkdir()

        # 1. Toolchain identity (gcc -dumpmachine, gcc -v).
        r_dm = _run_m2_sandbox(repo, output_dir, work, ['/usr/bin/gcc', '-dumpmachine'])
        r_gv = _run_m2_sandbox(repo, output_dir, work, ['/usr/bin/gcc', '-v'])
        dm_out = r_dm.stdout.strip()
        gv_err = r_gv.stderr
        id_ok = (
            r_dm.returncode == 0
            and dm_out == native_m2.M2_GCC_TARGET_TRIPLE
            and r_gv.returncode == 0
            and pkgversion in gv_err
            and 'Supported LTO compression algorithms: zlib zstd' in gv_err
            and '/home/' not in gv_err
        )
        _record('toolchain_identity', id_ok, {
            'dumpmachine': dm_out,
            'gcc_v_rc': r_gv.returncode,
            'has_pkgversion': pkgversion in gv_err,
            'has_lto_zlib_zstd': 'Supported LTO compression algorithms: zlib zstd' in gv_err,
            'has_host_home_leak': '/home/' in gv_err,
        })

        # 2. C++11 ABI default (=1) cross-library link & explicit ABI (=0).
        (work / 'sample_lib.cpp').write_text(
            '#include <string>\n'
            'std::string greet(const std::string& who) { return "cross-library " + who; }\n'
        )
        (work / 'sample_main.cpp').write_text(
            '#include <iostream>\n'
            '#include <string>\n'
            'std::string greet(const std::string& who);\n'
            'int main() {\n'
            '#if !defined(EXPECT_ABI0)\n'
            '  static_assert(_GLIBCXX_USE_CXX11_ABI == 1, "default ABI must be 1");\n'
            '#else\n'
            '  static_assert(_GLIBCXX_USE_CXX11_ABI == 0, "explicit ABI 0 expected");\n'
            '#endif\n'
            '  std::cout << greet("OK") << std::endl;\n'
            '  return 0;\n'
            '}\n'
        )
        r_lib1 = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-fPIC', '-shared', '-D_GLIBCXX_USE_CXX11_ABI=1',
            '-o', '/work/libsample_abi1.so', '/work/sample_lib.cpp',
        ])
        r_main1 = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-Wl,-rpath,/work',
            '-o', '/work/sample_main_abi1', '/work/sample_main.cpp', '/work/libsample_abi1.so',
        ])
        r_run1 = _run_m2_sandbox(repo, output_dir, work, ['/work/sample_main_abi1']) if r_main1.returncode == 0 else None

        r_lib0 = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-fPIC', '-shared', '-D_GLIBCXX_USE_CXX11_ABI=0',
            '-o', '/work/libsample_abi0.so', '/work/sample_lib.cpp',
        ])
        r_main0 = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-D_GLIBCXX_USE_CXX11_ABI=0', '-DEXPECT_ABI0', '-Wl,-rpath,/work',
            '-o', '/work/sample_main_abi0', '/work/sample_main.cpp', '/work/libsample_abi0.so',
        ])
        r_run0 = _run_m2_sandbox(repo, output_dir, work, ['/work/sample_main_abi0']) if r_main0.returncode == 0 else None

        abi_ok = (
            r_lib1.returncode == 0 and r_main1.returncode == 0
            and r_run1 is not None and r_run1.returncode == 0 and r_run1.stdout.strip() == 'cross-library OK'
            and r_lib0.returncode == 0 and r_main0.returncode == 0
            and r_run0 is not None and r_run0.returncode == 0 and r_run0.stdout.strip() == 'cross-library OK'
        )
        _record('cxx11_abi', abi_ok, {
            'abi1_out': r_run1.stdout.strip() if r_run1 else r_main1.stderr.strip(),
            'abi0_out': r_run0.stdout.strip() if r_run0 else r_main0.stderr.strip(),
        })

        # 3. 990 patch regression: std::ostringstream in shared library.
        (work / 'oss_lib.cpp').write_text(
            '#include <sstream>\n'
            '#include <string>\n'
            'std::string fmt_num(int v) {\n'
            '  std::ostringstream oss;\n'
            '  oss << "oss=" << v;\n'
            '  return oss.str();\n'
            '}\n'
        )
        (work / 'oss_main.cpp').write_text(
            '#include <iostream>\n'
            '#include <string>\n'
            'std::string fmt_num(int v);\n'
            'int main() { std::cout << fmt_num(990) << std::endl; return 0; }\n'
        )
        r_oss_l = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-fPIC', '-shared', '-o', '/work/liboss.so', '/work/oss_lib.cpp',
        ])
        r_oss_m = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-Wl,-rpath,/work',
            '-o', '/work/oss_main', '/work/oss_main.cpp', '/work/liboss.so',
        ])
        r_oss_r = _run_m2_sandbox(repo, output_dir, work, ['/work/oss_main']) if r_oss_m.returncode == 0 else None
        oss_ok = (
            r_oss_l.returncode == 0 and r_oss_m.returncode == 0
            and r_oss_r is not None and r_oss_r.returncode == 0 and r_oss_r.stdout.strip() == 'oss=990'
        )
        _record('patch_990_ostringstream', oss_ok, {
            'stdout': r_oss_r.stdout.strip() if r_oss_r else '',
            'stderr': (r_oss_l.stderr + r_oss_m.stderr).strip(),
        })

        # 4. C++ runtime libs, atomic, quadmath, OpenMP, glibc stubs, iconv(GB18030->UTF-8).
        (work / 'runtime_probe.cpp').write_text(
            '#include <atomic>\n'
            '#include <cmath>\n'
            '#include <cstring>\n'
            '#include <iconv.h>\n'
            '#include <iostream>\n'
            '#include <locale>\n'
            '#include <omp.h>\n'
            '#include <quadmath.h>\n'
            '#include <thread>\n'
            'int main() {\n'
            '  std::locale loc("C");\n'
            '  int tval = 0;\n'
            '  std::thread th([&]() { tval = 7; });\n'
            '  th.join();\n'
            '  std::atomic<__int128> a(10);\n'
            '  a.store(a.load() + 32);\n'
            '  __float128 q = 1.5Q + 2.5Q;\n'
            '  char qbuf[32];\n'
            '  quadmath_snprintf(qbuf, sizeof(qbuf), "%.1Qf", q);\n'
            '  int sum = 0;\n'
            '  #pragma omp parallel for reduction(+:sum)\n'
            '  for (int i = 1; i <= 10; ++i) sum += i;\n'
            '  iconv_t cd = iconv_open("UTF-8", "GB18030");\n'
            '  if (cd == (iconv_t)-1) return 10;\n'
            '  char inbuf[] = { (char)0xd6, (char)0xd0, (char)0xce, (char)0xc4 };\n'
            '  char outbuf[32] = {0};\n'
            '  char *pin = inbuf, *pout = outbuf;\n'
            '  size_t inleft = sizeof(inbuf), outleft = sizeof(outbuf) - 1;\n'
            '  if (iconv(cd, &pin, &inleft, &pout, &outleft) == (size_t)-1) return 11;\n'
            '  iconv_close(cd);\n'
            '  const unsigned char expect[6] = {0xe4, 0xb8, 0xad, 0xe6, 0x96, 0x87};\n'
            '  if (std::memcmp(outbuf, expect, 6) != 0) return 12;\n'
            '  if (tval != 7 || (long long)a.load() != 42 || std::strcmp(qbuf, "4.0") != 0 || sum != 55) return 13;\n'
            '  std::cout << "RUNTIME_OK loc=" << loc.name() << " sum=" << sum << " q=" << qbuf << std::endl;\n'
            '  return 0;\n'
            '}\n'
        )
        r_rt_c = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/g++', '-O2', '-fopenmp', '-pthread',
            '-o', '/work/runtime_probe', '/work/runtime_probe.cpp',
            '-latomic', '-lquadmath', '-lpthread', '-ldl', '-lrt', '-lutil', '-lanl', '-lm',
        ])
        r_rt_r = _run_m2_sandbox(repo, output_dir, work, ['/work/runtime_probe']) if r_rt_c.returncode == 0 else None
        rt_ok = (
            r_rt_c.returncode == 0
            and r_rt_r is not None and r_rt_r.returncode == 0
            and 'RUNTIME_OK' in r_rt_r.stdout
        )
        _record('cxx_runtime_and_iconv', rt_ok, {
            'stdout': r_rt_r.stdout.strip() if r_rt_r else '',
            'stderr': (r_rt_c.stderr + (r_rt_r.stderr if r_rt_r else '')).strip(),
        })

        # 5. UAPI version & ELF hardening probe (with native_flags default hardening flags).
        expected_uapi = expected_uapi_output(manifest['kernel_uapi_version'])
        (work / 'uapi_probe.c').write_text(
            '#include <linux/version.h>\n'
            '#include <stdio.h>\n'
            '#include <string.h>\n'
            '__attribute__((noinline)) void copy_msg(const char *src, size_t n) {\n'
            '  char buf[64];\n'
            '  if (n >= sizeof(buf)) n = sizeof(buf) - 1;\n'
            '  memcpy(buf, src, n);\n'
            '  buf[n] = \'\\0\';\n'
            '  puts(buf);\n'
            '}\n'
            'int main(int argc, char **argv) {\n'
            '  char ver[32];\n'
            '  int len = snprintf(ver, sizeof(ver), "%d.%d.%d", '
            '(LINUX_VERSION_CODE >> 16) & 255, (LINUX_VERSION_CODE >> 8) & 255, LINUX_VERSION_CODE & 255);\n'
            '  const char *p = argc > 99 ? argv[0] : ver;\n'
            '  copy_msg(p, (size_t)(argc > 99 ? strlen(p) : (size_t)len));\n'
            '  return 0;\n'
            '}\n'
        )
        cfg_path = seed_dir / native_seed.TOPDIR_NAME / '.config'
        if not cfg_path.is_file():
            cfg_path = repo / native_seed.DEFAULT_SEED_CONFIG
        flag_env = native_flags.derive_native_env(cfg_path, profile='default')
        cflags = flag_env['CFLAGS'].split()
        ldflags = flag_env['LDFLAGS'].split()
        r_uapi_c = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', *cflags, '-o', '/work/uapi_probe', '/work/uapi_probe.c', *ldflags,
        ])
        r_uapi_r = _run_m2_sandbox(repo, output_dir, work, ['/work/uapi_probe']) if r_uapi_c.returncode == 0 else None
        uapi_bin = work / 'uapi_probe'
        uapi_meta = inspect_elf_metadata(uapi_bin) if uapi_bin.is_file() else {}
        sym_out = _run_readelf(['-sW'], uapi_bin) if uapi_bin.is_file() else ''
        has_ssp = '__stack_chk_fail' in sym_out
        is_pie = bool(uapi_meta.get('type') and 'DYN' in str(uapi_meta.get('type')))
        uapi_ok = (
            r_uapi_c.returncode == 0
            and r_uapi_r is not None and r_uapi_r.returncode == 0
            and r_uapi_r.stdout.strip() == expected_uapi
            and 'X86-64' in str(uapi_meta.get('machine', ''))
            and is_pie
            and has_ssp
            and bool(uapi_meta.get('has_relro'))
            and bool(uapi_meta.get('has_bind_now'))
            and bool(uapi_meta.get('has_relr'))
            and bool(uapi_meta.get('has_build_id'))
        )
        _record('uapi_and_hardening', uapi_ok, {
            'uapi_output': r_uapi_r.stdout.strip() if r_uapi_r else '',
            'expected_uapi': expected_uapi,
            'pie': is_pie,
            'ssp': has_ssp,
            'relro': uapi_meta.get('has_relro'),
            'bind_now': uapi_meta.get('has_bind_now'),
            'relr': uapi_meta.get('has_relr'),
            'build_id': uapi_meta.get('has_build_id'),
        })

        # 6. LTO (zlib/zstd), ar auto-plugin, gcc-ranlib slim LTO, as --compress-debug-sections=zstd.
        (work / 'lto_lib.c').write_text('int compute_answer(int x) { return x * 2 + 2; }\n')
        (work / 'lto_main.c').write_text(
            '#include <stdio.h>\n'
            'int compute_answer(int x);\n'
            'int main(void) { printf("LTO=%d\\n", compute_answer(20)); return 0; }\n'
        )
        r_lto_c = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-O2', '-flto=auto', '-o', '/work/lto_direct',
            '/work/lto_lib.c', '/work/lto_main.c',
        ])
        r_lto_r = _run_m2_sandbox(repo, output_dir, work, ['/work/lto_direct']) if r_lto_c.returncode == 0 else None

        r_slim_o = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-O2', '-flto', '-fno-fat-lto-objects',
            '-c', '/work/lto_lib.c', '-o', '/work/lto_lib.o',
        ])
        r_ar = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/ar', 'rcs', '/work/liblto_ar.a', '/work/lto_lib.o',
        ])
        r_ar_link = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-O2', '-flto', '-o', '/work/lto_ar',
            '/work/lto_main.c', '/work/liblto_ar.a',
        ])
        r_ar_run = _run_m2_sandbox(repo, output_dir, work, ['/work/lto_ar']) if r_ar_link.returncode == 0 else None

        r_ar2 = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/ar', 'rc', '/work/liblto_ranlib.a', '/work/lto_lib.o',
        ])
        r_ranlib = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc-ranlib', '/work/liblto_ranlib.a',
        ])
        r_rl_link = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-O2', '-flto', '-o', '/work/lto_ranlib',
            '/work/lto_main.c', '/work/liblto_ranlib.a',
        ])
        r_rl_run = _run_m2_sandbox(repo, output_dir, work, ['/work/lto_ranlib']) if r_rl_link.returncode == 0 else None

        (work / 'dbg_zstd.c').write_text('int main(void) { volatile int v = 42; return v - 42; }\n')
        r_dbg_s = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-g', '-S', '/work/dbg_zstd.c', '-o', '/work/dbg_zstd.s',
        ])
        r_dbg_as = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/as', '--compress-debug-sections=zstd', '-o', '/work/dbg_zstd.o', '/work/dbg_zstd.s',
        ])
        r_dbg_ld = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-o', '/work/dbg_zstd', '/work/dbg_zstd.o',
        ])
        r_dbg_run = _run_m2_sandbox(repo, output_dir, work, ['/work/dbg_zstd']) if r_dbg_ld.returncode == 0 else None
        dbg_compressed = (
            (work / 'dbg_zstd.o').is_file()
            and 'COMPRESSED' in _run_readelf(['-t'], work / 'dbg_zstd.o')
        )

        lto_ok = (
            r_lto_c.returncode == 0 and r_lto_r is not None and r_lto_r.stdout.strip() == 'LTO=42'
            and r_slim_o.returncode == 0 and r_ar.returncode == 0
            and r_ar_link.returncode == 0 and r_ar_run is not None and r_ar_run.stdout.strip() == 'LTO=42'
            and r_ar2.returncode == 0 and r_ranlib.returncode == 0
            and r_rl_link.returncode == 0 and r_rl_run is not None and r_rl_run.stdout.strip() == 'LTO=42'
            and r_dbg_s.returncode == 0 and r_dbg_as.returncode == 0 and r_dbg_ld.returncode == 0
            and r_dbg_run is not None and r_dbg_run.returncode == 0 and dbg_compressed
        )
        _record('lto_and_binutils_zstd', lto_ok, {
            'direct': r_lto_r.stdout.strip() if r_lto_r else r_lto_c.stderr.strip(),
            'ar_plugin': r_ar_run.stdout.strip() if r_ar_run else r_ar_link.stderr.strip(),
            'gcc_ranlib': r_rl_run.stdout.strip() if r_rl_run else r_rl_link.stderr.strip(),
            'as_zstd_compressed': dbg_compressed,
        })

        if r_slim_o.returncode == 0:
            try:
                host_dir = Path(os.environ.get('NATIVE_HOST_ROOT') or repo / 'build_dir/native-host')
                streams = recode_lto_zlib(work / 'lto_lib.o', work / 'lto_lib_zlib.o',
                                           host_dir / 'staging_dir/host/bin/zstd')
                link = _run_m2_sandbox(repo, output_dir, work, [
                    '/usr/bin/gcc', '-O2', '-flto', '-flto-partition=none', '-o', '/work/lto_zlib',
                    '/work/lto_lib_zlib.o', '/work/lto_main.c',
                ])
                result = _run_m2_sandbox(repo, output_dir, work, ['/work/lto_zlib']) if link.returncode == 0 else link
                _record('zlib_lto_single_partition', result.returncode == 0 and result.stdout.strip() == 'LTO=42',
                        {'streams': streams, 'output': result.stdout.strip(), 'stderr': result.stderr.strip()})
            except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
                _record('zlib_lto_single_partition', False, {'error': str(exc)})

        # 7. Read-only root (EROFS=30) & network isolation probe.
        (work / 'ro_net_probe.c').write_text(
            '#include <errno.h>\n'
            '#include <fcntl.h>\n'
            '#include <stdio.h>\n'
            '#include <unistd.h>\n'
            'int main(void) {\n'
            '  const char *paths[] = {"/.m2_ro_test", "/usr/.m2_ro_test", "/etc/.m2_ro_test"};\n'
            '  for (int i = 0; i < 3; ++i) {\n'
            '    errno = 0;\n'
            '    int fd = open(paths[i], O_CREAT | O_WRONLY, 0644);\n'
            '    if (fd >= 0 || errno != EROFS) {\n'
            '      fprintf(stderr, "path=%s fd=%d errno=%d\\n", paths[i], fd, errno);\n'
            '      return 10 + i;\n'
            '    }\n'
            '  }\n'
            '  FILE *f = fopen("/proc/net/route", "r");\n'
            '  if (f) {\n'
            '    char line[256];\n'
            '    int routes = 0;\n'
            '    if (fgets(line, sizeof(line), f)) {\n'
            '      while (fgets(line, sizeof(line), f)) routes++;\n'
            '    }\n'
            '    fclose(f);\n'
            '    if (routes != 0) {\n'
            '      fprintf(stderr, "unexpected routes=%d\\n", routes);\n'
            '      return 20;\n'
            '    }\n'
            '  }\n'
            '  puts("RO_EROFS_NET_OK");\n'
            '  return 0;\n'
            '}\n'
        )
        r_rn_c = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-O2', '-o', '/work/ro_net_probe', '/work/ro_net_probe.c',
        ])
        r_rn_r = _run_m2_sandbox(repo, output_dir, work, ['/work/ro_net_probe']) if r_rn_c.returncode == 0 else None
        rn_ok = (
            r_rn_c.returncode == 0
            and r_rn_r is not None and r_rn_r.returncode == 0
            and r_rn_r.stdout.strip() == 'RO_EROFS_NET_OK'
        )
        _record('ro_erofs_and_net_isolation', rn_ok, {
            'stdout': r_rn_r.stdout.strip() if r_rn_r else '',
            'stderr': (r_rn_c.stderr + (r_rn_r.stderr if r_rn_r else '')).strip(),
        })

        # 8. Plan A negative (must fail without -dev overlay) & positive overlay test.
        (work / 'neg_zlib.c').write_text('#include <zlib.h>\nint main(void) { return 0; }\n')
        (work / 'neg_zstd.c').write_text('#include <zstd.h>\nint main(void) { return 0; }\n')
        r_neg_z = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-c', '/work/neg_zlib.c', '-o', '/work/neg_zlib.o',
        ])
        r_neg_zs = _run_m2_sandbox(repo, output_dir, work, [
            '/usr/bin/gcc', '-c', '/work/neg_zstd.c', '-o', '/work/neg_zstd.o',
        ])
        neg_ok = r_neg_z.returncode != 0 and r_neg_zs.returncode != 0
        _record('plan_a_negative_missing_dev_headers', neg_ok, {
            'zlib_h_rc': r_neg_z.returncode,
            'zstd_h_rc': r_neg_zs.returncode,
        })

        if support_repo is None and manifest.get('schema_version') == native_m2.M2_SCHEMA:
            support_repo = output_dir / 'layers/m2-final-libs-layer-repo'
        ovl_upper = Path(td) / 'ovl-upper'
        ovl_work = Path(td) / 'ovl-work'
        ovl_upper.mkdir()
        ovl_work.mkdir()
        r_ovl_inst = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / 'native-run.py'),
                '--repo', str(repo),
                '--stage', 'm2',
                '--seed-dir', str(output_dir),
                '--apk-overlay-install',
                '--overlay-upper', str(ovl_upper),
                '--overlay-work', str(ovl_work),
                *(['--extra-repo-dir', str(support_repo)] if support_repo else []),
                '--apk-pkg', 'zlib-dev',
                '--apk-pkg', 'libzstd-dev',
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
            pass_fds=native_m2._inherited_pass_fds(repo),
        )
        (work / 'compress_probe.c').write_text(
            '#include <stdio.h>\n'
            '#include <string.h>\n'
            '#include <zlib.h>\n'
            '#include <zstd.h>\n'
            'int main(void) {\n'
            '  const char *msg = "openwrt native m2 zero-m1 overlay test payload";\n'
            '  unsigned long srclen = (unsigned long)strlen(msg) + 1;\n'
            '  unsigned char zbuf[256], zout[256];\n'
            '  unsigned long zlen = sizeof(zbuf), zoutlen = sizeof(zout);\n'
            '  if (compress(zbuf, &zlen, (const unsigned char *)msg, srclen) != Z_OK) return 1;\n'
            '  if (uncompress(zout, &zoutlen, zbuf, zlen) != Z_OK) return 2;\n'
            '  if (zoutlen != srclen || memcmp(zout, msg, srclen) != 0) return 3;\n'
            '  unsigned char sbuf[256], sout[256];\n'
            '  size_t slen = ZSTD_compress(sbuf, sizeof(sbuf), msg, srclen, 1);\n'
            '  if (ZSTD_isError(slen)) return 4;\n'
            '  size_t soutlen = ZSTD_decompress(sout, sizeof(sout), sbuf, slen);\n'
            '  if (ZSTD_isError(soutlen) || soutlen != srclen || memcmp(sout, msg, srclen) != 0) return 5;\n'
            '  puts("ZLIB_ZSTD_OK");\n'
            '  return 0;\n'
            '}\n'
        )
        r_ovl_pc = None
        r_ovl_c = None
        r_ovl_r = None
        if r_ovl_inst.returncode == 0:
            r_ovl_pc = _run_m2_sandbox(
                repo, output_dir, work,
                ['/usr/bin/pkg-config', '--exists', 'zlib', 'libzstd'],
                overlay_upper=ovl_upper,
            )
            r_ovl_c = _run_m2_sandbox(
                repo, output_dir, work,
                ['/usr/bin/gcc', '-O2', '-o', '/work/compress_probe', '/work/compress_probe.c', '-lz', '-lzstd'],
                overlay_upper=ovl_upper,
            )
            if r_ovl_c.returncode == 0:
                r_ovl_r = _run_m2_sandbox(
                    repo, output_dir, work,
                    ['/work/compress_probe'],
                    overlay_upper=ovl_upper,
                )
        # Clean up overlay dirs (may contain userns files) before TemporaryDirectory exit.
        native_m2._rm_tree_with_userns(ovl_upper)
        native_m2._rm_tree_with_userns(ovl_work)

        pos_ok = (
            r_ovl_inst.returncode == 0
            and r_ovl_pc is not None and r_ovl_pc.returncode == 0
            and r_ovl_c is not None and r_ovl_c.returncode == 0
            and r_ovl_r is not None and r_ovl_r.returncode == 0
            and r_ovl_r.stdout.strip() == 'ZLIB_ZSTD_OK'
        )
        _record('plan_a_overlay_zlib_zstd', pos_ok, {
            'install_rc': r_ovl_inst.returncode,
            'pkg_config_rc': r_ovl_pc.returncode if r_ovl_pc else None,
            'stdout': r_ovl_r.stdout.strip() if r_ovl_r else '',
            'stderr': (
                r_ovl_inst.stderr
                + (r_ovl_pc.stderr if r_ovl_pc else '')
                + (r_ovl_c.stderr if r_ovl_c else '')
                + (r_ovl_r.stderr if r_ovl_r else '')
            ).strip(),
        })

    # Verify zero byte mutations on m2-toolchain-root and seed-root-m1.
    m2_sha_after = native_seed.compute_tree_sha256(m2_root)
    m2_unchanged = m2_sha_after == m2_sha_before
    if not m2_unchanged:
        errors.append(f'm2-toolchain-root mutated during probes: {m2_sha_before} -> {m2_sha_after}')
    seed_unchanged = True
    if seed_sha_before is not None:
        seed_sha_after = native_seed.compute_tree_sha256(seed_root)
        seed_unchanged = seed_sha_after == seed_sha_before
        if not seed_unchanged:
            errors.append(f'seed-root-m1 mutated during probes: {seed_sha_before} -> {seed_sha_after}')

    return {
        'passed': not errors,
        'errors': errors,
        'm2_root_unchanged': m2_unchanged,
        'seed_root_unchanged': seed_unchanged,
        'm2_root_sha256': m2_sha_after,
        'probes': probes,
    }


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        reject_unaudited_overrides(raw_argv)
    except ValueError as exc:
        print(f'native-m2-audit ERROR: {exc}', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--output-dir', type=Path, default=None)
    parser.add_argument('--seed-dir', type=Path, default=None)
    parser.add_argument('--userspace-repo', type=Path, help='Signed repository for the development header probe')
    parser.add_argument('--check-extensions', action='store_true', help='Also audit the complete userspace toolchain split')
    parser.add_argument('--check-compare', action='store_true')
    parser.add_argument('--check-repo', action='store_true')
    parser.add_argument('--check-root', action='store_true')
    parser.add_argument('--run-probes', action='store_true')
    parser.add_argument('--all', action='store_true', help='Run compare, repo, root, and zero-M1 probes')
    parser.add_argument('--json-out', type=Path, default=None)
    args = parser.parse_args(raw_argv)

    repo = args.repo.resolve()
    output_dir = (args.output_dir or (repo / native_m2.DEFAULT_OUTPUT_REL)).resolve()
    seed_dir = (args.seed_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()

    run_compare = args.all or args.check_compare
    if args.check_extensions and not args.userspace_repo:
        parser.error('--check-extensions requires --userspace-repo')
    run_repo = args.all or args.check_repo or args.check_extensions
    run_root = args.all or args.check_root
    run_probes = args.all or args.run_probes
    if not any((run_compare, run_repo, run_root, run_probes)):
        run_compare = run_repo = run_root = True

    report: dict[str, object] = {
        'repo': str(repo),
        'output_dir': str(output_dir),
        'seed_dir': str(seed_dir),
        'checks': {},
    }
    checks: dict[str, dict[str, object]] = {}
    all_passed = True

    if run_compare:
        checks['compare'] = audit_compare(output_dir)
        all_passed = all_passed and bool(checks['compare'].get('passed'))
    if run_repo:
        checks['repo'] = audit_repo(repo, output_dir, seed_dir,
                                    extensions=args.userspace_repo if args.check_extensions else None)
        all_passed = all_passed and bool(checks['repo'].get('passed'))
    if run_root:
        checks['root'] = audit_root(repo, output_dir, seed_dir)
        all_passed = all_passed and bool(checks['root'].get('passed'))
    if run_probes:
        checks['probes'] = run_zero_m1_probes(repo, output_dir, seed_dir, support_repo=args.userspace_repo)
        all_passed = all_passed and bool(checks['probes'].get('passed'))

    report['checks'] = checks
    report['passed'] = all_passed

    rendered = json.dumps(report, indent=2, sort_keys=True) + '\n'
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered)
    print(rendered, end='')
    return 0 if all_passed else 1
