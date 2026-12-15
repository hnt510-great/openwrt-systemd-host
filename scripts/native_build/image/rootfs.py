"""Install tracked overlays and prepare an offline native root filesystem."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from native_build.image.common import run


def copy_installer_overlay(repo_root: Path, rootfs: Path, work: Path, native_host_bin: Path) -> None:
    """Copy only Git-tracked files/ entries, as in the x86 installer recipe."""
    if not (repo_root / '.git').exists():
        return
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', 'files/'], cwd=repo_root)
    if not tracked:
        return
    tar = native_host_bin / 'tar'
    overlay = work / 'installer-overlay'
    overlay.mkdir()
    with tempfile.TemporaryFile(dir=work) as archive:
        subprocess.run([tar, '--null', '--no-recursion', '-T', '-', '-cf', '-'],
                       cwd=repo_root, input=tracked, stdout=archive, check=True)
        archive.seek(0)
        subprocess.run([tar, '-C', overlay, '-xf', '-'], stdin=archive, check=True)
    files = overlay / 'files'
    run([sys.executable, repo_root / 'scripts/merge-usr.py', files], capture=True)
    run([native_host_bin / 'cp', '-fpR', f'{files}/.', rootfs], capture=True)


def check_amd64_modules(rootfs: Path) -> None:
    """Check the final merged-/usr tree, including alternatives and overlays."""
    for item in ('usr/sbin/kmodloader', 'usr/share/openwrt-kernel/kmodloader-policy',
                 'usr/lib/openwrt-kernel/legacy_modules.py', 'etc/init.d/kmodloader',
                 'usr/lib/preinit/01-kmodloader', 'usr/lib/apk/commit_hooks.d/14-kernel-fallback',
                 'usr/lib/apk/commit_hooks.d/15-kernel-fallback', 'usr/lib/apk/commit_hooks.d/25-legacy-modules',
                 'usr/lib/systemd/system/openwrt-installer@.service.d/10-kmodloader.conf'):
        if os.path.lexists(rootfs / item):
            raise RuntimeError(f'Legacy module loader in amd64 image: /{item}')
    if not (rootfs / 'usr/sbin/kmod').is_file():
        raise RuntimeError('Missing /usr/sbin/kmod in amd64 image')
    for name in ('modprobe', 'depmod', 'modinfo', 'lsmod', 'insmod', 'rmmod'):
        path = rootfs / 'usr/sbin' / name
        if not path.is_symlink() or path.readlink() != Path('/usr/sbin/kmod'):
            raise RuntimeError(f'Expected {name} alternative to use /usr/sbin/kmod')
    for meta in (rootfs / 'usr/lib/apk/packages').glob('*.alternatives'):
        if 'kmodloader' in meta.read_text():
            raise RuntimeError(f'Legacy module alternative in amd64 image: {meta.name}')


def prepare_rootfs(
    *,
    repo_root: Path,
    rootfs: Path,
    native_host_bin: Path,
    source_date_epoch: int,
    systemd_enabled: bool,
) -> None:
    """Align 100% with include/rootfs.mk:80-138 using strictly native-host tools."""
    (rootfs / 'etc/rc.d').mkdir(parents=True, exist_ok=True)
    if systemd_enabled:
        run([sys.executable, repo_root / 'scripts/merge-usr.py', rootfs, '--aliases'], capture=True)
    (rootfs / 'var/lock').mkdir(parents=True, exist_ok=True)

    tar_bin = native_host_bin / 'tar'
    gzip_bin = native_host_bin / 'gzip'
    bash_bin = native_host_bin / 'bash'
    for req in (tar_bin, gzip_bin, bash_bin):
        if not req.exists() or not os.access(req, os.X_OK):
            raise FileNotFoundError(f'Missing native-host tool for rootfs prep: {req}')

    scripts_tar_gz = rootfs / 'lib/apk/db/scripts.tar.gz'
    scripts_tar = rootfs / 'lib/apk/db/scripts.tar'
    if scripts_tar_gz.is_file():
        run([gzip_bin, '-d', scripts_tar_gz], cwd=rootfs, capture=True)
        members = run([tar_bin, '-tf', scripts_tar], cwd=rootfs, capture=True).splitlines()
        postinst_members = sorted(m for m in members if m.endswith('.post-install'))
        if postinst_members:
            run(
                [tar_bin, '-C', rootfs / 'lib/apk/db', '-xf', scripts_tar, *postinst_members],
                cwd=rootfs,
                capture=True,
            )
            env = dict(os.environ, IPKG_INSTROOT=str(rootfs), PATH=f'{native_host_bin}:/usr/bin:/bin')
            for member in postinst_members:
                script_path = rootfs / 'lib/apk/db' / member
                res = subprocess.run(
                    [str(bash_bin), str(script_path)],
                    cwd=rootfs,
                    env=env,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )
                if res.returncode != 0:
                    raise RuntimeError(
                        f'post-install script {member} failed with exit {res.returncode}:\n{res.stdout}'
                    )
            # APK terminates the archive without padding it to a GNU tar record.
            run(
                [tar_bin, '--blocking-factor=1', '--delete', '-f', scripts_tar, *postinst_members],
                cwd=rootfs,
                capture=True,
            )
        run([gzip_bin, '-f', '-9n', '-S', '.gz', scripts_tar], cwd=rootfs, capture=True)

    init_d = rootfs / 'etc/init.d'
    rc_common = rootfs / 'etc/rc.common'
    if init_d.is_dir() and rc_common.is_file():
        env = dict(os.environ, IPKG_INSTROOT=str(rootfs), PATH=f'{native_host_bin}:/usr/bin:/bin')
        for script in sorted(init_d.iterdir()):
            if not script.is_file():
                continue
            try:
                head = script.read_bytes()[:256]
            except OSError:
                continue
            if b'#!/bin/sh /etc/rc.common' not in head:
                continue
            rel_script = './etc/init.d/' + script.name
            res = subprocess.run(
                [str(bash_bin), './etc/rc.common', rel_script, 'enable'],
                cwd=rootfs,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f'rc.common enable failed for {script.name} (exit {res.returncode}):\n{res.stdout}'
                )

    for cur_dir, dirnames, filenames in os.walk(rootfs, topdown=False, followlinks=False):
        cur_p = Path(cur_dir)
        for name in filenames:
            if name.startswith('.#'):
                (cur_p / name).unlink(missing_ok=True)
        for name in dirnames:
            if name in ('.svn', '.git'):
                shutil.rmtree(cur_p / name, ignore_errors=True)

    boot_dir = rootfs / 'boot'
    if boot_dir.is_symlink() or boot_dir.is_file():
        boot_dir.unlink()
    elif boot_dir.is_dir():
        shutil.rmtree(boot_dir)

    tmp_dir = rootfs / 'tmp'
    if tmp_dir.is_dir():
        for child in list(tmp_dir.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()

    db_dir = rootfs / 'lib/apk/db'
    if db_dir.is_dir():
        for child in list(db_dir.glob('*.post-install*')):
            child.unlink(missing_ok=True)

    lock_dir = rootfs / 'var/lock'
    if lock_dir.is_dir():
        for child in list(lock_dir.glob('*.lock')):
            child.unlink(missing_ok=True)

    epoch_ns = source_date_epoch * 1_000_000_000
    for cur_dir, dirnames, filenames in os.walk(rootfs, topdown=False, followlinks=False):
        cur_p = Path(cur_dir)
        for name in filenames + dirnames:
            p = cur_p / name
            try:
                os.utime(p, ns=(epoch_ns, epoch_ns), follow_symlinks=False)
            except (NotImplementedError, OSError):
                pass
    try:
        os.utime(rootfs, ns=(epoch_ns, epoch_ns), follow_symlinks=False)
    except (NotImplementedError, OSError):
        pass
