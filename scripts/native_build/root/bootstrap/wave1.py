"""Assemble and verify the Wave 1 snapshot."""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from native_build import hashing
from native_build.apk import (
    adbdump_json, compare_apk_versions, parse_apk_installed_db, repo_pkg_versions,
    verify_signed_apk_repo,
)
from native_build.compat import scan_for_private_keys
from native_build.filesystem import rm_tree, write_text_atomic
from native_build.paths import (
    SCRIPTS_DIR, WAVE1_MANIFEST_NAME, WAVE1_REPO_NAME, WAVE1_ROOT_NAME, find_host_apk,
)
from native_build.root.assembly import apply_bootstrap_base_files
from native_build.root.policy import (
    STATIC_GROUP, STATIC_HOSTS, STATIC_PASSWD, STATIC_SHELLS, WAVE1_ROOT_PACKAGES,
    builder_m2_packages, is_wave1_forbidden,
)
from native_build.root.verification import (
    audit_apk_root, audit_bootstrap_root_files, expected_wave1_audit_added_paths,
)


def assemble_wave1_root(
    repo: Path,
    m2_dir: Path,
    stage_packages_dir: Path,
    output_dir: Path,
    force: bool = False,
) -> dict:
    """Assemble zero-M1 m3-wave1-root strictly from m2-toolchain-repo + m3-wave1-repo."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    stage_packages_dir = stage_packages_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / WAVE1_ROOT_NAME
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    wave1_repo_dir = output_dir / WAVE1_REPO_NAME
    if not force and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_wave1_root(output_dir, m2_dir=m2_dir, repo=repo)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb', stage_packages_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for m3-wave1-root assembly: {req}')

    host_apk = find_host_apk(repo)
    pub_key = m2_root_dir / 'etc/apk/keys/public-key.pem'
    if not pub_key.is_file():
        raise RuntimeError(f'Missing M2 public key: {pub_key}')

    with tempfile.TemporaryDirectory(dir=output_dir, prefix=f'.{WAVE1_REPO_NAME}.staging.') as td:
        repo_staging = Path(td)
        for apk in sorted(stage_packages_dir.glob('*.apk')):
            shutil.copy2(apk, repo_staging / apk.name)
        shutil.copy2(stage_packages_dir / 'packages.adb', repo_staging / 'packages.adb')
        verify_signed_apk_repo(host_apk, repo_staging, pub_key.parent)
        incoming = repo_pkg_versions(host_apk, repo_staging)
        # Compare against the published APKs even when repairing a missing index.
        for published in sorted(wave1_repo_dir.glob('*.apk')):
            apk = repo_staging / published.name
            if apk.is_file():
                if hashing.sha256_file(published) != hashing.sha256_file(apk):
                    raise RuntimeError(f'Wave 1 APK already published with different bytes: {apk.name}; bump PKG_RELEASE')
                continue

            info = adbdump_json(host_apk, published)['info']
            name, old_version = info['name'], info['version']
            new_version = incoming.get(name)
            if new_version and compare_apk_versions(host_apk, new_version, old_version) == '<':
                raise RuntimeError(f'Wave 1 downgrade refused for {name}: {old_version} -> {new_version}')
        return _assemble_wave1_snapshot(host_apk, pub_key, m2_dir, output_dir, repo_staging)


def _assemble_wave1_snapshot(
    host_apk: Path, pub_key: Path, m2_dir: Path, output_dir: Path, repo_staging: Path,
) -> dict:
    m2_manifest = json.loads((m2_dir / 'm2-manifest.json').read_text())
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    root_dir = output_dir / WAVE1_ROOT_NAME
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    wave1_repo_dir = output_dir / WAVE1_REPO_NAME
    m2_versions = repo_pkg_versions(host_apk, m2_repo_dir)
    w1_versions = repo_pkg_versions(host_apk, repo_staging)

    m2_install_names = builder_m2_packages(m2_manifest)
    m2_pinned: list[str] = []
    for pkg in m2_install_names:
        ver = m2_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M2 repo missing APK version for {pkg}')
        m2_pinned.append(f'{pkg}={ver}')

    w1_install_names = sorted(set(WAVE1_ROOT_PACKAGES))
    overlap = sorted(w1_versions.keys() & m2_versions.keys())
    if overlap:
        raise RuntimeError(f'Wave 1 root package set overlaps M2 repo: {overlap}')

    w1_pinned: list[str] = []
    for pkg in w1_install_names:
        if is_wave1_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in Wave 1 root list: {pkg}')
        ver = w1_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'm3-wave1-repo missing APK version for {pkg}')
        w1_pinned.append(f'{pkg}={ver}')

    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_ROOT_NAME}.staging.'))
    try:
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

        cmd = [
            'unshare', '--user', '--map-root-user', '--net', '--',
            str(host_apk),
            '--root', str(staging.resolve()),
            '--initdb',
            '--arch', 'x86_64',
            '--keys-dir', str((staging / 'etc/apk/keys').resolve()),
            '--no-network',
            '--no-cache',
            '--no-logfile',
            '--repositories-file', '/dev/null',
            '--repository', f"file://{(m2_repo_dir / 'packages.adb').resolve()}",
            '--repository', f"file://{(repo_staging / 'packages.adb').resolve()}",
            'add', '--no-scripts',
            *m2_pinned,
            *w1_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'm3-wave1-root apk add failed (exit {res.returncode}):\n{res.stdout}')

        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                rm_tree(item)

        # Keep M2 packages version-pinned in /etc/apk/world; unpin Wave 1 packages so
        # future upgrades/overlays work smoothly.
        world_path = etc_apk / 'world'
        m2_set = set(m2_install_names)
        new_world_lines: list[str] = []
        for raw_line in world_path.read_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue
            pkg_base = line.split('=', 1)[0]
            new_world_lines.append(line if pkg_base in m2_set else pkg_base)
        world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
        os.chmod(world_path, 0o644)

        applied_alts = apply_bootstrap_base_files(staging)

        installed_db = staging / 'usr/lib/apk/db/installed'
        installed = parse_apk_installed_db(installed_db)
        expected_all = {p: m2_versions[p] for p in m2_install_names}
        for p in w1_install_names:
            expected_all[p] = w1_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(
            p for p in installed if is_wave1_forbidden(p)
        )
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'm3-wave1-root installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('m3-wave1-root file whitelist audit failed:\n  ' + '\n  '.join(file_errors))

        expected_added = expected_wave1_audit_added_paths(staging, applied_alts)
        audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
        if audit_errs:
            raise RuntimeError('m3-wave1-root apk audit failed:\n  ' + '\n  '.join(audit_errs))

        tree_sha = hashing.compute_tree_sha256(staging)
        manifest = {
            'schema_version': 1,
            'stage': 'm3-wave1',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': WAVE1_ROOT_NAME,
            'repo_rel': WAVE1_REPO_NAME,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': hashing.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_packages_count': 0,
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'wave1_packages': {p: w1_versions[p] for p in w1_install_names},
            'installed_packages': dict(sorted(installed.items())),
            'applied_alternatives': [[a, b] for a, b in applied_alts],
            'apk_audit': audit_evidence,
        }

        old_repo: Path | None = None
        if wave1_repo_dir.exists():
            old_repo = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_REPO_NAME}.old.'))
            old_repo.rmdir()
            os.replace(wave1_repo_dir, old_repo)
        try:
            os.replace(repo_staging, wave1_repo_dir)
        except BaseException:
            if old_repo is not None:
                os.replace(old_repo, wave1_repo_dir)
            raise
        if old_repo is not None:
            rm_tree(old_repo)

        old_root: Path | None = None
        if root_dir.exists():
            old_root = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{WAVE1_ROOT_NAME}.old.'))
            old_root.rmdir()
            os.replace(root_dir, old_root)
        try:
            os.replace(staging, root_dir)
            write_text_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
        except BaseException:
            if old_root is not None and old_root.exists() and not root_dir.exists():
                os.replace(old_root, root_dir)
            raise
        if old_root is not None and old_root.exists():
            rm_tree(old_root)
        return manifest
    except BaseException:
        if staging.exists():
            rm_tree(staging)
        raise


def verify_wave1_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
) -> list[str]:
    """Read-only verification of zero-M1 m3-wave1-root and its manifest."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / WAVE1_MANIFEST_NAME
    root_dir = output_dir / WAVE1_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing m3-wave1 manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing m3-wave1 root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid m3-wave1 manifest: {exc}']

    if manifest.get('stage') != 'm3-wave1':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3-wave1'")
    if manifest.get('m1_packages_count') != 0:
        errors.append(f"Expected m1_packages_count=0, got {manifest.get('m1_packages_count')!r}")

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

    sh_path = root_dir / 'usr/bin/sh'
    bash_path = root_dir / 'usr/bin/bash'
    if not sh_path.is_symlink() or not bash_path.is_file() or sh_path.resolve() != bash_path.resolve():
        errors.append('/usr/bin/sh does not resolve to /usr/bin/bash')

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
        errors.append('Forbidden /usr/bin/apk present in m3-wave1-root')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    keys_dir = root_dir / 'etc/apk/keys'
    pub_key = keys_dir / 'public-key.pem'
    if not keys_dir.is_dir() or sorted(p.name for p in keys_dir.iterdir()) != ['public-key.pem']:
        errors.append('/etc/apk/keys must contain only public-key.pem')
    elif hashing.sha256_file(pub_key) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against m3-wave1 manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('m3-wave1 installed APK DB does not match manifest')
        for pkg in installed:
            if is_wave1_forbidden(pkg):
                errors.append(f'Forbidden package installed in m3-wave1-root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = find_host_apk(base_repo)
        wave1_repo = output_dir / WAVE1_REPO_NAME
        try:
            verify_signed_apk_repo(host_apk, wave1_repo, keys_dir)
            versions = repo_pkg_versions(host_apk, wave1_repo)
            if {p: versions.get(p) for p in WAVE1_ROOT_PACKAGES} != manifest.get('wave1_packages'):
                errors.append('m3-wave1-root package versions do not match signed Wave 1 repository')
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside m3-wave1-root: {priv_keys}')
        actual_sha = hashing.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'm3-wave1-root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors
