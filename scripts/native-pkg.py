#!/usr/bin/env python3
"""Thin Make-to-bwrap executor for OpenWrt NATIVE_BUILD=1 package builds."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile


SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import native_flags  # noqa: E402


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


native_run = _load_module('native_run', 'native-run.py')
native_seed = _load_module('native_seed', 'native-seed.py')
checkout_lock = _load_module('checkout_lock', 'checkout-lock.py')


def _append_flags(base: str, extra: str) -> str:
    extra = extra.strip()
    if not extra:
        return base
    return f'{base} {extra}'.strip() if base else extra


def build_package_env_overrides(
    config_path: Path,
    profile: str = 'default',
    prefix_map_pkg: str | None = None,
    extra_cflags: str = '',
    extra_cxxflags: str = '',
    extra_cppflags: str = '',
    extra_ldflags: str = '',
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Compute and validate per-package sanitized environment overrides."""
    env = native_run.build_sandbox_env(
        config_path=config_path,
        profile=profile,
        prefix_map_pkg=prefix_map_pkg,
    )
    if profile == 'gcc-bootstrap':
        if any((extra_cflags, extra_cxxflags, extra_cppflags, extra_ldflags)):
            raise ValueError(
                'gcc-bootstrap profile forbids --extra-cflags/--extra-cxxflags/'
                '--extra-cppflags/--extra-ldflags; use BOOT_CFLAGS/*_FOR_TARGET'
            )
    else:
        if extra_cflags:
            env['CFLAGS'] = _append_flags(env.get('CFLAGS', ''), extra_cflags)
        if extra_cxxflags:
            env['CXXFLAGS'] = _append_flags(env.get('CXXFLAGS', ''), extra_cxxflags)
        if extra_cppflags:
            env['CPPFLAGS'] = _append_flags(env.get('CPPFLAGS', ''), extra_cppflags)
        if extra_ldflags:
            env['LDFLAGS'] = _append_flags(env.get('LDFLAGS', ''), extra_ldflags)

    if extra_env:
        env.update(extra_env)

    errors = native_flags.validate_native_env(env, profile=profile)
    if errors:
        raise ValueError('Package sandbox env failed validation: ' + '; '.join(errors))

    overrides: dict[str, str] = {}
    if profile != 'gcc-bootstrap':
        if extra_cflags:
            overrides['CFLAGS'] = env['CFLAGS']
        if extra_cxxflags:
            overrides['CXXFLAGS'] = env['CXXFLAGS']
        if extra_cppflags:
            overrides['CPPFLAGS'] = env['CPPFLAGS']
        if extra_ldflags:
            overrides['LDFLAGS'] = env['LDFLAGS']
    if extra_env:
        overrides.update(extra_env)
    return overrides


def prepare_work_layout(
    work_dir: Path,
    src_dir: Path,
    build_dir: Path | None = None,
    destdir: Path | None = None,
    ro_src: bool = False,
    extra_ro_binds: list[tuple[Path, str]] | None = None,
) -> tuple[list[tuple[Path, str]], list[tuple[Path, str]], str]:
    """Prepare /work/{src,build,destdir} mountpoints and return (ro_binds, rw_binds, default_chdir)."""
    src_resolved = src_dir.resolve()
    if not src_resolved.is_dir():
        raise ValueError(f'--src-dir does not exist or is not a directory: {src_resolved}')

    build_resolved = build_dir.resolve() if build_dir is not None else src_resolved
    in_tree = (build_resolved == src_resolved)
    if ro_src and in_tree:
        raise ValueError('--ro-src requires a separate --build-dir distinct from --src-dir')

    (work_dir / 'src').mkdir(parents=True, exist_ok=True)
    ro_binds: list[tuple[Path, str]] = []
    rw_binds: list[tuple[Path, str]] = []

    if ro_src:
        ro_binds.append((src_resolved, '/work/src'))
    else:
        rw_binds.append((src_resolved, '/work/src'))

    if in_tree:
        build_link = work_dir / 'build'
        if build_link.exists() or build_link.is_symlink():
            build_link.unlink()
        build_link.symlink_to('src')
        default_chdir = '/work/src'
    else:
        build_resolved.mkdir(parents=True, exist_ok=True)
        (work_dir / 'build').mkdir(parents=True, exist_ok=True)
        rw_binds.append((build_resolved, '/work/build'))
        default_chdir = '/work/build'

    if destdir is not None:
        destdir_resolved = destdir.resolve()
        destdir_resolved.mkdir(parents=True, exist_ok=True)
        (work_dir / 'destdir').mkdir(parents=True, exist_ok=True)
        rw_binds.append((destdir_resolved, '/work/destdir'))

    work_resolved = work_dir.resolve()
    reserved = {'/work/src', '/work/build', '/work/destdir'}
    for host_path, sandbox_path in (extra_ro_binds or []):
        host_resolved = host_path.resolve()
        if not host_resolved.exists():
            raise ValueError(f'--extra-ro-bind host path does not exist: {host_resolved}')
        norm_sandbox = native_run._validate_sandbox_work_path(
            sandbox_path,
            allow_work_root=False,
        )
        if norm_sandbox in reserved or any(norm_sandbox.startswith(r + '/') for r in reserved):
            raise ValueError(f'--extra-ro-bind sandbox path conflicts with reserved work dir: {norm_sandbox}')
        rel = norm_sandbox.removeprefix('/work/')
        rel_path = Path(rel)
        if not rel or rel_path.is_absolute() or '..' in rel_path.parts:
            raise ValueError(f'Invalid --extra-ro-bind relative sandbox path: {sandbox_path!r}')
        mountpoint = (work_resolved / rel_path).resolve()
        if mountpoint == work_resolved or not mountpoint.is_relative_to(work_resolved):
            raise ValueError(f'--extra-ro-bind mountpoint escapes work_dir: {sandbox_path!r}')
        if host_resolved.is_dir():
            mountpoint.mkdir(parents=True, exist_ok=True)
        else:
            mountpoint.parent.mkdir(parents=True, exist_ok=True)
            mountpoint.touch()
        ro_binds.append((host_resolved, norm_sandbox))

    return ro_binds, rw_binds, default_chdir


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


def build_native_run_cmd(
    repo: Path,
    stage: str,
    work_dir: Path,
    ro_binds: list[tuple[Path, str]],
    rw_binds: list[tuple[Path, str]],
    chdir_sandbox: str,
    profile: str,
    command: list[str],
    seed_dir: Path | None = None,
    root_dir: Path | None = None,
    root_manifest: Path | None = None,
    config_path: Path | None = None,
    overlay_upper: Path | None = None,
    prefix_map_pkg: str | None = None,
    env_overrides: dict[str, str] | None = None,
    nonblocking: bool = False,
    uid: int | None = None,
    gid: int | None = None,
    jobserver_fifo: Path | None = None,
) -> list[str]:
    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / 'native-run.py'),
        '--repo', str(repo.resolve()),
        '--stage', stage,
        '--work', str(work_dir.resolve()),
        '--chdir', chdir_sandbox,
        '--profile', profile,
    ]
    if root_dir is not None:
        cmd.extend(['--root-dir', str(root_dir.resolve())])
    if root_manifest is not None:
        cmd.extend(['--root-manifest', str(root_manifest.resolve())])
    if seed_dir is not None:
        cmd.extend(['--seed-dir', str(seed_dir.resolve())])
    if config_path is not None:
        cmd.extend(['--config', str(config_path.resolve())])
    if overlay_upper is not None:
        cmd.extend(['--overlay-upper', str(overlay_upper.resolve())])
    if prefix_map_pkg:
        cmd.extend(['--prefix-map-pkg', prefix_map_pkg])
    if uid is not None:
        cmd.extend(['--uid', str(uid)])
    if gid is not None:
        cmd.extend(['--gid', str(gid)])
    if jobserver_fifo is not None:
        cmd.extend(['--jobserver-fifo', str(jobserver_fifo.resolve())])
    if nonblocking:
        cmd.append('--nonblocking')
    for host_path, sandbox_path in ro_binds:
        cmd.extend(['--ro-bind-src', f'{host_path}:{sandbox_path}'])
    for host_path, sandbox_path in rw_binds:
        cmd.extend(['--bind-rw', f'{host_path}:{sandbox_path}'])
    for key in sorted((env_overrides or {}).keys()):
        cmd.extend(['--env', f'{key}={env_overrides[key]}'])
    cmd.append('--')
    cmd.extend(command)
    return cmd


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        native_run.reject_unaudited_overrides(raw_argv)
    except ValueError as exc:
        print(f'native-pkg ERROR: {exc}', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--stage', choices=native_run.SUPPORTED_STAGES, default='native')
    parser.add_argument('--root-dir', type=Path, default=None)
    parser.add_argument('--root-manifest', type=Path, default=None)
    parser.add_argument('--seed-dir', type=Path, default=None)
    parser.add_argument('--config', type=Path, default=None)
    parser.add_argument('--overlay-upper', type=Path, default=None)
    parser.add_argument('--overlay-dir', type=Path, default=None)
    parser.add_argument('--profile', choices=native_flags.PROFILES, default='default')
    parser.add_argument('--prefix-map-pkg', default=None)
    parser.add_argument('--uid', type=int, default=None)
    parser.add_argument('--gid', type=int, default=None)
    parser.add_argument('--jobserver-auth', default=None)
    parser.add_argument('--src-dir', type=Path, required=True)
    parser.add_argument('--build-dir', type=Path, default=None)
    parser.add_argument('--destdir', type=Path, default=None)
    parser.add_argument('--ro-src', action='store_true')
    parser.add_argument('--chdir', default=None)
    parser.add_argument('--extra-cflags', default='')
    parser.add_argument('--extra-cxxflags', default='')
    parser.add_argument('--extra-cppflags', default='')
    parser.add_argument('--extra-ldflags', default='')
    parser.add_argument('--extra-ro-bind', action='append', default=[])
    parser.add_argument('--env', action='append', default=[])
    parser.add_argument('--env-list', default='')
    parser.add_argument('--script', default=None)
    parser.add_argument('--nonblocking', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args(raw_argv)

    repo = args.repo.resolve()
    cmd = args.command
    if cmd and cmd[0] == '--':
        cmd = cmd[1:]
    if args.script is not None and cmd:
        print('native-pkg ERROR: specify either --script or a command, not both', file=sys.stderr)
        return 2
    if args.script is not None:
        cmd = ['/usr/bin/bash', '-euo', 'pipefail', '-c', args.script]
    if not cmd:
        print('native-pkg ERROR: missing command or --script', file=sys.stderr)
        return 2

    if args.config is not None:
        cfg_path = args.config.resolve()
        if not cfg_path.is_file():
            print(f'native-pkg ERROR: --config file does not exist: {cfg_path}', file=sys.stderr)
            return 2
    else:
        cfg_candidates = [repo / '.config']
        if args.seed_dir is not None:
            cfg_candidates.append(args.seed_dir.resolve() / native_seed.TOPDIR_NAME / '.config')
        cfg_candidates.append(repo / 'build_dir/native-host/native-base.config')
        cfg_candidates.append(repo / native_seed.DEFAULT_OUTPUT_REL / native_seed.TOPDIR_NAME / '.config')
        cfg_candidates.append(repo / native_seed.DEFAULT_SEED_CONFIG)
        cfg_path = next((p for p in cfg_candidates if p.is_file()), cfg_candidates[-1])

    eff_overlay_upper = args.overlay_upper
    if args.overlay_dir is not None:
        if eff_overlay_upper is not None:
            print('native-pkg ERROR: cannot combine --overlay-dir with --overlay-upper', file=sys.stderr)
            return 2
        sources_path = args.overlay_dir.resolve() / 'tool-sources.json'
        if not sources_path.is_file():
            print(f'native-pkg ERROR: missing overlay state metadata: {sources_path}', file=sys.stderr)
            return 2
        try:
            meta = json.loads(sources_path.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            print(f'native-pkg ERROR: invalid overlay metadata {sources_path}: {exc}', file=sys.stderr)
            return 2
        mode = meta.get('mode')
        if mode == 'ro-overlay':
            cand_upper = args.overlay_dir.resolve() / 'upper'
            if not cand_upper.is_dir():
                print(f'native-pkg ERROR: missing overlay upper dir for ro-overlay mode: {cand_upper}', file=sys.stderr)
                return 2
            eff_overlay_upper = cand_upper
        elif mode == 'ro-bind':
            eff_overlay_upper = None
        else:
            print(f'native-pkg ERROR: unknown overlay mode {mode!r} in {sources_path}', file=sys.stderr)
            return 2

    try:
        env_specs: list[str] = []
        if args.env_list.strip():
            env_specs.extend(shlex.split(args.env_list))
        env_specs.extend(args.env)
        extra_env = dict(native_run.parse_env_spec(s) for s in env_specs)
        env_overrides = build_package_env_overrides(
            config_path=cfg_path,
            profile=args.profile,
            prefix_map_pkg=args.prefix_map_pkg,
            extra_cflags=args.extra_cflags,
            extra_cxxflags=args.extra_cxxflags,
            extra_cppflags=args.extra_cppflags,
            extra_ldflags=args.extra_ldflags,
            extra_env=extra_env,
        )
        extra_ro_binds = [native_run.parse_bind_spec(s) for s in args.extra_ro_bind]
        with tempfile.TemporaryDirectory(prefix='native-pkg-work.') as tmp:
            work_dir = Path(tmp)
            ro_binds, rw_binds, default_chdir = prepare_work_layout(
                work_dir=work_dir,
                src_dir=args.src_dir,
                build_dir=args.build_dir,
                destdir=args.destdir,
                ro_src=args.ro_src,
                extra_ro_binds=extra_ro_binds,
            )
            chdir_sandbox = args.chdir or default_chdir
            jobserver_fifo = parse_jobserver_fifo(args.jobserver_auth)
            run_cmd = build_native_run_cmd(
                repo=repo,
                stage=args.stage,
                work_dir=work_dir,
                ro_binds=ro_binds,
                rw_binds=rw_binds,
                chdir_sandbox=chdir_sandbox,
                profile=args.profile,
                command=cmd,
                seed_dir=args.seed_dir,
                root_dir=args.root_dir,
                root_manifest=args.root_manifest,
                config_path=cfg_path if args.config is not None else None,
                overlay_upper=eff_overlay_upper,
                prefix_map_pkg=args.prefix_map_pkg,
                env_overrides=env_overrides,
                nonblocking=args.nonblocking,
                uid=args.uid,
                gid=args.gid,
                jobserver_fifo=jobserver_fifo,
            )
            if args.dry_run:
                print('native-pkg dry-run:', ' '.join(shlex.quote(tok) for tok in run_cmd))
                return 0
            lock_path = checkout_lock.checkout_lock_path(repo)
            inherited_fd = checkout_lock.inherited_lock_matches(lock_path)
            pass_fds = (inherited_fd,) if inherited_fd is not None else ()
            res = subprocess.run(run_cmd, pass_fds=pass_fds)
            return res.returncode
    except ValueError as exc:
        print(f'native-pkg ERROR: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
