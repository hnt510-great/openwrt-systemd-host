"""Assemble and check x86/64 EFI disks and installer ISO media."""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import shutil
import sys
import tempfile
from apk_world import finalize_world
from contextlib import ExitStack
from pathlib import Path

from native_build.hashing import sha256_file
from native_build.image.common import (
    DEFAULT_IMAGE_FILENAME, DEFAULT_INSTALLER_FILENAME, collect_missing_assets,
    commit_image_artifacts, make_public_keys_dir, run, verify_host_tools,
)
from native_build.image.disk import build_disk, prepare_esp
from native_build.image.installer import build_iso, selected_firmware
from native_build.image.repository import VALID_TRACKS, load_and_verify_unified_repo
from native_build.image.rootfs import check_amd64_modules, prepare_rootfs
from native_build.image.selection import (
    parse_installed_db, parse_kconfig, resolve_configured_package_names, resolve_install_requests,
)
from native_build.kernel.decision import manifest_series
from native_build.kernel.verification import load_and_verify_kernel_manifest, validate_amd64_packages
from native_build.root.toolchain_packages import verified_install_sources


def read_source_date_epoch(repo_root: Path, override: int | None) -> int:
    if override is not None:
        return override
    out = run([repo_root / 'scripts/get_source_date_epoch.sh'], cwd=repo_root, capture=True).strip()
    return int(out)


def build_image(
    *,
    repo_root: Path,
    config_path: Path,
    repo_dir: Path,
    work_dir: Path,
    kernel_manifest_path: Path,
    host_dir: Path,
    keys_dir: Path,
    output_dir: Path,
    output_path: Path | None = None,
    epoch_override: int | None = None,
    manifest_output: Path | None = None,
    m2_manifest: Path | None = None,
    root_manifest: Path | None = None,
) -> dict:
    repo_root = repo_root.resolve()
    config_path = config_path.resolve()
    repo_dir = repo_dir.resolve()
    work_dir = work_dir.resolve()
    kernel_manifest_path = kernel_manifest_path.resolve()
    host_dir = host_dir.resolve()
    keys_dir = keys_dir.resolve()
    output_dir = output_dir.resolve()

    missing = collect_missing_assets(
        config_path=config_path,
        repo_dir=repo_dir,
        work_dir=work_dir,
        kernel_manifest_path=kernel_manifest_path,
        host_dir=host_dir,
        keys_dir=keys_dir,
    )
    if missing:
        raise FileNotFoundError(
            'Missing required image assembly asset(s):\n  - ' + '\n  - '.join(missing)
        )

    host_tools = verify_host_tools(host_dir)
    native_host_bin = (host_dir / 'bin').resolve()
    host_apk = Path(host_tools['apk'])
    fakeroot_bin = Path(host_tools['fakeroot'])
    public_key = (keys_dir / 'public-key.pem').resolve()
    pub_sha = sha256_file(public_key)
    packageinfo_path = work_dir / 'tmp/.packageinfo'
    pkginfo_dir = work_dir / 'staging_dir/pkginfo'

    toolchain = build_root = None
    if m2_manifest is not None and root_manifest is not None:
        toolchain = json.loads(m2_manifest.read_text())
        build_root = json.loads(root_manifest.read_text())
        if (toolchain['generation_id'] != build_root['m2_generation_id']
            or toolchain['root_tree_sha256'] != build_root['m2_root_tree_sha256']):
            raise RuntimeError('Image build root does not match selected M2')
        if toolchain['public_key_sha256'] != pub_sha or build_root['public_key_sha256'] != pub_sha:
            raise RuntimeError('Image build root and M2 must use the image signing identity')

    config = parse_kconfig(config_path)
    config_sha = sha256_file(config_path)
    if config.get('CONFIG_SIGNED_PACKAGES') != 'y':
        raise RuntimeError('CONFIG_SIGNED_PACKAGES=y is required for native image assembly')
    if config.get('CONFIG_USE_APK') != 'y':
        raise RuntimeError('CONFIG_USE_APK=y is required for native image assembly')

    arch = config.get('CONFIG_TARGET_ARCH_PACKAGES', 'x86_64')
    systemd_enabled = config.get('CONFIG_OPENWRT_SYSTEMD') == 'y'
    kernel_upgrade_enabled = config.get('CONFIG_OPENWRT_KERNEL_UPGRADE') == 'y'
    installer_enabled = config.get('CONFIG_INSTALLER_ISO_IMAGES') == 'y'
    tools_path = f'{native_host_bin}:/usr/bin:/bin'
    version = config.get('CONFIG_VERSION_NUMBER') or 'SNAPSHOT'
    if installer_enabled:
        if arch != 'x86_64' or not systemd_enabled or not kernel_upgrade_enabled:
            raise RuntimeError('Installer ISO requires x86_64, systemd and the kernel bundle')
        sign_key = keys_dir / 'private-key.pem'
        if not sign_key.is_file():
            raise FileNotFoundError(f'Missing native-host installer index signing key: {sign_key}')
        xorriso = shutil.which('xorriso', path=tools_path)
        if xorriso is None:
            raise FileNotFoundError('xorriso is required for CONFIG_INSTALLER_ISO_IMAGES=y')
        host_tools['xorriso'] = xorriso
    kernel_sha = sha256_file(kernel_manifest_path)
    km = load_and_verify_kernel_manifest(kernel_manifest_path, public_key, installer_enabled=installer_enabled, host_apk=host_apk)
    if kernel_upgrade_enabled and config.get('CONFIG_OPENWRT_KERNEL_SEQUENCE') != str(km['sequence']):
        raise RuntimeError('Image configuration and Track 1 kernel sequence differ (run "make kernel-tree")')
    kernel_release = km['kernel_release']
    modern = km.get('schema_version') == 3
    if modern != (config.get('CONFIG_NATIVE_AMD64_KERNEL') == 'y'):
        raise RuntimeError('Image configuration and verified kernel layout differ')
    if modern:
        major, minor = manifest_series(km)
        if config.get(f'CONFIG_LINUX_{major}_{minor}') != 'y':
            raise RuntimeError('Image configuration and verified kernel series differ')
    tracker = 'linux-image-amd64' if modern else 'linux-image-openwrt'
    metadata_dir = 'usr/lib/linux' if modern else 'usr/lib/openwrt-kernel'
    expected_kernel_ver = km['packages'][tracker]['version'] if modern else km['kernel_version']
    source_date_epoch = read_source_date_epoch(repo_root, epoch_override)

    if output_path is None:
        output_path = output_dir / DEFAULT_IMAGE_FILENAME
    else:
        output_path = output_path.resolve()
    installer_path = output_path.parent / DEFAULT_INSTALLER_FILENAME
    if installer_enabled and output_path == installer_path:
        raise ValueError('The disk image output cannot use the installer ISO filename')

    lock_file = repo_dir / '.repo-index.flock'
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    scratch_parent = work_dir if work_dir.is_dir() else output_path.parent
    scratch_parent.mkdir(parents=True, exist_ok=True)

    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=scratch_parent, prefix='.native-image-work.')))
        pub_keys_dir = make_public_keys_dir(public_key, work)
        rootfs = work / 'rootfs'
        (rootfs / 'tmp').mkdir(parents=True)

        # Capture both the disk image and installer package sets from a single signed index.
        with lock_file.open('a') as lf:
            fcntl.flock(lf, fcntl.LOCK_SH)
            repo_manifest = load_and_verify_unified_repo(
                host_apk=host_apk,
                pub_keys_dir=pub_keys_dir,
                repo_dir=repo_dir,
                kernel_manifest=km,
            )
            if build_root is not None:
                uapi = build_root['installed_apks']['linux-uapi-headers']
                if not any(entry['name'] == 'linux-uapi-headers'
                           and entry['filename'] == uapi['filename']
                           and entry['sha256'] == uapi['sha256']
                           for entry in repo_manifest['packages']):
                    raise RuntimeError('Image repository UAPI does not match the native build root')
            toolchain_sources = verified_install_sources(
                repo_root, work_dir, toolchain,
                (entry for entry in repo_manifest['packages']
                 if config.get('CONFIG_PACKAGE_' + entry['name']) in ('y', 'm')),
            )
            install_specs, pins = resolve_install_requests(
                config=config,
                packageinfo_path=packageinfo_path,
                pkginfo_dir=pkginfo_dir,
                repo_manifest=repo_manifest,
                kernel_manifest=km,
                toolchain_sources=toolchain_sources,
                repo_root=repo_root,
            )

            add_cmd = [
                fakeroot_bin,
                host_apk,
                '--root', rootfs,
                '--keys-dir', pub_keys_dir,
                '--no-logfile',
                '--preserve-env',
                'add',
                '--no-cache',
                '--initdb',
                '--no-scripts',
                '--no-network',
                '--arch', arch,
                '--repositories-file', '/dev/null',
                '--repository', f"file://{(repo_dir / 'packages.adb')}",
                *install_specs,
            ]
            run(
                add_cmd,
                env=dict(os.environ, IPKG_INSTROOT=str(rootfs), STAGING_DIR_HOST=str(host_dir)),
                capture=True,
            )
            if installer_enabled:
                additional_names = set(resolve_configured_package_names(
                    config=config, packageinfo_path=packageinfo_path, pkginfo_dir=pkginfo_dir,
                    repo_manifest=repo_manifest, selection='m', repo_root=repo_root,
                    toolchain_sources=toolchain_sources,
                ))
                additional_apks = [
                    f"{entry['name']}={entry['version']}" for entry in repo_manifest['packages']
                    if entry['name'] in additional_names
                ]
                installer_root = work / 'installer-rootfs'
                components_dir = work / 'installer-components'
                install_list = work / 'installer-install-list'
                install_list.write_text('\n'.join(install_specs) + '\n', encoding='utf-8')
                run([
                    sys.executable, repo_root / 'scripts/build-installer-components.py',
                    '--config', repo_root / 'configs/installer-components.json',
                    '--apk', host_apk, '--fakeroot', fakeroot_bin,
                    '--package-dir', repo_dir, '--keys-dir', pub_keys_dir,
                    '--public-key', public_key, '--sign-key', sign_key,
                    '--arch', arch, '--version', version,
                    '--kernel-release', kernel_release, '--kernel-version', expected_kernel_ver,
                    '--base-files-version', pins['base-files'], '--libc-version', pins['libc'],
                    '--package-install-list', install_list, '--image-root', rootfs,
                    '--base-root-out', installer_root,
                    '--components-out', components_dir,
                    *(['--base-firmware', *selected_firmware(repo_manifest, install_specs)] if modern else []),
                    '--additional-apks', *additional_apks,
                ], env=dict(os.environ, PATH=tools_path, STAGING_DIR_HOST=str(host_dir)), capture=True)

        # Audit the installed payload before post-install scripts apply
        # alternatives and other intentional changes to package-owned paths.
        audit_output = run([
            fakeroot_bin, host_apk, '--root', rootfs, '--no-network', '--no-logfile',
            '--repositories-file', '/dev/null', 'audit', '--system',
        ], capture=True)
        if audit_output.strip():
            raise RuntimeError(f'Installed root failed apk audit --system:\n{audit_output}')

        repo_lookup = {
            (p['name'], p['version']): p
            for p in repo_manifest['packages']
        }

        installed = parse_installed_db(rootfs)
        expected_kpkg = f'linux-image-{kernel_release}'
        if kernel_upgrade_enabled and expected_kpkg not in installed:
            raise RuntimeError(
                f'Installed rootfs missing expected kernel image package {expected_kpkg}'
            )

        installed_vmlinuz = rootfs / metadata_dir / kernel_release / 'vmlinuz'
        if not modern and not installed_vmlinuz.is_file():
            installed_vmlinuz = rootfs / 'lib/openwrt-kernel' / kernel_release / 'vmlinuz'
        if not installed_vmlinuz.is_file():
            raise RuntimeError(f'Installed rootfs missing vmlinuz for {kernel_release}')
        rootfs_vmlinuz_sha = sha256_file(installed_vmlinuz)
        if rootfs_vmlinuz_sha != km['bzimage_sha256']:
            raise RuntimeError(
                f'Installed {installed_vmlinuz} SHA-256 does not match Track 1 bzImage {km["bzimage_sha256"]}'
            )

        if modern:
            validate_amd64_packages(km, installed, installed)
        elif installed.get('kernel', {}).get('version') != expected_kernel_ver:
            raise RuntimeError(
                f"Installed kernel version {installed.get('kernel', {}).get('version')} != {expected_kernel_ver}"
            )
        if kernel_upgrade_enabled:
            kmeta_deps = installed.get(tracker, {}).get('depends', [])
            if not any(d == expected_kpkg or d.startswith(expected_kpkg + '=') for d in kmeta_deps):
                raise RuntimeError(
                    f'{tracker} does not depend on {expected_kpkg}: {kmeta_deps}'
                )
        for pkg_name, pkg_info in sorted(installed.items()):
            meta = repo_lookup.get((pkg_name, pkg_info['version']))
            if meta is None:
                raise RuntimeError(f'Installed package not found in unified repo: {pkg_name}={pkg_info["version"]}')
            if pkg_name.startswith('kmod-'):
                if meta['track'] != 'kernel' or pkg_name not in km['kmods']:
                    raise RuntimeError(
                        f'Installed kmod {pkg_name} does not belong to Track 1 kernel generation {kernel_release}'
                    )
                kdeps = pkg_info.get('depends', [])
                if (
                    f'kernel={expected_kernel_ver}' not in kdeps
                    and not any(d.startswith('linux-image-openwrt') for d in kdeps)
                ):
                    raise RuntimeError(
                        f'Installed kmod {pkg_name} lacks kernel/linux-image-openwrt dependency: {kdeps}'
                    )

        rootfs_keys = rootfs / 'etc/apk/keys'
        if not rootfs_keys.is_dir() or not any(
            p.is_file() and p.suffix == '.pem' and sha256_file(p) == pub_sha
            for p in rootfs_keys.iterdir()
        ):
            raise RuntimeError(f'Installed rootfs {rootfs_keys} missing build public key {public_key.name}')

        trackers = {tracker} if kernel_upgrade_enabled else set()
        if modern and kernel_upgrade_enabled:
            trackers.add('linux-headers-amd64')
        finalize_world(rootfs, trackers)

        run_dir = rootfs / 'run'
        if run_dir.is_dir():
            for child in list(run_dir.iterdir()):
                if child.name == '.keep':
                    continue
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()

        # Move boot payloads from installed APKs to the ESP before prepare_rootfs
        # strips /boot from the squashfs. The installer uses the same ESP tree.
        boot = prepare_esp(repo_root, work, config, km, source_date_epoch,
                           rootfs=rootfs, installed=installed)
        prepare_rootfs(
            repo_root=repo_root,
            rootfs=rootfs,
            native_host_bin=native_host_bin,
            source_date_epoch=source_date_epoch,
            systemd_enabled=systemd_enabled,
        )

        if km.get('schema_version') == 3:
            check_amd64_modules(rootfs)
        # Build LZ4 SquashFS strictly via native-host mksquashfs4.
        sqfs_path = work / 'rootfs.squashfs'
        sqfs_block = config.get('CONFIG_TARGET_SQUASHFS_BLOCK_SIZE', '256')
        sqfs_breaders = config.get('CONFIG_TARGET_SQUASHFS_BLOCK_READERS', '4')
        sqfs_sreaders = config.get('CONFIG_TARGET_SQUASHFS_SMALL_READERS', '4')
        sqfs_options = [
            '-nopad',
            '-noappend',
            '-root-owned',
            '-comp', 'lz4',
            '-b', f'{sqfs_block}k',
            '-p', '/dev d 755 0 0',
            '-p', '/dev/console c 600 0 0 5 1',
            '-xattrs' if config.get('CONFIG_SELINUX') == 'y' else '-no-xattrs',
            '-block-readers', sqfs_breaders,
            '-small-readers', sqfs_sreaders,
        ]
        run([host_tools['mksquashfs4'], rootfs, sqfs_path, *sqfs_options], capture=True)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        staged_dir = Path(cleanup.enter_context(tempfile.TemporaryDirectory(
            dir=output_path.parent, prefix='.native-image-staging.')))
        if installer_enabled:
            staged_iso = staged_dir / installer_path.name
            installer_catalog = build_iso(
                repo_root=repo_root, work=work, config=config, host_tools=host_tools,
                native_host_bin=native_host_bin, tools_path=tools_path, source_date_epoch=source_date_epoch,
                km=km, installer_root=installer_root, components_dir=components_dir,
                sqfs_options=sqfs_options, esp=boot, staged_iso=staged_iso)
        tmp_out = staged_dir / output_path.name
        raw_sha, layout = build_disk(
            repo_root=repo_root, work=work, config=config, host_tools=host_tools,
            tools_path=tools_path, source_date_epoch=source_date_epoch, boot=boot,
            sqfs_path=sqfs_path, tmp_out=tmp_out)

        installed_records = []
        for pkg_name in sorted(installed):
            ver = installed[pkg_name]['version']
            meta = repo_lookup[(pkg_name, ver)]
            installed_records.append({
                'name': pkg_name,
                'version': ver,
                'arch': meta['arch'],
                'filename': meta['filename'],
                'sha256': meta['sha256'],
                'track': meta['track'],
                'source': meta['source'],
            })

        if manifest_output is None:
            stem = output_path.name
            for suffix in ('.img.gz', '.img'):
                if stem.endswith(suffix):
                    stem = stem[:-len(suffix)]
                    break
            manifest_output = output_path.parent / f'{stem}.manifest.json'
        else:
            manifest_output = manifest_output.resolve()

        manifest = {
            'schema_version': 2,
            'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'config_path': str(config_path),
            'config_sha256': config_sha,
            'source_date_epoch': source_date_epoch,
            'image_path': str(output_path),
            'image_sha256': sha256_file(tmp_out),
            'raw_image_sha256': raw_sha,
            'repo_dir': str(repo_dir),
            'repo_index_sha256': repo_manifest['index_sha256'],
            'host_bin_dir': str(native_host_bin),
            'host_tools': host_tools,
            'public_key_sha256': pub_sha,
            'kernel_manifest_path': str(kernel_manifest_path),
            'kernel_manifest_sha256': kernel_sha,
            'kernel_release': kernel_release,
            'kernel_version': expected_kernel_ver,
            'kernel_sequence': km.get('sequence'),
            'vermagic': km.get('vermagic'),
            'bzimage_sha256': km['bzimage_sha256'],
            'esp_vmlinuz_sha256': sha256_file(boot.directory / 'boot/vmlinuz'),
            'rootfs_vmlinuz_sha256': rootfs_vmlinuz_sha,
            'partition_layout': layout,
            'version_pins': pins,
            'requested_packages': install_specs,
            'installed_package_count': len(installed_records),
            'installed_packages': installed_records,
            'apk_system_audit_entries': 0,
            'track_counts': {
                t: sum(1 for r in installed_records if r['track'] == t)
                for t in VALID_TRACKS
            },
            'track1_elf_audit': repo_manifest['track1_elf_audit'],
        }
        if toolchain is not None and build_root is not None:
            manifest['m2_generation_id'] = toolchain['generation_id']
            manifest['m2_bootstrap_uapi'] = toolchain['kernel_uapi_version']
            manifest['native_root_uapi'] = build_root['installed_apks']['linux-uapi-headers']
        installer_output = None
        if installer_enabled:
            manifest['installer_iso'] = {
                'path': str(installer_path),
                'sha256': sha256_file(staged_iso),
                'offline_index_sha256': installer_catalog['repo_index_sha256'],
                'base_package_count': installer_catalog['base_package_count'],
                'components': [entry['id'] for entry in installer_catalog['components']],
                'additional_apks': installer_catalog['additional_apks'],
            }
            installer_output = (installer_path, staged_iso)
        if (kernel_manifest_path.with_name(kernel_manifest_path.name + '.pending').exists()
                or kernel_sha != sha256_file(kernel_manifest_path) or config_sha != sha256_file(config_path)):
            raise RuntimeError('Kernel manifest or configuration changed during image assembly')
        commit_image_artifacts(output_path, tmp_out, manifest_output, manifest, installer=installer_output)
        return manifest
