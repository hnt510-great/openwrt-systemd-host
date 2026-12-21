"""Install dependencies for staged bootstrap roots."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from native_build.apk import parse_apk_installed_db
from native_build.compat import checkout_lock
from native_build.filesystem import rm_tree, write_text_atomic
from native_build.paths import SCRIPTS_DIR, WAVE1_REPO_NAME
from native_build.root.metadata import is_dev_package


def overlay_install(
    repo: Path,
    root_stage: str,
    seed_dir: Path | None,
    state_dir: Path,
    package_dir: Path,
    m2_repo_dir: Path,
    pkg_info_dir: Path,
    lock_file: Path,
    dev_depends: list[str],
    tool_depends: list[str],
    extra_repo_dirs: list[Path] | None = None,
) -> bool:
    """Install NATIVE_DEV_DEPENDS + NATIVE_TOOL_DEPENDS into private overlay under LOCK_SH and emit dev-closure.d."""
    repo = repo.resolve()
    state_dir = state_dir.resolve()
    package_dir = package_dir.resolve()
    m2_repo_dir = m2_repo_dir.resolve()
    pkg_info_dir = pkg_info_dir.resolve()
    lock_file = lock_file.resolve()

    dev_pkgs = sorted({p for p in dev_depends if p})
    tool_pkgs = sorted({p for p in tool_depends if p})
    all_pkgs = sorted(set(dev_pkgs) | set(tool_pkgs))

    overlay_dir = state_dir / 'overlay'
    upper_dir = overlay_dir / 'upper'
    work_dir = overlay_dir / 'work'
    installed_stamp = overlay_dir / '.installed'
    synced_stamp = overlay_dir / '.synced'
    closure_dep_file = overlay_dir / 'dev-closure.d'
    digest_file = overlay_dir / '.digest'

    overlay_dir.mkdir(parents=True, exist_ok=True)
    if not all_pkgs:
        write_text_atomic(closure_dep_file, '')
        if not installed_stamp.exists():
            installed_stamp.touch()
        return False

    # Determine base root installed DB so we can isolate overlay-added packages accurately.
    from native_build.runner.stages import resolve_stage_root
    _, _, base_root = resolve_stage_root(repo, root_stage, seed_dir)
    base_installed = parse_apk_installed_db(base_root / 'usr/lib/apk/db/installed')

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open('a') as lf:
        fcntl.flock(lf, fcntl.LOCK_SH)

        # Build into a fresh staging overlay so removed/changed deps leave zero stale files.
        tmp_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.new.'))
        tmp_work = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.work.new.'))
        try:
            # Prefer local stage package_dir if it has packages.adb, then base root's paired repo
            # (m3-wave1-repo for m3-wave1, repo for m3), then m2_repo_dir, then explicit extras.
            repo_dirs: list[Path] = []
            if (package_dir / 'packages.adb').is_file():
                repo_dirs.append(package_dir)
            if root_stage == 'm3-wave1':
                w1_repo = base_root.parent / WAVE1_REPO_NAME
                if (w1_repo / 'packages.adb').is_file() and w1_repo not in repo_dirs:
                    repo_dirs.append(w1_repo)
            elif root_stage == 'm3':
                m3_repo = base_root.parent / 'repo'
                if (m3_repo / 'packages.adb').is_file() and m3_repo not in repo_dirs:
                    repo_dirs.append(m3_repo)
            if (m2_repo_dir / 'packages.adb').is_file() and m2_repo_dir not in repo_dirs:
                repo_dirs.append(m2_repo_dir)
            for er in (extra_repo_dirs or []):
                er_res = er.resolve()
                if not (er_res / 'packages.adb').is_file():
                    raise RuntimeError(f'Extra overlay repo missing signed packages.adb: {er_res}')
                if er_res not in repo_dirs:
                    repo_dirs.append(er_res)
            if not repo_dirs:
                raise RuntimeError(
                    f'No packages.adb available for overlay install (checked {package_dir} and {m2_repo_dir})'
                )

            primary_repo = repo_dirs[0]
            extra_repos = repo_dirs[1:]

            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / 'native-run.py'),
                '--repo', str(repo),
                '--stage', root_stage,
                '--apk-overlay-install',
                '--apk-upgrade',
                '--overlay-upper', str(tmp_upper),
                '--overlay-work', str(tmp_work),
                '--repo-dir', str(primary_repo),
            ]
            if seed_dir is not None:
                cmd.extend(['--seed-dir', str(seed_dir.resolve())])
            for er in extra_repos:
                cmd.extend(['--extra-repo-dir', str(er)])
            for pkg in all_pkgs:
                cmd.extend(['--apk-pkg', pkg])

            lock_path = checkout_lock.checkout_lock_path(repo)
            inherited_fd = checkout_lock.inherited_lock_matches(lock_path)
            pass_fds = (inherited_fd,) if inherited_fd is not None else ()
            res = subprocess.run(cmd, pass_fds=pass_fds)
            if res.returncode != 0:
                raise RuntimeError(f'Overlay apk install failed (exit {res.returncode}) for {all_pkgs}')

            # Inspect installed DB inside overlay upper to find all added/upgraded packages.
            upper_db = tmp_upper / 'usr/lib/apk/db/installed'
            if not upper_db.is_file():
                upper_db = tmp_upper / 'lib/apk/db/installed'
            if not upper_db.is_file():
                raise RuntimeError(f'Overlay install did not write installed APK DB under {tmp_upper}')
            after_installed = parse_apk_installed_db(upper_db)

            # Determine full transitive -dev closure installed in the overlay (excluding base root -dev like libc-dev).
            dev_closure: list[str] = []
            for pkg, ver in sorted(after_installed.items()):
                if pkg in base_installed and base_installed[pkg] == ver:
                    continue
                if is_dev_package(pkg) or pkg in dev_pkgs or (pkg_info_dir / f'{pkg}.dev-hash').is_file():
                    dev_closure.append(pkg)
            for pkg in dev_pkgs:
                if pkg not in dev_closure:
                    dev_closure.append(pkg)
            dev_closure = sorted(set(dev_closure))

            # Build content digest:
            # - Requested tool package NAMES only (not versions, per Contract B §3.1 #4)
            # - Full transitive -dev closure names + each .dev-hash content
            digest_lines: list[str] = [
                'TOOLS:' + ' '.join(tool_pkgs),
                'DEV_REQ:' + ' '.join(dev_pkgs),
            ]
            dep_targets: list[str] = []
            for dp in dev_closure:
                dh_path = pkg_info_dir / f'{dp}.dev-hash'
                if dh_path.is_file():
                    dh_val = dh_path.read_text().strip()
                    dep_targets.append(str(dh_path))
                else:
                    dh_val = f'apk-ver:{after_installed.get(dp, "unknown")}'
                digest_lines.append(f'DEV:{dp}={dh_val}')
            new_digest = '\n'.join(digest_lines) + '\n'

            # Atomically replace overlay/upper and clean work dir.
            old_upper: Path | None = None
            if upper_dir.exists():
                old_upper = Path(tempfile.mkdtemp(dir=overlay_dir, prefix='.upper.old.'))
                old_upper.rmdir()
                os.replace(upper_dir, old_upper)
            try:
                os.replace(tmp_upper, upper_dir)
            except BaseException:
                if old_upper is not None and old_upper.exists() and not upper_dir.exists():
                    os.replace(old_upper, upper_dir)
                raise
            if old_upper is not None and old_upper.exists():
                rm_tree(old_upper)
            if work_dir.exists():
                rm_tree(work_dir)
            rm_tree(tmp_work)

            # Write standard Make depfile (dev-closure.d) tracking full transitive -dev closure.
            dep_line = f'{synced_stamp}: {" ".join(dep_targets)}\n' if dep_targets else ''
            write_text_atomic(closure_dep_file, dep_line)

            # Refresh .installed mtime ONLY if combined closure content digest changed or stamp missing.
            prev_digest = digest_file.read_text() if digest_file.is_file() else None
            if prev_digest != new_digest or not installed_stamp.is_file():
                write_text_atomic(digest_file, new_digest)
                installed_stamp.touch()
                return True
            return False
        except BaseException:
            if tmp_upper.exists():
                rm_tree(tmp_upper)
            if tmp_work.exists():
                rm_tree(tmp_work)
            raise
