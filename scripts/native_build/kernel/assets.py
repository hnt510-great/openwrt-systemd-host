"""Install immutable batches and recover interrupted repository updates."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from native_build.apk import adbdump_json
from native_build.hashing import sha256_file
from native_build.filesystem import write_text_atomic
from native_build.kernel import amd64
from native_build.kernel.support import copy_grub
from native_build.kernel.verification import (
    AMD64_PATHS, ASSET_PATHS, MANIFEST_NAME, REQUIRED_GRUB_IMAGE_FILES, asset_id, require_btf, verify_assets,
)
from native_build.root.repository.imports import import_track_apks


def sync_track1_to_unified_repo(
    repo: Path,
    manifest: dict,
    unified_repo_dir: Path,
    sign_key: Path,
    pub_key: Path,
) -> None:
    """Import verified Track 1 APKs into the unified signed repo under track='kernel'."""
    pkg_dir = Path(manifest['packages_dir']).resolve()
    packages = manifest.get('packages') or {}
    specs: list[tuple[str, Path, str]] = []
    support = manifest.get('support_packages', {})
    for name, entry in sorted({**packages, **support}.items()):
        apk_path = (pkg_dir / 'support' if name in support else pkg_dir) / entry['filename']
        src_id = f"kernel:{entry.get('source_path', 'kernel/linux')}"
        if entry.get('variant'):
            src_id += f":{entry['variant']}"
        specs.append((name, apk_path, src_id))
    import_track_apks(
        repo=repo,
        repo_dir=unified_repo_dir,
        lock_file=unified_repo_dir / '.repo-index.flock',
        track='kernel',
        entries=specs,
        sign_key=sign_key,
        pub_key=pub_key,
        prune_missing_for_track=True,
    )


def recover_assets(repo, path, priv, pub, apk, target):
    pending = path.with_name(path.name + '.pending')
    if not pending.exists():
        return
    record = json.loads(pending.read_text())
    if not target or record['repo'] != str(target.resolve()):
        raise RuntimeError(f'Resume kernel transaction with --sync-repo {record["repo"]}')
    # A previous manifest remains authoritative until the atomic switch.
    # On first import only, finish installing the verified new batch.
    current = path if path.is_file() else pending.with_suffix('.candidate')
    verified = verify_assets(repo, current, pub, apk, recovering=True)
    sync_track1_to_unified_repo(repo, verified, target, priv, pub)
    if current != path:
        os.replace(current, path)
    pending.unlink()


def install_assets(repo, path, source, priv, pub, apk, target, recheck=None):
    linux = Path(source['bzimage_path']).parents[3]
    files = {'linux.config': linux / '.config', 'kernel.release': linux / 'include/config/kernel.release'}
    if 'CONFIG_DEBUG_INFO_BTF=y' in files['linux.config'].read_text().splitlines():
        files['vmlinux'] = linux / 'vmlinux'
    data = dict(source, schema_version=2, files={k: sha256_file(v) for k, v in files.items()}, **ASSET_PATHS)
    data.pop('host_bin_dir', None)
    if 'kernel_inputs_version' in data:
        data.pop('created_at', None)
    data['asset_dir'] = 'assets/' + asset_id(data)
    final = path.parent / data['asset_dir']
    if final.parent.resolve() != final.parent:
        raise ValueError('Unsafe asset destination')
    final.parent.mkdir(parents=True, exist_ok=True)
    if not final.exists():
        files.update({'phase.config': Path(source['config_path']), 'bzImage': Path(source['bzimage_path'])})
        for name in REQUIRED_GRUB_IMAGE_FILES:
            files['grub/' + name] = Path(source['grub_image_dir']) / name
        for name in ['packages.adb', *(p['filename'] for p in source['packages'].values())]:
            if Path(name).name != name:
                raise ValueError('Unsafe APK filename')
            files['packages/' + name] = Path(source['packages_dir']) / name
        with tempfile.TemporaryDirectory(dir=final.parent) as td:
            candidate = Path(td) / 'batch'
            for name, src in files.items():
                dst = candidate / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(['cp', '--reflink=auto', '--', src, dst], check=True)
                if sha256_file(dst) != sha256_file(src):
                    raise RuntimeError(f'Copy mismatch: {name}')
            candidate.rename(final)
    return commit_assets(repo, path, data, priv, pub, apk, target, recheck)


def commit_assets(repo, path, data, priv, pub, apk, target, recheck):
    encoded = json.dumps(data, sort_keys=True, indent=2) + '\n'
    candidate = path.with_name(path.name + '.candidate')
    write_text_atomic(candidate, encoded)
    verified = verify_assets(repo, candidate, pub, apk)
    if recheck:
        recheck()
    if candidate.read_text() != encoded:
        raise RuntimeError('Kernel candidate changed during verification')
    pending = path.with_name(path.name + '.pending')
    if target:
        write_text_atomic(pending, json.dumps({'repo': str(target.resolve())}))
        try:
            sync_track1_to_unified_repo(repo, verified, target, priv, pub)
        except BaseException:
            if path.is_file():
                recover_assets(repo, path, priv, pub, apk, target)
            raise
    if path.exists() and path.read_text() == encoded:
        candidate.unlink()
    else:
        os.replace(candidate, path)
    pending.unlink(missing_ok=True)
    return verified


def install_amd64(repo, path, phase, linux, args, state, selected, fields, tools, prior, target, recheck):
    """Commit a signed seven-package group and the profile's separate boot assets."""
    host = args.host
    apk, keys = host / 'staging_dir/host/bin/apk', host / 'keys'
    grub = phase / 'staging_dir/target-x86_64/image/grub2'
    media = {'grub_image_dir': grub, 'grub_image_sha256': {
        name: sha256_file(grub / name) for name in REQUIRED_GRUB_IMAGE_FILES}}
    assets = path.parent / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    if assets.resolve() != assets:
        raise ValueError('Unsafe amd64 asset destination')
    with tempfile.TemporaryDirectory(dir=assets) as td:
        if prior:
            # A new firmware selection must not repackage immutable Linux APKs.
            data = {**prior, **AMD64_PATHS}
            if data.get('asset_dir') != 'assets/' + asset_id(data):
                raise RuntimeError('Missing or inconsistent original amd64 assets')
            group = Path(td) / data['kernel_release']
            group.mkdir()
            for name in ('bzImage', 'linux.config', 'packages.adb',
                         *(entry['filename'] for entry in data['packages'].values())):
                shutil.copyfile(Path(prior['packages_dir']) / name, group / name)
            copy_grub(media, group)
            data['grub_image_sha256'] = media['grub_image_sha256']
        else:
            args.linux, = linux.glob('linux-[0-9]*')
            group = amd64.build(args, Path(td), state, media)
            data = json.loads((group / MANIFEST_NAME).read_text())
            if 'CONFIG_DEBUG_INFO_BTF=y' in (group / 'linux.config').read_text().splitlines():
                require_btf(args.linux / 'vmlinux')
        support = group / 'support'
        support.mkdir()
        packages = {}
        for source in (phase / 'bin/systemd/targets/x86/64/packages', phase / 'bin/systemd/packages/x86_64/base'):
            for package in sorted(source.glob('*.apk')):
                info = adbdump_json(apk, package)['info']
                name = info['name']
                if name not in selected or name in packages:
                    raise RuntimeError(f'Unexpected or duplicate amd64 support APK: {package}')
                shutil.copyfile(package, support / package.name)
                packages[name] = dict(selected[name], filename=package.name, sha256=sha256_file(package),
                                      arch=info['arch'], version=info['version'])
        if packages.keys() != selected.keys():
            raise RuntimeError(f'Missing amd64 support APKs: {sorted(selected.keys() - packages.keys())}')
        # A support refresh did not rebuild Linux. Keep its original signed
        # compiler closure even when an equivalent APK has been republished.
        if prior:
            tools = dict(tools, packages=prior['kbuild_tools']['packages'])
        data.update(fields, kbuild_tools=tools, support_packages=packages)
        data['asset_dir'] = 'assets/' + asset_id(data)
        final = path.parent / data['asset_dir']
        (group / MANIFEST_NAME).unlink(missing_ok=True)
        if not final.exists():
            group.rename(final)
    return commit_assets(repo, path, data, keys / 'private-key.pem', keys / 'public-key.pem', apk, target, recheck)
