"""Assemble and atomically activate a signed native root."""

from __future__ import annotations

import datetime
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from native_build import hashing
from native_build.apk import (
    adbdump_json, apk_db_identity, apk_header_paths, index_apk_files, installed_apk_identities,
    parse_apk_installed_db, repo_pkg_versions,
)
from native_build.compat import native_seed, scan_for_private_keys
from native_build.filesystem import rm_tree, write_text_atomic
from native_build.m2.recipes import UAPI_PACKAGE
from native_build.paths import find_host_apk, native_host_root
from native_build.root.policy import (
    CORE_ROOT_PACKAGES, STATIC_GROUP, STATIC_HOSTS, STATIC_PASSWD, STATIC_SHELLS,
    builder_m2_packages, is_m3_forbidden,
)
from native_build.root.repository.producers import read_producers_ledger
from native_build.root.verification import (
    audit_apk_root, audit_bootstrap_root_files, expected_wave1_audit_added_paths,
    verify_native_root,
)


def apply_bootstrap_base_files(staging: Path) -> list[tuple[str, str]]:
    """Install Contract A static /etc files, GNU/binutils alternatives, /usr/bin/sh, and bzip2 aliases."""
    (staging / 'root').mkdir(parents=True, exist_ok=True)
    os.chmod(staging / 'root', 0o700)
    (staging / 'etc').mkdir(parents=True, exist_ok=True)
    for rel, content in (
        ('etc/passwd', STATIC_PASSWD),
        ('etc/group', STATIC_GROUP),
        ('etc/shells', STATIC_SHELLS),
        ('etc/hosts', STATIC_HOSTS),
    ):
        target = staging / rel
        target.write_text(content)
        os.chmod(target, 0o644)

    applied = native_seed.apply_openwrt_alternatives(staging)

    # Ensure bunzip2 and bzcat aliases exist alongside bzip2.
    if (staging / 'usr/bin/bzip2').is_file():
        for alias in ('bunzip2', 'bzcat'):
            link = staging / 'usr/bin' / alias
            if not link.exists() and not link.is_symlink():
                os.symlink('bzip2', link)
                applied.append((f'/usr/bin/{alias}', 'bzip2'))
    return applied


def _verified_selection(host_apk, pub_key, repo_dir, m2_dir, m2_manifest, m2_install_names, all_root_names):
    """Verify both the selected payloads and their signed index records under the read lock."""
    index_path = repo_dir / 'packages.adb'
    with tempfile.TemporaryDirectory(prefix='native-root-keys.') as kd:
        kd_path = Path(kd)
        shutil.copyfile(pub_key, kd_path / 'public-key.pem')
        res_idx = subprocess.run(
            [str(host_apk), 'verify', '--keys-dir', str(kd_path), str(index_path)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
        )
        if res_idx.returncode != 0:
            raise RuntimeError(f'Unified repo index signature verification failed:\n{res_idx.stdout}')

        indexed_pkgs = {
            p['name']: p for p in adbdump_json(host_apk, index_path)['packages']
        }
        m2_repo_versions = repo_pkg_versions(host_apk, m2_dir / 'repo')

        installed_apks: dict[str, dict] = {}
        apks_to_verify: list[Path] = []
        for pkg in all_root_names:
            if pkg not in indexed_pkgs:
                raise RuntimeError(f'Unified repo {repo_dir} missing required root package: {pkg}')
            ver = indexed_pkgs[pkg]['version']
            if pkg != UAPI_PACKAGE and pkg in m2_install_names and m2_repo_versions.get(pkg) and ver != m2_repo_versions[pkg]:
                raise RuntimeError(
                    f'Unified repo M2 package version mismatch for {pkg}: {ver} != {m2_repo_versions[pkg]}'
                )
            apk_fname = f'{pkg}-{ver}.apk'
            apk_path = repo_dir / apk_fname
            if not apk_path.is_file():
                raise RuntimeError(f'Unified repo missing APK file {apk_path}')
            apks_to_verify.append(apk_path)
            installed_apks[pkg] = {
                'filename': apk_fname,
                'version': ver,
                'sha256': hashing.sha256_file(apk_path),
            }
            if pkg != UAPI_PACKAGE and pkg in m2_install_names:
                if installed_apks[pkg]['sha256'] != m2_manifest['apks'].get(apk_fname):
                    raise RuntimeError(f'Unified repo M2 APK does not match selected toolchain: {apk_fname}')

        res_apks = subprocess.run(
            [str(host_apk), 'verify', '--keys-dir', str(kd_path), *map(str, apks_to_verify)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False,
        )
        if res_apks.returncode != 0:
            raise RuntimeError(f'Unified repo root APK signature verification failed:\n{res_apks.stdout}')
        rebuilt = index_apk_files(host_apk, kd_path, apks_to_verify)
        if {p['name']: p for p in rebuilt['packages']} != {p: indexed_pkgs[p] for p in all_root_names}:
            raise RuntimeError(f'Unified repo {repo_dir}: signed index does not match root APK contents')
    return installed_apks, m2_repo_versions, apk_db_identity(indexed_pkgs[UAPI_PACKAGE])


def _apk_add(staging, host_apk, index_path, specs, *, initialize):
    """Use the same offline repository and trust settings for both root transactions."""
    cmd = [
        'unshare', '--user', '--map-root-user', '--net', '--',
        str(host_apk), '--root', str(staging.resolve()),
        *(['--initdb', '--arch', 'x86_64'] if initialize else []),
        '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
        '--no-network', '--no-cache', '--no-logfile', '--repositories-file', '/dev/null',
        '--repository', index_path.resolve().as_uri(), 'add', '--no-scripts',
        *([] if initialize else ['--force-reinstall']), *specs,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode:
        raise RuntimeError(f'native-root apk add failed (exit {res.returncode}):\n{res.stdout}')


def _install_packages(staging, host_apk, pub_key, index_path, expected_versions, m2_set):
    """Install exact versions and retain only frozen M2 pins in the build root."""
    pinned_specs = [f'{name}={version}' for name, version in expected_versions.items()]
    for rel in ('usr/bin', 'usr/sbin', 'usr/lib', 'etc/apk/keys', 'dev', 'proc', 'tmp', 'work'):
        (staging / rel).mkdir(parents=True, exist_ok=True)
    os.chmod(staging / 'tmp', 0o1777)
    os.symlink('usr/bin', staging / 'bin')
    os.symlink('usr/sbin', staging / 'sbin')
    os.symlink('usr/lib', staging / 'lib')
    os.symlink('usr/lib', staging / 'lib64')
    os.symlink('lib', staging / 'usr/lib64')

    shutil.copyfile(pub_key, staging / 'etc/apk/keys/public-key.pem')
    os.chmod(staging / 'etc/apk/keys/public-key.pem', 0o644)

    _apk_add(staging, host_apk, index_path, pinned_specs, initialize=True)

    etc_apk = staging / 'etc/apk'
    for item in list(etc_apk.iterdir()):
        if item.name not in ('arch', 'world', 'keys'):
            rm_tree(item)

    world_path = etc_apk / 'world'
    new_world_lines: list[str] = []
    for raw_line in world_path.read_text().splitlines():
        line = raw_line.strip()
        if not line:
            continue
        pkg_base = line.split('=', 1)[0]
        new_world_lines.append(line if pkg_base in m2_set else pkg_base)
    world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
    os.chmod(world_path, 0o644)

    return apply_bootstrap_base_files(staging)


def _replace_uapi(staging, root_dir, host_apk, index_path, identity):
    """Update one exact signed APK in an independent copy of the verified root."""
    subprocess.run(['cp', '-a', '--reflink=auto', '--', f'{root_dir}/.', staging], check=True)
    db = staging / 'usr/lib/apk/db/installed'
    expected = installed_apk_identities(db)
    expected[UAPI_PACKAGE] = identity
    world = staging / 'etc/apk/world'
    original = world.read_text()
    spec = f'{UAPI_PACKAGE}><{identity}'
    # Select by index identity even for a same-version rebuild. Installing
    # a local APK by path would record a different identity in the database.
    _apk_add(staging, host_apk, index_path, [spec], initialize=False)
    if installed_apk_identities(db) != expected:
        raise RuntimeError('native-root UAPI update changed unexpected APK identities')
    # Restore the unpinned userspace request, preserving all frozen M2 pins.
    if sorted(world.read_text().splitlines()) != sorted(
            spec if line == UAPI_PACKAGE else line for line in original.splitlines()):
        raise RuntimeError('native-root UAPI update changed unexpected world entries')
    world.write_text(original)
    if not (root_dir / 'usr/lib/apk/db/lock').exists():
        (db.parent / 'lock').unlink(missing_ok=True)


def _audit_staging(staging, host_apk, repo_dir, m2_dir, m2_repo_versions, installed_apks,
                   expected_versions, applied_alts):
    """Reject unexpected files and packages before changing the live generation."""
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    installed_db = staging / 'usr/lib/apk/db/installed'
    installed = parse_apk_installed_db(installed_db)
    extra_pkgs = sorted(set(installed.keys()) - set(expected_versions.keys()))
    missing_pkgs = sorted(set(expected_versions.keys()) - set(installed.keys()))
    bad_vers = sorted(
        f'{p}: got {installed[p]}, expected {expected_versions[p]}'
        for p in expected_versions
        if p in installed and installed[p] != expected_versions[p]
    )
    forbidden_pkgs = sorted(p for p in installed if is_m3_forbidden(p))
    if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
        raise RuntimeError(
            f'native-root installed DB mismatch: extra={extra_pkgs} '
            f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
        )

    uapi = dict(installed_apks[UAPI_PACKAGE])
    uapi['files'] = apk_header_paths(host_apk, repo_dir / uapi['filename'])
    m2_uapi = f"{UAPI_PACKAGE}-{m2_repo_versions[UAPI_PACKAGE]}.apk"
    uapi['m2_files'] = apk_header_paths(host_apk, m2_dir / 'repo' / m2_uapi)
    file_errors = audit_bootstrap_root_files(staging, m2_root_dir, uapi)
    if file_errors:
        raise RuntimeError('native-root Plan A whitelist audit failed:\n  ' + '\n  '.join(file_errors))

    expected_added = expected_wave1_audit_added_paths(staging, applied_alts)
    audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
    if audit_errs:
        raise RuntimeError('native-root apk audit failed:\n  ' + '\n  '.join(audit_errs))

    sh_path = staging / 'bin/sh'
    bash_path = staging / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        raise RuntimeError('/bin/sh does not resolve to /usr/bin/bash in assembled native-root')

    priv_keys = scan_for_private_keys(staging)
    if priv_keys:
        raise RuntimeError(f'Private keys found inside assembled native-root: {priv_keys}')
    return installed, uapi, audit_evidence


def _activate_root(staging: Path, root_dir: Path, manifest_path: Path, manifest: dict) -> None:
    """Promote root and manifest together, restoring both on failure."""
    backup = Path(tempfile.mkdtemp(dir=root_dir.parent, prefix='.native-root-backup.'))
    touched: list[tuple[Path, Path]] = []
    try:
        next_manifest = backup / manifest_path.name
        write_text_atomic(next_manifest, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        old_root = backup / root_dir.name
        if root_dir.exists():
            os.replace(root_dir, old_root)
        touched.append((root_dir, old_root))
        os.replace(staging, root_dir)
        old_manifest = backup / (manifest_path.name + '.old')
        if manifest_path.exists():
            os.replace(manifest_path, old_manifest)
        touched.append((manifest_path, old_manifest))
        os.replace(next_manifest, manifest_path)
    except BaseException:
        for live_path, old_path in reversed(touched):
            rm_tree(live_path)
            if old_path.exists():
                os.replace(old_path, live_path)
        rm_tree(backup)
        raise
    rm_tree(backup)


def assemble_native_root(
    repo: Path,
    m2_dir: Path,
    repo_dir: Path,
    root_dir: Path,
    manifest_path: Path,
    *,
    extra_root_packages: list[str] | None = None,
    force: bool = False,
    uapi_only: bool = False,
) -> dict:
    """Assemble a signed root or update its UAPI without reselecting tools."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    repo_dir = repo_dir.resolve()
    root_dir = root_dir.resolve()
    manifest_path = manifest_path.resolve()

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    pub_key = native_host_root(repo) / 'keys/public-key.pem'
    lock_file = repo_dir / '.repo-index.flock'
    for req in (m2_manifest_path, m2_root_dir, pub_key, repo_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for native-root assembly: {req}')

    host_apk = find_host_apk(repo)
    m2_manifest = json.loads(m2_manifest_path.read_text())
    pub_sha = hashing.sha256_file(pub_key)
    if pub_sha != m2_manifest.get('public_key_sha256'):
        raise RuntimeError(f'Public key {pub_key} does not match frozen M2 public_key_sha256')

    prev_extras: list[str] = []
    prev_manifest: dict | None = None
    if manifest_path.is_file():
        try:
            prev_manifest = json.loads(manifest_path.read_text())
            prev_extras = list(prev_manifest.get('extra_root_packages') or [])
        except (OSError, ValueError):
            prev_manifest = None
            prev_extras = []
    merged_extras = sorted(set(prev_extras) | {p for p in (extra_root_packages or []) if p})

    m2_install_names = builder_m2_packages(m2_manifest)
    core_install_names = sorted(set(CORE_ROOT_PACKAGES) | set(merged_extras))
    all_root_names = sorted(set(m2_install_names) | set(core_install_names))
    for pkg in core_install_names:
        if is_m3_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in native-root install list: {pkg}')

    if uapi_only:
        if force or extra_root_packages or not prev_manifest:
            raise ValueError('UAPI refresh requires an existing root and unchanged tool selection')
        errors = verify_native_root(root_dir, manifest_path, m2_dir=m2_dir, repo=repo, check_apk_audit=False)
        if errors:
            raise RuntimeError('Cannot refresh unverified native-root:\n' + '\n'.join(errors))

    root_dir.parent.mkdir(parents=True, exist_ok=True)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)
        index_path = repo_dir / 'packages.adb'
        if not index_path.is_file():
            raise RuntimeError(f'Unified repo missing packages.adb: {index_path}')

        installed_apks, m2_repo_versions, uapi_identity = _verified_selection(
            host_apk, pub_key, repo_dir, m2_dir, m2_manifest, m2_install_names,
            [UAPI_PACKAGE] if uapi_only else all_root_names,
        )
        if uapi_only:
            producer = read_producers_ledger(repo_dir).get(UAPI_PACKAGE, {})
            if producer.get('track') != 'userspace' or any(
                    producer.get(k) != v for k, v in installed_apks[UAPI_PACKAGE].items()):
                raise RuntimeError('UAPI producer does not match the signed repository')
            installed_apks = prev_manifest['installed_apks'] | installed_apks
        expected_versions = {name: apk['version'] for name, apk in installed_apks.items()}

        # If existing root already matches identical APK digests and passes verification, keep generation_id.
        if (
            not force
            and prev_manifest is not None
            and root_dir.is_dir()
            and prev_manifest.get('installed_apks') == installed_apks
            and prev_manifest.get('extra_root_packages') == merged_extras
        ):
            errs = verify_native_root(root_dir, manifest_path, m2_dir=m2_dir, repo=repo, check_apk_audit=False)
            if not errs:
                return prev_manifest

        staging = Path(tempfile.mkdtemp(dir=root_dir.parent, prefix='.native-root.staging.'))
        try:
            m2_set = set(m2_install_names) - {UAPI_PACKAGE}
            if uapi_only:
                _replace_uapi(staging, root_dir, host_apk, index_path, uapi_identity)
                applied_alts = prev_manifest['applied_alternatives']
            else:
                applied_alts = _install_packages(staging, host_apk, pub_key, index_path, expected_versions, m2_set)
            installed, uapi, audit_evidence = _audit_staging(
                staging, host_apk, repo_dir, m2_dir, m2_repo_versions, installed_apks,
                expected_versions, applied_alts,
            )

            tree_sha = hashing.compute_tree_sha256(staging)
            generation_id = f'root-{tree_sha[:16]}'
            manifest = {
                'schema_version': 2,
                'kind': 'native-root',
                'generation_id': generation_id,
                'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'root_dir': str(root_dir),
                'repo_dir': str(repo_dir),
                'repo_index_sha256': hashing.sha256_file(index_path),
                'root_tree_sha256': tree_sha,
                'public_key_sha256': pub_sha,
                'm2_generation_id': m2_manifest.get('generation_id'),
                'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
                'm2_packages': {p: expected_versions[p] for p in sorted(m2_set)},
                'uapi': uapi,
                'core_packages': {p: expected_versions[p] for p in sorted(CORE_ROOT_PACKAGES)},
                'extra_root_packages': merged_extras,
                'installed_packages': dict(sorted(installed.items())),
                'installed_apks': dict(sorted(installed_apks.items())),
                'applied_alternatives': [[a, b] for a, b in applied_alts],
                'apk_audit': audit_evidence,
            }

            if uapi_only:
                # Only the header package was selected from the new index.
                uapi['repo_index_sha256'] = manifest['repo_index_sha256']
                manifest['repo_index_sha256'] = prev_manifest['repo_index_sha256']
                manifest['tool_generation_id'] = prev_manifest.get('tool_generation_id', prev_manifest['generation_id'])
            _activate_root(staging, root_dir, manifest_path, manifest)
            return manifest
        except BaseException:
            if staging.exists():
                rm_tree(staging)
            raise
