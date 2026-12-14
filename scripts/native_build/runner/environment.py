"""Validate native overrides and derive the environment used inside the sandbox."""

from __future__ import annotations

import native_flags
import os
from pathlib import Path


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


def parse_env_spec(spec: str) -> tuple[str, str]:
    if '=' not in spec:
        raise ValueError(f'Env spec must be KEY=VALUE, got {spec!r}')
    key, val = spec.split('=', 1)
    if not key:
        raise ValueError(f'Empty env key in {spec!r}')
    return key, val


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
