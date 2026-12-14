"""Sanitize phase commands, inherit checkout locks and pass the Make jobserver."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from native_build.compat import checkout_lock


def clean_host_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        'NATIVE_BUILD',
        'NATIVE_WORK_DIR',
        'NATIVE_ROOT_DIR',
        'NATIVE_ROOT_MANIFEST',
        'NATIVE_REPO_DIR',
        'NATIVE_CONFIG',
        'NATIVE_PREP_MODE',
        'OPENWRT_BUILD',
        'STAGING_DIR',
        'STAGING_DIR_HOST',
        'STAGING_DIR_HOSTPKG',
        'TOOLCHAIN_DIR',
        'TARGET_CROSS',
        'PKG_CONFIG_PATH',
        'CFLAGS',
        'CXXFLAGS',
        'LDFLAGS',
        'CPPFLAGS',
        'TMP_DIR',
        'TMPDIR',
    ):
        env.pop(key, None)
    env['LC_ALL'] = 'C'
    env['LANG'] = 'C'
    env['TZ'] = 'UTC'
    return env


def phase_parallelism(env, jobs):
    auth = os.environ.get('NATIVE_KERNEL_JOBSERVER', '')
    prefix = '--jobserver-auth=fifo:'
    if auth.startswith(prefix) and Path(auth[len(prefix):]).is_fifo():
        env['MAKEFLAGS'] = '-j ' + auth
        return []
    return [f'-j{jobs}']


def run_logged(cmd: list[str], cwd: Path, log_path: Path, env: dict[str, str]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('wb') as lf:
        lf.write(f'+ {" ".join(cmd)}\n'.encode('utf-8'))
        lf.flush()
        lock = checkout_lock
        fd = lock.inherited_lock_matches(lock.checkout_lock_path(env.get("NATIVE_KERNEL_CHECKOUT", cwd)))
        proc = subprocess.Popen(
            cmd,
            pass_fds=(fd,) if fd is not None else (),
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert proc.stdout is not None
        with proc.stdout:
            for line in proc.stdout:
                lf.write(line)
                sys.stdout.buffer.write(line)
        sys.stdout.buffer.flush()
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f'Command failed (exit {rc}): {" ".join(cmd)} (see {log_path})')
