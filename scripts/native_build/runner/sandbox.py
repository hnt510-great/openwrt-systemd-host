"""Build read-only source, package overlay and jobserver mounts."""

from __future__ import annotations

import os
import posixpath
import re
import stat
from pathlib import Path


# Increment for payload-affecting mount or namespace changes not represented in the command.
SANDBOX_VERSION = 1
SANDBOX_JOBSERVER_FIFO = '/work/.jobserver-fifo'


def _validate_sandbox_work_path(sandbox_path: str, *, allow_work_root: bool = False) -> str:
    if not sandbox_path.startswith('/'):
        raise ValueError(f'Sandbox path must be absolute: {sandbox_path!r}')
    norm = posixpath.normpath(sandbox_path)
    if allow_work_root and norm == '/work':
        return norm
    if not norm.startswith('/work/'):
        raise ValueError(f'Sandbox bind/chdir path must stay under /work/: {sandbox_path!r}')
    return norm


def parse_bind_spec(spec: str) -> tuple[Path, str]:
    if ':' not in spec:
        raise ValueError(f'Bind spec must be HOST:SANDBOX, got {spec!r}')
    host_raw, sandbox_raw = spec.rsplit(':', 1)
    if not host_raw or not sandbox_raw:
        raise ValueError(f'Bind spec must be HOST:SANDBOX, got {spec!r}')
    sandbox = _validate_sandbox_work_path(sandbox_raw, allow_work_root=False)
    return Path(host_raw).resolve(), sandbox


def parse_jobserver_fifo(
    spec: str | None = None,
    env: dict[str, str] | None = None,
) -> Path | None:
    """Extract a valid host POSIX FIFO jobserver path from spec, MAKE_JOBSERVER, or MAKEFLAGS."""
    source = os.environ if env is None else env
    candidates = [spec or '', source.get('MAKE_JOBSERVER', ''), source.get('MAKEFLAGS', '')]
    for raw in candidates:
        if not raw:
            continue
        m = re.search(r'--jobserver-auth=fifo:(\S+)', raw)
        if not m:
            continue
        fifo_path = Path(m.group(1))
        try:
            st = fifo_path.stat()
            if stat.S_ISFIFO(st.st_mode):
                return fifo_path.resolve()
        except OSError:
            continue
    return None


def build_bwrap_ro_cmd(
    seed_root: Path,
    work_dir: Path,
    sandbox_env: dict[str, str],
    command: list[str],
    overlay_upper: Path | None = None,
    ro_binds: list[tuple[Path, str]] | None = None,
    rw_binds: list[tuple[Path, str]] | None = None,
    chdir_sandbox: str = '/work',
    uid: int | None = None,
    gid: int | None = None,
    jobserver_fifo: Path | None = None,
    private_pid: bool = False,
    as_pid_1: bool = False,
) -> list[str]:
    chdir_norm = _validate_sandbox_work_path(chdir_sandbox, allow_work_root=True)
    cmd = ['bwrap', '--unshare-user']
    if uid is not None:
        cmd.extend(['--uid', str(uid)])
    if gid is not None:
        cmd.extend(['--gid', str(gid)])
    cmd.append('--unshare-net')
    if private_pid:
        cmd.append('--unshare-pid')
    if as_pid_1:
        if not private_pid:
            raise ValueError('--as-pid-1 requires --private-pid')
        cmd.extend(['--as-pid-1', '--die-with-parent'])
    if overlay_upper is not None:
        cmd.extend([
            '--overlay-src', str(seed_root.resolve()),
            '--overlay-src', str(overlay_upper.resolve()),
            '--ro-overlay', '/',
        ])
    else:
        cmd.extend(['--ro-bind', str(seed_root.resolve()), '/'])

    cmd.extend([
        '--dev', '/dev',
        '--proc', '/proc',
        '--tmpfs', '/tmp',
        '--bind', str(work_dir.resolve()), '/work',
    ])
    for host_path, sandbox_path in (ro_binds or []):
        sb = _validate_sandbox_work_path(sandbox_path, allow_work_root=False)
        cmd.extend(['--ro-bind', str(host_path.resolve()), sb])
    for host_path, sandbox_path in (rw_binds or []):
        sb = _validate_sandbox_work_path(sandbox_path, allow_work_root=False)
        cmd.extend(['--bind', str(host_path.resolve()), sb])

    effective_env = dict(sandbox_env)
    if jobserver_fifo is not None:
        cmd.extend(['--bind', str(jobserver_fifo.resolve()), SANDBOX_JOBSERVER_FIFO])
        effective_env['MAKEFLAGS'] = f'-j --jobserver-auth=fifo:{SANDBOX_JOBSERVER_FIFO}'

    cmd.extend([
        '--chdir', chdir_norm,
        '--clearenv',
    ])
    for key in sorted(effective_env.keys()):
        cmd.extend(['--setenv', key, effective_env[key]])
    cmd.append('--')
    cmd.extend(command)
    return cmd


def build_bwrap_apk_overlay_cmd(
    seed_root: Path,
    overlay_upper: Path,
    overlay_work: Path,
    target_mount: Path,
    host_apk: Path,
    repo_dir: Path,
    packages: list[str],
    extra_repo_dirs: list[Path] | None = None,
    apk_upgrade: bool = False,
    apk_force_reinstall: bool = False,
) -> list[str]:
    target_str = str(target_mount.resolve())
    repo_args: list[str] = ['--repository', f"file://{repo_dir.resolve() / 'packages.adb'}"]
    for extra in (extra_repo_dirs or []):
        repo_args.extend(['--repository', f"file://{extra.resolve() / 'packages.adb'}"])
    add_args = ['add', '--no-scripts']
    if apk_upgrade:
        add_args.append('--upgrade')
    if apk_force_reinstall:
        add_args.append('--force-reinstall')
    return [
        'bwrap',
        '--unshare-user',
        '--uid', '0',
        '--gid', '0',
        '--cap-add', 'CAP_DAC_OVERRIDE',
        '--cap-add', 'CAP_CHOWN',
        '--cap-add', 'CAP_FOWNER',
        '--unshare-net',
        '--ro-bind', '/', '/',
        '--dev', '/dev',
        '--proc', '/proc',
        '--bind', str(overlay_upper.resolve()), str(overlay_upper.resolve()),
        '--bind', str(overlay_work.resolve()), str(overlay_work.resolve()),
        '--overlay-src', str(seed_root.resolve()),
        '--overlay', str(overlay_upper.resolve()), str(overlay_work.resolve()), target_str,
        '--',
        str(host_apk.resolve()),
        '--root', target_str,
        '--arch', 'x86_64',
        '--keys-dir', f'{target_str}/etc/apk/keys',
        '--no-network',
        '--no-cache',
        '--no-logfile',
        '--repositories-file', '/dev/null',
        *repo_args,
        *add_args,
        *packages,
    ]
