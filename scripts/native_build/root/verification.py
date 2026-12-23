"""Check the native root and audit protected bootstrap paths."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess

from native_build import hashing
from native_build.apk import parse_apk_installed_db
from native_build.compat import scan_for_private_keys
from native_build.paths import SCRIPTS_DIR, find_host_apk
from native_build.root.policy import (
    CORE_ROOT_PACKAGES, M1_LEGACY_DEV_SO_LINKS, STATIC_GROUP, STATIC_HOSTS, STATIC_PASSWD,
    STATIC_SHELLS, is_m3_forbidden,
)


def _collect_protected_file_sets(root: Path) -> dict[str, set[str]]:
    """Collect relative paths under protected dev/header/lib categories."""
    sets: dict[str, set[str]] = {
        'usr_include': set(),
        'usr_lib_pkgconfig': set(),
        'usr_lib_cmake': set(),
        'usr_lib_static_a': set(),
        'usr_lib_unversioned_so': set(),
    }
    root = root.resolve()

    inc = root / 'usr/include'
    if inc.is_dir():
        for dp, dns, fns in os.walk(inc, followlinks=False):
            dp_path = Path(dp)
            for name in list(dns) + fns:
                p = dp_path / name
                if p.is_symlink() or p.is_file():
                    sets['usr_include'].add(p.relative_to(root).as_posix())

    for key, sub in (
        ('usr_lib_pkgconfig', 'usr/lib/pkgconfig'),
        ('usr_lib_cmake', 'usr/lib/cmake'),
    ):
        d = root / sub
        if d.is_dir():
            for dp, dns, fns in os.walk(d, followlinks=False):
                dp_path = Path(dp)
                for name in list(dns) + fns:
                    p = dp_path / name
                    if p.is_symlink() or p.is_file():
                        sets[key].add(p.relative_to(root).as_posix())

    usr_lib = root / 'usr/lib'
    if usr_lib.is_dir():
        for dp, dns, fns in os.walk(usr_lib, followlinks=False):
            dp_path = Path(dp)
            for name in list(dns) + fns:
                p = dp_path / name
                if (p.is_symlink() or p.is_file()) and name.endswith('.a'):
                    sets['usr_lib_static_a'].add(p.relative_to(root).as_posix())
        for entry in usr_lib.iterdir():
            if (entry.is_symlink() or entry.is_file()) and re.match(r'^lib.*\.so$', entry.name):
                # elfutils and gettext-tools name versioned runtime libraries lib<name>-<ver>.so.
                runtime = re.fullmatch(r'(lib(?:asm|dw|elf))-\d+(?:\.\d+)+\.so', entry.name)
                if runtime and entry.is_file() and not entry.is_symlink():
                    soname_link = usr_lib / f'{runtime[1]}.so.1'
                    if soname_link.is_symlink() and os.readlink(soname_link) == entry.name:
                        continue
                if re.fullmatch(r'libgettext(?:lib|src)-\d+(?:\.\d+)+\.so', entry.name) and entry.is_file() and not entry.is_symlink():
                    continue
                sets['usr_lib_unversioned_so'].add(entry.relative_to(root).as_posix())

    return sets


def audit_bootstrap_root_files(root_dir: Path, m2_root_dir: Path, uapi: dict | None = None) -> list[str]:
    """Assert all headers, pkgconfig, cmake, static .a, and unversioned .so strictly match frozen M2."""
    errors: list[str] = []
    allowed = _collect_protected_file_sets(m2_root_dir)
    if uapi is not None:
        allowed['usr_include'].difference_update(uapi['m2_files'])
        allowed['usr_include'].update(uapi['files'])
    actual = _collect_protected_file_sets(root_dir)
    for key in sorted(allowed.keys()):
        extra = sorted(actual[key] - allowed[key])
        if extra:
            sample = ', '.join(extra[:10])
            more = f' (+{len(extra) - 10} more)' if len(extra) > 10 else ''
            errors.append(f'Bootstrap root whitelist violation in {key}: {sample}{more}')
    for rel in M1_LEGACY_DEV_SO_LINKS:
        p = root_dir / rel
        if p.exists() or p.is_symlink():
            errors.append(f'M1 legacy unversioned .so still present: /{rel}')
    return errors


def expected_wave1_audit_added_paths(root_dir: Path, applied_alts: list[tuple[str, str]]) -> set[str]:
    expected = {
        'bin',
        'sbin',
        'lib',
        'lib64',
        'usr/lib64',
        'dev',
        'proc',
        'tmp',
        'work',
        'root',
        'etc/passwd',
        'etc/group',
        'etc/shells',
        'etc/hosts',
        'etc/apk/keys/public-key.pem',
    }
    for link_path, _ in applied_alts:
        expected.add(link_path.lstrip('/'))
    # Also include any parent dirs of added files if apk audit --full reports them.
    for p in list(expected):
        parts = p.split('/')
        for i in range(1, len(parts)):
            expected.add('/'.join(parts[:i]))
    return expected


def audit_apk_root(
    host_apk: Path,
    root_dir: Path,
    expected_added_paths: set[str],
) -> tuple[list[str], dict]:
    """Run apk audit --system and --full inside userns uid 0."""
    errors: list[str] = []
    root_dir = root_dir.resolve()
    base_cmd = [
        'unshare', '--user', '--map-root-user', '--net', '--',
        str(host_apk), '--root', str(root_dir), '--no-network', '--no-cache', '--no-logfile',
    ]

    sys_res = subprocess.run(
        [*base_cmd, 'audit', '--system'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    sys_lines = [l for l in sys_res.stdout.splitlines() if l.strip()]
    if sys_res.returncode != 0:
        errors.append(f'apk audit --system exited {sys_res.returncode}: {sys_res.stderr.strip()}')
    if sys_lines:
        errors.append(f'apk audit --system reported {len(sys_lines)} unexpected entries: {sys_lines[:10]}')

    full_res = subprocess.run(
        [*base_cmd, 'audit', '--full'],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    full_lines = [l for l in full_res.stdout.splitlines() if l.strip()]
    if full_res.returncode != 0:
        errors.append(f'apk audit --full exited {full_res.returncode}: {full_res.stderr.strip()}')

    allowed_dirs = {'usr/lib/apk/db/', 'work/', 'dev/', 'proc/', 'tmp/', 'root/'}
    unexpected_full: list[str] = []
    for line in full_lines:
        parts = line.split(None, 1)
        if len(parts) != 2:
            unexpected_full.append(line)
            continue
        code, rel = parts[0], parts[1].lstrip('/')
        if code == 'A' and rel in expected_added_paths:
            continue
        if code == 'D' and rel in allowed_dirs:
            continue
        unexpected_full.append(line)
    if unexpected_full:
        errors.append(
            f'apk audit --full reported {len(unexpected_full)} unexpected entries: {unexpected_full[:15]}'
        )

    evidence = {
        'system_rc': sys_res.returncode,
        'system_stdout_lines': len(sys_lines),
        'full_rc': full_res.returncode,
        'full_stdout_lines': len(full_lines),
        'full_unexpected_lines': len(unexpected_full),
    }
    return errors, evidence


def verify_root_layout(
    root_dir: Path, manifest: dict, *, root_name: str, manifest_name: str, shell: str = 'usr/bin/sh',
) -> list[str]:
    """Check the filesystem contract shared by bootstrap and native roots."""
    errors: list[str] = []
    for rel, target in (
        ('bin', 'usr/bin'),
        ('sbin', 'usr/sbin'),
        ('lib', 'usr/lib'),
        ('lib64', 'usr/lib'),
        ('usr/lib64', 'lib'),
    ):
        p = root_dir / rel
        if not p.is_symlink() or os.readlink(p) != target:
            errors.append(f'Expected symlink {rel} -> {target}')

    sh_path = root_dir / shell
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append(f'/{shell} does not resolve to /usr/bin/bash')

    for rel, expected in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        p = root_dir / rel
        if not p.is_file() or p.read_text() != expected:
            errors.append(f'Static /{rel} missing or does not match Contract A')

    if not (root_dir / 'etc/nsswitch.conf').is_file():
        errors.append('Missing /etc/nsswitch.conf inherited from M2 libc')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append(f'Forbidden /usr/bin/apk present in {root_name}')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = etc_apk / 'keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif hashing.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append(f'public-key.pem SHA-256 mismatch against {manifest_name} manifest')
    return errors


def verify_native_root(
    root_dir: Path,
    manifest_path: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
    host_apk: Path | None = None,
) -> list[str]:
    """Read-only verification of unified build_dir/native-root/ and native-root.manifest.json."""
    errors: list[str] = []
    root_dir = root_dir.resolve()
    manifest_path = manifest_path.resolve()

    if not manifest_path.is_file():
        return [f'Missing native-root manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing native-root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid native-root manifest: {exc}']

    if manifest.get('kind') != 'native-root':
        errors.append(f"Unexpected manifest kind {manifest.get('kind')!r}, expected 'native-root'")
    if not str(manifest.get('generation_id', '')).startswith('root-'):
        errors.append(f"Invalid generation_id: {manifest.get('generation_id')!r}")

    errors.extend(verify_root_layout(
        root_dir, manifest, root_name='native-root', manifest_name='native-root', shell='bin/sh',
    ))

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('native-root installed APK DB does not match manifest')
        missing_core = sorted(set(CORE_ROOT_PACKAGES) - set(installed.keys()))
        if missing_core:
            errors.append(f'native-root missing required core package(s): {missing_core}')
        for pkg in installed:
            if is_m3_forbidden(pkg):
                errors.append(f'Forbidden package installed in native-root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            record_path = m2_dir / 'm2-manifest.json'
            if record_path.is_file():
                try:
                    toolchain = json.loads(record_path.read_text())
                except (OSError, ValueError) as error:
                    errors.append(f'Invalid selected M2 manifest: {error}')
                else:
                    if (manifest.get('m2_generation_id') != toolchain.get('generation_id')
                        or manifest.get('m2_root_tree_sha256') != toolchain.get('root_tree_sha256')):
                        errors.append('native-root is not assembled against the selected M2 generation')
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir, manifest.get('uapi')))
        else:
            errors.append(f'Missing M2 root for Plan A whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = host_apk or find_host_apk(base_repo)
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside native-root: {priv_keys}')
        actual_sha = hashing.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'native-root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors
