#!/usr/bin/env python3
"""Kernel read-only bwrap runner for audited native bootstrap roots (M1/M2)."""

from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import posixpath
import stat
import subprocess
import sys
import tempfile


SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import native_flags  # noqa: E402


M2_DEFAULT_OUTPUT_REL = 'build_dir/native-m2'
M2_ROOT_NAME = 'm2-toolchain-root'
M2_MANIFEST_NAME = 'm2-manifest.json'
M2_REPO_DIR_NAME = 'repo'
M3_DEFAULT_OUTPUT_REL = 'build_dir/native-m3'
M3_BOOTSTRAP_ROOT_NAME = 'm3-wave1-bootstrap-root'
M3_WAVE1_ROOT_NAME = 'm3-wave1-root'
M3_ROOT_NAME = 'seed-root-m3'
NATIVE_ROOT_REL = 'build_dir/native-root'
NATIVE_ROOT_MANIFEST_REL = 'build_dir/native-root.manifest.json'
UNIFIED_REPO_REL = 'bin/systemd/packages/x86_64'
M1_STAGES = ('m1', 'm2-base')
SUPPORTED_STAGES = ('native', 'm1-host-tools', *M1_STAGES,
                    'm2', 'm3-wave1-bootstrap', 'm3-wave1', 'm3')
SANDBOX_JOBSERVER_FIFO = '/work/.jobserver-fifo'
ALLOWED_INTERACTIVE_TERMS = {
    'dumb', 'linux', 'vt100', 'vt220',
    'xterm', 'xterm-color', 'xterm-256color',
    'screen', 'screen-256color', 'tmux', 'tmux-256color',
    'rxvt-unicode', 'rxvt-unicode-256color', 'alacritty', 'foot', 'kitty',
}


def _load_module(name: str, filename: str):
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


checkout_lock = _load_module('checkout_lock', 'checkout-lock.py')
native_seed = _load_module('native_seed', 'native-seed.py')


def reject_unaudited_overrides(argv: list[str], env: dict[str, str] | None = None) -> None:
    """Explicitly reject NATIVE_ROOT env var and any unaudited --root CLI argument."""
    source = os.environ if env is None else env
    if 'NATIVE_ROOT' in source:
        raise ValueError('NATIVE_ROOT environment override is forbidden; use an audited seed-dir')
    for arg in argv:
        if arg == '--':
            break
        if arg == '--root' or arg.startswith('--root='):
            raise ValueError('Arbitrary --root override is forbidden; use an audited seed-dir')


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


def parse_env_spec(spec: str) -> tuple[str, str]:
    if '=' not in spec:
        raise ValueError(f'Env spec must be KEY=VALUE, got {spec!r}')
    key, val = spec.split('=', 1)
    if not key:
        raise ValueError(f'Empty env key in {spec!r}')
    return key, val


def verify_m2_root(
    m2_dir: Path,
    check_apk_verify: bool = True,
    repo: Path | None = None,
) -> list[str]:
    """Verify an audited M2 toolchain root (delegates to native-m2.py when present)."""
    native_m2_path = SCRIPTS_DIR / 'native-m2.py'
    if native_m2_path.is_file():
        native_m2 = _load_module('native_m2', 'native-m2.py')
        if hasattr(native_m2, 'verify_m2_root'):
            return native_m2.verify_m2_root(
                m2_dir,
                check_apk_verify=check_apk_verify,
                repo=repo,
            )

    errors: list[str] = []
    manifest_path = m2_dir / M2_MANIFEST_NAME
    root_dir = m2_dir / M2_ROOT_NAME
    repo_dir = m2_dir / M2_REPO_DIR_NAME
    if not manifest_path.is_file():
        return [f'Missing M2 manifest: {manifest_path}']
    if not root_dir.is_dir():
        return [f'Missing M2 root directory: {root_dir}']

    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return [f'Invalid M2 manifest {manifest_path}: {exc}']

    if manifest.get('stage') != 'm2':
        errors.append(f"M2 manifest stage={manifest.get('stage')!r}, expected 'm2'")

    expected_links = {
        'bin': 'usr/bin',
        'sbin': 'usr/sbin',
        'lib': 'usr/lib',
        'lib64': 'usr/lib',
        'usr/lib64': 'lib',
    }
    for rel, target in expected_links.items():
        p = root_dir / rel
        if not p.is_symlink():
            errors.append(f'Expected symlink {rel} -> {target}')
        elif os.readlink(p) != target:
            errors.append(f'Symlink {rel} points to {os.readlink(p)!r}, expected {target!r}')

    if (root_dir / 'usr/bin/bash').exists() or (root_dir / 'usr/bin/bash').is_symlink():
        errors.append('Unexpected /usr/bin/bash present in M2 toolchain root (M1 leak)')

    if (root_dir / 'usr/bin/apk').exists() or (root_dir / 'usr/bin/apk').is_symlink():
        errors.append('Forbidden /usr/bin/apk exists in m2-toolchain-root')

    etc_apk = root_dir / 'etc/apk'
    if not etc_apk.is_dir():
        errors.append('Missing /etc/apk directory in m2-toolchain-root')
    else:
        entries = sorted(p.name for p in etc_apk.iterdir())
        if entries != ['arch', 'keys', 'world']:
            errors.append(f'/etc/apk entries {entries} != [arch, keys, world]')

    priv_keys = native_seed._scan_for_private_keys(root_dir)
    if priv_keys:
        errors.append(f'Private key files found inside m2-toolchain-root: {priv_keys}')

    keys_dir = root_dir / 'etc/apk/keys'
    if not keys_dir.is_dir():
        errors.append('Missing /etc/apk/keys directory in m2-toolchain-root')
    else:
        key_entries = sorted(p.name for p in keys_dir.iterdir())
        if key_entries != ['public-key.pem']:
            errors.append(f'/etc/apk/keys entries {key_entries} != [public-key.pem]')

    pub_in_root = keys_dir / 'public-key.pem'
    if not pub_in_root.is_file():
        errors.append('Missing /etc/apk/keys/public-key.pem in m2-toolchain-root')
    elif native_seed.sha256_file(pub_in_root) != manifest.get('public_key_sha256'):
        errors.append('public-key.pem SHA-256 mismatch against M2 manifest')

    if not (root_dir / 'usr/lib/apk/db/installed').is_file():
        errors.append('Missing /usr/lib/apk/db/installed in m2-toolchain-root')

    index_path = repo_dir / 'packages.adb'
    if not index_path.is_file():
        errors.append(f'Missing M2 repo index: {index_path}')
    elif native_seed.sha256_file(index_path) != manifest.get('index_sha256'):
        errors.append('M2 packages.adb SHA-256 mismatch against manifest')

    manifest_apks = manifest.get('apks') or {}
    if not isinstance(manifest_apks, dict) or not manifest_apks:
        errors.append('M2 manifest has empty apks map')
    elif repo_dir.is_dir():
        actual_apks = sorted(p.name for p in repo_dir.glob('*.apk'))
        if actual_apks != sorted(manifest_apks.keys()):
            errors.append('M2 repo APK set does not match manifest')
        for apk_name, expected_hash in sorted(manifest_apks.items()):
            pkg = native_seed.apk_package_name(apk_name)
            if native_seed.is_forbidden_pkg(pkg):
                errors.append(f'Forbidden package in M2 repo: {apk_name}')
            apk_path = repo_dir / apk_name
            if not apk_path.is_file():
                errors.append(f'Missing APK in M2 repo: {apk_name}')
            elif native_seed.sha256_file(apk_path) != expected_hash:
                errors.append(f'M2 APK SHA-256 mismatch: {apk_name}')

    expected_sha = manifest.get('root_tree_sha256')
    if not expected_sha:
        errors.append('M2 manifest missing root_tree_sha256')
    else:
        actual_sha = native_seed.compute_tree_sha256(root_dir)
        if actual_sha != expected_sha:
            errors.append(
                f'M2 root tree hash mismatch: expected {expected_sha}, got {actual_sha}'
            )

    compare_evidence = manifest.get('compare_evidence')
    if not isinstance(compare_evidence, dict) or not (
        compare_evidence.get('passed') is True or compare_evidence.get('status') == 'pass'
    ):
        errors.append('M2 manifest missing passing compare_evidence')

    if check_apk_verify and not errors:
        base_repo = (repo or SCRIPTS_DIR.parent).resolve()
        host_apk_candidates = [
            base_repo / 'build_dir/native-host/staging_dir/host/bin/apk',
            m2_dir / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk',
            base_repo / native_seed.DEFAULT_OUTPUT_REL / native_seed.TOPDIR_NAME / 'staging_dir/host/bin/apk',
        ]
        host_apk = next((p for p in host_apk_candidates if p.is_file()), None)
        if host_apk is None:
            errors.append('Missing host apk binary for M2 signature verification')
        else:
            res = subprocess.run(
                [
                    str(host_apk), 'verify',
                    '--keys-dir', str(keys_dir),
                    str(index_path),
                    *[str(repo_dir / name) for name in sorted(manifest_apks.keys())],
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                detail = res.stderr.strip() or res.stdout.strip() or f'exit {res.returncode}'
                errors.append(f'M2 host apk verify failed: {detail}')

    return errors


def verify_m3_bootstrap_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    native_root = _load_module('native_root', 'native-root.py')
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return native_root.verify_bootstrap_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        check_tree_hash=check_tree_hash,
    )


def verify_m3_wave1_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    native_root = _load_module('native_root', 'native-root.py')
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return native_root.verify_wave1_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def verify_m3_root(
    m3_dir: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    native_root = _load_module('native_root', 'native-root.py')
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return native_root.verify_m3_root(
        m3_dir,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def verify_unified_native_root(
    root_dir: Path,
    manifest_path: Path,
    repo: Path | None = None,
    check_tree_hash: bool = False,
) -> list[str]:
    native_root = _load_module('native_root', 'native-root.py')
    base_repo = (repo or SCRIPTS_DIR.parent).resolve()
    m2_dir = Path(os.environ.get('NATIVE_M2_DIR') or base_repo / M2_DEFAULT_OUTPUT_REL)
    return native_root.verify_native_root(
        root_dir,
        manifest_path,
        m2_dir=m2_dir if m2_dir.is_dir() else None,
        repo=base_repo,
        check_tree_hash=check_tree_hash,
        check_apk_audit=False,
    )


def resolve_stage_root(
    repo: Path,
    stage: str,
    seed_dir: Path | None,
    root_dir: Path | None = None,
    root_manifest: Path | None = None,
) -> tuple[str, Path, Path]:
    if stage == 'native':
        rdir = (root_dir or (repo / NATIVE_ROOT_REL)).resolve()
        rman = (root_manifest or (repo / NATIVE_ROOT_MANIFEST_REL)).resolve()
        return stage, rman, rdir
    if stage == 'm1-host-tools':
        if seed_dir is None:
            raise ValueError('M1 host tools require an explicit --seed-dir')
        base = seed_dir.resolve()
        return stage, base, base / 'sysroot'
    if stage in M1_STAGES:
        base = (seed_dir or (repo / native_seed.DEFAULT_OUTPUT_REL)).resolve()
        root_name = 'm2-tools-root' if stage == 'm2-base' else native_seed.SEED_ROOT_NAME
        return stage, base, base / root_name
    if stage == 'm2':
        base = (seed_dir or (repo / M2_DEFAULT_OUTPUT_REL)).resolve()
        return stage, base, base / M2_ROOT_NAME
    if stage == 'm3-wave1-bootstrap':
        base = (seed_dir or (repo / M3_DEFAULT_OUTPUT_REL)).resolve()
        return stage, base, base / M3_BOOTSTRAP_ROOT_NAME
    if stage == 'm3-wave1':
        base = (seed_dir or (repo / M3_DEFAULT_OUTPUT_REL)).resolve()
        return stage, base, base / M3_WAVE1_ROOT_NAME
    if stage == 'm3':
        base = (seed_dir or (repo / M3_DEFAULT_OUTPUT_REL)).resolve()
        return stage, base, base / M3_ROOT_NAME
    raise ValueError(f'Unsupported stage {stage!r}; expected one of {SUPPORTED_STAGES}')


def build_sandbox_env(
    config_path: Path,
    profile: str = 'default',
    prefix_map_pkg: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    env = {
        'PATH': '/usr/bin:/usr/sbin',
        'HOME': '/work',
        'LANG': 'C',
        'LC_ALL': 'C',
        'TZ': 'UTC',
        'TERM': 'dumb',
    }
    env.update(
        native_flags.derive_native_env(
            config_path,
            profile=profile,
            prefix_map_pkg=prefix_map_pkg,
        )
    )
    if extra_env:
        env.update(extra_env)
    errors = native_flags.validate_native_env(env, profile=profile)
    if errors:
        raise ValueError('Sandbox env failed validation: ' + '; '.join(errors))
    return env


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
                host_gcc = _load_module('native_host_gcc', 'native-host-gcc.py')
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
                native_root = _load_module('native_root', 'native-root.py')
                host_apk = native_root.find_host_apk(repo, seed_dir if stage != 'native' else None)
                if stage == 'native':
                    apk_repo = (args.repo_dir or (repo / UNIFIED_REPO_REL)).resolve()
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
                native_root = _load_module('native_root', 'native-root.py')
                cfg_candidates.append(native_root.native_host_root(repo) / 'native-base.config')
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
                native_root = _load_module('native_root', 'native-root.py')
                host_apk = native_root.find_host_apk(repo)
                repo_candidates: list[Path] = []
                cand_list = (
                    (args.repo_dir, repo / UNIFIED_REPO_REL, *args.extra_repo_dir)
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


if __name__ == '__main__':
    sys.exit(main())
