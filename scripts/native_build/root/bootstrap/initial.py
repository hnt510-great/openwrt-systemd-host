"""Assemble and verify the temporary Wave 1 bootstrap root."""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from native_build import hashing
from native_build.apk import parse_apk_installed_db, repo_pkg_versions
from native_build.compat import native_seed, scan_for_private_keys
from native_build.filesystem import rm_tree, write_text_atomic
from native_build.paths import BOOTSTRAP_MANIFEST_NAME, BOOTSTRAP_ROOT_NAME, find_host_apk
from native_build.root.assembly import apply_bootstrap_base_files
from native_build.root.policy import (
    M1_LEGACY_DEV_SO_LINKS, M1_SCAFFOLD_EXACT, STATIC_GROUP, STATIC_HOSTS, STATIC_PASSWD,
    STATIC_SHELLS, builder_m2_packages, is_bootstrap_forbidden,
)
from native_build.root.verification import audit_bootstrap_root_files


def assemble_bootstrap_root(
    repo: Path,
    m2_dir: Path,
    m1_dir: Path,
    output_dir: Path,
    force: bool = False,
) -> dict:
    """Assemble temporary m3-wave1-bootstrap-root from frozen M2 + whitelisted M1 Shell/GNU."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    m1_dir = m1_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / BOOTSTRAP_ROOT_NAME
    manifest_path = output_dir / BOOTSTRAP_MANIFEST_NAME
    if not force and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_bootstrap_root(output_dir, m2_dir=m2_dir, check_tree_hash=False)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    m1_manifest_path = m1_dir / native_seed.HOST_GCC_M3_MANIFEST
    m1_repo_dir = m1_dir / native_seed.REPO_DIR_NAME
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb',
                m1_manifest_path, m1_repo_dir / 'packages.adb'):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for bootstrap root assembly: {req}')

    m2_manifest = json.loads(m2_manifest_path.read_text())
    m1_manifest = json.loads(m1_manifest_path.read_text())
    host_apk = find_host_apk(repo, seed_dir=m1_dir)
    pub_key = m2_root_dir / 'etc/apk/keys/public-key.pem'
    if not pub_key.is_file():
        raise RuntimeError(f'Missing M2 public key: {pub_key}')

    # 1. Exact version-pinned M2 package set: 27 root packages + glibc-locale-utf8.
    m2_versions = repo_pkg_versions(host_apk, m2_repo_dir)

    m2_install_names = builder_m2_packages(m2_manifest)
    m2_pinned: list[str] = []
    for pkg in m2_install_names:
        ver = m2_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M2 repo missing APK version for {pkg}')
        m2_pinned.append(f'{pkg}={ver}')

    # 2. Exact version-pinned M1 pure Shell/GNU scaffolding.
    m1_versions = repo_pkg_versions(host_apk, m1_repo_dir)

    m1_install_names = sorted(
        set(M1_SCAFFOLD_EXACT)
        | {p for p in m1_versions if p.startswith('coreutils-')}
    )
    m2_all_names = set(m2_versions.keys())
    overlap = sorted(set(m1_install_names) & m2_all_names)
    if overlap:
        raise RuntimeError(f'M1 scaffold overlaps M2 package set: {overlap}')

    m1_pinned: list[str] = []
    for pkg in m1_install_names:
        if is_bootstrap_forbidden(pkg):
            raise RuntimeError(f'Forbidden package in M1 scaffold list: {pkg}')
        ver = m1_versions.get(pkg)
        if not ver:
            raise RuntimeError(f'M1 manifest missing APK version for {pkg}')
        m1_pinned.append(f'{pkg}={ver}')

    # 3. Clean offline install from empty staging dir.
    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{BOOTSTRAP_ROOT_NAME}.staging.'))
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
            '--repository', f"file://{(m1_repo_dir / 'packages.adb').resolve()}",
            'add', '--no-scripts',
            *m2_pinned,
            *m1_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'Bootstrap root apk add failed (exit {res.returncode}):\n{res.stdout}')

        # Clean /etc/apk so only arch, world, keys remain.
        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                rm_tree(item)

        # Keep M2 packages version-pinned in /etc/apk/world, but unpin temporary M1
        # scaffolding packages so per-package overlays can cleanly upgrade M1 runtime
        # libs (e.g. libattr/libacl/libpcre2) to freshly built native M3 versions.
        world_path = etc_apk / 'world'
        m2_set = set(m2_install_names)
        new_world_lines: list[str] = []
        for raw_line in world_path.read_text().splitlines():
            line = raw_line.strip()
            if not line:
                continue
            pkg_base = line.split('=', 1)[0]
            if pkg_base in m2_set:
                new_world_lines.append(line)
            else:
                new_world_lines.append(pkg_base)
        world_path.write_text('\n'.join(sorted(set(new_world_lines))) + '\n')
        os.chmod(world_path, 0o644)

        # Remove the 7 legacy M1 unversioned development .so symlinks.
        removed_dev_so: list[str] = []
        for rel in M1_LEGACY_DEV_SO_LINKS:
            target = staging / rel
            if target.exists() or target.is_symlink():
                target.unlink()
                removed_dev_so.append(rel)

        apply_bootstrap_base_files(staging)

        # Verify installed DB matches exact M2 + M1 expectations (zero leaks).
        installed_db = staging / 'usr/lib/apk/db/installed'
        installed = parse_apk_installed_db(installed_db)
        expected_all = {p: m2_versions[p] for p in m2_install_names}
        for p in m1_install_names:
            expected_all[p] = m1_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(p for p in installed if is_bootstrap_forbidden(p))
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'Bootstrap root installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        # Full-root actual file whitelist scan against frozen m2-toolchain-root.
        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('Bootstrap root file audit failed:\n  ' + '\n  '.join(file_errors))

        tree_sha = hashing.compute_tree_sha256(staging)
        manifest = {
            'schema_version': 1,
            'stage': 'm3-wave1-bootstrap',
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': BOOTSTRAP_ROOT_NAME,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': hashing.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_generation_id': m1_manifest.get('generation_id'),
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'm1_scaffold_packages': {p: m1_versions[p] for p in m1_install_names},
            'installed_packages': dict(sorted(installed.items())),
            'removed_m1_dev_so': sorted(removed_dev_so),
        }

        # Atomic swap of root dir + manifest.
        old_root: Path | None = None
        if root_dir.exists():
            old_root = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{BOOTSTRAP_ROOT_NAME}.old.'))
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


def verify_bootstrap_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    check_tree_hash: bool = True,
) -> list[str]:
    """Read-only verification of m3-wave1-bootstrap-root and its manifest."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / BOOTSTRAP_MANIFEST_NAME
    root_dir = output_dir / BOOTSTRAP_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing bootstrap manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing bootstrap root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid bootstrap manifest: {exc}']

    if manifest.get('stage') != 'm3-wave1-bootstrap':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3-wave1-bootstrap'")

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
        errors.append('Forbidden /usr/bin/apk present in bootstrap root')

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
        errors.append('public-key.pem SHA-256 mismatch against bootstrap manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('Bootstrap installed APK DB does not match manifest')
        for pkg in installed:
            if is_bootstrap_forbidden(pkg):
                errors.append(f'Forbidden package installed in bootstrap root: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_tree_hash:
        priv_keys = scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside bootstrap root: {priv_keys}')
        actual_sha = hashing.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'Bootstrap root tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors
