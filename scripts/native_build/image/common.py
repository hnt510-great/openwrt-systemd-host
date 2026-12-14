"""Image locations, host commands and transactional output replacement."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path

from native_build.hashing import sha256_file
from native_build.root.repository.producers import PRODUCERS_LEDGER_NAME


DEFAULT_REPO_DIR_REL = 'bin/systemd/packages/x86_64'
DEFAULT_IMAGES_DIR_REL = 'bin/systemd/targets/x86/64-glibc'
DEFAULT_WORK_DIR_REL = 'build_dir/native'
DEFAULT_KEYS_DIR_REL = 'build_dir/native-host/keys'
DEFAULT_IMAGE_FILENAME = 'openwrt-x86-64-generic-squashfs-combined-efi.img.gz'
DEFAULT_INSTALLER_FILENAME = 'openwrt-x86-64-generic-installer.iso'
REQUIRED_HOST_TOOLS = (
    'apk',
    'bash',
    'fakeroot',
    'mksquashfs4',
    'ptgen',
    'mkfs.fat',
    'mcopy',
    'mmd',
    'pigz',
    'grub-bios-setup',
    'tar',
    'gzip',
)


def run(cmd: list[str | Path], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        capture: bool = False) -> str:
    argv = [str(c) for c in cmd]
    if capture:
        res = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f'Command failed (exit {res.returncode}): {" ".join(argv)}\n'
                f'stdout:\n{res.stdout[-4000:]}\nstderr:\n{res.stderr[-4000:]}'
            )
        return res.stdout
    res = subprocess.run(argv, cwd=cwd, env=env)
    if res.returncode != 0:
        raise RuntimeError(f'Command failed (exit {res.returncode}): {" ".join(argv)}')
    return ''


def write_text_atomic(path: Path, content: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def commit_image_artifacts(
    image: Path, staged: Path, manifest: Path, content: dict,
    *, installer: tuple[Path, Path] | None = None,
) -> None:
    """Commit the images and their shared manifest, restoring prior files on failure."""
    outputs = [(image, staged, content['image_sha256'])]
    if installer is not None:
        outputs.append((*installer, content['installer_iso']['sha256']))
    paths = [*(path for path, _, _ in outputs), manifest]
    if len(set(paths)) != len(paths):
        raise ValueError('Image artifacts and manifest must have different output paths')
    for path, candidate, digest in outputs:
        if sha256_file(candidate) != digest:
            raise RuntimeError(f'Staged {path.name} SHA-256 does not match its manifest')
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as cleanup:
        manifest_tmp = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=manifest.parent, prefix='.native-image-manifest.'))) / manifest.name
        write_text_atomic(manifest_tmp, json.dumps(content, indent=2, sort_keys=True) + '\n')
        backups = {}
        for path in paths:
            if path.exists():
                backup_dir = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
                    dir=path.parent, prefix='.native-image-backup.')))
                backup = backup_dir / path.name
                os.link(path, backup)
                backups[path] = backup
        committed = []
        try:
            for path, candidate, _ in outputs:
                os.replace(candidate, path)
                committed.append(path)
            os.replace(manifest_tmp, manifest)
        except BaseException:
            for path in reversed(committed):
                if path in backups:
                    os.replace(backups[path], path)
                else:
                    path.unlink()
            raise


def make_public_keys_dir(public_key: Path, parent: Path) -> Path:
    keys_dir = parent / 'apk-public-keys'
    keys_dir.mkdir(parents=True, exist_ok=True)
    dst = keys_dir / public_key.name
    shutil.copyfile(public_key, dst)
    os.chmod(dst, 0o644)
    return keys_dir


def verify_host_tools(host_dir: Path) -> dict[str, str]:
    """Verify every required image assembly binary exists strictly under native-host."""
    host_bin = (host_dir / 'bin').resolve()
    missing: list[str] = []
    resolved: dict[str, str] = {}
    for tool in REQUIRED_HOST_TOOLS:
        p = host_bin / tool
        if not p.exists() or not os.access(p, os.X_OK):
            missing.append(f'native-host tool {tool}: {p}')
        else:
            resolved[tool] = str(p)
    if missing:
        raise FileNotFoundError(
            'Missing required native-host image tool(s) (run "make native-host"):\n  - '
            + '\n  - '.join(missing)
        )
    return resolved


def collect_missing_assets(
    *,
    config_path: Path,
    repo_dir: Path,
    work_dir: Path,
    kernel_manifest_path: Path,
    host_dir: Path,
    keys_dir: Path,
) -> list[str]:
    """Check all prebuilt assets required by standalone `make images` and report every missing item."""
    missing: list[str] = []
    if not config_path.is_file():
        missing.append(f'Kconfig file (.config): {config_path} (run "make defconfig" or "make menuconfig")')

    pub_key = keys_dir / 'public-key.pem'
    if not pub_key.is_file():
        missing.append(f'native-host signing public key: {pub_key} (run "make native-host")')

    host_bin = host_dir / 'bin'
    for tool in REQUIRED_HOST_TOOLS:
        tp = host_bin / tool
        if not tp.exists() or not os.access(tp, os.X_OK):
            missing.append(f'native-host binary {tool}: {tp} (run "make native-host")')

    if not kernel_manifest_path.is_file():
        missing.append(f'Track 1 kernel manifest: {kernel_manifest_path} (run "make kernel-tree" or "make -j16")')

    if not repo_dir.is_dir():
        missing.append(f'Unified signed APK repo directory: {repo_dir} (run "make -j16")')
    else:
        if not (repo_dir / 'packages.adb').is_file():
            missing.append(f'Unified signed repo index: {repo_dir / "packages.adb"} (run "make -j16")')
        if not (repo_dir / PRODUCERS_LEDGER_NAME).is_file():
            missing.append(f'Unified repo producer ledger: {repo_dir / PRODUCERS_LEDGER_NAME} (run "make -j16")')

    packageinfo_path = work_dir / 'tmp/.packageinfo'
    pkginfo_dir = work_dir / 'staging_dir/pkginfo'
    if not packageinfo_path.is_file():
        missing.append(f'Native package metadata (.packageinfo): {packageinfo_path} (run "make defconfig" or "make -j16")')
    if not pkginfo_dir.is_dir():
        missing.append(f'Native pkginfo directory: {pkginfo_dir} (run "make -j16")')

    return missing
