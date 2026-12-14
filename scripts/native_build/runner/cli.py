"""Run commands against audited native roots in bubblewrap."""

from __future__ import annotations

import argparse
import fcntl
import native_flags
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from native_build.bootstrap import gcc as host_gcc
from native_build.compat import checkout_lock, native_seed
from native_build.m2.toolchain import DEFAULT_OUTPUT_REL as M2_DEFAULT_OUTPUT_REL, M2_REPO_DIR_NAME, verify_m2_root
from native_build.paths import DEFAULT_UNIFIED_REPO_REL, SCRIPTS_DIR, find_host_apk, native_host_root
from native_build.runner.environment import build_sandbox_env, parse_env_spec, reject_unaudited_overrides
from native_build.runner.sandbox import (
    _validate_sandbox_work_path, build_bwrap_apk_overlay_cmd, build_bwrap_ro_cmd, parse_bind_spec,
)
from native_build.runner.stages import (
    M1_STAGES, SUPPORTED_STAGES,
    resolve_stage_root, verify_m3_bootstrap_root, verify_m3_root, verify_m3_wave1_root,
    verify_unified_native_root,
)


ALLOWED_INTERACTIVE_TERMS = {
    'dumb', 'linux', 'vt100', 'vt220',
    'xterm', 'xterm-color', 'xterm-256color',
    'screen', 'screen-256color', 'tmux', 'tmux-256color',
    'rxvt-unicode', 'rxvt-unicode-256color', 'alacritty', 'foot', 'kitty',
}


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        reject_unaudited_overrides(raw_argv)
    except ValueError as exc:
        print(f'native-run ERROR: {exc}', file=sys.stderr)
        return 2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=SCRIPTS_DIR.parent)
    parser.add_argument('--stage', choices=SUPPORTED_STAGES, default='native')
    parser.add_argument('--root-dir', type=Path, default=None)
    parser.add_argument('--root-manifest', type=Path, default=None)
    parser.add_argument('--seed-dir', type=Path, default=None)
    parser.add_argument('--config', type=Path, default=None)
    parser.add_argument('--work', type=Path, default=None)
    parser.add_argument('--chdir', default='/work')
    parser.add_argument('--profile', choices=native_flags.PROFILES, default='default')
    parser.add_argument('--prefix-map-pkg', default=None)
    parser.add_argument('--uid', type=int, default=None)
    parser.add_argument('--gid', type=int, default=None)
    parser.add_argument('--private-pid', action='store_true')
    parser.add_argument('--jobserver-fifo', type=Path, default=None)
    parser.add_argument('--ro-bind-src', action='append', default=[])
    parser.add_argument('--bind-rw', action='append', default=[])
    parser.add_argument('--env', action='append', default=[])
    parser.add_argument('--overlay-upper', type=Path, default=None)
    parser.add_argument('--overlay-work', type=Path, default=None)
    parser.add_argument('--overlay-pkg', action='append', default=[])
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--apk-overlay-install', action='store_true')
    parser.add_argument('--apk-upgrade', action='store_true')
    parser.add_argument('--apk-force-reinstall', action='store_true')
    parser.add_argument('--repo-dir', type=Path, default=None)
    parser.add_argument('--extra-repo-dir', type=Path, action='append', default=[])
    parser.add_argument('--apk-pkg', action='append', default=[])
    parser.add_argument('--nonblocking', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args(raw_argv)

    repo = args.repo.resolve()
    try:
        stage, seed_dir, seed_root = resolve_stage_root(
            repo, args.stage, args.seed_dir,
            root_dir=args.root_dir, root_manifest=args.root_manifest,
        )
        ro_binds = [parse_bind_spec(s) for s in args.ro_bind_src]
        rw_binds = [parse_bind_spec(s) for s in args.bind_rw]
        extra_env = dict(parse_env_spec(s) for s in args.env)
        chdir_norm = _validate_sandbox_work_path(args.chdir, allow_work_root=True)
        jobserver_fifo: Path | None = None
        if args.config is not None:
            cfg_cand = args.config.resolve()
            if not cfg_cand.is_file():
                raise ValueError(f'--config file does not exist: {cfg_cand}')
        if args.jobserver_fifo is not None:
            cand = args.jobserver_fifo.resolve()
            if not cand.exists() or not stat.S_ISFIFO(cand.stat().st_mode):
                raise ValueError(f'--jobserver-fifo is not a valid FIFO: {args.jobserver_fifo}')
            jobserver_fifo = cand
    except ValueError as exc:
        print(f'native-run ERROR: {exc}', file=sys.stderr)
        return 2

    cmd = args.command
    if cmd and cmd[0] == '--':
        cmd = cmd[1:]

    if args.dry_run:
        mode = 'apk-overlay-install' if args.apk_overlay_install else (
            'ro-overlay' if args.overlay_upper else 'ro-bind'
        )
        print(f'native-run dry-run ({mode}, stage={stage}): seed_dir={seed_dir}')
        return 0

    verify_root_payload = checkout_lock.inherited_lock_matches(checkout_lock.checkout_lock_path(repo)) is None
    try:
        lock_ctx = checkout_lock.acquire_checkout_lock(repo, nonblocking=args.nonblocking)
    except BaseException as exc:
        print(f'native-run ERROR: {exc}', file=sys.stderr)
        return 1

    os.umask(0o022)

    try:
        with lock_ctx:
            if stage == 'm1-host-tools':
                if not cmd or args.work is None or args.config is None:
                    raise ValueError('M1 host tools require a command, workspace and effective configuration')
                if args.apk_overlay_install or not args.overlay_upper or args.overlay_pkg:
                    raise ValueError('M1 host tools use the temporary sysroot for dependencies')
                sandbox_env = build_sandbox_env(args.config, args.profile, args.prefix_map_pkg, extra_env)
                return subprocess.run(host_gcc.package_sandbox(
                    seed_dir, args.work, sandbox_env, cmd, ro_binds=ro_binds,
                    rw_binds=rw_binds, chdir=chdir_norm, sysroot=args.overlay_upper,
                )).returncode
            if stage == 'native':
                errors = verify_unified_native_root(seed_root, seed_dir, repo=repo, check_tree_hash=verify_root_payload)
            elif stage in M1_STAGES:
                if args.config is None:
                    raise ValueError('M1 host-gcc requires the effective configuration')
                errors = native_seed.verify_host_gcc_seed(seed_dir, args.config,
                                                          check_payload=verify_root_payload,
                                                          formal_libc=stage == 'm2-base')
            elif stage == 'm2':
                errors = verify_m2_root(seed_dir, check_apk_verify=True, repo=repo)
            elif stage == 'm3-wave1':
                errors = verify_m3_wave1_root(seed_dir, repo=repo, check_tree_hash=False)
            elif stage == 'm3':
                errors = verify_m3_root(seed_dir, repo=repo, check_tree_hash=False)
            else:
                errors = verify_m3_bootstrap_root(seed_dir, repo=repo, check_tree_hash=False)
            if errors:
                print(
                    f'native-run ERROR: audited {stage} root verification failed:',
                    file=sys.stderr,
                )
                for err in errors:
                    print(f'  {err}', file=sys.stderr)
                return 1

            if args.apk_overlay_install:
                if not args.overlay_upper or not args.overlay_work or not args.apk_pkg:
                    print(
                        'native-run ERROR: --apk-overlay-install requires --overlay-upper, '
                        '--overlay-work, and at least one --apk-pkg',
                        file=sys.stderr,
                    )
                    return 2
                args.overlay_upper.mkdir(parents=True, exist_ok=True)
                args.overlay_work.mkdir(parents=True, exist_ok=True)
                host_apk = find_host_apk(repo, seed_dir if stage != 'native' else None)
                if stage == 'native':
                    apk_repo = (args.repo_dir or (repo / DEFAULT_UNIFIED_REPO_REL)).resolve()
                else:
                    default_repo_name = (
                        native_seed.REPO_DIR_NAME if stage == 'm1' else M2_REPO_DIR_NAME
                    )
                    apk_repo = (args.repo_dir or (seed_dir / default_repo_name)).resolve()
                with tempfile.TemporaryDirectory(prefix='native-ovl-mnt.') as mnt:
                    bwrap_cmd = build_bwrap_apk_overlay_cmd(
                        seed_root=seed_root,
                        overlay_upper=args.overlay_upper,
                        overlay_work=args.overlay_work,
                        target_mount=Path(mnt),
                        host_apk=host_apk,
                        repo_dir=apk_repo,
                        packages=args.apk_pkg,
                        extra_repo_dirs=args.extra_repo_dir,
                        apk_upgrade=args.apk_upgrade,
                        apk_force_reinstall=args.apk_force_reinstall,
                    )
                    res = subprocess.run(bwrap_cmd)
                    return res.returncode

            if not cmd:
                if stage == 'm2':
                    print(
                        'native-run ERROR: --stage m2 requires an explicit command '
                        '(m2-toolchain-root does not contain /usr/bin/bash)',
                        file=sys.stderr,
                    )
                    return 2
                cmd = ['/usr/bin/bash']

            if args.config is not None:
                cfg_path = args.config.resolve()
                if not cfg_path.is_file():
                    raise ValueError(f'--config file does not exist: {cfg_path}')
            else:
                cfg_candidates = []
                if stage == 'native':
                    cfg_candidates.append(repo / '.config')
                if args.seed_dir is not None:
                    cfg_candidates.append(args.seed_dir.resolve() / native_seed.TOPDIR_NAME / '.config')
                cfg_candidates.append(native_host_root(repo) / 'native-base.config')
                cfg_candidates.append(
                    repo / native_seed.DEFAULT_OUTPUT_REL / native_seed.TOPDIR_NAME / '.config'
                )
                cfg_candidates.append(repo / native_seed.DEFAULT_SEED_CONFIG)
                cfg_path = next((p for p in cfg_candidates if p.is_file()), cfg_candidates[-1])
            if args.interactive or (cmd == ['/usr/bin/bash'] and stage in ('native', 'm3')):
                extra_env.setdefault('PS1', f'[native-{stage} \\w]$ ')
                host_term = os.environ.get('TERM', '')
                if host_term in ALLOWED_INTERACTIVE_TERMS:
                    extra_env.setdefault('TERM', host_term)

            sandbox_env = build_sandbox_env(
                cfg_path,
                profile=args.profile,
                prefix_map_pkg=args.prefix_map_pkg,
                extra_env=extra_env,
            )
            eff_uid = args.uid if args.uid is not None else (
                1000 if stage in ('native', 'm3-wave1-bootstrap', 'm3-wave1', 'm3') else None
            )
            eff_gid = args.gid if args.gid is not None else (
                1000 if stage in ('native', 'm3-wave1-bootstrap', 'm3-wave1', 'm3') else None
            )

            tmp_overlay_ctx = None
            eff_overlay_upper = args.overlay_upper
            if args.overlay_pkg:
                if eff_overlay_upper is not None:
                    raise ValueError('Cannot combine --overlay-pkg with --overlay-upper')
                tmp_overlay_ctx = tempfile.TemporaryDirectory(prefix='native-shell-ovl.')
                ovl_base = Path(tmp_overlay_ctx.name)
                ovl_upper = ovl_base / 'upper'
                ovl_work = ovl_base / 'work'
                ovl_mnt = ovl_base / 'mnt'
                ovl_upper.mkdir()
                ovl_work.mkdir()
                ovl_mnt.mkdir()
                host_apk = find_host_apk(repo)
                repo_candidates: list[Path] = []
                cand_list = (
                    (args.repo_dir, repo / DEFAULT_UNIFIED_REPO_REL, *args.extra_repo_dir)
                    if stage == 'native'
                    else (
                        args.repo_dir,
                        seed_dir / M2_REPO_DIR_NAME,
                        seed_dir / 'm3-wave1-repo',
                        repo / M2_DEFAULT_OUTPUT_REL / M2_REPO_DIR_NAME,
                        *args.extra_repo_dir,
                    )
                )
                for cand in cand_list:
                    if cand is not None and (cand / 'packages.adb').is_file() and cand.resolve() not in repo_candidates:
                        repo_candidates.append(cand.resolve())
                if not repo_candidates:
                    tmp_overlay_ctx.cleanup()
                    raise ValueError('No packages.adb found for --overlay-pkg')
                ovl_cmd = build_bwrap_apk_overlay_cmd(
                    seed_root=seed_root,
                    overlay_upper=ovl_upper,
                    overlay_work=ovl_work,
                    target_mount=ovl_mnt,
                    host_apk=host_apk,
                    repo_dir=repo_candidates[0],
                    packages=args.overlay_pkg,
                    extra_repo_dirs=repo_candidates[1:],
                    apk_upgrade=True,
                    apk_force_reinstall=args.apk_force_reinstall,
                )
                repo_lock = repo_candidates[0] / '.repo-index.flock'
                with repo_lock.open('a') as rlf:
                    fcntl.flock(rlf, fcntl.LOCK_SH)
                    ovl_res = subprocess.run(ovl_cmd)
                if ovl_res.returncode != 0:
                    tmp_overlay_ctx.cleanup()
                    return ovl_res.returncode
                eff_overlay_upper = ovl_upper

            try:
                if args.work is not None:
                    args.work.mkdir(parents=True, exist_ok=True)
                    if jobserver_fifo is not None:
                        (args.work / '.jobserver-fifo').touch()
                    bwrap_cmd = build_bwrap_ro_cmd(
                        seed_root=seed_root,
                        work_dir=args.work,
                        sandbox_env=sandbox_env,
                        command=cmd,
                        overlay_upper=eff_overlay_upper,
                        ro_binds=ro_binds,
                        rw_binds=rw_binds,
                        chdir_sandbox=chdir_norm,
                        uid=eff_uid,
                        gid=eff_gid,
                        jobserver_fifo=jobserver_fifo, private_pid=args.private_pid,
                    )
                    res = subprocess.run(bwrap_cmd)
                    return res.returncode

                with tempfile.TemporaryDirectory(prefix='native-run-work.') as tmp_work:
                    tmp_work_path = Path(tmp_work)
                    if jobserver_fifo is not None:
                        (tmp_work_path / '.jobserver-fifo').touch()
                    bwrap_cmd = build_bwrap_ro_cmd(
                        seed_root=seed_root,
                        work_dir=tmp_work_path,
                        sandbox_env=sandbox_env,
                        command=cmd,
                        overlay_upper=eff_overlay_upper,
                        ro_binds=ro_binds,
                        rw_binds=rw_binds,
                        chdir_sandbox=chdir_norm,
                        uid=eff_uid,
                        gid=eff_gid,
                        jobserver_fifo=jobserver_fifo, private_pid=args.private_pid,
                    )
                    res = subprocess.run(bwrap_cmd)
                    return res.returncode
            finally:
                if tmp_overlay_ctx is not None:
                    tmp_overlay_ctx.cleanup()
    except BlockingIOError as exc:
        print(f'native-run ERROR: checkout lock busy: {exc}', file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f'native-run ERROR: {exc}', file=sys.stderr)
        return 1
    except (ValueError, RuntimeError) as exc:
        print(f'native-run ERROR: {exc}', file=sys.stderr)
        return 2
