"""Assemble and verify the M3 seed snapshot."""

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
    M3_MANIFEST_NAME, M3_REPO_NAME, M3_ROOT_NAME, SCRIPTS_DIR, find_host_apk, native_host_root,
)
from native_build.root.assembly import apply_bootstrap_base_files
from native_build.root.policy import (
    M3_PACKAGE_MIGRATIONS, STATIC_GROUP, STATIC_HOSTS, STATIC_PASSWD, STATIC_SHELLS,
    WAVE1_ROOT_PACKAGES, WAVE2_ROOT_PACKAGES, builder_m2_packages, is_m3_forbidden,
)
from native_build.root.verification import (
    audit_apk_root, audit_bootstrap_root_files, expected_wave1_audit_added_paths,
)


def _merge_and_index_m3_repo(
    host_apk: Path,
    sign_key: Path,
    pub_key: Path,
    source_repo_dirs: list[Path],
    dest_staging: Path,
) -> dict[str, str]:
    """Keep the newest APK for each package, taking equal versions from later inputs."""
    dest_staging.mkdir(parents=True, exist_ok=True)
    chosen: dict[str, tuple[str, Path]] = {}
    for sdir in source_repo_dirs:
        if not sdir.is_dir():
            continue
        for apk in sorted(sdir.glob('*.apk')):
            dump = adbdump_json(host_apk, apk)
            info = dump.get('info') or {}
            name = info.get('name')
            ver = info.get('version')
            if not name or not ver:
                continue
            previous = chosen.get(name)
            if previous is not None:
                if compare_apk_versions(host_apk, ver, previous[0]) == '<':
                    continue
            chosen[name] = (ver, apk)

    if not chosen:
        raise RuntimeError(f'No APKs found across source repos: {source_repo_dirs}')

    apk_paths: list[Path] = []
    for name in sorted(chosen.keys()):
        _, src_apk = chosen[name]
        dst_apk = dest_staging / src_apk.name
        shutil.copy2(src_apk, dst_apk)
        apk_paths.append(dst_apk)

    with tempfile.TemporaryDirectory(dir=dest_staging, prefix='.m3-idx.') as td:
        td_path = Path(td)
        keys_dir = td_path / 'etc/apk/keys'
        keys_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pub_key, keys_dir / 'public-key.pem')
        tmp_adb = td_path / 'packages.adb'
        subprocess.run(
            [
                str(host_apk), 'mkndx',
                '--root', str(td_path),
                '--keys-dir', str(keys_dir),
                '--allow-untrusted',
                '--sign', str(sign_key.resolve()),
                '--output', str(tmp_adb),
                *[p.name for p in apk_paths],
            ],
            cwd=dest_staging,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        os.replace(tmp_adb, dest_staging / 'packages.adb')

    verify_signed_apk_repo(host_apk, dest_staging, pub_key.parent)
    return {name: ver for name, (ver, _) in chosen.items()}


def assemble_m3_root(
    repo: Path,
    m2_dir: Path,
    source_repo_dirs: list[Path],
    output_dir: Path,
    extra_root_packages: list[str] | None = None,
    force: bool = False,
) -> dict:
    """Assemble/refresh mutable-on-disk seed-root-m3 and signed m3-tools-repo with atomic backup/rollback."""
    repo = repo.resolve()
    m2_dir = m2_dir.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    root_dir = output_dir / M3_ROOT_NAME
    manifest_path = output_dir / M3_MANIFEST_NAME
    m3_repo_dir = output_dir / M3_REPO_NAME
    if not force and not extra_root_packages and manifest_path.is_file() and root_dir.is_dir():
        errs = verify_m3_root(output_dir, m2_dir=m2_dir, repo=repo)
        if not errs:
            return json.loads(manifest_path.read_text())

    m2_manifest_path = m2_dir / 'm2-manifest.json'
    m2_root_dir = m2_dir / 'm2-toolchain-root'
    m2_repo_dir = m2_dir / 'repo'
    host_dir = native_host_root(repo)
    sign_key = host_dir / 'keys/private-key.pem'
    pub_key = host_dir / 'keys/public-key.pem'
    for req in (m2_manifest_path, m2_root_dir, m2_repo_dir / 'packages.adb', sign_key, pub_key):
        if not req.exists():
            raise RuntimeError(f'Missing prerequisite for seed-root-m3 assembly: {req}')

    host_apk = find_host_apk(repo)
    m2_manifest = json.loads(m2_manifest_path.read_text())
    m2_versions = repo_pkg_versions(host_apk, m2_repo_dir)

    prev_extras: list[str] = []
    if manifest_path.is_file():
        try:
            prev_extras = list(json.loads(manifest_path.read_text()).get('extra_root_packages') or [])
        except (OSError, ValueError):
            prev_extras = []
    merged_extras = sorted(set(prev_extras) | {p for p in (extra_root_packages or []) if p})

    repo_staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{M3_REPO_NAME}.staging.'))
    staging = Path(tempfile.mkdtemp(dir=output_dir, prefix=f'.{M3_ROOT_NAME}.staging.'))
    try:
        m3_versions = _merge_and_index_m3_repo(host_apk, sign_key, pub_key, source_repo_dirs, repo_staging)

        m2_install_names = builder_m2_packages(m2_manifest)
        m2_pinned: list[str] = []
        for pkg in m2_install_names:
            ver = m2_versions.get(pkg)
            if not ver:
                raise RuntimeError(f'M2 repo missing APK version for {pkg}')
            m2_pinned.append(f'{pkg}={ver}')

        overlap = sorted(m3_versions.keys() & m2_versions.keys())
        if overlap:
            raise RuntimeError(f'M3 repo overlaps M2 repo packages: {overlap}')

        m3_install_names = sorted(set(WAVE1_ROOT_PACKAGES) | set(WAVE2_ROOT_PACKAGES) | set(merged_extras))
        m3_pinned: list[str] = []
        for pkg in m3_install_names:
            if is_m3_forbidden(pkg):
                raise RuntimeError(f'Forbidden package in seed-root-m3 install list: {pkg}')
            ver = m3_versions.get(pkg)
            if not ver:
                raise RuntimeError(f'm3-tools-repo missing APK version for {pkg}')
            m3_pinned.append(f'{pkg}={ver}')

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
            *m3_pinned,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'seed-root-m3 apk add failed (exit {res.returncode}):\n{res.stdout}')

        etc_apk = staging / 'etc/apk'
        for item in list(etc_apk.iterdir()):
            if item.name not in ('arch', 'world', 'keys'):
                rm_tree(item)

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
        for p in m3_install_names:
            expected_all[p] = m3_versions[p]

        extra_pkgs = sorted(set(installed.keys()) - set(expected_all.keys()))
        missing_pkgs = sorted(set(expected_all.keys()) - set(installed.keys()))
        bad_vers = sorted(
            f'{p}: got {installed[p]}, expected {expected_all[p]}'
            for p in expected_all
            if p in installed and installed[p] != expected_all[p]
        )
        forbidden_pkgs = sorted(p for p in installed if is_m3_forbidden(p))
        if extra_pkgs or missing_pkgs or bad_vers or forbidden_pkgs:
            raise RuntimeError(
                f'seed-root-m3 installed DB mismatch: extra={extra_pkgs} '
                f'missing={missing_pkgs} bad_vers={bad_vers} forbidden={forbidden_pkgs}'
            )

        file_errors = audit_bootstrap_root_files(staging, m2_root_dir)
        if file_errors:
            raise RuntimeError('seed-root-m3 file whitelist audit failed:\n  ' + '\n  '.join(file_errors))

        expected_added = expected_wave1_audit_added_paths(staging, applied_alts)
        audit_errs, audit_evidence = audit_apk_root(host_apk, staging, expected_added)
        if audit_errs:
            raise RuntimeError('seed-root-m3 apk audit failed:\n  ' + '\n  '.join(audit_errs))

        tree_sha = hashing.compute_tree_sha256(staging)
        generation_id = f'm3-{tree_sha[:16]}'
        manifest = {
            'schema_version': 1,
            'stage': 'm3',
            'generation_id': generation_id,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'root_rel': M3_ROOT_NAME,
            'repo_rel': M3_REPO_NAME,
            'mutable_on_disk': True,
            'root_tree_sha256': tree_sha,
            'public_key_sha256': hashing.sha256_file(staging / 'etc/apk/keys/public-key.pem'),
            'm2_generation_id': m2_manifest.get('generation_id'),
            'm2_root_tree_sha256': m2_manifest.get('root_tree_sha256'),
            'm1_packages_count': 0,
            'm2_packages': {p: m2_versions[p] for p in m2_install_names},
            'wave1_packages': {p: m3_versions[p] for p in sorted(WAVE1_ROOT_PACKAGES)},
            'wave2_packages': {p: m3_versions[p] for p in sorted(WAVE2_ROOT_PACKAGES)},
            'extra_root_packages': merged_extras,
            'installed_packages': dict(sorted(installed.items())),
            'repo_packages': dict(sorted(m3_versions.items())),
            'package_migrations': M3_PACKAGE_MIGRATIONS,
            'applied_alternatives': [[a, b] for a, b in applied_alts],
            'apk_audit': audit_evidence,
        }

        # Readers use the checkout lock, so all three paths form one snapshot.
        backup = Path(tempfile.mkdtemp(dir=output_dir, prefix='.m3-backup.'))
        touched: list[tuple[Path, Path]] = []
        try:
            next_manifest = backup / M3_MANIFEST_NAME
            write_text_atomic(next_manifest, json.dumps(manifest, indent=2, sort_keys=True) + '\n')
            for new_path, live_path in ((repo_staging, m3_repo_dir), (staging, root_dir)):
                old_path = backup / live_path.name
                if live_path.exists():
                    os.replace(live_path, old_path)
                touched.append((live_path, old_path))
                os.replace(new_path, live_path)
            os.replace(next_manifest, manifest_path)
        except BaseException:
            for live_path, old_path in reversed(touched):
                rm_tree(live_path)
                if old_path.exists():
                    os.replace(old_path, live_path)
            rm_tree(backup)
            raise
        rm_tree(backup)
        return manifest
    except BaseException:
        if staging.exists():
            rm_tree(staging)
        if repo_staging.exists():
            rm_tree(repo_staging)
        raise


def verify_m3_root(
    output_dir: Path,
    m2_dir: Path | None = None,
    repo: Path | None = None,
    check_tree_hash: bool = True,
    check_apk_audit: bool = True,
) -> list[str]:
    """Read-only verification of zero-M1 seed-root-m3, m3-tools-repo, and m3-manifest.json."""
    errors: list[str] = []
    output_dir = output_dir.resolve()
    manifest_path = output_dir / M3_MANIFEST_NAME
    root_dir = output_dir / M3_ROOT_NAME

    if not manifest_path.is_file():
        return [f'Missing m3 manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing seed-root-m3 directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as exc:
        return [f'Invalid m3 manifest: {exc}']

    if manifest.get('stage') != 'm3':
        errors.append(f"Unexpected stage {manifest.get('stage')!r}, expected 'm3'")
    if manifest.get('m1_packages_count') != 0:
        errors.append(f"Expected m1_packages_count=0, got {manifest.get('m1_packages_count')!r}")
    if not str(manifest.get('generation_id', '')).startswith('m3-'):
        errors.append(f"Invalid generation_id: {manifest.get('generation_id')!r}")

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
        errors.append('Forbidden /usr/bin/apk present in seed-root-m3')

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
        errors.append('public-key.pem SHA-256 mismatch against m3 manifest')

    installed_db = root_dir / 'usr/lib/apk/db/installed'
    if not installed_db.is_file():
        errors.append('Missing /usr/lib/apk/db/installed')
    else:
        installed = parse_apk_installed_db(installed_db)
        expected_installed = manifest.get('installed_packages') or {}
        if installed != expected_installed:
            errors.append('seed-root-m3 installed APK DB does not match manifest')
        for pkg in installed:
            if is_m3_forbidden(pkg):
                errors.append(f'Forbidden package installed in seed-root-m3: {pkg}')

    if m2_dir is not None:
        m2_root_dir = m2_dir.resolve() / 'm2-toolchain-root'
        if m2_root_dir.is_dir():
            errors.extend(audit_bootstrap_root_files(root_dir, m2_root_dir))
        else:
            errors.append(f'Missing M2 root for whitelist audit: {m2_root_dir}')

    if check_apk_audit:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk = find_host_apk(base_repo)
        m3_repo = output_dir / M3_REPO_NAME
        try:
            verify_signed_apk_repo(host_apk, m3_repo, keys_dir)
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
            errors.append(str(exc))
        applied_alts = [(a, b) for a, b in (manifest.get('applied_alternatives') or [])]
        expected_added = expected_wave1_audit_added_paths(root_dir, applied_alts)
        audit_errs, _ = audit_apk_root(host_apk, root_dir, expected_added)
        errors.extend(audit_errs)

    if check_tree_hash:
        priv_keys = scan_for_private_keys(root_dir)
        if priv_keys:
            errors.append(f'Private keys found inside seed-root-m3: {priv_keys}')
        actual_sha = hashing.compute_tree_sha256(root_dir)
        if actual_sha != manifest.get('root_tree_sha256'):
            errors.append(
                f'seed-root-m3 tree SHA-256 mismatch: {actual_sha} != {manifest.get("root_tree_sha256")}'
            )

    return errors
