"""Adapters for legacy CLI scripts pending conversion to normal imports."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType


def load_script(name: str) -> ModuleType:
    """Share the module keys used by the unconverted native entry points."""
    key = name.replace('-', '_')
    if key in sys.modules:
        return sys.modules[key]
    path = Path(__file__).resolve().parents[1] / f'{name}.py'
    spec = importlib.util.spec_from_file_location(key, path)
    if spec is None or spec.loader is None:
        raise ImportError(f'Cannot load {path}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[key]
        raise
    return module


native_seed = load_script('native-seed')
checkout_lock = load_script('checkout-lock')
scan_for_private_keys = native_seed._scan_for_private_keys
clean_make_env = native_seed._clean_make_env


def run_m2_logged(cmd, cwd, log_path, repo, env=None):
    load_script('native-m2')._run_logged(cmd, cwd, log_path, repo, env)


def extract_m2_apks(repo, seed_dir, apk_paths, upper, log_path, *, overwrite=False):
    load_script('native-m2')._extract_apks_into_upper(
        repo, seed_dir, apk_paths, upper, log_path, overwrite=overwrite,
    )


def m2_make_env():
    return load_script('native-m2')._make_env()
